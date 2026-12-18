"""Minimal standalone experimental data collection tool for FT702LT V1.5 (R12).

Completely separate from the ordinary GUI runtime (ZERO automatic persistence, ZERO database).
Reuses DirectRS485DataSource + FT702LT protocol/validation without opening COM concurrently
with the GUI (close the GUI before running a physical capture on COM4).

Outputs:
- <out>.csv         : chronological D0 (original) + D1 (validated/transformed) + optional D2 (filtered) columns
- <out>.meta.json   : trial metadata, known sensor config, experimental conditions, reference info
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import sys
import time
from typing import Any, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.core.events import SampleEvent, SourceErrorEvent
from gui_python.core.models import DirectionReference, QualityCode
from gui_python.gui.widgets.wind_compass import CircularDirectionFilter


CSV_COLUMNS: tuple[str, ...] = (
    "trial_id",
    "sequence_id",
    "received_timestamp_utc",
    "received_monotonic_ns",
    "raw_speed_mps",
    "raw_dir_deg",
    "corrected_dir_deg",
    "sensor_status",
    "checksum_ok",
    "is_valid",
    "quality_code",
    "q1_digital_integrity",
    "q2_instrumental_validity",
    "q3_physical_significance",
    "q4_metrological_reliability",
    "direction_reference",
    "direction_offset_deg",
    "raw_frame",
    "filtered_dir_deg",
    "coherence_r",
    "filter_is_coherent",
)


def capture_experimental_dataset(
    *,
    port: str,
    duration_s: float,
    output_csv: Path,
    trial_id: str = "E00_TRIAL",
    sensor_id: str = "FT702LT_UNKNOWN",
    baud_rate: int = 19200,
    enable_cu: bool = False,
    acquisition_interval_s: float = 0.2,
    direction_offset_deg: float = 0.0,
    direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE,
    conditions: str = "UNSPECIFIED",
    known_sensor_config: Optional[dict[str, Any]] = None,
    tau_signal_s: float = 0.800,
    serial_factory: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    """Capture an explicit experimental dataset from FT702LT into CSV + sidecar JSON metadata."""
    out_csv = Path(output_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    meta_path = out_csv.with_suffix(".meta.json")

    ev_q: "queue.Queue[object]" = queue.Queue(maxsize=4096)
    src = DirectRS485DataSource(
        port=port,
        baud_rate=baud_rate,
        event_queue=ev_q,
        enable_cu=enable_cu,
        acquisition_interval_s=acquisition_interval_s,
        direction_offset_deg=direction_offset_deg,
        calm_threshold_mps=0.0,
        serial_factory=serial_factory,
    )

    circ_filter = CircularDirectionFilter(tau_signal_s=tau_signal_s)
    rows_written = 0
    valid_rows = 0
    calm_rows = 0
    errors: list[str] = []
    started_utc = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()

    src.start()
    try:
        with out_csv.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(CSV_COLUMNS))
            writer.writeheader()

            while (time.monotonic() - t0) < duration_s:
                try:
                    ev = ev_q.get(timeout=0.05)
                except queue.Empty:
                    continue

                if isinstance(ev, SourceErrorEvent):
                    errors.append(f"{ev.code}: {ev.message}")
                    if ev.fatal:
                        break
                    continue

                if not isinstance(ev, SampleEvent):
                    continue

                s = ev.sample
                qdims = s.quality_dimensions
                filt_dir: Optional[float] = None
                coh_r: Optional[float] = None
                filt_coh: Optional[bool] = None

                if s.is_valid:
                    valid_rows += 1
                    if s.quality_code == QualityCode.CALM:
                        calm_rows += 1
                        circ_filter.notify_calm(s.received_monotonic_ns)
                    elif s.wind_dir_corrected_deg is not None:
                        filt_dir, coh_r, filt_coh = circ_filter.update(
                            float(s.wind_dir_corrected_deg),
                            s.received_monotonic_ns,
                            connection_id=s.connection_id,
                            sequence_id=s.sequence_id,
                        )

                eff_ref = (
                    DirectionReference.UNVERIFIED_OFFSET
                    if (direction_reference == DirectionReference.SENSOR_RELATIVE and abs(direction_offset_deg % 360.0) > 1e-6)
                    else direction_reference
                )

                writer.writerow(
                    {
                        "trial_id": trial_id,
                        "sequence_id": s.sequence_id,
                        "received_timestamp_utc": s.received_timestamp_utc,
                        "received_monotonic_ns": s.received_monotonic_ns,
                        "raw_speed_mps": "" if s.wind_speed_mps is None else f"{s.wind_speed_mps:.3f}",
                        "raw_dir_deg": "" if s.wind_dir_raw_deg is None else str(s.wind_dir_raw_deg),
                        "corrected_dir_deg": "" if s.wind_dir_corrected_deg is None else f"{s.wind_dir_corrected_deg:.4f}",
                        "sensor_status": s.sensor_status,
                        "checksum_ok": "" if s.checksum_ok is None else str(s.checksum_ok),
                        "is_valid": str(s.is_valid),
                        "quality_code": s.quality_code.value,
                        "q1_digital_integrity": qdims.digital_integrity.value,
                        "q2_instrumental_validity": qdims.instrumental_validity.value,
                        "q3_physical_significance": qdims.physical_significance.value,
                        "q4_metrological_reliability": qdims.metrological_reliability.value,
                        "direction_reference": eff_ref.value,
                        "direction_offset_deg": f"{direction_offset_deg:.2f}",
                        "raw_frame": ev.raw_line,
                        "filtered_dir_deg": "" if filt_dir is None else f"{filt_dir:.4f}",
                        "coherence_r": "" if coh_r is None else f"{coh_r:.5f}",
                        "filter_is_coherent": "" if filt_coh is None else str(filt_coh),
                    }
                )
                rows_written += 1
    finally:
        src.stop()

    finished_utc = datetime.now(timezone.utc).isoformat()
    metadata = {
        "trial_id": trial_id,
        "sensor_id": sensor_id,
        "port": port,
        "baud_rate": baud_rate,
        "enable_cu": enable_cu,
        "acquisition_interval_s": acquisition_interval_s,
        "direction_reference": direction_reference.value,
        "direction_offset_deg": direction_offset_deg,
        "calm_speed_threshold_mps": 0.0,
        "tau_signal_s_visual_reference": tau_signal_s,
        "experimental_conditions": conditions,
        "known_sensor_config": known_sensor_config or {
            "primary_handbook": "FT702LT Turbine Control Wind Sensor — User Handbook, A4781, Issue 4, August 2005",
            "model_variant": "UNKNOWN / NOT VERIFIED",
            "serial_number": "UNKNOWN / NOT VERIFIED",
            "firmware_build": "UNKNOWN / NOT VERIFIED",
            "full_scale_mps": "UNKNOWN / NOT VERIFIED (handbook nominal 0..50 m/s; software validates 0..50 m/s)",
            "internal_filter_FL": "UNKNOWN / NOT VERIFIED (handbook §3.8.9 p. 24 factory default: enabled, 8-sample moving average, ~1 s response)",
            "internal_offset_CF": "UNKNOWN / NOT VERIFIED",
            "user_calibration_UC": "UNKNOWN / NOT VERIFIED",
            "heater_config_HT": "UNKNOWN / NOT VERIFIED",
        },
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "elapsed_s": round(time.monotonic() - t0, 3),
        "rows_written": rows_written,
        "valid_rows": valid_rows,
        "calm_rows": calm_rows,
        "errors": errors,
        "csv_file": out_csv.name,
    }
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    return metadata


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FT702LT V1.5 standalone experimental dataset capture (R12).")
    parser.add_argument("--port", required=True, help="Porta COM (es. COM4; chiudere prima la GUI)")
    parser.add_argument("--baud", type=int, default=19200, help="Baud rate RS485 (default 19200)")
    parser.add_argument("--duration", type=float, default=60.0, help="Durata acquisizione [s]")
    parser.add_argument("--trial-id", default="E01_STILL_AIR", help="Identificativo prova (es. E01..E07)")
    parser.add_argument("--sensor-id", default="FT702LT_UNKNOWN", help="Identificativo sensore")
    parser.add_argument("--conditions", default="UNSPECIFIED", help="Descrizione condizioni sperimentali")
    parser.add_argument("--offset", type=float, default=0.0, help="Offset direzionale software [deg]")
    parser.add_argument("--enable-cu", action="store_true", help="Invia CUE all'avvio (default: ascolto passivo)")
    parser.add_argument("--out", required=True, help="Percorso file CSV di output")
    args = parser.parse_args(argv)

    meta = capture_experimental_dataset(
        port=args.port,
        duration_s=args.duration,
        output_csv=Path(args.out),
        trial_id=args.trial_id,
        sensor_id=args.sensor_id,
        baud_rate=args.baud,
        enable_cu=args.enable_cu,
        direction_offset_deg=args.offset,
        conditions=args.conditions,
    )
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
