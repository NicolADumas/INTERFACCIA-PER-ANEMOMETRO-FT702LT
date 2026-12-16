"""Unit tests for FT702LT XOR checksum computation and CUE/CUD command building."""

import pytest

from gui_python.communication.ft702lt_direct_protocol import (
    build_ft702lt_cud_command,
    build_ft702lt_cue_command,
    build_ft702lt_wvp_frame,
    compute_xor_checksum,
    format_xor_checksum,
    parse_ft702lt_wvp_frame,
)


def test_documented_reference_wvp_checksum():
    # Documented FT702LT reference frame: $WI,WVP=020.0,045,0*73
    payload = "WI,WVP=020.0,045,0"
    assert compute_xor_checksum(payload) == 0x73
    assert format_xor_checksum(payload) == "73"

    parsed = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*73\r\n")
    assert parsed.ok is True
    assert parsed.checksum_ok is True
    assert parsed.wind_speed_mps == pytest.approx(20.0)
    assert parsed.wind_dir_deg == 45
    assert parsed.sensor_status == "0"
    assert parsed.diagnostic_error is None


def test_build_cu_commands_real_checksum_and_wildcard_protection():
    cue = build_ft702lt_cue_command(0.2, listener_id="01")
    assert cue.startswith("$01,CUE00001*") and cue.endswith("\r\n")

    cud = build_ft702lt_cud_command(listener_id="01")
    assert cud.startswith("$01,CUD*") and cud.endswith("\r\n")

    with pytest.raises(ValueError):
        build_ft702lt_cue_command(0.2, listener_id="//", allow_wildcard_listener=False)

    with pytest.raises(ValueError):
        build_ft702lt_cud_command(listener_id="//", allow_wildcard_listener=False)


def test_wrong_and_non_hex_checksum_rejected():
    bad_cs = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*74\r\n")
    assert bad_cs.ok is False
    assert bad_cs.checksum_ok is False
    assert bad_cs.diagnostic_error == "CHECKSUM_ERROR"

    non_hex = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*ZZ\r\n")
    assert non_hex.ok is False
    assert non_hex.checksum_ok is False
    assert non_hex.diagnostic_error == "CHECKSUM_ERROR"

    short_cs = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*7\r\n")
    assert short_cs.ok is False
    assert short_cs.checksum_ok is False
    assert short_cs.diagnostic_error == "CHECKSUM_ERROR"


def test_roundtrip_wvp_frame_builder():
    frame = build_ft702lt_wvp_frame(12.3, 359, "0")
    parsed = parse_ft702lt_wvp_frame(frame)
    assert parsed.ok is True
    assert parsed.checksum_ok is True
    assert parsed.wind_speed_mps == pytest.approx(12.3)
    assert parsed.wind_dir_deg == 359
    assert parsed.sensor_status == "0"
