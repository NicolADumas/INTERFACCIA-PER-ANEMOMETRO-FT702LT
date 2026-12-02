"""Long-running scientific Campaign & Multi-Segment management (V1.2 P09).

Data hierarchy:
    Campaign
      ├── Segment 1 (SQLite session DB + metadata)
      ├── InterruptionRecord (explicit gap, never fabricated)
      ├── Segment 2 (SQLite session DB + metadata)
      └── ...

Guarantees:
- Atomic manifest persistence (temp file + os.replace).
- Cross-process crash recovery without losing committed SQLite rows.
- O(1)-RAM aggregate statistics across arbitrarily many segments using
  IncrementalWindStatistics (Welford + circular + vector mean).
- Never alters default Hardware Disconnected startup.
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from gui_python.acquisition.raw_logger import RawLogger
from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.core.models import (
    DataSourceType,
    DirectionReference,
    OperatorMetadata,
    QualityCode,
    SamplingMode,
    StatisticsSource,
    WindSample,
)
from gui_python.storage.exporter import ExportProfile, export_lookup_csv
from gui_python.storage.session_storage import SessionStorage


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(data, indent=2, ensure_ascii=False)
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


@dataclass
class SegmentRecord:
    """Persistent metadata for one continuous acquisition segment inside a campaign."""

    segment_id: str
    segment_index: int
    session_id: str
    db_relpath: str
    start_utc: str
    end_utc: Optional[str] = None
    status: str = "ACTIVE"  # ACTIVE | COMPLETED | INTERRUPTED
    reason: str = ""
    source: str = DataSourceType.HARDWARE.value
    sampling_period_s: float = 1.0
    sampling_mode: str = SamplingMode.SNAPSHOT.value
    n_raw_samples: int = 0
    n_lookup_rows: int = 0
    n_valid_samples: int = 0
    n_missing_lut: int = 0


@dataclass
class InterruptionRecord:
    """Explicitly recorded discontinuity between segments (never filled with synthetic data)."""

    interruption_id: str
    after_segment_id: Optional[str]
    started_utc: str
    ended_utc: Optional[str] = None
    duration_s: Optional[float] = None
    reason: str = ""
    recovery_action: str = ""


@dataclass
class CampaignMetadata:
    """Persistent metadata for a multi-hour / multi-day acquisition campaign."""

    campaign_id: str
    name: str
    created_utc: str
    updated_utc: str
    status: str = "ACTIVE"  # ACTIVE | COMPLETED | INTERRUPTED
    planned_duration_days: float = 1.0
    sampling_period_s: float = 1.0
    sampling_mode: str = SamplingMode.SNAPSHOT.value
    save_raw_enabled: bool = True
    direction_offset_deg: float = 0.0
    direction_reference: str = DirectionReference.SENSOR_RELATIVE.value
    operator: dict[str, Any] = field(default_factory=dict)
    segments: list[SegmentRecord] = field(default_factory=list)
    interruptions: list[InterruptionRecord] = field(default_factory=list)
    schema_version: str = "1.2"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "campaign_id": self.campaign_id,
            "name": self.name,
            "created_utc": self.created_utc,
            "updated_utc": self.updated_utc,
            "status": self.status,
            "planned_duration_days": self.planned_duration_days,
            "sampling_period_s": self.sampling_period_s,
            "sampling_mode": self.sampling_mode,
            "save_raw_enabled": self.save_raw_enabled,
            "direction_offset_deg": self.direction_offset_deg,
            "direction_reference": self.direction_reference,
            "operator": dict(self.operator),
            "segments": [asdict(s) for s in self.segments],
            "interruptions": [asdict(i) for i in self.interruptions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CampaignMetadata":
        return cls(
            schema_version=str(data.get("schema_version", "1.2")),
            campaign_id=str(data["campaign_id"]),
            name=str(data.get("name", data["campaign_id"])),
            created_utc=str(data.get("created_utc", "")),
            updated_utc=str(data.get("updated_utc", "")),
            status=str(data.get("status", "COMPLETED")),
            planned_duration_days=float(data.get("planned_duration_days", 1.0)),
            sampling_period_s=float(data.get("sampling_period_s", 1.0)),
            sampling_mode=str(data.get("sampling_mode", SamplingMode.SNAPSHOT.value)),
            save_raw_enabled=bool(data.get("save_raw_enabled", True)),
            direction_offset_deg=float(data.get("direction_offset_deg", 0.0)),
            direction_reference=str(
                data.get("direction_reference", DirectionReference.SENSOR_RELATIVE.value)
            ),
            operator=dict(data.get("operator", {})),
            segments=[SegmentRecord(**s) for s in data.get("segments", [])],
            interruptions=[InterruptionRecord(**i) for i in data.get("interruptions", [])],
        )


@dataclass(frozen=True)
class CampaignAggregateReport:
    """Combined O(1)-RAM statistical summary across all segments of a campaign."""

    campaign_id: str
    campaign_name: str
    status: str
    basis: StatisticsSource
    n_segments: int
    n_completed_segments: int
    n_interrupted_segments: int
    n_interruptions: int
    total_raw_rows: int
    total_lookup_rows: int
    total_missing_rows: int
    statistics: WindStatistics


class CampaignManager:
    """Manages long-running scientific campaigns, segments, interruptions, recovery, and export."""

    MANIFEST_NAME = "campaign_manifest.json"

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = Path(base_dir)
        self._campaigns_root = self._base_dir / "campaigns"
        self._campaigns_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._active_campaign: Optional[CampaignMetadata] = None
        self._active_dir: Optional[Path] = None

    @property
    def campaigns_root(self) -> Path:
        return self._campaigns_root

    @property
    def active_campaign(self) -> Optional[CampaignMetadata]:
        with self._lock:
            return self._active_campaign

    @property
    def active_campaign_dir(self) -> Optional[Path]:
        with self._lock:
            return self._active_dir

    # ------------------------------------------------------------------
    # Storage capacity planning (delegates to SessionStorage)
    # ------------------------------------------------------------------

    @staticmethod
    def estimate_storage_requirements(
        *,
        duration_days: float,
        poll_hz: float = 5.0,
        sampling_period_s: float = 1.0,
        save_raw: bool = True,
        available_disk_mb: Optional[float] = None,
        target_dir: Optional[Path] = None,
    ) -> dict[str, Any]:
        """Compute disk-space forecast and safety margin for a planned campaign."""
        days = max(0.01, float(duration_days))
        plan = SessionStorage.estimate_storage_planning(
            target_dir or Path.cwd(),
            poll_hz=poll_hz,
            sampling_period_s=sampling_period_s,
            save_raw=save_raw,
        )
        est_total_mb = round(float(plan["estimated_daily_mb"]) * days, 2)
        est_raw_rows = int(round(int(plan["samples_per_day"]) * days))
        est_lut_rows = int(round(int(plan["lut_rows_per_day"]) * days))
        avail = (
            float(available_disk_mb)
            if available_disk_mb is not None
            else float(plan["free_disk_mb"])
        )
        fits_disk = avail >= est_total_mb * 1.25
        return {
            **plan,
            "duration_days": days,
            "estimated_raw_rows": est_raw_rows,
            "estimated_lookup_rows": est_lut_rows,
            "estimated_total_mb": est_total_mb,
            "available_disk_mb": avail,
            "fits_with_25pct_margin": fits_disk,
        }

    # ------------------------------------------------------------------
    # Campaign & segment lifecycle
    # ------------------------------------------------------------------

    def create_campaign(
        self,
        *,
        name: str,
        planned_duration_days: float = 1.0,
        sampling_period_s: float = 1.0,
        sampling_mode: SamplingMode = SamplingMode.SNAPSHOT,
        save_raw_enabled: bool = True,
        direction_offset_deg: float = 0.0,
        direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE,
        operator: Optional[OperatorMetadata] = None,
    ) -> tuple[CampaignMetadata, Path]:
        """Create and persist a new campaign folder and manifest."""
        with self._lock:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            short_id = uuid.uuid4().hex[:6]
            cid = f"CMP_{ts}_{short_id}"
            cdir = self._campaigns_root / cid
            cdir.mkdir(parents=True, exist_ok=True)
            now_iso = _utc_now_iso()
            meta = CampaignMetadata(
                campaign_id=cid,
                name=(name or cid).strip(),
                created_utc=now_iso,
                updated_utc=now_iso,
                status="ACTIVE",
                planned_duration_days=max(0.01, float(planned_duration_days)),
                sampling_period_s=float(sampling_period_s),
                sampling_mode=sampling_mode.value,
                save_raw_enabled=bool(save_raw_enabled),
                direction_offset_deg=float(direction_offset_deg),
                direction_reference=direction_reference.value,
                operator=asdict(operator) if operator is not None else {},
            )
            self._active_campaign = meta
            self._active_dir = cdir
            self._save_manifest(meta, cdir)
            return meta, cdir

    def open_segment(
        self,
        *,
        session_id: str,
        db_path: Path,
        source: DataSourceType = DataSourceType.HARDWARE,
        sampling_period_s: Optional[float] = None,
        sampling_mode: Optional[SamplingMode] = None,
        reason: str = "INITIAL",
    ) -> SegmentRecord:
        """Register a new acquisition segment in the active campaign."""
        with self._lock:
            if self._active_campaign is None or self._active_dir is None:
                raise RuntimeError("No active campaign. Call create_campaign() or resume_campaign() first.")

            # Close any still-open interruption timestamp
            if self._active_campaign.interruptions:
                last_int = self._active_campaign.interruptions[-1]
                if last_int.ended_utc is None:
                    now_iso = _utc_now_iso()
                    last_int.ended_utc = now_iso
                    try:
                        t0 = datetime.fromisoformat(last_int.started_utc)
                        t1 = datetime.fromisoformat(now_iso)
                        last_int.duration_s = max(0.0, round((t1 - t0).total_seconds(), 3))
                    except ValueError:
                        last_int.duration_s = None

            idx = len(self._active_campaign.segments) + 1
            seg_id = f"SEG_{idx:03d}"
            try:
                rel = str(Path(db_path).resolve().relative_to(self._active_dir.resolve()))
            except ValueError:
                rel = str(Path(db_path).resolve())

            seg = SegmentRecord(
                segment_id=seg_id,
                segment_index=idx,
                session_id=session_id,
                db_relpath=rel,
                start_utc=_utc_now_iso(),
                status="ACTIVE",
                reason=reason,
                source=source.value,
                sampling_period_s=(
                    float(sampling_period_s)
                    if sampling_period_s is not None
                    else self._active_campaign.sampling_period_s
                ),
                sampling_mode=(
                    sampling_mode.value
                    if sampling_mode is not None
                    else self._active_campaign.sampling_mode
                ),
            )
            self._active_campaign.segments.append(seg)
            self._active_campaign.status = "ACTIVE"
            self._active_campaign.updated_utc = _utc_now_iso()
            self._save_manifest(self._active_campaign, self._active_dir)
            return seg

    def close_active_segment(
        self,
        *,
        status: str = "COMPLETED",
        reason: str = "",
        n_raw_samples: int = 0,
        n_lookup_rows: int = 0,
        n_valid_samples: int = 0,
        n_missing_lut: int = 0,
    ) -> Optional[SegmentRecord]:
        """Finalize the currently active segment with exact counts."""
        with self._lock:
            if self._active_campaign is None or self._active_dir is None:
                return None
            if not self._active_campaign.segments:
                return None
            seg = self._active_campaign.segments[-1]
            if seg.status == "ACTIVE":
                seg.status = status
                seg.end_utc = _utc_now_iso()
                seg.reason = reason or seg.reason
                seg.n_raw_samples = int(n_raw_samples)
                seg.n_lookup_rows = int(n_lookup_rows)
                seg.n_valid_samples = int(n_valid_samples)
                seg.n_missing_lut = int(n_missing_lut)
                self._active_campaign.updated_utc = _utc_now_iso()
                self._save_manifest(self._active_campaign, self._active_dir)
            return seg

    def record_interruption(
        self,
        *,
        reason: str,
        recovery_action: str = "NEW_SEGMENT_PENDING",
        n_raw_samples: int = 0,
        n_lookup_rows: int = 0,
        n_valid_samples: int = 0,
        n_missing_lut: int = 0,
    ) -> InterruptionRecord:
        """Mark active segment INTERRUPTED and record an explicit InterruptionRecord."""
        with self._lock:
            if self._active_campaign is None or self._active_dir is None:
                raise RuntimeError("No active campaign.")
            prev_seg = self.close_active_segment(
                status="INTERRUPTED",
                reason=reason,
                n_raw_samples=n_raw_samples,
                n_lookup_rows=n_lookup_rows,
                n_valid_samples=n_valid_samples,
                n_missing_lut=n_missing_lut,
            )
            int_id = f"INT_{len(self._active_campaign.interruptions) + 1:03d}"
            rec = InterruptionRecord(
                interruption_id=int_id,
                after_segment_id=prev_seg.segment_id if prev_seg else None,
                started_utc=_utc_now_iso(),
                reason=reason,
                recovery_action=recovery_action,
            )
            self._active_campaign.interruptions.append(rec)
            self._active_campaign.updated_utc = _utc_now_iso()
            self._save_manifest(self._active_campaign, self._active_dir)
            return rec

    def close_campaign(self, *, status: str = "COMPLETED", reason: str = "USER_STOP") -> Optional[CampaignMetadata]:
        """Finalize active segment (if any) and close the campaign cleanly."""
        with self._lock:
            if self._active_campaign is None or self._active_dir is None:
                return None
            if self._active_campaign.segments and self._active_campaign.segments[-1].status == "ACTIVE":
                self.close_active_segment(status=status, reason=reason)
            self._active_campaign.status = status
            self._active_campaign.updated_utc = _utc_now_iso()
            self._save_manifest(self._active_campaign, self._active_dir)
            closed = self._active_campaign
            self._active_campaign = None
            self._active_dir = None
            return closed

    def resume_campaign(self, campaign_id: str) -> tuple[CampaignMetadata, Path]:
        """Load an existing campaign from disk for cross-process continuation."""
        with self._lock:
            cdir = self._campaigns_root / campaign_id
            manifest = cdir / self.MANIFEST_NAME
            if not manifest.exists():
                raise FileNotFoundError(f"Campaign manifest not found: {manifest}")
            meta = CampaignMetadata.from_dict(json.loads(manifest.read_text(encoding="utf-8")))
            self._active_campaign = meta
            self._active_dir = cdir
            return meta, cdir

    # ------------------------------------------------------------------
    # Cross-process crash recovery & historical listing
    # ------------------------------------------------------------------

    def recover_interrupted_campaigns(self) -> list[str]:
        """Mark any ACTIVE segments left by an unclean process exit as INTERRUPTED."""
        recovered_ids: list[str] = []
        with self._lock:
            for cdir in sorted(self._campaigns_root.iterdir()):
                if not cdir.is_dir():
                    continue
                manifest = cdir / self.MANIFEST_NAME
                if not manifest.exists():
                    continue
                try:
                    meta = CampaignMetadata.from_dict(
                        json.loads(manifest.read_text(encoding="utf-8"))
                    )
                except Exception:
                    continue

                dirty = False
                for seg in meta.segments:
                    if seg.status == "ACTIVE":
                        seg.status = "INTERRUPTED"
                        seg.end_utc = _utc_now_iso()
                        seg.reason = seg.reason or "UNCLEAN_PROCESS_EXIT"
                        # Re-read actual committed SQLite counts from disk
                        dbp = self._resolve_segment_db(cdir, seg)
                        if dbp.exists():
                            counts = self._inspect_db_counts(dbp)
                            seg.n_raw_samples = counts["raw"]
                            seg.n_lookup_rows = counts["lut"]
                            seg.n_valid_samples = counts["valid"]
                            seg.n_missing_lut = counts["missing"]
                        meta.interruptions.append(
                            InterruptionRecord(
                                interruption_id=f"INT_{len(meta.interruptions) + 1:03d}",
                                after_segment_id=seg.segment_id,
                                started_utc=seg.end_utc,
                                reason="UNCLEAN_PROCESS_EXIT",
                                recovery_action="RECOVERED_ON_STARTUP",
                            )
                        )
                        dirty = True

                if dirty:
                    meta.status = "INTERRUPTED"
                    meta.updated_utc = _utc_now_iso()
                    self._save_manifest(meta, cdir)
                    recovered_ids.append(meta.campaign_id)
        return recovered_ids

    def list_campaigns(self) -> list[CampaignMetadata]:
        """List all persisted campaigns sorted newest-first."""
        out: list[CampaignMetadata] = []
        for cdir in sorted(self._campaigns_root.iterdir(), reverse=True):
            manifest = cdir / self.MANIFEST_NAME
            if not manifest.exists():
                continue
            try:
                out.append(CampaignMetadata.from_dict(json.loads(manifest.read_text(encoding="utf-8"))))
            except Exception:
                continue
        return out

    # ------------------------------------------------------------------
    # O(1)-RAM Multi-segment aggregate statistics & export
    # ------------------------------------------------------------------

    def compute_campaign_aggregate_statistics(
        self,
        campaign_id: str,
        *,
        basis: StatisticsSource = StatisticsSource.LOOKUP_TABLE,
    ) -> CampaignAggregateReport:
        """Compute exact Welford + circular + vector statistics across ALL segments in O(1) RAM."""
        cdir = self._campaigns_root / campaign_id
        manifest = cdir / self.MANIFEST_NAME
        meta = CampaignMetadata.from_dict(json.loads(manifest.read_text(encoding="utf-8")))

        inc = RawLogger(enabled=True)
        total_raw = 0
        total_lut = 0
        total_missing = 0
        completed = 0
        interrupted = 0

        for seg in meta.segments:
            if seg.status == "COMPLETED":
                completed += 1
            elif seg.status == "INTERRUPTED":
                interrupted += 1

            db_path = self._resolve_segment_db(cdir, seg)
            if not db_path.exists():
                continue
            counts = self._inspect_db_counts(db_path)
            total_raw += counts["raw"]
            total_lut += counts["lut"]
            total_missing += counts["missing"]

            if basis == StatisticsSource.LOOKUP_TABLE:
                for row in SessionStorage.iter_lookup_rows(db_path):
                    inc.record(
                        WindSample(
                            sequence_id=row.sample_index,
                            connection_id=seg.segment_id,
                            arduino_ms=row.arduino_ms,
                            arduino_unwrapped_ms=row.arduino_ms,
                            received_monotonic_ns=0,
                            received_timestamp_utc=row.timestamp_utc,
                            wind_speed_mps=row.wind_speed_mps,
                            wind_dir_raw_deg=(
                                int(round(row.wind_dir_raw_deg))
                                if row.wind_dir_raw_deg is not None
                                else None
                            ),
                            wind_dir_corrected_deg=row.wind_dir_corrected_deg,
                            sensor_status=row.sensor_status or "00",
                            checksum_ok=row.checksum_ok,
                            is_valid=row.is_valid,
                            quality_code=row.quality_code,
                            source=row.source,
                        )
                    )
            else:
                for sample in SessionStorage.iter_raw_samples(db_path):
                    inc.record(sample)

        raw_snap = inc.get_statistics()
        stats = WindStatistics(
            source_basis=basis,
            n_total=raw_snap.n_total,
            n_valid=raw_snap.n_valid,
            n_invalid=raw_snap.n_invalid,
            n_calm=raw_snap.n_calm,
            valid_percent=raw_snap.valid_percent,
            last_valid_speed_mps=raw_snap.last_valid_speed_mps,
            speed_mean_mps=raw_snap.speed_mean_mps,
            speed_min_mps=raw_snap.speed_min_mps,
            speed_max_mps=raw_snap.speed_max_mps,
            speed_std_mps=raw_snap.speed_std_mps,
            n_direction_samples=raw_snap.n_direction_samples,
            mean_direction_deg=raw_snap.mean_direction_deg,
            direction_resultant=raw_snap.direction_resultant,
            circular_std_deg=raw_snap.circular_std_deg,
            direction_indeterminate=raw_snap.direction_indeterminate,
            vector_mean_direction_deg=raw_snap.vector_mean_direction_deg,
            vector_mean_speed_mps=raw_snap.vector_mean_speed_mps,
            vector_direction_indeterminate=raw_snap.vector_direction_indeterminate,
        )

        return CampaignAggregateReport(
            campaign_id=meta.campaign_id,
            campaign_name=meta.name,
            status=meta.status,
            basis=basis,
            n_segments=len(meta.segments),
            n_completed_segments=completed,
            n_interrupted_segments=interrupted,
            n_interruptions=len(meta.interruptions),
            total_raw_rows=total_raw,
            total_lookup_rows=total_lut,
            total_missing_rows=total_missing,
            statistics=stats,
        )

    def export_segment(
        self,
        *,
        campaign_id: str,
        segment_id: str,
        output_dir: Path,
        profile: ExportProfile = ExportProfile.STANDARD,
    ) -> Path:
        """Export a single segment's Lookup Table CSV atomically."""
        cdir = self._campaigns_root / campaign_id
        meta = CampaignMetadata.from_dict(
            json.loads((cdir / self.MANIFEST_NAME).read_text(encoding="utf-8"))
        )
        seg = next((s for s in meta.segments if s.segment_id == segment_id), None)
        if seg is None:
            raise KeyError(f"Segment {segment_id} not found in campaign {campaign_id}")
        db_path = self._resolve_segment_db(cdir, seg)
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"{campaign_id}_{segment_id}_lookup.csv"
        export_lookup_csv(db_path=db_path, dest_path=dest, profile=profile)
        return dest

    def export_campaign_bundle(
        self,
        *,
        campaign_id: str,
        output_dir: Path,
        profile: ExportProfile = ExportProfile.STANDARD,
    ) -> dict[str, Path]:
        """Export full campaign bundle: manifest, interruptions, aggregate stats, combined LUT."""
        cdir = self._campaigns_root / campaign_id
        meta = CampaignMetadata.from_dict(
            json.loads((cdir / self.MANIFEST_NAME).read_text(encoding="utf-8"))
        )
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        manifest_out = out / f"{campaign_id}_manifest.json"
        _atomic_write_json(manifest_out, meta.to_dict())

        # Interruptions CSV
        int_csv = out / f"{campaign_id}_interruptions.csv"
        tmp_int = int_csv.with_suffix(".csv.tmp")
        with tmp_int.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([
                "interruption_id",
                "after_segment_id",
                "started_utc",
                "ended_utc",
                "duration_s",
                "reason",
                "recovery_action",
            ])
            for intr in meta.interruptions:
                w.writerow([
                    intr.interruption_id,
                    intr.after_segment_id or "",
                    intr.started_utc,
                    intr.ended_utc or "",
                    "" if intr.duration_s is None else f"{intr.duration_s:.3f}",
                    intr.reason,
                    intr.recovery_action,
                ])
        os.replace(tmp_int, int_csv)

        # Combined LUT CSV with explicit segment_id column (streaming O(1) RAM)
        combined_lut = out / f"{campaign_id}_combined_lookup.csv"
        tmp_lut = combined_lut.with_suffix(".csv.tmp")
        sep = ";" if profile == ExportProfile.EXCEL_IT else ","
        with tmp_lut.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter=sep)
            w.writerow([
                "campaign_id",
                "segment_id",
                "sample_index",
                "t_s",
                "timestamp_utc",
                "wind_speed_mps",
                "wind_dir_raw_deg",
                "wind_dir_corrected_deg",
                "quality_code",
                "is_valid",
                "n_received",
            ])
            for seg in meta.segments:
                db_path = self._resolve_segment_db(cdir, seg)
                if not db_path.exists():
                    continue
                for row in SessionStorage.iter_lookup_rows(db_path):
                    w.writerow([
                        campaign_id,
                        seg.segment_id,
                        row.sample_index,
                        f"{row.t_s:.3f}",
                        row.timestamp_utc,
                        "" if row.wind_speed_mps is None else f"{row.wind_speed_mps:.3f}",
                        "" if row.wind_dir_raw_deg is None else f"{row.wind_dir_raw_deg:.1f}",
                        "" if row.wind_dir_corrected_deg is None else f"{row.wind_dir_corrected_deg:.1f}",
                        row.quality_code.value,
                        1 if row.is_valid else 0,
                        "" if row.n_received is None else row.n_received,
                    ])
        os.replace(tmp_lut, combined_lut)

        # Aggregate statistics JSON
        agg = self.compute_campaign_aggregate_statistics(campaign_id, basis=StatisticsSource.LOOKUP_TABLE)
        stats_out = out / f"{campaign_id}_aggregate_statistics.json"
        stats_dict = asdict(agg)
        stats_dict["basis"] = agg.basis.value
        stats_dict["statistics"]["source_basis"] = agg.statistics.source_basis.value
        _atomic_write_json(stats_out, stats_dict)

        return {
            "manifest_json": manifest_out,
            "interruptions_csv": int_csv,
            "combined_lookup_csv": combined_lut,
            "aggregate_statistics_json": stats_out,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _save_manifest(self, meta: CampaignMetadata, cdir: Path) -> None:
        _atomic_write_json(cdir / self.MANIFEST_NAME, meta.to_dict())

    @staticmethod
    def _resolve_segment_db(cdir: Path, seg: SegmentRecord) -> Path:
        p = Path(seg.db_relpath)
        return p if p.is_absolute() else (cdir / p)

    @staticmethod
    def _inspect_db_counts(db_path: Path) -> dict[str, int]:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        try:
            raw_n = conn.execute("SELECT COUNT(*) FROM raw_samples").fetchone()[0]
            lut_n = conn.execute("SELECT COUNT(*) FROM lookup_rows").fetchone()[0]
            val_n = conn.execute("SELECT COUNT(*) FROM lookup_rows WHERE is_valid = 1").fetchone()[0]
            mis_n = conn.execute(
                "SELECT COUNT(*) FROM lookup_rows WHERE quality_code = 'MISSING'"
            ).fetchone()[0]
            return {
                "raw": int(raw_n),
                "lut": int(lut_n),
                "valid": int(val_n),
                "missing": int(mis_n),
            }
        finally:
            conn.close()
