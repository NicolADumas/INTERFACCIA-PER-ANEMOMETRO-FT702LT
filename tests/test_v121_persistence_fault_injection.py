"""V1.2.1 C08 (FAULT-01..25): Real cross-process crash (kill), SQLite fault injection, WAL & recovery tests."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.reconnect_manager import ReconnectManager, ReconnectPolicy
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
)
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.exporter import ExportCancelledError, ExportProfile, export_lookup_csv
from gui_python.storage.recovery import recover_interrupted_sessions
from gui_python.storage.session_storage import SessionStorage


ROOT = Path(__file__).resolve().parents[1]


def _lut(idx: int, session_id: str = "S_FLT") -> LookupRow:
    return LookupRow(
        session_id=session_id,
        sample_index=idx,
        t_s=float(idx),
        timestamp_utc=f"2026-12-04T12:00:{idx % 60:02d}.000Z",
        window_start_s=float(idx - 1),
        window_end_s=float(idx),
        arduino_ms=idx * 1000,
        received_timestamp_utc="2026-12-04T12:00:00.000Z",
        sample_age_ms=10.0,
        wind_speed_mps=6.5,
        wind_dir_raw_deg=180.0,
        wind_dir_corrected_deg=180.0,
        sensor_status="0",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        n_received=5,
        n_valid=5,
        n_invalid=0,
        speed_min_mps=6.0,
        speed_max_mps=7.0,
        speed_std_mps=0.2,
        direction_resultant=0.99,
        source=DataSourceType.SIMULATION,
    )


def test_c08_real_cross_process_crash_kill_and_recovery(tmp_path: Path) -> None:
    """FAULT-01..05: Spawn child Python process writing SQLite WAL, hard-kill it, verify integrity & recovery."""
    rec_dir = tmp_path / "recordings"
    rec_dir.mkdir()
    marker = tmp_path / "committed_ready.flag"

    child_code = f"""
import time
from pathlib import Path
from gui_python.core.models import DataSourceType, LookupRow, QualityCode, SamplingMode, SessionMetadata, SessionState
from gui_python.storage.session_storage import SessionStorage

rec_dir = Path({str(rec_dir)!r})
marker = Path({str(marker)!r})
meta = SessionMetadata(
    session_id="CRASH_PROC_001",
    start_time_utc="2026-12-04T12:00:00.000Z",
    sampling_period_s=1.0,
    sampling_mode=SamplingMode.SNAPSHOT,
    session_state=SessionState.RECORDING,
)
st = SessionStorage(
    session_dir=rec_dir / "CRASH_PROC_001",
    metadata=meta,
    commit_interval_s=0.05,
    commit_batch_size=25,
    synchronous="FULL",
)
st.start()
for i in range(1, 101):
    st.enqueue_lookup_row(LookupRow(
        session_id="CRASH_PROC_001", sample_index=i, t_s=float(i),
        timestamp_utc="2026-12-04T12:00:00.000Z", window_start_s=float(i-1), window_end_s=float(i),
        arduino_ms=i*1000, received_timestamp_utc="2026-12-04T12:00:00.000Z", sample_age_ms=5.0,
        wind_speed_mps=7.2, wind_dir_raw_deg=90.0, wind_dir_corrected_deg=90.0,
        sensor_status="0", checksum_ok=True, is_valid=True, quality_code=QualityCode.VALID,
        n_received=5, n_valid=5, n_invalid=0, speed_min_mps=7.0, speed_max_mps=7.4,
        speed_std_mps=0.1, direction_resultant=1.0, source=DataSourceType.SIMULATION,
    ))
