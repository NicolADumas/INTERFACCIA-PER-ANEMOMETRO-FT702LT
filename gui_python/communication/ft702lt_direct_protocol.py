"""FT702LT direct RS485 protocol: NMEA 0183 MWV, Continuous Update (CUE/CUD), and bounded framing.

Native FT702LT RS485 frame parser supporting NMEA `$WIMWV` and Polar WVP formats,
while reusing its XOR checksum primitives and FT702LT Polar WVP frame parser.

Reference documentation:
- Primary: FT Technologies FT702LT Turbine Control Wind Sensor — User Handbook
  (A4781, Issue 4, August 2005).
- Complementary (only where compatible): FT702LT Digital RS485 Manual (A4206-4-EN, July 2017):
  * Continuous Update enable:  $aa,CUEsssss*xx\\r\\n  (sssss = 00001..59999 in 0.2 s steps)
  * Continuous Update disable: $aa,CUD*xx\\r\\n       (must be sent within 4 s of sensor power-up)
  * NMEA 0183 MWV sentence:    $WIMWV,045,R,020.0,M,A*3D\\r\\n
  * Polar WVP sentence:        $WI,WVP=020.0,045,0*73\\r\\n
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Optional

from gui_python.analysis.data_validation import (
    WIND_DIR_MAX_DEG,
    WIND_DIR_MIN_DEG,
    WIND_SPEED_MAX_MPS,
    WIND_SPEED_MIN_MPS,
)


# ---------------------------------------------------------------------------
# FT702LT Shared Protocol Primitives (XOR Checksum & Polar WVP)
# ---------------------------------------------------------------------------


def compute_xor_checksum(payload: str) -> int:
    """Compute 8-bit XOR checksum over all ASCII characters between '$' and '*'."""
    acc = 0
    for ch in payload:
        acc ^= ord(ch) & 0xFF
    return acc


def format_xor_checksum(payload: str) -> str:
    return f"{compute_xor_checksum(payload):02X}"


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


def validate_ft702lt_id(id_str: str, *, allow_wildcard: bool = False) -> str:
    """Validate a 2-character FT702LT Listener/Talker ID (strict ASCII alphanumeric, or '//' if allowed)."""
    if not isinstance(id_str, str) or len(id_str) != 2:
        raise ValueError("L'identificativo FT702LT deve essere composto da esattamente 2 caratteri ASCII (es. '01' o 'WI')")
    if id_str == "//":
        if not allow_wildcard:
            raise ValueError("L'identificativo wildcard '//' non è consentito durante l'operatività normale")
        return id_str
    if not all(c.isascii() and c.isalnum() for c in id_str):
        raise ValueError(f"Identificativo FT702LT non valido: {id_str!r} (ammessi solo 2 caratteri ASCII alfanumerici)")
    return id_str


def parse_ft702lt_wvp_frame(
    frame: str,
    expected_talker_id: Optional[str] = "WI",
    max_len: int = 64,
) -> ParsedWvpFrame:
    """Strictly parse and validate a raw FT702LT Polar response frame ($WI,WVP=020.0,045,0*73)."""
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

    if rx_cs != compute_xor_checksum(payload):
        return ParsedWvpFrame(False, None, None, "", False, "CHECKSUM_ERROR")

    if "," not in payload:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    talker, rest = payload.split(",", 1)
    if len(talker) != 2 or not all(c.isascii() and c.isalnum() for c in talker):
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")
    if expected_talker_id is not None and talker != expected_talker_id:
        return ParsedWvpFrame(False, None, None, "", True, "TALKER_ID_ERROR")

    if not rest.startswith("WVP="):
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    fields = rest[4:].split(",")
    if len(fields) != 3:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    speed_str, dir_str, status_str = fields
    if not speed_str or not dir_str or not status_str or not status_str.isalnum():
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
        if dir_str.startswith("-") or dir_str.isdigit():
            dir_val = int(dir_str)
        else:
            return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")
    except ValueError:
        return ParsedWvpFrame(False, None, None, "", True, "FORMAT_ERROR")

    if dir_val < WIND_DIR_MIN_DEG or dir_val > WIND_DIR_MAX_DEG:
        return ParsedWvpFrame(False, None, None, "", True, "RANGE_ERROR")

    return ParsedWvpFrame(True, speed_val, dir_val, status_str, True, None)


CU_STEP_SECONDS: float = 0.2
CU_MIN_STEPS: int = 1
CU_MAX_STEPS: int = 59999
CU_MIN_INTERVAL_S: float = CU_MIN_STEPS * CU_STEP_SECONDS  # 0.2 s (5.0 Hz)
CU_MAX_INTERVAL_S: float = CU_MAX_STEPS * CU_STEP_SECONDS  # 11999.8 s

MAX_DIRECT_FRAME_BYTES: int = 128
MAX_DIRECT_RX_BUFFER_BYTES: int = 512


# ---------------------------------------------------------------------------
# Continuous Update (CUE / CUD) Command Builders
# ---------------------------------------------------------------------------


def interval_seconds_to_cu_steps(interval_s: float) -> int:
    """Convert acquisition interval in seconds to FT702LT CUE steps (multiples of 0.2 s).

    Matches the FT702LT User Handbook (A4781 Issue 4, Aug 2005 / A4206-4-EN) and the reference LabVIEW calculation
    (interval_s / 0.2). Valid range: 1..59999 (0.2 s .. 11999.8 s).
    """
    if isinstance(interval_s, bool) or not isinstance(interval_s, (int, float)):
        raise ValueError("acquisition interval must be numeric")
    val = float(interval_s)
    if math.isnan(val) or math.isinf(val):
        raise ValueError("acquisition interval must be finite")
    if val < CU_MIN_INTERVAL_S - 1e-9 or val > CU_MAX_INTERVAL_S + 1e-9:
        raise ValueError(
            f"Intervallo CU fuori intervallo valido [{CU_MIN_INTERVAL_S:.1f}, {CU_MAX_INTERVAL_S:.1f}] s: {val}"
        )
    steps = int(round(val / CU_STEP_SECONDS))
    return max(CU_MIN_STEPS, min(CU_MAX_STEPS, steps))


def effective_cu_interval_seconds(interval_s: float) -> float:
    """Return the exact quantized sensor interval (steps * 0.2 s) for a requested interval."""
    return round(interval_seconds_to_cu_steps(interval_s) * CU_STEP_SECONDS, 4)


def build_ft702lt_cue_command(
    interval_s: float = 0.2,
    listener_id: str = "01",
    *,
    use_real_checksum: bool = True,
    allow_wildcard_listener: bool = False,
) -> str:
    """Build FT702LT Continuous Update Enable command: ``$aa,CUEsssss*xx\\r\\n``."""
    validate_ft702lt_id(listener_id, allow_wildcard=allow_wildcard_listener)
    steps = interval_seconds_to_cu_steps(interval_s)
    payload = f"{listener_id},CUE{steps:05d}"
    cs = format_xor_checksum(payload) if use_real_checksum else "//"
    return f"${payload}*{cs}\r\n"


def build_ft702lt_cud_command(
    listener_id: str = "01",
    *,
    use_real_checksum: bool = True,
    allow_wildcard_listener: bool = False,
) -> str:
    """Build FT702LT Continuous Update Disable command: ``$aa,CUD*xx\\r\\n``.

    Note: Per FT702LT documentation (A4781 Issue 4 / A4206-4-EN), once CU is active the sensor acts as talker-only
    and ignores CUD unless sent within the first 4 seconds after sensor power-up.
    """
    validate_ft702lt_id(listener_id, allow_wildcard=allow_wildcard_listener)
    payload = f"{listener_id},CUD"
    cs = format_xor_checksum(payload) if use_real_checksum else "//"
    return f"${payload}*{cs}\r\n"


# ---------------------------------------------------------------------------
# NMEA 0183 MWV Builder & Strict Parser
# ---------------------------------------------------------------------------


def build_nmea_mwv_frame(
    wind_dir_deg: Optional[float],
    wind_speed_mps: Optional[float],
    *,
    reference: str = "R",
    units: str = "M",
    status: str = "A",
    talker_id: str = "WI",
    checksum_override: Optional[str] = None,
) -> str:
    """Build a canonical NMEA 0183 MWV frame, e.g. ``$WIMWV,045,R,020.0,M,A*3D\\r\\n``."""
    dir_s = "" if wind_dir_deg is None else f"{int(round(wind_dir_deg)):03d}"
    spd_s = "" if wind_speed_mps is None else f"{float(wind_speed_mps):05.1f}"
    payload = f"{talker_id}MWV,{dir_s},{reference},{spd_s},{units},{status}"
    cs = checksum_override if checksum_override is not None else format_xor_checksum(payload)
    return f"${payload}*{cs}\r\n"


@dataclass(frozen=True)
class ParsedDirectFrame:
    """Normalized result from parsing a direct FT702LT RS485 frame (NMEA MWV or Polar WVP)."""

    ok: bool
    protocol: str  # "NMEA_MWV", "POLAR_WVP", or "UNKNOWN"
    talker_id: str
    wind_speed_mps: Optional[float]
    wind_dir_deg: Optional[int]
    reference: Optional[str]  # "R" / "T" for MWV, None for WVP
    units: Optional[str]  # "M" for MWV, "M" for WVP
    sensor_status: str  # "A"/"V" for MWV, "0"/... for WVP, or diagnostic code
    checksum_ok: Optional[bool]
    valid_sensor_statuses: tuple[str, ...]
    diagnostic_error: Optional[str]
    raw_frame: str


def parse_nmea_mwv_frame(
    frame: str,
    *,
    expected_talker_id: Optional[str] = "WI",
    max_len: int = MAX_DIRECT_FRAME_BYTES,
) -> ParsedDirectFrame:
    """Strictly parse and validate an NMEA 0183 MWV wind sentence.

    Reference positive case:
        $WIMWV,045,R,020.0,M,A*3D
    """
    cleaned = frame.strip("\r\n")
    if not cleaned or len(cleaned) > max_len:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="FRAME_ERROR",
            checksum_ok=None,
            valid_sensor_statuses=("A",),
            diagnostic_error="FRAME_ERROR",
            raw_frame=cleaned,
        )

    if any(ord(c) < 0x20 or ord(c) > 0x7E for c in cleaned):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="FRAME_ERROR",
            checksum_ok=None,
            valid_sensor_statuses=("A",),
            diagnostic_error="FRAME_ERROR",
            raw_frame=cleaned,
        )

    if not cleaned.startswith("$") or cleaned.count("*") != 1:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="FRAME_ERROR",
            checksum_ok=None,
            valid_sensor_statuses=("A",),
            diagnostic_error="FRAME_ERROR",
            raw_frame=cleaned,
        )

    star_idx = cleaned.index("*")
    payload = cleaned[1:star_idx]
    cs_str = cleaned[star_idx + 1 :]

    if len(cs_str) != 2:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="CHECKSUM_ERROR",
            checksum_ok=False,
            valid_sensor_statuses=("A",),
            diagnostic_error="CHECKSUM_ERROR",
            raw_frame=cleaned,
        )

    try:
        rx_cs = int(cs_str, 16)
    except ValueError:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="CHECKSUM_ERROR",
            checksum_ok=False,
            valid_sensor_statuses=("A",),
            diagnostic_error="CHECKSUM_ERROR",
            raw_frame=cleaned,
        )

    if rx_cs != compute_xor_checksum(payload):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="CHECKSUM_ERROR",
            checksum_ok=False,
            valid_sensor_statuses=("A",),
            diagnostic_error="CHECKSUM_ERROR",
            raw_frame=cleaned,
        )

    fields = payload.split(",")
    if len(fields) != 6:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    hdr, dir_str, ref_str, speed_str, units_str, status_str = (f.strip() for f in fields)
    if len(hdr) != 5 or not hdr.endswith("MWV"):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id="",
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=None,
            units=None,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    talker = hdr[:2]
    if expected_talker_id and talker != expected_talker_id:
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id=talker,
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=ref_str or None,
            units=units_str or None,
            sensor_status="TALKER_ID_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="TALKER_ID_ERROR",
            raw_frame=cleaned,
        )

    # Reference must be R (Relative) or T (True)
    if ref_str not in ("R", "T"):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id=talker,
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=ref_str or None,
            units=units_str or None,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    # Units must strictly be 'M' (meters per second); never silently accept knots/kmh
    if units_str != "M":
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id=talker,
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=ref_str,
            units=units_str or None,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    # Status must be 'A' (valid) or 'V' (invalid)
    if status_str not in ("A", "V"):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id=talker,
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=ref_str,
            units=units_str,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    # Parse optional numeric values without EVER turning empty fields into 0
    wind_dir_val: Optional[int] = None
    if dir_str != "":
        try:
            dir_f = float(dir_str)
        except ValueError:
            return ParsedDirectFrame(
                ok=False,
                protocol="NMEA_MWV",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=ref_str,
                units=units_str,
                sensor_status="FORMAT_ERROR",
                checksum_ok=True,
                valid_sensor_statuses=("A",),
                diagnostic_error="FORMAT_ERROR",
                raw_frame=cleaned,
            )
        if math.isnan(dir_f) or math.isinf(dir_f) or dir_f < WIND_DIR_MIN_DEG or dir_f >= 360.0:
            return ParsedDirectFrame(
                ok=False,
                protocol="NMEA_MWV",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=ref_str,
                units=units_str,
                sensor_status="RANGE_ERROR",
                checksum_ok=True,
                valid_sensor_statuses=("A",),
                diagnostic_error="RANGE_ERROR",
                raw_frame=cleaned,
            )
        dir_int = int(dir_f) if dir_f.is_integer() else int(round(dir_f)) % 360
        if dir_int < WIND_DIR_MIN_DEG or dir_int > WIND_DIR_MAX_DEG:
            return ParsedDirectFrame(
                ok=False,
                protocol="NMEA_MWV",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=ref_str,
                units=units_str,
                sensor_status="RANGE_ERROR",
                checksum_ok=True,
                valid_sensor_statuses=("A",),
                diagnostic_error="RANGE_ERROR",
                raw_frame=cleaned,
            )
        wind_dir_val = dir_int

    wind_speed_val: Optional[float] = None
    if speed_str != "":
        try:
            spd_f = float(speed_str)
        except ValueError:
            return ParsedDirectFrame(
                ok=False,
                protocol="NMEA_MWV",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=ref_str,
                units=units_str,
                sensor_status="FORMAT_ERROR",
                checksum_ok=True,
                valid_sensor_statuses=("A",),
                diagnostic_error="FORMAT_ERROR",
                raw_frame=cleaned,
            )
        if (
            math.isnan(spd_f)
            or math.isinf(spd_f)
            or spd_f < WIND_SPEED_MIN_MPS
            or spd_f > WIND_SPEED_MAX_MPS
        ):
            return ParsedDirectFrame(
                ok=False,
                protocol="NMEA_MWV",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=ref_str,
                units=units_str,
                sensor_status="RANGE_ERROR",
                checksum_ok=True,
                valid_sensor_statuses=("A",),
                diagnostic_error="RANGE_ERROR",
                raw_frame=cleaned,
            )
        wind_speed_val = spd_f

    # If status is 'A' (valid), both numeric fields must be present
    if status_str == "A" and (wind_speed_val is None or wind_dir_val is None):
        return ParsedDirectFrame(
            ok=False,
            protocol="NMEA_MWV",
            talker_id=talker,
            wind_speed_mps=None,
            wind_dir_deg=None,
            reference=ref_str,
            units=units_str,
            sensor_status="FORMAT_ERROR",
            checksum_ok=True,
            valid_sensor_statuses=("A",),
            diagnostic_error="FORMAT_ERROR",
            raw_frame=cleaned,
        )

    return ParsedDirectFrame(
        ok=(status_str == "A"),
        protocol="NMEA_MWV",
        talker_id=talker,
        wind_speed_mps=wind_speed_val,
        wind_dir_deg=wind_dir_val,
        reference=ref_str,
        units=units_str,
        sensor_status=status_str,
        checksum_ok=True,
        valid_sensor_statuses=("A",),
        diagnostic_error=None,
        raw_frame=cleaned,
    )


def parse_ft702lt_direct_frame(
    frame: str,
    *,
    expected_talker_id: Optional[str] = "WI",
    allow_polar_wvp: bool = True,
) -> ParsedDirectFrame:
    """Parse an FT702LT direct RS485 frame: NMEA 0183 MWV (primary) or Polar WVP (optional)."""
    cleaned = frame.strip("\r\n")
    # Detect Polar WVP ($WI,WVP=...) cleanly without masking malformed MWV frames
    if allow_polar_wvp and cleaned.startswith("$") and ",WVP=" in cleaned:
        wvp = parse_ft702lt_wvp_frame(
            cleaned,
            expected_talker_id=expected_talker_id or "WI",
            max_len=MAX_DIRECT_FRAME_BYTES,
        )
        talker = cleaned[1:3] if len(cleaned) >= 3 else ""
        if wvp.diagnostic_error is not None:
            return ParsedDirectFrame(
                ok=False,
                protocol="POLAR_WVP",
                talker_id=talker,
                wind_speed_mps=None,
                wind_dir_deg=None,
                reference=None,
                units="M",
                sensor_status=wvp.diagnostic_error,
                checksum_ok=wvp.checksum_ok,
                valid_sensor_statuses=("0",),
                diagnostic_error=wvp.diagnostic_error,
                raw_frame=cleaned,
            )
        return ParsedDirectFrame(
            ok=wvp.ok and wvp.sensor_status == "0",
            protocol="POLAR_WVP",
            talker_id=talker,
            wind_speed_mps=wvp.wind_speed_mps,
            wind_dir_deg=wvp.wind_dir_deg,
            reference=None,
            units="M",
            sensor_status=wvp.sensor_status,
            checksum_ok=wvp.checksum_ok,
            valid_sensor_statuses=("0",),
            diagnostic_error=None,
            raw_frame=cleaned,
        )

    return parse_nmea_mwv_frame(cleaned, expected_talker_id=expected_talker_id)


# ---------------------------------------------------------------------------
# Bounded Stream Framing Buffer (Incomplete, Concatenated, Non-ASCII, Resync)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedRawFrame:
    """One framed candidate or framing error extracted from raw RS485 bytes."""

    frame_text: Optional[str]
    error_code: Optional[str] = None  # NON_ASCII, LINE_TOO_LONG, FRAME_ERROR
    error_detail: str = ""
    raw_preview: str = ""


class FT702LTStreamFramingBuffer:
    """Bounded RS485 stream framer for FT702LT NMEA MWV / Polar WVP sentences.

    Handles:
    - Fragmented / partial frames split across arbitrary VISA/PySerial chunks (e.g. 64 bytes).
    - Multiple concatenated frames in one chunk (both CRLF-separated and back-to-back ``$...$...``).
    - Non-ASCII bytes rejected explicitly (NEVER silently stripped via ``errors="ignore"``).
    - Hard memory ceiling (``max_buffer_bytes``) and frame ceiling (``max_frame_bytes``).
    - Clean resynchronization to the next ``$`` delimiter after malformed or truncated frames.
    """

    def __init__(
        self,
        max_frame_bytes: int = MAX_DIRECT_FRAME_BYTES,
        max_buffer_bytes: int = MAX_DIRECT_RX_BUFFER_BYTES,
    ) -> None:
        if max_frame_bytes < 16 or max_buffer_bytes < max_frame_bytes:
            raise ValueError("Invalid framing buffer limits")
        self._max_frame_bytes = int(max_frame_bytes)
        self._max_buffer_bytes = int(max_buffer_bytes)
        self._buf = bytearray()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buf)

    def reset(self) -> None:
        self._buf.clear()

    def feed(self, chunk: bytes) -> list[ExtractedRawFrame]:
        """Ingest raw serial bytes and return all completed frames or framing errors."""
        results: list[ExtractedRawFrame] = []
        if not chunk:
            return results

        # Append in bounded slices so internal buffer NEVER exceeds max_buffer_bytes
        offset = 0
        n = len(chunk)
        while offset < n:
            room = self._max_buffer_bytes - len(self._buf)
            if room <= 0:
                # Buffer full without delimiter -> resync and emit overflow error
                preview = bytes(self._buf[:64]).decode("ascii", errors="replace")
                self._buf.clear()
                results.append(
                    ExtractedRawFrame(
                        frame_text=None,
                        error_code="LINE_TOO_LONG",
                        error_detail=(
                            f"Buffer ricezione RS485 pieno ({self._max_buffer_bytes} byte) "
                            "senza terminatore valido; risincronizzazione eseguita"
                        ),
                        raw_preview=preview,
                    )
                )
                room = self._max_buffer_bytes

            take = min(room, n - offset)
            self._buf.extend(chunk[offset : offset + take])
            offset += take
            self._drain_buffer(results)

        return results

    def _drain_buffer(self, results: list[ExtractedRawFrame]) -> None:
        while self._buf:
            # 1. If buffer does not start with '$', inspect leading garbage up to next '$' or '\n'
            if self._buf[0] != 0x24:  # '$'
                dollar_idx = self._buf.find(b"$")
                nl_idx = self._buf.find(b"\n")
                if dollar_idx == -1 and nl_idx == -1:
                    # Drop pure whitespace/CR; keep bounded if garbage
                    stripped = self._buf.lstrip(b"\r\n \t")
                    if not stripped:
                        self._buf.clear()
                        return
                    if any(b > 0x7F or (b < 0x20 and b not in (0x0D, 0x0A)) for b in self._buf):
                        preview = bytes(self._buf[:64]).decode("ascii", errors="replace")
                        self._buf.clear()
                        results.append(
                            ExtractedRawFrame(
                                frame_text=None,
                                error_code="NON_ASCII",
                                error_detail="Byte non-ASCII o di controllo rilevati fuori frame RS485",
                                raw_preview=preview,
                            )
                        )
                        return
                    if len(self._buf) > self._max_frame_bytes:
                        preview = bytes(self._buf[:64]).decode("ascii", errors="replace")
                        self._buf.clear()
                        results.append(
                            ExtractedRawFrame(
                                frame_text=None,
                                error_code="LINE_TOO_LONG",
                                error_detail="Flusso RS485 senza delimitatore '$' oltre il limite massimo",
                                raw_preview=preview,
                            )
                        )
                    return

                # Cut leading segment before the earliest '$' or after '\n'
                if dollar_idx != -1 and (nl_idx == -1 or dollar_idx < nl_idx):
                    lead = bytes(self._buf[:dollar_idx])
                    del self._buf[:dollar_idx]
                else:
                    lead = bytes(self._buf[: nl_idx + 1])
                    del self._buf[: nl_idx + 1]

                lead_clean = lead.strip(b"\r\n \t")
                if lead_clean:
                    self._report_malformed_bytes(lead_clean, results)
                continue

            # 2. Buffer starts with '$'. Check for newline or a second '$' (concatenated without CRLF)
            nl_idx = self._buf.find(b"\n", 1)
            next_dollar_idx = self._buf.find(b"$", 1)

            if next_dollar_idx != -1 and (nl_idx == -1 or next_dollar_idx < nl_idx):
                # Concatenated frame or truncated frame before next '$'
                raw_cand = bytes(self._buf[:next_dollar_idx]).rstrip(b"\r")
                del self._buf[:next_dollar_idx]
                self._emit_candidate(raw_cand, results)
                continue

            if nl_idx != -1:
                raw_cand = bytes(self._buf[:nl_idx]).rstrip(b"\r")
                del self._buf[: nl_idx + 1]
                self._emit_candidate(raw_cand, results)
                continue

            # No terminator yet: enforce max_frame_bytes strictly
            if len(self._buf) > self._max_frame_bytes:
                preview = bytes(self._buf[:64]).decode("ascii", errors="replace")
                self._buf.clear()
                results.append(
                    ExtractedRawFrame(
                        frame_text=None,
                        error_code="LINE_TOO_LONG",
                        error_detail=f"Frame RS485 superiore a {self._max_frame_bytes} byte scartato",
                        raw_preview=preview,
                    )
                )
            return

    def _report_malformed_bytes(
        self, raw: bytes, results: list[ExtractedRawFrame]
    ) -> None:
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            results.append(
                ExtractedRawFrame(
                    frame_text=None,
                    error_code="NON_ASCII",
                    error_detail="Byte non-ASCII rilevati nel flusso RS485",
                    raw_preview=raw[:64].decode("ascii", errors="replace"),
                )
            )
            return
        if any(ord(c) < 0x20 or ord(c) > 0x7E for c in text):
            results.append(
                ExtractedRawFrame(
                    frame_text=None,
                    error_code="NON_ASCII",
                    error_detail="Caratteri di controllo non validi nel flusso RS485",
                    raw_preview=text[:64],
                )
            )
            return
        results.append(
            ExtractedRawFrame(
                frame_text=None,
                error_code="FRAME_ERROR",
                error_detail="Dati spurii RS485 scartati durante risincronizzazione",
                raw_preview=text[:64],
            )
        )

    def _emit_candidate(self, raw: bytes, results: list[ExtractedRawFrame]) -> None:
        if len(raw) > self._max_frame_bytes:
            results.append(
                ExtractedRawFrame(
                    frame_text=None,
                    error_code="LINE_TOO_LONG",
                    error_detail=f"Lunghezza frame {len(raw)} > {self._max_frame_bytes} byte",
                    raw_preview=raw[:64].decode("ascii", errors="replace"),
                )
            )
            return

        # Strict ASCII decoding — NEVER use errors="ignore"
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            results.append(
                ExtractedRawFrame(
                    frame_text=None,
                    error_code="NON_ASCII",
                    error_detail="Byte non-ASCII rilevati nel frame FT702LT",
                    raw_preview=raw[:64].decode("ascii", errors="replace"),
                )
            )
            return

        if any(ord(c) < 0x20 or ord(c) > 0x7E for c in text):
            results.append(
                ExtractedRawFrame(
                    frame_text=None,
                    error_code="NON_ASCII",
                    error_detail="Caratteri di controllo non validi nel frame FT702LT",
                    raw_preview=text[:64],
                )
            )
            return

        results.append(ExtractedRawFrame(frame_text=text))
