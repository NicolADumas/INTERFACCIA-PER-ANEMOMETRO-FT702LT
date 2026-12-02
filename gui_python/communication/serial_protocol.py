"""FT702LT Polar protocol helpers and Arduino-PC 5-column CSV stream parser."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Optional, Union

from gui_python.analysis.data_validation import (
    FIRMWARE_DIAGNOSTIC_MAP,
    WIND_DIR_MAX_DEG,
    WIND_DIR_MIN_DEG,
    WIND_SPEED_MAX_MPS,
    WIND_SPEED_MIN_MPS,
)
from gui_python.core.clock import format_utc_iso
from gui_python.core.models import ControlMessage


MAX_LINE_BYTES = 256
CSV_HEADER_CANONICAL = "arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok"


# ---------------------------------------------------------------------------
# FT702LT Native RS485 Polar Protocol (for verification & simulation parity)
# ---------------------------------------------------------------------------


def compute_xor_checksum(payload: str) -> int:
    """Compute 8-bit XOR checksum over all ASCII characters between '$' and '*'."""
    acc = 0
    for ch in payload:
        acc ^= ord(ch) & 0xFF
    return acc


def format_xor_checksum(payload: str) -> str:
    return f"{compute_xor_checksum(payload):02X}"


def build_ft702lt_wv_query(
    listener_id: str = "01",
    use_real_checksum: bool = True,
    allow_wildcard_listener: bool = False,
) -> str:
    """Build FT702LT WV? query command with real XOR checksum or wildcard '//'."""
    if len(listener_id) != 2:
        raise ValueError("listener_id must be exactly 2 characters")
    if listener_id == "//" and not allow_wildcard_listener:
        raise ValueError("Wildcard listener ID '//' is forbidden during normal polling")
    payload = f"{listener_id},WV?"
    cs = format_xor_checksum(payload) if use_real_checksum else "//"
    return f"${payload}*{cs}\r\n"


def build_ft702lt_wvp_frame(
    wind_speed_mps: float,
    wind_dir_deg: int,
    sensor_status: str = "0",
    talker_id: str = "WI",
    checksum_override: Optional[str] = None,
) -> str:
    """Build an FT702LT Polar response frame, e.g. $WI,WVP=020.0,045,0*73\\r\\n."""
    payload = f"{talker_id},WVP={wind_speed_mps:05.1f},{int(wind_dir_deg):03d},{sensor_status}"
    cs = checksum_override if checksum_override is not None else format_xor_checksum(payload)
    return f"${payload}*{cs}\r\n"


@dataclass(frozen=True)
class ParsedWvpFrame:
    ok: bool
    wind_speed_mps: Optional[float]
    wind_dir_deg: Optional[int]
    sensor_status: str
    checksum_ok: Optional[bool]
    diagnostic_error: Optional[str]


def parse_ft702lt_wvp_frame(
    frame: str,
    expected_talker_id: str = "WI",
    max_len: int = 64,
) -> ParsedWvpFrame:
    """Strictly parse and validate a raw FT702LT Polar response frame.

    Reference positive case:
        $WI,WVP=020.0,045,0*73
    """
    cleaned = frame.rstrip("\r\n")
    if not cleaned or len(cleaned) > max_len:
        return ParsedWvpFrame(False, None, None, "", None, "FRAME_ERROR")

    if any(ord(c) < 0x20 or ord(c) > 0x7E for c in cleaned):
        return ParsedWvpFrame(False, None, None, "", None, "FRAME_ERROR")

    if not cleaned.startswith("$") or cleaned.count("*") != 1:
        return ParsedWvpFrame(False, None, None, "", None, "FRAME_ERROR")

    star_idx = cleaned.index("*")
    payload = cleaned[1:star_idx]
    cs_str = cleaned[star_idx + 1 :]

    if len(cs_str) != 2:
        return ParsedWvpFrame(False, None, None, "", False, "CHECKSUM_ERROR")

    try:
        rx_cs = int(cs_str, 16)
    except ValueError:
        return ParsedWvpFrame(False, None, None, "", False, "CHECKSUM_ERROR")

    calc_cs = compute_xor_checksum(payload)
    if rx_cs != calc_cs:
        return ParsedWvpFrame(False, None, None, "", False, "CHECKSUM_ERROR")

    # Payload: <TALKER>,WVP=<speed>,<dir>,<status>
    if "," not in payload:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    talker, rest = payload.split(",", 1)
    if len(talker) != 2:
        # e.g., NMEA $WIMWV,... has no comma after 2-char talker
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")
    if talker != expected_talker_id:
        return ParsedWvpFrame(False, None, None, "", True, "TALKER_ID_ERROR")

    if not rest.startswith("WVP="):
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    fields = rest[4:].split(",")
    if len(fields) != 3:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    speed_str, dir_str, status_str = fields
    if not speed_str or not dir_str or not status_str:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")
    if not status_str.isalnum():
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    try:
        speed_val = float(speed_str)
    except ValueError:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    if math.isnan(speed_val) or math.isinf(speed_val):
        return ParsedWvpFrame(False, None, None, "", True, "RANGE_ERROR")
    if speed_val < WIND_SPEED_MIN_MPS or speed_val > WIND_SPEED_MAX_MPS:
        return ParsedWvpFrame(False, None, None, "", True, "RANGE_ERROR")

    try:
        if dir_str.startswith("-"):
            dir_val = int(dir_str)
        elif dir_str.isdigit():
            dir_val = int(dir_str)
        else:
            return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")
    except ValueError:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    if dir_val < WIND_DIR_MIN_DEG or dir_val > WIND_DIR_MAX_DEG:
        return ParsedWvpFrame(False, None, None, "", True, "RANGE_ERROR")

    return ParsedWvpFrame(True, speed_val, dir_val, status_str, True, None)


# ---------------------------------------------------------------------------
# Arduino-PC 5-Column CSV + '#' Control Stream Protocol
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParsedCsvRow:
    arduino_ms: int
    wind_speed_mps: Optional[float]
    wind_dir_raw_deg: Optional[int]
    sensor_status: str
    checksum_ok: Optional[bool]
    raw_line: str


@dataclass(frozen=True)
class ParsedHeaderLine:
    raw_line: str


@dataclass(frozen=True)
class ParsedProtocolError:
    code: str  # NON_ASCII, LINE_TOO_LONG, MALFORMED_CSV
    detail: str
    raw_line: str


ParsedLine = Union[ParsedCsvRow, ControlMessage, ParsedHeaderLine, ParsedProtocolError]


def parse_control_line(
    line: str,
    received_monotonic_ns: int = 0,
    received_timestamp_utc: str = "",
) -> ControlMessage:
    """Parse a '#' prefixed control line like '#BOOT,protocol=1,fw=1.0.0'."""
    body = line[1:].strip()
    parts = [p.strip() for p in body.split(",") if p.strip()]
    kind = parts[0].upper() if parts else "UNKNOWN"
    params: dict[str, str] = {}
    for item in parts[1:]:
        if "=" in item:
            k, v = item.split("=", 1)
            params[k.strip()] = v.strip()
        else:
            params[item] = "1"
    return ControlMessage(
        kind=kind,
        params=params,
        raw_line=line,
        received_monotonic_ns=received_monotonic_ns,
        received_timestamp_utc=received_timestamp_utc,
    )


def parse_arduino_line(
    raw_bytes: bytes,
    *,
    received_monotonic_ns: int = 0,
    received_timestamp_utc: str = "",
    max_line_bytes: int = MAX_LINE_BYTES,
) -> Optional[ParsedLine]:
    """Decode and parse a single line received from Arduino Uno R3 or simulator.

    Returns None only for empty/whitespace-only lines.
    """
    if len(raw_bytes) > max_line_bytes:
        preview = raw_bytes[:64].decode("ascii", errors="replace")
        return ParsedProtocolError(
            code="LINE_TOO_LONG",
            detail=f"Lunghezza riga {len(raw_bytes)} > {max_line_bytes} byte",
            raw_line=preview,
        )

    # Reject non-ASCII bytes explicitly
    try:
        text = raw_bytes.decode("ascii")
    except UnicodeDecodeError:
        preview = raw_bytes.decode("ascii", errors="replace").strip()
        return ParsedProtocolError(
            code="NON_ASCII",
            detail="Byte non-ASCII rilevati nel flusso seriale",
            raw_line=preview,
        )

    line = text.strip()
    if not line:
        return None

    # Control line prefixed with '#'
    if line.startswith("#"):
        return parse_control_line(
            line,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
        )

    # Repeated CSV header line
    if line.lower().replace(" ", "") == CSV_HEADER_CANONICAL:
        return ParsedHeaderLine(raw_line=line)

    # Reject any non-printable control characters inside line
    if any(ord(c) < 0x20 or ord(c) > 0x7E for c in line):
        return ParsedProtocolError(
            code="NON_ASCII",
            detail="Caratteri di controllo non validi nella riga CSV",
            raw_line=line,
        )

    cols = line.split(",")
    if len(cols) != 5:
        return ParsedProtocolError(
            code="MALFORMED_CSV",
            detail=f"Attese 5 colonne CSV, trovate {len(cols)}",
            raw_line=line,
        )

    ms_str, speed_str, dir_str, status_str, cs_str = (c.strip() for c in cols)

    # Column 1: arduino_ms (unsigned 32-bit integer)
    if not ms_str.isdigit():
        return ParsedProtocolError(
            code="MALFORMED_CSV",
            detail=f"arduino_ms non valido: '{ms_str}'",
            raw_line=line,
        )
    arduino_ms = int(ms_str)
    if arduino_ms < 0 or arduino_ms > 0xFFFFFFFF:
        return ParsedProtocolError(
            code="MALFORMED_CSV",
            detail=f"arduino_ms fuori intervallo uint32: {arduino_ms}",
            raw_line=line,
        )

    # Column 4: status (must be non-empty)
    if not status_str:
        return ParsedProtocolError(
            code="MALFORMED_CSV",
            detail="Campo status vuoto",
            raw_line=line,
        )

    # Column 5: checksum_ok ('1', '0', or '')
    checksum_ok: Optional[bool]
    if cs_str == "":
        checksum_ok = None
    elif cs_str == "1":
        checksum_ok = True
    elif cs_str == "0":
        checksum_ok = False
    else:
        return ParsedProtocolError(
            code="MALFORMED_CSV",
            detail=f"Campo checksum_ok non valido: '{cs_str}'",
            raw_line=line,
        )

    # Column 2: wind_speed_mps (empty allowed for diagnostics, never converted to 0)
    wind_speed: Optional[float]
    if speed_str == "":
        wind_speed = None
    else:
        try:
            wind_speed = float(speed_str)
        except ValueError:
            return ParsedProtocolError(
                code="MALFORMED_CSV",
                detail=f"Velocità non numerica: '{speed_str}'",
                raw_line=line,
            )

    # Column 3: wind_dir_deg (empty allowed for diagnostics, never converted to 0)
    wind_dir: Optional[int]
    if dir_str == "":
        wind_dir = None
    else:
        try:
            dir_f = float(dir_str)
            if math.isnan(dir_f) or math.isinf(dir_f) or not dir_f.is_integer():
                return ParsedProtocolError(
                    code="MALFORMED_CSV",
                    detail=f"Direzione non intera: '{dir_str}'",
                    raw_line=line,
                )
            wind_dir = int(dir_f)
        except ValueError:
            return ParsedProtocolError(
                code="MALFORMED_CSV",
                detail=f"Direzione non numerica: '{dir_str}'",
                raw_line=line,
            )

    return ParsedCsvRow(
        arduino_ms=arduino_ms,
        wind_speed_mps=wind_speed,
        wind_dir_raw_deg=wind_dir,
        sensor_status=status_str,
        checksum_ok=checksum_ok,
        raw_line=line,
    )


class SerialLineAssembler:
    """Reconstructs LF-delimited lines from arbitrary fragmented byte chunks.

    Enforces a strict maximum buffer length so runaway streams cannot exhaust RAM.
    """

    def __init__(self, max_line_bytes: int = MAX_LINE_BYTES) -> None:
        self._max_line_bytes = max_line_bytes
        self._buf = bytearray()
        self._overflowing = False

    def feed(self, chunk: bytes) -> list[tuple[bytes, bool]]:
        """Feed incoming bytes and return list of (line_bytes, was_overflow)."""
        out: list[tuple[bytes, bool]] = []
        for b in chunk:
            if b == 0x0A:  # '\n'
                if self._overflowing:
                    out.append((bytes(self._buf), True))
                else:
                    line = bytes(self._buf).rstrip(b"\r")
                    if line:
                        out.append((line, False))
                self._buf.clear()
                self._overflowing = False
            else:
                if not self._overflowing:
                    if len(self._buf) < self._max_line_bytes:
                        self._buf.append(b)
                    else:
                        self._overflowing = True
        return out

    def reset(self) -> None:
        self._buf.clear()
        self._overflowing = False


def format_arduino_csv_row(
    arduino_ms: int,
    wind_speed_mps: Optional[float],
    wind_dir_deg: Optional[int],
    status: str,
    checksum_ok: Optional[bool],
) -> str:
    """Format a 5-column Arduino-PC CSV row (used by simulator & tests)."""
    spd_s = "" if wind_speed_mps is None else f"{wind_speed_mps:.1f}"
    dir_s = "" if wind_dir_deg is None else f"{int(wind_dir_deg)}"
    cs_s = "" if checksum_ok is None else ("1" if checksum_ok else "0")
    return f"{int(arduino_ms) & 0xFFFFFFFF},{spd_s},{dir_s},{status},{cs_s}"
