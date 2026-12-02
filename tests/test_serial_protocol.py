"""Unit tests for FT702LT Polar frame parser and Arduino-PC 5-column CSV stream parser."""

import pytest

from gui_python.communication.serial_protocol import (
    ParsedCsvRow,
    ParsedHeaderLine,
    ParsedProtocolError,
    SerialLineAssembler,
    build_ft702lt_wvp_frame,
    format_xor_checksum,
    parse_arduino_line,
    parse_ft702lt_wvp_frame,
)
from gui_python.core.models import ControlMessage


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

    # NMEA sentence (incompatible format)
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


def test_arduino_csv_valid_and_diagnostic_lines():
    row = parse_arduino_line(b"200,4.2,45,0,1")
    assert isinstance(row, ParsedCsvRow)
    assert row.arduino_ms == 200
    assert row.wind_speed_mps == pytest.approx(4.2)
    assert row.wind_dir_raw_deg == 45
    assert row.sensor_status == "0"
    assert row.checksum_ok is True

    # Timeout diagnostic: empty numeric fields and empty checksum_ok (never 0!)
    diag_to = parse_arduino_line(b"1000,,,TIMEOUT,")
    assert isinstance(diag_to, ParsedCsvRow)
    assert diag_to.wind_speed_mps is None
    assert diag_to.wind_dir_raw_deg is None
    assert diag_to.sensor_status == "TIMEOUT"
    assert diag_to.checksum_ok is None

    # Checksum error diagnostic
    diag_cs = parse_arduino_line(b"1200,,,CHECKSUM_ERROR,0")
    assert isinstance(diag_cs, ParsedCsvRow)
    assert diag_cs.wind_speed_mps is None
    assert diag_cs.sensor_status == "CHECKSUM_ERROR"
    assert diag_cs.checksum_ok is False


def test_arduino_control_headers_and_non_ascii():
    boot = parse_arduino_line(b"#BOOT,protocol=1,fw=1.0.0")
    assert isinstance(boot, ControlMessage)
    assert boot.kind == "BOOT"
    assert boot.params["protocol"] == "1"
    assert boot.params["fw"] == "1.0.0"

    ready = parse_arduino_line(b"#READY")
    assert isinstance(ready, ControlMessage)
    assert ready.kind == "READY"

    hdr = parse_arduino_line(b"arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok")
    assert isinstance(hdr, ParsedHeaderLine)

    non_ascii = parse_arduino_line(b"200,4.2,\xff,0,1")
    assert isinstance(non_ascii, ParsedProtocolError)
    assert non_ascii.code == "NON_ASCII"


def test_fragmented_serial_line_assembly_and_overflow():
    asm = SerialLineAssembler(max_line_bytes=40)
    out = []
    for chunk in (b"#REA", b"DY\r\n200,4.", b"2,45,0,1\n"):
        out.extend(asm.feed(chunk))

    assert len(out) == 2
    assert out[0] == (b"#READY", False)
    assert out[1] == (b"200,4.2,45,0,1", False)

    # Oversized line flagged cleanly without unbounded buffering
    over = asm.feed(b"A" * 100 + b"\n200,1.0,10,0,1\n")
    assert len(over) == 2
    assert over[0][1] is True
    assert over[1] == (b"200,1.0,10,0,1", False)