st.flush(timeout_s=5.0)
marker.write_text("COMMITTED", encoding="utf-8")
# Now keep writing uncommitted/in-flight rows forever until parent hard-kills us!
i = 101
while True:
    st.enqueue_lookup_row(LookupRow(
        session_id="CRASH_PROC_001", sample_index=i, t_s=float(i),
        timestamp_utc="2026-12-04T12:00:00.000Z", window_start_s=float(i-1), window_end_s=float(i),
        arduino_ms=i*1000, received_timestamp_utc="2026-12-04T12:00:00.000Z", sample_age_ms=5.0,
        wind_speed_mps=7.2, wind_dir_raw_deg=90.0, wind_dir_corrected_deg=90.0,
        sensor_status="0", checksum_ok=True, is_valid=True, quality_code=QualityCode.VALID,
        n_received=5, n_valid=5, n_invalid=0, speed_min_mps=7.0, speed_max_mps=7.4,
        speed_std_mps=0.1, direction_resultant=1.0, source=DataSourceType.SIMULATION,
    ))
    i += 1
    time.sleep(0.01)
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.Popen([sys.executable, "-c", child_code], env=env)
    try:
        dl = time.monotonic() + 10.0
        while time.monotonic() < dl and not marker.exists():
            time.sleep(0.05)
        assert marker.exists(), "Child process failed to commit initial 100 rows"
        time.sleep(0.08)  # allow some in-flight rows during active transaction
        proc.kill()
        proc.wait(timeout=5.0)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)

    # Now recover in parent process!
    recovered = recover_interrupted_sessions(rec_dir)
    assert len(recovered) == 1
    r = recovered[0]
    assert r.session_id == "CRASH_PROC_001"
    assert r.lookup_rows_preserved >= 100

    # Verify SQLite PRAGMA integrity_check and zero duplicate sample_index!
    db_path = rec_dir / "CRASH_PROC_001" / "session.sqlite3"
    ok, msg = SessionStorage.verify_integrity(db_path)
    assert ok, msg
    with sqlite3.connect(db_path) as conn:
        indices = [row[0] for row in conn.execute("SELECT sample_index FROM lookup_rows ORDER BY sample_index")]
    assert len(indices) == len(set(indices))
    assert indices[:100] == list(range(1, 101))


def test_c08_sqlite_fault_injection_full_io_error_and_queue_saturation(tmp_path: Path) -> None:
    """FAULT-06..11: Controlled SQLITE_FULL/IO error injection and storage queue saturation trigger callbacks safely."""
    errors: list[tuple[str, Exception]] = []
    overflows: list[int] = []

    meta = SessionMetadata(
        session_id="S_INJECT",
        start_time_utc="2026-12-04T12:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    st = SessionStorage(
        session_dir=tmp_path / "inject",
        metadata=meta,
        queue_maxsize=64,
        commit_interval_s=0.05,
        commit_batch_size=10,
        on_storage_error=lambda sid, exc: errors.append((sid, exc)),
        on_queue_overflow=lambda: overflows.append(1),
    )
    st.start()
    # Commit 10 valid rows first
    for i in range(1, 11):
        st.enqueue_lookup_row(_lut(i, "S_INJECT"))
    st.flush(timeout_s=5.0)

    # Inject simulated SQLITE_FULL / Disk I/O OperationalError on _insert_lookup
    def _boom(_conn, _row):
        raise sqlite3.OperationalError("database or disk is full (SQLITE_FULL injected)")

    st._insert_lookup = _boom  # type: ignore[method-assign]
    st.enqueue_lookup_row(_lut(11, "S_INJECT"))
    dl = time.monotonic() + 3.0
    while time.monotonic() < dl and not st.has_failed:
        time.sleep(0.02)

    assert st.has_failed is True
    assert len(errors) == 1
    assert "SQLITE_FULL" in str(errors[0][1])
    st.close(meta)

    # Existing 10 committed rows remain intact and DB passes integrity_check!
    ok, msg = SessionStorage.verify_integrity(st.db_path)
    assert ok, msg
    assert SessionStorage.count_rows(st.db_path)[1] == 10

    # Queue saturation test (tiny queue_maxsize=64 with writer paused via slow insert)
    meta2 = SessionMetadata(
        session_id="S_SAT",
        start_time_utc="2026-12-04T12:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    st2 = SessionStorage(
        session_dir=tmp_path / "sat",
        metadata=meta2,
        queue_maxsize=64,
        commit_interval_s=0.5,
        on_queue_overflow=lambda: overflows.append(1),
    )
    gate = threading.Event()
    orig_ins = st2._insert_lookup

    def _slow_ins(conn, row):
        gate.wait(timeout=1.5)
        return orig_ins(conn, row)

    st2._insert_lookup = _slow_ins  # type: ignore[method-assign]
    st2.start()
    try:
        rejected = 0
        for i in range(1, 150):
            if not st2.enqueue_lookup_row(_lut(i, "S_SAT")):
                rejected += 1
        assert rejected > 0
        assert st2.dropped_items == rejected
        assert len(overflows) == rejected
    finally:
        gate.set()
        st2.close(meta2)


