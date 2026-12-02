"""Unit tests for WindStatistics (speed, validity, calm exclusion, online RawLogger parity)."""

import pytest

from gui_python.acquisition.raw_logger import RawLogger
from gui_python.analysis.wind_statistics import compute_wind_statistics_from_samples
from gui_python.core.models import DataSourceType, QualityCode, WindSample


def _s(seq: int, speed: float | None, direction: float | None, valid: bool = True,
       qcode: QualityCode = QualityCode.VALID) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="c",
        arduino_ms=seq * 200,
        arduino_unwrapped_ms=seq * 200,
        received_monotonic_ns=seq * 200_000_000,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=int(direction) if direction is not None else None,
        wind_dir_corrected_deg=direction,
        sensor_status="0" if valid else "TIMEOUT",
        checksum_ok=True if valid else None,
        is_valid=valid,
        quality_code=qcode,
        source=DataSourceType.SIMULATION,
    )


def test_empty_single_and_all_invalid_datasets():
    empty = compute_wind_statistics_from_samples([])
    assert empty.n_total == 0
    assert empty.speed_mean_mps is None
    assert empty.speed_std_mps is None
    assert empty.valid_percent is None

    single = compute_wind_statistics_from_samples([_s(1, 5.0, 90.0)])
    assert single.n_valid == 1
    assert single.speed_mean_mps == pytest.approx(5.0)
    assert single.speed_min_mps == pytest.approx(5.0)
    assert single.speed_max_mps == pytest.approx(5.0)
    assert single.speed_std_mps is None  # Sample std requires >= 2 valid samples

    all_inv = compute_wind_statistics_from_samples(
        [_s(1, None, None, valid=False, qcode=QualityCode.TIMEOUT)]
    )
    assert all_inv.n_total == 1
    assert all_inv.n_valid == 0
    assert all_inv.valid_percent == pytest.approx(0.0)
    assert all_inv.speed_mean_mps is None


def test_calm_included_in_speed_but_excluded_from_direction():
    samples = [
        _s(1, 0.0, 180.0, valid=True, qcode=QualityCode.CALM),
        _s(2, 6.0, 350.0, valid=True, qcode=QualityCode.VALID),
        _s(3, 6.0, 10.0, valid=True, qcode=QualityCode.VALID),
        _s(4, None, None, valid=False, qcode=QualityCode.CHECKSUM_ERROR),
    ]
    batch = compute_wind_statistics_from_samples(samples)

    raw_logger = RawLogger()
    for s in samples:
        raw_logger.record(s)
    online = raw_logger.get_statistics()

    for st in (batch, online):
        assert st.n_total == 4
        assert st.n_valid == 3
        assert st.n_calm == 1
        assert st.valid_percent == pytest.approx(75.0)
        assert st.speed_min_mps == pytest.approx(0.0)
        assert st.speed_max_mps == pytest.approx(6.0)
        assert st.speed_mean_mps == pytest.approx(4.0)
        assert st.speed_std_mps == pytest.approx(3.4641016, rel=1e-4)
        # Direction excludes CALM (180°) -> only 350° and 10° -> 0°!
        assert st.n_direction_samples == 2
        assert st.mean_direction_deg == pytest.approx(0.0, abs=1e-5)
