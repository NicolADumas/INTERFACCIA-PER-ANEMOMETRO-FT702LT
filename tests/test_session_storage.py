"""Unit tests for SQLite SessionStorage (progressive commits, uniqueness, no overwrite, errors)."""

from pathlib import Path
import sqlite3
import pytest

from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    WindSample,
)
from gui_python.storage.session_storage import SessionStorage


def _meta(session_id: str) -> SessionMetadata:
    return SessionMetadata(
        session_id=session_id,
        start_time_utc="2026-12-02T12:45:00.000Z",
        source=DataSourceType.SIMULATION,
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        session_state=SessionState.RECORDING,
    )


def _raw(seq: int) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="c1",
        arduino_ms=seq * 200,
        arduino_unwrapped_ms=seq * 200,
        received_monotonic_ns=seq * 200_000_000,
        received_timestamp_utc="2026-12-02T12:45:00.200Z",
        wind_speed_mps=4.2,
        wind_dir_raw_deg=45,
        wind_dir_corrected_deg=45.0,
        sensor_status="0",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        source=DataSourceType.SIMULATION,
    )


def _lut(session_id: str, idx: int) -> LookupRow:
    return LookupRow(
        session_id=session_id,
        sample_index=idx,
        t_s=float(idx),
        timestamp_utc="2026-12-02T12:45:01.000Z",
        window_start_s=float(idx - 1),
        window_end_s=float(idx),
        arduino_ms=idx * 1000,
        received_timestamp_utc="2026-12-02T12:45:00.900Z",
        sample_age_ms=100.0,
        wind_speed_mps=4.2,
        wind_dir_raw_deg=45.0,
        wind_dir_corrected_deg=45.0,
        sensor_status="0",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        n_received=5,
        n_valid=5,
        n_invalid=0,
        speed_min_mps=None,
        speed_max_mps=None,
        speed_std_mps=None,
        direction_resultant=None,
        source=DataSourceType.SIMULATION,
    )


def test_session_storage_create_commit_uniqueness_and_no_overwrite(tmp_path: Path):
    sdir = tmp_path / "20261202_124500_a82f"
    meta = _meta("20261202_124500_a82f")
    storage = SessionStorage(sdir, meta, commit_interval_s=0.05, commit_batch_size=2)
    storage.start()

    # Duplicate sequence_id and sample_index must be deduplicated cleanly by UNIQUE constraints
    storage.enqueue_raw_sample(_raw(1))
    storage.enqueue_raw_sample(_raw(1))
    storage.enqueue_raw_sample(_raw(2))
    storage.enqueue_lookup_row(_lut(meta.session_id, 1))
    storage.enqueue_lookup_row(_lut(meta.session_id, 1))
    storage.enqueue_lookup_row(_lut(meta.session_id, 2))
    assert storage.flush(timeout_s=3.0) is True

    raw_cnt, lut_cnt = SessionStorage.count_rows(storage.db_path)
    assert raw_cnt == 2
    assert lut_cnt == 2

    meta.session_state = SessionState.COMPLETED
    storage.close(final_metadata=meta)

    loaded = SessionStorage.load_metadata(storage.db_path)
    assert loaded is not None
    assert loaded.session_state == SessionState.COMPLETED

    # Attempting to reuse the same session directory must raise FileExistsError (never overwrite!)
    dup_storage = SessionStorage(sdir, _meta("20261202_124500_a82f"))
    with pytest.raises(FileExistsError):
        dup_storage.start()


def test_storage_inaccessible_path_raises(tmp_path: Path):
    # Create a regular file and attempt to create a session directory underneath it -> OSError
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    storage = SessionStorage(blocker / "sess_bad", _meta("sess_bad"))
    with pytest.raises(OSError):
        storage.start()


def test_storage_simulated_write_error_triggers_callback(tmp_path: Path, monkeypatch):
    errors: list[tuple[str, Exception]] = []
    sdir = tmp_path / "20261202_124500_err1"
    meta = _meta("20261202_124500_err1")
    storage = SessionStorage(
        sdir,
        meta,
        commit_interval_s=0.05,
        on_storage_error=lambda sid, exc: errors.append((sid, exc)),
    )
    storage.start()

    # Simulate disk full / SQLite operational error inside _insert_raw
    def boom(conn, sample):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(storage, "_insert_raw", boom)
    storage.enqueue_raw_sample(_raw(1))
    storage.close(timeout_s=3.0)

    assert storage.has_failed is True
    assert len(errors) == 1
    assert "disk is full" in str(errors[0][1])
