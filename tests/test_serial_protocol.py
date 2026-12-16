"""Unit tests for FT702LT Polar WVP frame parser edge cases."""

from gui_python.communication.ft702lt_direct_protocol import (
    build_ft702lt_wvp_frame,
    format_xor_checksum,
    parse_ft702lt_wvp_frame,
)


def test_ft702lt_frame_validation_edge_cases():
    # Incomplete frame (missing '*')
    r = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0")
    assert not r.ok and r.diagnostic_error == "FRAME_ERROR"

    # Overlong frame
    r = parse_ft702lt_wvp_frame("$" + "A" * 80 + "*00")
    assert not r.ok and r.diagnostic_error == "FRAME_ERROR"

    # Different talker ID (e.g., "XX" instead of "WI")
    frame_bad_talker = build_ft702lt_wvp_frame(10.0, 90, "0", talker_id="XX")
    r = parse_ft702lt_wvp_frame(frame_bad_talker, expected_talker_id="WI")
    assert not r.ok and r.checksum_ok is True and r.diagnostic_error == "TALKER_ID_ERROR"

    # NMEA sentence (incompatible format for WVP parser)
    nmea_payload = "WIMWV,045,R,020.0,M,A"
    nmea_frame = f"${nmea_payload}*{format_xor_checksum(nmea_payload)}\r\n"
    r = parse_ft702lt_wvp_frame(nmea_frame)
    assert not r.ok and r.diagnostic_error == "FORMAT_ERROR"

    # Sensor error status preserved when checksum valid
    err_frame = build_ft702lt_wvp_frame(4.8, 52, sensor_status="1")
    r = parse_ft702lt_wvp_frame(err_frame)
    assert r.ok is True
    assert r.sensor_status == "1"
    assert r.checksum_ok is True

    # Out-of-range wind speed (> 50.0 m/s)
    hi_spd = build_ft702lt_wvp_frame(55.0, 100, "0")
    r = parse_ft702lt_wvp_frame(hi_spd)
    assert not r.ok and r.diagnostic_error == "RANGE_ERROR"

    # Out-of-range direction (360 deg)
    bad_dir_payload = "WI,WVP=010.0,360,0"
    bad_dir_frame = f"${bad_dir_payload}*{format_xor_checksum(bad_dir_payload)}"
    r = parse_ft702lt_wvp_frame(bad_dir_frame)
    assert not r.ok and r.diagnostic_error == "RANGE_ERROR"