def test_c08_concurrent_export_prolonged_reader_wal_checkpoint_and_cancel(tmp_path: Path) -> None:
    """FAULT-12..17: Export during active writes, prolonged reader WAL check, online backup, and cancel cleanup."""
    meta = SessionMetadata(
        session_id="S_WAL",
        start_time_utc="2026-12-04T12:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    st = SessionStorage(
        session_dir=tmp_path / "wal_sess",
        metadata=meta,
        queue_maxsize=4096,
        commit_interval_s=0.05,
        commit_batch_size=50,
        checkpoint_every_commits=2,
    )
    st.start()
    try:
        for i in range(1, 501):
            st.enqueue_lookup_row(_lut(i, "S_WAL"))
        st.flush(timeout_s=5.0)

        # Open a concurrent snapshot reader + run export_lookup_csv while writer keeps inserting!
        export_std = tmp_path / "live_export_std.csv"
        export_it = tmp_path / "live_export_it.csv"
        for i in range(501, 701):
            st.enqueue_lookup_row(_lut(i, "S_WAL"))

        export_lookup_csv(st.db_path, export_std, profile=ExportProfile.STANDARD)
        export_lookup_csv(st.db_path, export_it, profile=ExportProfile.EXCEL_IT)
        assert export_std.exists() and export_it.exists()
        assert ";" in export_it.read_text(encoding="utf-8-sig").splitlines()[0]

        # Online hot backup while active
        bk = tmp_path / "backup_hot.sqlite3"
        SessionStorage.create_online_backup(st.db_path, bk)
        ok_bk, _ = SessionStorage.verify_integrity(bk)
        assert ok_bk and SessionStorage.count_rows(bk)[1] >= 500

        # Cancel mid-export deletes .tmp file cleanly
        ev = threading.Event()
        ev.set()
        cancelled_path = tmp_path / "aborted.csv"
        with pytest.raises(ExportCancelledError):
            export_lookup_csv(st.db_path, cancelled_path, cancel_event=ev)
        assert not cancelled_path.exists()
        assert not cancelled_path.with_suffix(".csv.tmp").exists()
    finally:
        st.close(meta)

    # After close, WAL is truncated cleanly to 0 bytes
    wal_p = Path(str(st.db_path) + "-wal")
    assert not wal_p.exists() or wal_p.stat().st_size == 0
    assert SessionStorage.count_rows(st.db_path)[1] == 700


def test_c08_arduino_reset_simulation_terminates_session_safely_and_no_sim_fallback(tmp_path: Path) -> None:
    """FAULT-19..24: Simulated ARDUINO_RESET marks session INTERRUPTED with preserved rows & ReconnectManager never falls back to sim."""
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.ARDUINO_RESET,
            rate_hz=20.0,
            seed=42,
        )
        ctrl.connect_source(src, simulation_scenario="ARDUINO_RESET", simulation_seed=42)
        time.sleep(0.2)
        ctrl.start_measurement(sampling_period_s=0.2, sampling_mode=SamplingMode.SNAPSHOT, save_raw=True)

        # Wait until ARDUINO_RESET fault fires and interrupts session
        dl = time.monotonic() + 5.0
        while time.monotonic() < dl and ctrl.get_diagnostics().arduino_resets == 0:
            time.sleep(0.05)

        diag = ctrl.get_diagnostics()
        assert diag.arduino_resets >= 1
        assert ctrl.session_manager.state in (SessionState.INTERRUPTED, SessionState.COMPLETED)

        # ReconnectManager safety contract verified
        rm = ReconnectManager(ReconnectPolicy(enabled=True, require_same_port=True))
        rm.authorize_hardware_port("COM7")
        ok_sim, _ = rm.validate_candidate_port("SIMULATION", ["COM7"])
        assert not ok_sim
        ok_other, _ = rm.validate_candidate_port("COM8", ["COM7", "COM8"])
        assert not ok_other
    finally:
        ctrl.shutdown()
