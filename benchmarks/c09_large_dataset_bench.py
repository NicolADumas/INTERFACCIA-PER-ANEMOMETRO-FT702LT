"""V1.2.1 C09 — Large Dataset & Accelerated Scalability Validation (Levels A, B, C, D).

Executes cleanly separated validation levels:
  - Level A (Temporal clock acceleration): 7-day SamplingScheduler drift & 32-bit millis rollover.
  - Level B (Nominal Data Volume): Real SQLite WAL + RawLogger + Streaming Export + Pagination
            at 1h (18k raw / 3.6k LUT), 8h (144k / 28.8k), 24h (432k / 86.4k), and 7d (3.024M / 604.8k LUT)
            plus comparison of SessionStorage.estimate_storage_planning() vs real DB size.
  - Level C (Full Productive Pipeline): SimulatedDataSource @ 100 Hz -> AcquisitionController ->
            AcquisitionBuffer -> SamplingScheduler -> SessionManager -> SessionStorage + reconciliation.
  - Level D (GUI with Historical Data): LookupTableWidget pagination latency on 86,400-row (24h) SQLite DB.

Resource safety: checks disk free space before running and deletes temporary DBs on exit.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.raw_logger import RawLogger
from gui_python.acquisition.sampling_scheduler import SamplingScheduler
from gui_python.core.clock import UINT32_MOD, ArduinoMillisUnwrapper
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    WindSample,
)
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.exporter import ExportProfile, export_lookup_csv, export_statistics_summary
from gui_python.storage.session_storage import SCHEMA_SQL, SessionStorage


def _level_a_temporal_clock() -> dict[str, Any]:
    t0_ns = 1_000_000_000_000
    t0_utc = datetime(2026, 12, 4, 0, 0, 0, tzinfo=timezone.utc)
    sched = SamplingScheduler(1.0, t0_ns, t0_utc)
    n_7d = 7 * 86_400  # 604,800 intervals
    b_7d = sched.boundary_ns(n_7d)
    drift_ns = b_7d - (t0_ns + n_7d * 1_000_000_000)

    # 32-bit millis() wrap-around simulation across 60 days (> 49.7d rollover!)
    # Step by 60,000 ms (1 min) -> 86,400 steps = 60 days, crossing 2^32 smoothly within the 10-min rollover guard
    u = ArduinoMillisUnwrapper()
    t_cur = 0
    resets = 0
    step_ms = 60_000
    n_steps = 86_400
    for step in range(n_steps):
        raw_ms = (step * step_ms) % UINT32_MOD
        unwrapped, is_reset = u.update(raw_ms, t0_ns + step * step_ms * 1_000_000)
        if is_reset:
            resets += 1
        t_cur = unwrapped
    return {
        "scheduler_7d_intervals": n_7d,
        "scheduler_drift_ns": drift_ns,
        "millis_rollover_60d_final_ms": t_cur,
        "millis_false_resets": resets,
        "pass": (drift_ns == 0 and resets == 0 and t_cur == (n_steps - 1) * step_ms),
    }


def _populate_nominal_sqlite_db(
    db_path: Path,
    *,
    session_id: str,
    n_raw: int,
    n_lut: int,
) -> dict[str, Any]:
    """Create a schema-identical SQLite WAL DB with exact nominal raw & LUT row volumes."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(SCHEMA_SQL)

        # Insert exact n_lut rows in 10k chunks
        chunk = 10_000
        for start in range(1, n_lut + 1, chunk):
            end = min(n_lut, start + chunk - 1)
            batch = [
                (
                    session_id,
                    i,
                    float(i),
                    "2026-12-04T00:00:00.000Z",
                    float(i - 1),
                    float(i),
                    i * 1000,
                    "2026-12-04T00:00:00.000Z",
                    10.0,
                    5.0 + (i % 15) * 0.5,
                    float((i * 3) % 360),
                    float((i * 3) % 360),
                    "0",
                    1,
                    1,
                    "VALID",
                    5,
                    5,
                    0,
                    4.5,
                    12.5,
                    0.4,
                    0.99,
                    "SIMULATION",
                )
                for i in range(start, end + 1)
            ]
            conn.executemany(
                """
                INSERT INTO lookup_rows (
                    session_id, sample_index, t_s, timestamp_utc,
                    window_start_s, window_end_s, arduino_ms, received_timestamp_utc,
                    sample_age_ms, wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                    sensor_status, checksum_ok, is_valid, quality_code,
                    n_received, n_valid, n_invalid,
                    speed_min_mps, speed_max_mps, speed_std_mps, direction_resultant, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
            conn.commit()

        # Insert exact n_raw rows in 25k chunks
        raw_chunk = 25_000
        for start in range(1, n_raw + 1, raw_chunk):
            end = min(n_raw, start + raw_chunk - 1)
            rbatch = [
                (
                    session_id,
                    i,
                    "SCALE",
                    i * 200,
                    i * 200,
                    i * 200_000_000,
                    "2026-12-04T00:00:00.000Z",
                    5.0 + (i % 15) * 0.5,
                    (i * 3) % 360,
                    float((i * 3) % 360),
                    "0",
                    1,
                    1,
                    "VALID",
                    "SIMULATION",
                )
                for i in range(start, end + 1)
            ]
            conn.executemany(
                """
                INSERT INTO raw_samples (
                    session_id, sequence_id, connection_id,
                    arduino_ms, arduino_unwrapped_ms,
                    received_monotonic_ns, received_timestamp_utc,
                    wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                    sensor_status, checksum_ok, is_valid, quality_code, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rbatch,
            )
            conn.commit()

        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    finally:
        conn.close()
    write_s = time.perf_counter() - t0

    # Integrity & indexed pagination checks
    ti0 = time.perf_counter()
    ok_int, int_msg = SessionStorage.verify_integrity(db_path)
    int_s = time.perf_counter() - ti0

    tp0 = time.perf_counter()
    p_first = SessionStorage.fetch_lookup_page(db_path, offset=0, limit=500)
    p_mid = SessionStorage.fetch_lookup_page(db_path, offset=max(0, n_lut // 2), limit=500)
    p_last = SessionStorage.fetch_lookup_page(db_path, offset=max(0, n_lut - 500), limit=500)
    page_ms = (time.perf_counter() - tp0) * 1000.0

    # Streaming CSV export of complete LUT + O(1) RAM peak measurement
    csv_path = db_path.with_suffix(".csv")
    tracemalloc.start()
    _, peak0 = tracemalloc.get_traced_memory()
    te0 = time.perf_counter()
    export_lookup_csv(db_path, csv_path, profile=ExportProfile.STANDARD)
    export_s = time.perf_counter() - te0
    _, peak1 = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    db_mb = db_path.stat().st_size / (1024 * 1024)
    csv_mb = csv_path.stat().st_size / (1024 * 1024)
    raw_cnt, lut_cnt = SessionStorage.count_rows(db_path)

    # Compare against SessionStorage.estimate_storage_planning
    days_eq = n_lut / 86_400.0
    plan = SessionStorage.estimate_storage_planning(
        db_path.parent, poll_hz=5.0, sampling_period_s=1.0, save_raw=True
    )
    est_mb = round(plan["estimated_daily_mb"] * days_eq, 2)

    return {
        "n_raw": raw_cnt,
        "n_lut": lut_cnt,
        "days_equivalent": round(days_eq, 3),
        "write_s": round(write_s, 2),
        "db_size_mb": round(db_mb, 2),
        "estimated_db_mb_empirical": est_mb,
        "ratio_real_vs_est": round(db_mb / max(0.01, est_mb), 2),
        "integrity_ok": ok_int,
        "integrity_msg": int_msg,
        "integrity_s": round(int_s, 2),
        "pagination_3pages_ms": round(page_ms, 2),
        "page_bounds_ok": (
            p_first[0].sample_index == 1
            and p_last[-1].sample_index == n_lut
            and len(p_mid) > 0
        ),
        "lut_csv_export_s": round(export_s, 2),
        "lut_csv_rows_per_s": round(n_lut / max(1e-6, export_s), 1),
        "lut_csv_size_mb": round(csv_mb, 2),
        "export_peak_tracemalloc_mb": round(max(0.0, (peak1 - peak0) / (1024 * 1024)), 3),
    }


def _level_c_full_pipeline(tmp_root: Path) -> dict[str, Any]:
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.1
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_root / "level_c")
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.RANDOM_CONTROLLED,
            rate_hz=100.0,
            seed=2026,
        )
        ctrl.connect_source(src, simulation_scenario="RANDOM_CONTROLLED", simulation_seed=2026)
        time.sleep(0.15)
        ctrl.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        time.sleep(3.0)
        ctrl.stop_measurement()
        ctrl.stop_connection()
        rec = ctrl.get_reconciliation()
        db_p = ctrl.session_manager.current_db_path
        ok_int, _ = SessionStorage.verify_integrity(db_p) if db_p else (False, "missing")
        return {
            "rate_hz": 100.0,
            "duration_s": 3.0,
            "reconciliation": rec.__dict__,
            "integrity_ok": ok_int,
            "pass": (
                ok_int
                and rec.dropped_sample_queue == 0
                and rec.dropped_storage_queue == 0
                and rec.valid_samples >= 200
                and rec.raw_committed_storage == rec.raw_enqueued_storage
                and rec.lut_rows_committed >= rec.lut_rows_generated
            ),
        }
    finally:
        ctrl.shutdown()


def _level_d_gui_historical_24h(db_24h: Path) -> dict[str, Any]:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.widgets.lookup_table import LookupTableWidget

    app = QApplication.instance() or QApplication([])
    w = LookupTableWidget(page_size=1000)
    try:
        w._total_rows = 86_400
        w._db_path = db_24h
        lat_ms: list[float] = []
        for pg_idx in (0, 20, 43, 65, 85):
            t0 = time.perf_counter()
            w._load_db_page(pg_idx)
            app.processEvents()
            lat_ms.append(round((time.perf_counter() - t0) * 1000.0, 2))
        return {
            "total_rows": 86_400,
            "page_size": 1000,
            "pages_tested": [0, 20, 43, 65, 85],
            "load_latencies_ms": lat_ms,
            "max_page_load_ms": max(lat_ms),
            "last_page_row_count": w.model.rowCount(),
            "pass": (max(lat_ms) < 500.0 and w.model.rowCount() == 1000),
        }
    finally:
        w.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-7d", action="store_true", default=True)
    ap.add_argument("--out", type=Path, default=Path("benchmarks/results/c09_large_dataset.json"))
    args = ap.parse_args()

    tmp_root = Path(tempfile.mkdtemp(prefix="ft702lt_c09_scale_"))
    free_mb = shutil.disk_usage(tmp_root).free / (1024 * 1024)
    if free_mb < 3000.0:
        print(f"Insufficient disk space ({free_mb:.0f} MB < 3000 MB)")
        shutil.rmtree(tmp_root, ignore_errors=True)
        return 2

    res: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "disk_free_before_mb": round(free_mb, 1),
        "level_a_temporal": _level_a_temporal_clock(),
        "level_b_volumes": {},
    }

    try:
        # SCALE-01 (1h), SCALE-02 (8h), SCALE-03 (24h)
        for label, n_raw, n_lut in (
            ("SCALE-01_1h", 18_000, 3_600),
            ("SCALE-02_8h", 144_000, 28_800),
            ("SCALE-03_24h", 432_000, 86_400),
        ):
            dbp = tmp_root / f"{label}.sqlite3"
            res["level_b_volumes"][label] = _populate_nominal_sqlite_db(
                dbp, session_id=label, n_raw=n_raw, n_lut=n_lut
            )
            if label != "SCALE-03_24h":
                dbp.unlink(missing_ok=True)
                dbp.with_suffix(".csv").unlink(missing_ok=True)

        # Level D GUI on real 24h (86,400 LUT rows) database!
        db_24h = tmp_root / "SCALE-03_24h.sqlite3"
        res["level_d_gui_24h"] = _level_d_gui_historical_24h(db_24h)
        # Also test streaming stats export on 24h DB (432k raw + 86.4k LUT)
        meta_24h = SessionMetadata(
            session_id="SCALE-03_24h",
            start_time_utc="2026-12-04T00:00:00.000Z",
            sampling_period_s=1.0,
            save_raw_enabled=True,
            session_state=SessionState.COMPLETED,
        )
        tracemalloc.start()
        _, sp0 = tracemalloc.get_traced_memory()
        ts0 = time.perf_counter()
        export_statistics_summary(db_24h, meta_24h, tmp_root / "stats_24h.json")
        stats_24h_s = time.perf_counter() - ts0
        _, sp1 = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        res["level_b_volumes"]["SCALE-03_24h"]["streaming_stats_export_s"] = round(stats_24h_s, 2)
        res["level_b_volumes"]["SCALE-03_24h"]["streaming_stats_peak_mb"] = round(
            max(0.0, (sp1 - sp0) / (1024 * 1024)), 3
        )
        db_24h.unlink(missing_ok=True)
        db_24h.with_suffix(".csv").unlink(missing_ok=True)

        # SCALE-05 (7d nominal: 3,024,000 raw + 604,800 LUT!)
        if args.include_7d:
            db_7d = tmp_root / "SCALE-05_7d.sqlite3"
            res["level_b_volumes"]["SCALE-05_7d"] = _populate_nominal_sqlite_db(
                db_7d, session_id="SCALE-05_7d", n_raw=3_024_000, n_lut=604_800
            )
            db_7d.unlink(missing_ok=True)
            db_7d.with_suffix(".csv").unlink(missing_ok=True)

        # Level C Full Pipeline Accelerated (100 Hz)
        res["level_c_pipeline"] = _level_c_full_pipeline(tmp_root)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
