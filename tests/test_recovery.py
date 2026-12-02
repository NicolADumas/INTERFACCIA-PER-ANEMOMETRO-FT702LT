"""Unit tests for crash recovery of interrupted SQLite recording sessions."""

from pathlib import Path
import sqlite3

from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
)
from gui_python.storage.recovery import recover_interrupted_sessions
from gui_python.storage.session_storage import SessionStorage


def test_recover_unclean_recording_session(tmp_path: Path):
    sid = "20261202_130000_beef"
    sdir = tmp_path / sid
    meta = SessionMetadata(
        session_id=sid,
        start_time_utc="2026-12-02T13:00:00.000Z",
        source=DataSourceType.SIMULATION,
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        session_state=SessionState.RECORDING,
    )
    storage = SessionStorage(sdir, meta, commit_interval_s=0.05)
    storage.start()
    storage.enqueue_lookup_row(
        LookupRow(
            session_id=sid,
            sample_index=1,
            t_s=1.0,
            timestamp_utc="2026-12-02T13:00:01.000Z",
            window_start_s=0.0,
            window_end_s=1.0,
            arduino_ms=1000,
            received_timestamp_utc="2026-12-02T13:00:01.000Z",
            sample_age_ms=0.0,
            wind_speed_mps=6.1,
            wind_dir_raw_deg=120.0,
            wind_dir_corrected_deg=120.0,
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
    )
    assert storage.flush(timeout_s=3.0) is True
    # Close WITHOUT passing final COMPLETED metadata -> leaves session_state == RECORDING like a crash
    storage.close(final_metadata=None)

    # Confirm state is still RECORDING prior to recovery
    pre = SessionStorage.load_metadata(storage.db_path)
    assert pre is not None and pre.session_state == SessionState.RECORDING

    recovered = recover_interrupted_sessions(tmp_path)
    assert len(recovered) == 1
    assert recovered[0].session_id == sid
    assert recovered[0].lookup_rows_preserved == 1

    post = SessionStorage.load_metadata(storage.db_path)
    assert post is not None
    assert post.session_state == SessionState.INTERRUPTED
    assert post.termination_reason == "UNCLEAN_SHUTDOWN_RECOVERED"

    # Running recovery a second time is idempotent
    assert recover_interrupted_sessions(tmp_path) == []
