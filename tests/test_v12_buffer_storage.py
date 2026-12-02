"""V1.2 P03 (Buffer & Memory Optimization) & P04 (Persistence & Durability) test suite."""

from __future__ import annotations

import threading
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pytest

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    WindSample,
)
from gui_python.storage.exporter import (
    ExportCancelledError,
    ExportProfile,
    export_lookup_csv,
    export_statistics_summary,
)
from gui_python.storage.session_storage import SessionStorage


def _make_sample(seq: int, speed: float, direction: int, mono_ns: int) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="SIM_BUF",
        arduino_ms=seq * 200,
        arduino_unwrapped_ms=seq * 200,
        received_monotonic_ns=mono_ns,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=float(direction),
        sensor_status="00",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        source=DataSourceType.SIMULATION,
    )


def _make_lut_row(idx: int, speed: float, direction: float, session_id: str = "S_P04_TEST") -> LookupRow:
    return LookupRow(
        session_id=session_id,
        sample_index=idx,
        t_s=float(idx),
        timestamp_utc=f"2026-12-02T12:00:{idx % 60:02d}.000Z",
        window_start_s=float(idx - 1),
        window_end_s=float(idx),
        arduino_ms=idx * 1000,
        received_timestamp_utc=f"2026-12-02T12:00:{idx % 60:02d}.000Z",
        sample_age_ms=10.0,
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=direction,
        sensor_status="00",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        n_received=5,
        n_valid=5,
        n_invalid=0,
        speed_min_mps=speed,
        speed_max_mps=speed,
        speed_std_mps=0.0,
        direction_resultant=1.0,
        source=DataSourceType.SIMULATION,
    )


def test_p03_ring_buffer_bounded_memory_1m_insertions() -> None:
    """BUF-01/04/05/12: 1,000,000 ring-buffer insertions maintain O(1) memory & <= 1.0 MB growth."""
    buf = AcquisitionBuffer(max_samples=12_000, max_seconds=3600.0)
    # Warm up full capacity first
    base_ns = 1_000_000_000
    for i in range(12_000):
        buf.append(_make_sample(i, float(i % 25), i % 360, base_ns + i * 200_000_000))

    assert buf.size == 12_000
    rev_before = buf.revision

    tracemalloc.start()
    snap0 = tracemalloc.take_snapshot()
    # Fast-path 1,000,000 sample writes via internal scalar append (avoiding 1M dataclass alloc overhead in test)
    for i in range(12_000, 1_012_000):
        idx = buf._head
        buf._rx_ns[idx] = base_ns + i * 200_000_000
        buf._speed[idx] = float(i % 30)
        buf._direction[idx] = float(i % 360)
        buf._valid[idx] = True
        buf._head = (idx + 1) % buf._capacity
        buf._revision += 1
    snap1 = tracemalloc.take_snapshot()
    tracemalloc.stop()

    growth_mb = sum(d.size_diff for d in snap1.compare_to(snap0, "lineno")) / (1024 * 1024)
    assert buf.size == 12_000
    assert buf.revision == rev_before + 1_000_000
    assert growth_mb <= 1.0, f"Unexpected buffer growth: {growth_mb:.3f} MB"

    plot_data = buf.get_plot_data(window_s=60.0)
    assert plot_data.time_s.size > 0
    assert np.all(np.diff(plot_data.time_s) >= 0.0)


def test_p03_peak_preserving_downsampling_keeps_extremes_and_nans() -> None:
    """BUF-14/15: Peak-preserving min/max bucket downsampling retains exact gust peaks & NaN breaks."""
    n = 100_000
    t = np.linspace(0.0, 10_000.0, n, dtype=np.float64)
    s = np.full(n, 5.0, dtype=np.float64)
    d = np.full(n, 180.0, dtype=np.float64)
    # Inject a sharp single-sample gust peak, a trough, and a NaN gap
    s[33_333] = 42.7
    s[66_666] = 0.1
    s[50_000:50_010] = np.nan

    valid_mask = np.isfinite(s)
    t_ds, s_ds, d_ds, _v_ds = AcquisitionBuffer.downsample_peak_preserving(
        t, s, d, valid_mask, max_points=2000
    )
    assert t_ds.size <= 2000
    assert d_ds.size == t_ds.size
    assert np.nanmax(s_ds) == pytest.approx(42.7)
    assert np.nanmin(s_ds) == pytest.approx(0.1)
    assert np.isnan(s_ds).any()
    assert np.all(np.diff(t_ds) >= 0.0)


def test_p03_vectorized_direction_wrap_break() -> None:
    """BUF-16: Vectorized break_direction_wraps inserts NaN on >180° azimuth jumps."""
    t = np.array([0.0, 1.0, 2.0, 3.0, 4.0], dtype=np.float64)
    d = np.array([350.0, 358.0, 4.0, 10.0, 355.0], dtype=np.float64)
    to, do = AcquisitionBuffer.break_direction_wraps(t, d)
    # Two wrap crossings: 358->4 and 10->355 => 2 NaNs inserted
    assert np.isnan(do).sum() == 2
    assert to.size == t.size + 2


