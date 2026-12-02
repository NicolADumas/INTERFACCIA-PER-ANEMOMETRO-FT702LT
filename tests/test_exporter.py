"""Unit tests for atomic CSV/JSON exporter (Standard UTF-8 & Excel IT profiles)."""

import csv
import json
from pathlib import Path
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
from gui_python.storage.exporter import (
    ExportProfile,
    LOOKUP_CSV_COLUMNS,
    build_default_export_filename,
    export_full_session_bundle,
    export_lookup_csv,
)
from gui_python.storage.session_storage import SessionStorage


def _build_test_session(tmp_path: Path) -> tuple[Path, SessionMetadata]:
    sid = "20261202_124500_a82f"
    meta = SessionMetadata(
        session_id=sid,
        start_time_utc="2026-12-02T12:45:00.000Z",
        end_time_utc="2026-12-02T12:45:02.000Z",
        duration_s=2.0,
        source=DataSourceType.HARDWARE,
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        session_state=SessionState.COMPLETED,
    )
    storage = SessionStorage(tmp_path / sid, meta, commit_interval_s=0.05)
    storage.start()
    storage.enqueue_raw_sample(
        WindSample(
            sequence_id=1,
            connection_id="c1",
            arduino_ms=1000,
            arduino_unwrapped_ms=1000,
            received_monotonic_ns=1_000_000_000,
            received_timestamp_utc="2026-12-02T12:45:01.000Z",
            wind_speed_mps=4.25,
            wind_dir_raw_deg=45,
            wind_dir_corrected_deg=45.0,
            sensor_status="0",
            checksum_ok=True,
            is_valid=True,
            quality_code=QualityCode.VALID,
            source=DataSourceType.HARDWARE,
        )
    )
    storage.enqueue_lookup_row(
        LookupRow(
            session_id=sid,
            sample_index=1,
            t_s=1.0,
            timestamp_utc="2026-12-02T12:45:01.000Z",
            window_start_s=0.0,
            window_end_s=1.0,
            arduino_ms=1000,
            received_timestamp_utc="2026-12-02T12:45:01.000Z",
            sample_age_ms=0.0,
            wind_speed_mps=4.25,
            wind_dir_raw_deg=45.0,
            wind_dir_corrected_deg=45.0,
            sensor_status="0",
            checksum_ok=True,
            is_valid=True,
            quality_code=QualityCode.VALID,
            n_received=1,
            n_valid=1,
            n_invalid=0,
            speed_min_mps=None,
            speed_max_mps=None,
            speed_std_mps=None,
            direction_resultant=None,
            source=DataSourceType.HARDWARE,
        )
    )
    # Row 2: MISSING (numeric fields MUST remain empty strings, never "0"!)
    storage.enqueue_lookup_row(
        LookupRow(
            session_id=sid,
            sample_index=2,
            t_s=2.0,
            timestamp_utc="2026-12-02T12:45:02.000Z",
            window_start_s=1.0,
            window_end_s=2.0,
            arduino_ms=None,
            received_timestamp_utc=None,
            sample_age_ms=None,
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            wind_dir_corrected_deg=None,
            sensor_status=None,
            checksum_ok=None,
            is_valid=False,
            quality_code=QualityCode.MISSING,
            n_received=0,
            n_valid=0,
            n_invalid=0,
            speed_min_mps=None,
            speed_max_mps=None,
            speed_std_mps=None,
            direction_resultant=None,
            source=DataSourceType.HARDWARE,
        )
    )
    storage.close(final_metadata=meta)
    return storage.db_path, meta


def test_default_export_filename():
    meta = SessionMetadata(
        session_id="20261202_124500_a82f",
        start_time_utc="2026-12-02T12:45:00.000Z",
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        source=DataSourceType.HARDWARE,
    )
    assert build_default_export_filename(meta) == "FT702LT_2026-12-02_12-45-00_Ts1s_SNAPSHOT_a82f.csv"


def test_export_standard_and_excel_it_profiles(tmp_path: Path):
    db_path, meta = _build_test_session(tmp_path)

    # Standard UTF-8
    std_path = export_lookup_csv(db_path, tmp_path / "out_std.csv", ExportProfile.STANDARD)
    with std_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh, delimiter=","))
    assert tuple(rows[0]) == LOOKUP_CSV_COLUMNS
    assert len(rows) == 3
    assert rows[1][9] == "4.25"
    assert rows[2][9] == ""   # Missing speed is empty, never 0
    assert rows[2][15] == "MISSING"

    # Excel IT (UTF-8 BOM, semicolon separator, comma decimal)
    it_path = export_lookup_csv(db_path, tmp_path / "out_it.csv", ExportProfile.EXCEL_IT)
    raw_bytes = it_path.read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf")
    with it_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows_it = list(csv.reader(fh, delimiter=";"))
    assert rows_it[1][9] == "4,25"
    assert rows_it[2][9] == ""


def test_export_full_bundle_and_preserve_storage_on_error(tmp_path: Path):
    db_path, meta = _build_test_session(tmp_path)
    out_dir = tmp_path / "exports"
    bundle = export_full_session_bundle(db_path, meta, out_dir, ExportProfile.STANDARD)
    assert bundle.lookup_csv.exists()
    assert bundle.raw_csv is not None and bundle.raw_csv.exists()
    assert bundle.metadata_json.exists()
    assert bundle.statistics_json.exists()

    stats_doc = json.loads(bundle.statistics_json.read_text(encoding="utf-8"))
    assert stats_doc["statistics_raw_valid"]["n_valid"] == 1

    # Simulated export failure (target path is an existing directory) preserves original DB intact
    bad_target = tmp_path / "dir_as_file"
    bad_target.mkdir()
    with pytest.raises(OSError):
        export_lookup_csv(db_path, bad_target, ExportProfile.STANDARD)

    assert db_path.exists()
    assert SessionStorage.count_rows(db_path) == (1, 2)
