"""V1.2.1 C07 (PROTO-03..08): Exhaustive FT702LT Polar WVP & diagnostic validation edge cases."""

from __future__ import annotations

import pytest

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.ft702lt_direct_protocol import (
    compute_xor_checksum,
    parse_ft702lt_wvp_frame,
)
from gui_python.core.models import (
    DataSourceType,
    QualityCode,
)


def _wvp_frame(speed_str: str, dir_str: str, status: str = "0", talker: str = "WI") -> str:
    payload = f"{talker},WVP={speed_str},{dir_str},{status}"
    cs = compute_xor_checksum(payload)
    return f"${payload}*{cs:02X}\r\n"


def test_c07_protocol_valid_malformed_checksum_bounds_and_status() -> None:
    """PROTO-03..08: Exhaustive FT702LT WVP & transport diagnostic validation edge cases."""
    ok = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*73\r\n")
    assert ok.ok and ok.wind_speed_mps == pytest.approx(20.0) and ok.wind_dir_deg == 45 and ok.checksum_ok

    # Boundary speeds 0.0 and 50.0 valid; 50.1 and dir 360 out-of-range
    s0 = parse_ft702lt_wvp_frame(_wvp_frame("000.0", "000", "0"))
    assert s0.ok and s0.wind_speed_mps == pytest.approx(0.0) and s0.wind_dir_deg == 0
    s50 = parse_ft702lt_wvp_frame(_wvp_frame("050.0", "359", "0"))
    assert s50.ok and s50.wind_speed_mps == pytest.approx(50.0) and s50.wind_dir_deg == 359
    s_over = parse_ft702lt_wvp_frame(_wvp_frame("050.1", "090", "0"))
    assert not s_over.ok and s_over.diagnostic_error == "RANGE_ERROR"
    d_over = parse_ft702lt_wvp_frame(_wvp_frame("010.0", "360", "0"))
    assert not d_over.ok and d_over.diagnostic_error == "RANGE_ERROR"

    # Truncated, wrong checksum, non-hex, talker mismatch
    for bad_frame, expected_err in (
        ("$WI,WVP=020.0,045,0*74", "CHECKSUM_ERROR"),
        ("$WI,WVP=020.0,045,0*ZZ", "CHECKSUM_ERROR"),
        ("$WI,WVP=020.0", "FRAME_ERROR"),
        (_wvp_frame("010.0", "090", "0", talker="XX"), "TALKER_ID_ERROR"),
    ):
        res = parse_ft702lt_wvp_frame(bad_frame)
        assert not res.ok and res.diagnostic_error == expected_err

    # Transport diagnostic codes (TIMEOUT, FRAME_ERROR, BUFFER_OVERFLOW)
    for diag_code, expected_q in (
        ("TIMEOUT", QualityCode.TIMEOUT),
        ("FRAME_ERROR", QualityCode.FRAME_ERROR),
        ("BUFFER_OVERFLOW", QualityCode.FRAME_ERROR),
    ):
        sample = build_validated_sample(
            sequence_id=1,
            connection_id="C",
            received_monotonic_ns=1_000_000,
            received_timestamp_utc="2026-12-04T12:00:00.000Z",
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            sensor_status=diag_code,
            checksum_ok=None,
            source=DataSourceType.DIRECT_RS485,
        )
        assert not sample.is_valid
        assert sample.quality_code == expected_q
