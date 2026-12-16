"""Unit tests for FT702LT measurement validation, calm handling, and direction offset."""

import math
import pytest

from gui_python.analysis.data_validation import (
    apply_direction_offset,
    build_validated_sample,
)
from gui_python.core.models import DataSourceType, QualityCode


def _make_sample(**overrides):
    defaults = dict(
        sequence_id=1,
        connection_id="c1",
        received_monotonic_ns=1_000_000_000,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=5.5,
        wind_dir_raw_deg=350,
        sensor_status="0",
        checksum_ok=True,
        source=DataSourceType.DIRECT_RS485,
        direction_offset_deg=20.0,
    )
    defaults.update(overrides)
    return build_validated_sample(**defaults)


def test_valid_sample_and_direction_offset_wrap():
    s = _make_sample(wind_dir_raw_deg=350, direction_offset_deg=20.0)
    assert s.is_valid is True
    assert s.quality_code == QualityCode.VALID
    assert s.wind_dir_raw_deg == 350
    assert s.wind_dir_corrected_deg == pytest.approx(10.0)
    assert apply_direction_offset(0, 360.0) == 0.0


def test_calm_sample_is_valid_speed_but_non_significant_direction():
    s = _make_sample(wind_speed_mps=0.0, wind_dir_raw_deg=123, direction_offset_deg=10.0)
    assert s.is_valid is True
    assert s.is_calm is True
    assert s.quality_code == QualityCode.CALM
    assert s.wind_speed_mps == 0.0
    assert s.wind_dir_raw_deg == 123
    assert s.has_significant_direction is False


def test_reject_negative_out_of_range_nan_inf_and_errors():
    for bad_spd in (-0.1, 50.1, math.nan, math.inf, -math.inf):
        s = _make_sample(wind_speed_mps=bad_spd)
        assert s.is_valid is False
        assert s.quality_code == QualityCode.RANGE_ERROR
        assert s.wind_speed_mps is None

    for bad_dir in (-1, 360, 720):
        s = _make_sample(wind_dir_raw_deg=bad_dir)
        assert s.is_valid is False
        assert s.quality_code == QualityCode.RANGE_ERROR

    # Sensor error preserves original status code
    s_err = _make_sample(sensor_status="2", wind_speed_mps=4.0, wind_dir_raw_deg=90)
    assert s_err.is_valid is False
    assert s_err.quality_code == QualityCode.SENSOR_ERROR
    assert s_err.sensor_status == "2"

    # Transport TIMEOUT never substitutes 0 for missing fields
    s_to = _make_sample(
        wind_speed_mps=None,
        wind_dir_raw_deg=None,
        sensor_status="TIMEOUT",
        checksum_ok=None,
    )
    assert s_to.is_valid is False
    assert s_to.quality_code == QualityCode.TIMEOUT
    assert s_to.wind_speed_mps is None
    assert s_to.wind_dir_raw_deg is None