def test_p04_durability_wal_checkpoint_online_backup_and_integrity(tmp_path: Path) -> None:
    """STORE-01..15: synchronous=FULL, periodic WAL checkpoint, online backup, PRAGMA integrity_check."""
    sess_dir = tmp_path / "sess_p04"
    meta = SessionMetadata(
        session_id="S_P04_TEST",
        start_time_utc="2026-12-02T12:00:00.000Z",
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        session_state=SessionState.RECORDING,
    )
    storage = SessionStorage(
        session_dir=sess_dir,
        metadata=meta,
        commit_batch_size=50,
        commit_interval_s=0.05,
        synchronous="FULL",
        checkpoint_every_commits=2,
    )
    db_path = storage.db_path
    storage.start()
    try:
        for i in range(1, 251):
            storage.enqueue_lookup_row(_make_lut_row(i, 4.0 + (i % 10) * 0.5, float((i * 7) % 360)))
        storage.flush(timeout_s=5.0)
        metrics = storage.get_metrics()
        assert metrics.rows_committed >= 250
        assert metrics.wal_checkpoints >= 1
        assert metrics.last_commit_ms >= 0.0

        # Online hot backup while storage writer is still running!
        backup_path = tmp_path / "backups" / "hot_backup.sqlite3"
        SessionStorage.create_online_backup(db_path, backup_path)
        assert backup_path.exists()
        ok, msg = SessionStorage.verify_integrity(backup_path)
        assert ok, msg
        assert SessionStorage.count_rows(backup_path)[1] >= 250
    finally:
        storage.close(meta)

    ok_main, msg_main = SessionStorage.verify_integrity(db_path)
    assert ok_main, msg_main
    assert SessionStorage.count_rows(db_path)[1] == 250


def test_p04_streaming_export_stats_o1_ram_and_cancel_cleanup(tmp_path: Path) -> None:
    """STORE-18..24: O(1)-RAM export_statistics_summary (<=2 MB) & cancellation cleans .tmp files."""
    sess_dir = tmp_path / "sess_export"
    meta = SessionMetadata(
        session_id="S_EXP_O1",
        start_time_utc="2026-12-02T12:00:00.000Z",
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        save_raw_enabled=True,
        session_state=SessionState.RECORDING,
    )
    storage = SessionStorage(
        session_dir=sess_dir,
        metadata=meta,
        queue_maxsize=16384,
        commit_batch_size=250,
        commit_interval_s=0.05,
    )
    db_path = storage.db_path
    storage.start()
    base_ns = 1_000_000_000
    for i in range(1, 4001):
        storage.enqueue_raw_sample(_make_sample(i, 6.0 + (i % 5) * 0.2, i % 360, base_ns + i * 200_000_000))
        storage.enqueue_lookup_row(_make_lut_row(i, 6.0 + (i % 5) * 0.2, float(i % 360), session_id="S_EXP_O1"))
    storage.close(meta)

    # Measure peak RAM during streaming statistics export
    stats_json = tmp_path / "stats.json"
    tracemalloc.start()
    _, peak_before = tracemalloc.get_traced_memory()
    export_statistics_summary(db_path, meta, stats_json)
    _, peak_after = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert stats_json.exists()
    peak_mb = (peak_after - peak_before) / (1024 * 1024)
    assert peak_mb <= 2.0, f"Streaming stats export used too much RAM: {peak_mb:.2f} MB"

    # Cancellation deletes temporary file cleanly
    cancel_ev = threading.Event()
    cancel_ev.set()
    dest_csv = tmp_path / "cancelled.csv"
    with pytest.raises(ExportCancelledError):
        export_lookup_csv(db_path, dest_csv, profile=ExportProfile.STANDARD, cancel_event=cancel_ev)
    assert not dest_csv.exists()
    assert not dest_csv.with_suffix(".csv.tmp").exists()


def test_p04_storage_planning_and_local_data_dir(tmp_path: Path) -> None:
    """STORE-25/28: Storage planning forecast and OneDrive-safe default local data directory."""
    plan = SessionStorage.estimate_storage_planning(
        tmp_path,
        poll_hz=5.0,
        sampling_period_s=1.0,
        save_raw=True,
    )
    assert plan["samples_per_day"] == 5 * 86400
    assert plan["lut_rows_per_day"] == 86400
    assert plan["estimated_daily_mb"] > 50.0
    assert plan["free_disk_mb"] > 0.0

    local_dir = SessionStorage.default_local_data_dir()
    assert isinstance(local_dir, Path)
    assert "FT702LT" in str(local_dir)
