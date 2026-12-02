"""Atomic CSV/JSON exporters supporting Standard UTF-8 and Italian Excel profiles."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
import threading
from typing import Any, Iterable, Optional

from gui_python.acquisition.raw_logger import RawLogger
from gui_python.analysis.wind_statistics import (
    WindStatistics,
    compute_wind_statistics_from_lookup,
    compute_wind_statistics_from_samples,
)
from gui_python.core.models import LookupRow, QualityCode, SessionMetadata, StatisticsSource, WindSample
from gui_python.storage.session_storage import SessionStorage


class ExportCancelledError(RuntimeError):
    """Raised when a streaming export is cancelled cleanly via cancel_event (P04.6)."""


class ExportProfile(str, Enum):
    STANDARD = "STANDARD"      # UTF-8, comma delimiter, dot decimal
    EXCEL_IT = "EXCEL_IT"      # UTF-8-SIG (BOM), semicolon delimiter, comma decimal


LOOKUP_CSV_COLUMNS: tuple[str, ...] = (
    "session_id",
    "sample_index",
    "t_s",
    "timestamp_utc",
    "window_start_s",
    "window_end_s",
    "arduino_ms",
    "received_timestamp_utc",
    "sample_age_ms",
    "wind_speed_mps",
    "wind_dir_raw_deg",
    "wind_dir_corrected_deg",
    "sensor_status",
    "checksum_ok",
    "is_valid",
    "quality_code",
    "n_received",
    "n_valid",
    "n_invalid",
    "speed_min_mps",
    "speed_max_mps",
    "speed_std_mps",
    "direction_resultant",
    "source",
)

RAW_CSV_COLUMNS: tuple[str, ...] = (
    "session_id",
    "sequence_id",
    "connection_id",
    "arduino_ms",
    "arduino_unwrapped_ms",
    "received_monotonic_ns",
    "received_timestamp_utc",
    "wind_speed_mps",
    "wind_dir_raw_deg",
    "wind_dir_corrected_deg",
    "sensor_status",
    "checksum_ok",
    "is_valid",
    "quality_code",
    "source",
)


@dataclass(frozen=True)
class ExportBundleResult:
    lookup_csv: Path
    raw_csv: Optional[Path]
    metadata_json: Path
    statistics_json: Path


def format_ts_tag(sampling_period_s: float) -> str:
    if float(sampling_period_s).is_integer():
        return f"Ts{int(sampling_period_s)}s"
    return f"Ts{sampling_period_s:g}s".replace(".", "p")


def build_default_export_filename(
    metadata: SessionMetadata,
    suffix: str = "",
    ext: str = "csv",
) -> str:
    """Build canonical export filename:
    FT702LT_2026-12-02_12-45-00_Ts1s_SNAPSHOT_a82f.csv
    """
    # start_time_utc is ISO 8601 like 2026-12-02T12:45:00.123Z
    ts_part = metadata.start_time_utc[:19].replace("T", "_").replace(":", "-")
    ts_tag = format_ts_tag(metadata.sampling_period_s)
    mode_tag = metadata.sampling_mode.value
    short_id = metadata.session_id.split("_")[-1]
    sim_tag = "_SIM" if metadata.source.value == "SIMULATION" else ""
    extra = f"_{suffix}" if suffix else ""
    return f"{metadata.sensor_model}_{ts_part}_{ts_tag}_{mode_tag}{sim_tag}_{short_id}{extra}.{ext}"


def _format_cell(val: Any, decimal_sep: str) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, float):
        text = f"{val:.6g}" if abs(val) >= 1e-4 or val == 0.0 else f"{val:.6f}"
        # Keep clean standard decimal representation without scientific notation for typical wind ranges
        if "e" not in text and "E" not in text:
            s = f"{val:.4f}".rstrip("0").rstrip(".")
            if s == "-0":
                s = "0"
        else:
            s = text
        return s.replace(".", decimal_sep) if decimal_sep != "." else s
    return str(val)


def _profile_params(profile: ExportProfile) -> tuple[str, str, str]:
    if profile == ExportProfile.EXCEL_IT:
        return "utf-8-sig", ";", ","
    return "utf-8", ",", "."


def _atomic_write_csv(
    dest_path: Path,
    headers: Iterable[str],
    rows_iter: Iterable[list[Any]],
    profile: ExportProfile,
    *,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_name(dest_path.name + ".tmp")
    encoding, delimiter, decimal_sep = _profile_params(profile)

    try:
        with tmp_path.open("w", encoding=encoding, newline="") as fh:
            writer = csv.writer(fh, delimiter=delimiter)
            writer.writerow(list(headers))
            for idx, row in enumerate(rows_iter):
                if cancel_event is not None and (idx & 0xFF) == 0 and cancel_event.is_set():
                    raise ExportCancelledError("Esportazione CSV annullata dall'utente.")
                writer.writerow([_format_cell(v, decimal_sep) for v in row])
            if cancel_event is not None and cancel_event.is_set():
                raise ExportCancelledError("Esportazione CSV annullata dall'utente.")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest_path)
        return dest_path
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _atomic_write_json(dest_path: Path, payload: dict[str, Any]) -> Path:
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_name(dest_path.name + ".tmp")
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest_path)
        return dest_path
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def export_lookup_csv(
    db_path: Path,
    dest_path: Path,
    profile: ExportProfile = ExportProfile.STANDARD,
    *,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    """Export complete Lookup Table from authoritative SQLite database atomically (streaming)."""

    def row_gen() -> Iterable[list[Any]]:
        for r in SessionStorage.iter_lookup_rows(db_path):
            yield [
                r.session_id,
                r.sample_index,
                r.t_s,
                r.timestamp_utc,
                r.window_start_s,
                r.window_end_s,
                r.arduino_ms,
                r.received_timestamp_utc,
                r.sample_age_ms,
                r.wind_speed_mps,
                r.wind_dir_raw_deg,
                r.wind_dir_corrected_deg,
                r.sensor_status,
                r.checksum_ok,
                r.is_valid,
                r.quality_code.value,
                r.n_received,
                r.n_valid,
                r.n_invalid,
                r.speed_min_mps,
                r.speed_max_mps,
                r.speed_std_mps,
                r.direction_resultant,
                r.source.value,
            ]

    return _atomic_write_csv(
        dest_path, LOOKUP_CSV_COLUMNS, row_gen(), profile, cancel_event=cancel_event
    )


def export_raw_csv(
    db_path: Path,
    session_id: str,
    dest_path: Path,
    profile: ExportProfile = ExportProfile.STANDARD,
    *,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    """Export complete raw samples table from SQLite atomically (streaming)."""

    def row_gen() -> Iterable[list[Any]]:
        for s in SessionStorage.iter_raw_samples(db_path):
            yield [
                session_id,
                s.sequence_id,
                s.connection_id,
                s.arduino_ms,
                s.arduino_unwrapped_ms,
                s.received_monotonic_ns,
                s.received_timestamp_utc,
                s.wind_speed_mps,
                s.wind_dir_raw_deg,
                s.wind_dir_corrected_deg,
                s.sensor_status,
                s.checksum_ok,
                s.is_valid,
                s.quality_code.value,
                s.source.value,
            ]

    return _atomic_write_csv(
        dest_path, RAW_CSV_COLUMNS, row_gen(), profile, cancel_event=cancel_event
    )


def export_metadata_json(metadata: SessionMetadata, dest_path: Path) -> Path:
    return _atomic_write_json(dest_path, metadata.to_dict())


def _compute_streaming_statistics_from_db(db_path: Path) -> tuple[WindStatistics, WindStatistics]:
    """O(1)-RAM Welford + circular statistics over SQLite tables (never materializes full lists)."""
    raw_acc = RawLogger(enabled=True)
    for sample in SessionStorage.iter_raw_samples(db_path):
        raw_acc.record(sample)
    raw_stats = raw_acc.get_statistics()

    lut_acc = RawLogger(enabled=True)
    for r in SessionStorage.iter_lookup_rows(db_path):
        lut_acc.record(
            WindSample(
                sequence_id=r.sample_index,
                connection_id="lut",
                arduino_ms=r.arduino_ms,
                arduino_unwrapped_ms=r.arduino_ms,
                received_monotonic_ns=0,
                received_timestamp_utc=r.timestamp_utc,
                wind_speed_mps=r.wind_speed_mps,
                wind_dir_raw_deg=int(round(r.wind_dir_raw_deg)) if r.wind_dir_raw_deg is not None else None,
                wind_dir_corrected_deg=r.wind_dir_corrected_deg,
                sensor_status=r.sensor_status or "",
                checksum_ok=r.checksum_ok,
                is_valid=r.is_valid,
                quality_code=r.quality_code,
                source=r.source,
            )
        )
    s_lut = lut_acc.get_statistics()
    lut_stats = WindStatistics(
        source_basis=StatisticsSource.LOOKUP_TABLE,
        n_total=s_lut.n_total,
        n_valid=s_lut.n_valid,
        n_invalid=s_lut.n_invalid,
        n_calm=s_lut.n_calm,
        valid_percent=s_lut.valid_percent,
        last_valid_speed_mps=s_lut.last_valid_speed_mps,
        speed_mean_mps=s_lut.speed_mean_mps,
        speed_min_mps=s_lut.speed_min_mps,
        speed_max_mps=s_lut.speed_max_mps,
        speed_std_mps=s_lut.speed_std_mps,
        n_direction_samples=s_lut.n_direction_samples,
        mean_direction_deg=s_lut.mean_direction_deg,
        direction_resultant=s_lut.direction_resultant,
        circular_std_deg=s_lut.circular_std_deg,
        direction_indeterminate=s_lut.direction_indeterminate,
        vector_mean_direction_deg=s_lut.vector_mean_direction_deg,
        vector_mean_speed_mps=s_lut.vector_mean_speed_mps,
        vector_direction_indeterminate=s_lut.vector_direction_indeterminate,
    )
    return raw_stats, lut_stats


def export_statistics_summary(
    db_path: Path,
    metadata: SessionMetadata,
    dest_path: Path,
) -> Path:
    """Export experimental statistics computed in O(1) RAM on RAW_VALID and LOOKUP_TABLE bases."""
    raw_stats, lut_stats = _compute_streaming_statistics_from_db(db_path)
    payload = {
        "session_id": metadata.session_id,
        "source": metadata.source.value,
        "sampling_period_s": metadata.sampling_period_s,
        "sampling_mode": metadata.sampling_mode.value,
        "direction_offset_deg": metadata.direction_offset_deg,
        "direction_reference": metadata.direction_reference.value,
        "note": (
            "speed_max_mps rappresenta la velocità massima registrata nel periodo e NON una "
            "raffica meteorologica standardizzata WMO (che richiede un intervallo di aggregazione dedicato)."
        ),
        "statistics_raw_valid": raw_stats.to_dict(),
        "statistics_lookup_table": lut_stats.to_dict(),
    }
    return _atomic_write_json(dest_path, payload)


def export_full_session_bundle(
    db_path: Path,
    metadata: SessionMetadata,
    output_dir: Path,
    profile: ExportProfile = ExportProfile.STANDARD,
    *,
    cancel_event: Optional[threading.Event] = None,
) -> ExportBundleResult:
    """Export LUT CSV, Raw CSV (if available), metadata JSON, and statistics JSON."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    lut_name = build_default_export_filename(metadata, suffix="", ext="csv")
    raw_name = build_default_export_filename(metadata, suffix="RAW", ext="csv")
    meta_name = build_default_export_filename(metadata, suffix="META", ext="json")
    stats_name = build_default_export_filename(metadata, suffix="STATS", ext="json")

    lut_path = export_lookup_csv(
        db_path, output_dir / lut_name, profile=profile, cancel_event=cancel_event
    )
    raw_cnt, _ = SessionStorage.count_rows(db_path)
    raw_path: Optional[Path] = None
    if raw_cnt > 0:
        raw_path = export_raw_csv(
            db_path,
            metadata.session_id,
            output_dir / raw_name,
            profile=profile,
            cancel_event=cancel_event,
        )
    meta_path = export_metadata_json(metadata, output_dir / meta_name)
    stats_path = export_statistics_summary(db_path, metadata, output_dir / stats_name)

    return ExportBundleResult(
        lookup_csv=lut_path,
        raw_csv=raw_path,
        metadata_json=meta_path,
        statistics_json=stats_path,
    )
