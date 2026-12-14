"""Core domain models and enumerations for FT702LT Wind DAQ (V1.3.1 Single Hardware Source)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class DataSourceType(str, Enum):
    DIRECT_RS485 = "DIRECT_RS485"
    HARDWARE = "HARDWARE"  # Temporary Arduino Uno R3 legacy fallback pending FA05 physical gate

    @property
    def is_hardware(self) -> bool:
        return True


class QualityCode(str, Enum):
    VALID = "VALID"
    CALM = "CALM"
    SENSOR_ERROR = "SENSOR_ERROR"
    CHECKSUM_ERROR = "CHECKSUM_ERROR"
    TIMEOUT = "TIMEOUT"
    FRAME_ERROR = "FRAME_ERROR"
    RANGE_ERROR = "RANGE_ERROR"
    MISSING = "MISSING"
    STALE = "STALE"
    QUEUE_OVERFLOW = "QUEUE_OVERFLOW"
    DISCONNECTED = "DISCONNECTED"
    ARDUINO_RESET = "ARDUINO_RESET"  # Temporary until FA05 physical gate
    TIMING_OVERRUN = "TIMING_OVERRUN"
    PARTIAL_VALID = "PARTIAL_VALID"


class ConnectionState(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    ARDUINO_CONNECTED = "ARDUINO_CONNECTED"  # Temporary until FA05 physical gate
    WAITING_SENSOR = "WAITING_SENSOR"
    LIVE = "LIVE"
    DEGRADED = "DEGRADED"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class SessionState(str, Enum):
    """Lifecycle state of the temporary in-RAM measurement period."""

    IDLE = "IDLE"
    RECORDING = "RECORDING"
    COMPLETED = "COMPLETED"
    INTERRUPTED = "INTERRUPTED"


class SamplingMode(str, Enum):
    SNAPSHOT = "SNAPSHOT"
    INTERVAL_MEAN = "INTERVAL_MEAN"


class DirectionReference(str, Enum):
    SENSOR_RELATIVE = "SENSOR_RELATIVE"
    TRUE_NORTH_VERIFIED = "TRUE_NORTH_VERIFIED"


class StatisticsSource(str, Enum):
    RAW_VALID = "RAW_VALID"
    LOOKUP_TABLE = "LOOKUP_TABLE"


@dataclass(frozen=True)
class RevisionSnapshot:
    """Independent domain revision counters for Zero-Work selective GUI updates."""

    acquisition_rev: int = 0
    buffer_rev: int = 0
    connection_rev: int = 0
    period_rev: int = 0
    lut_rev: int = 0
    stats_rev: int = 0
    diagnostics_rev: int = 0


@dataclass(frozen=True)
class WindSample:
    """Immutable validated wind sample held temporarily in RAM."""

    sequence_id: int
    connection_id: str
    arduino_ms: Optional[int]
    arduino_unwrapped_ms: Optional[int]
    received_monotonic_ns: int
    received_timestamp_utc: str
    wind_speed_mps: Optional[float]
    wind_dir_raw_deg: Optional[int]
    wind_dir_corrected_deg: Optional[float]
    sensor_status: str
    checksum_ok: Optional[bool]
    is_valid: bool
    quality_code: QualityCode
    source: DataSourceType

    @property
    def is_calm(self) -> bool:
        return self.quality_code == QualityCode.CALM

    @property
    def has_significant_direction(self) -> bool:
        return (
            self.is_valid
            and not self.is_calm
            and self.wind_dir_corrected_deg is not None
        )


@dataclass(frozen=True)
class LookupRow:
    """Lookup Table row representing a scheduled interval (t_(n-1), t_n] in RAM."""

    session_id: str
    sample_index: int
    t_s: float
    timestamp_utc: str
    window_start_s: float
    window_end_s: float
    arduino_ms: Optional[int]
    received_timestamp_utc: Optional[str]
    sample_age_ms: Optional[float]
    wind_speed_mps: Optional[float]
    wind_dir_raw_deg: Optional[float]
    wind_dir_corrected_deg: Optional[float]
    sensor_status: Optional[str]
    checksum_ok: Optional[bool]
    is_valid: bool
    quality_code: QualityCode
    n_received: Optional[int]
    n_valid: Optional[int]
    n_invalid: Optional[int]
    speed_min_mps: Optional[float]
    speed_max_mps: Optional[float]
    speed_std_mps: Optional[float]
    direction_resultant: Optional[float]
    source: DataSourceType


@dataclass(frozen=True)
class ControlMessage:
    """Control/diagnostic message emitted by a DataSource (e.g. CUE_SENT or Arduino #)."""

    kind: str
    params: dict[str, str]
    raw_line: str
    received_monotonic_ns: int
    received_timestamp_utc: str


@dataclass
class DiagnosticsSnapshot:
    """Essential thread-safe snapshot of runtime communication and acquisition health."""

    total_queries: int = 0
    valid_responses: int = 0
    invalid_responses: int = 0
    timeouts: int = 0
    checksum_errors: int = 0
    frame_errors: int = 0
    sensor_errors: int = 0
    range_errors: int = 0
    format_errors: int = 0
    talker_id_errors: int = 0
    non_ascii_errors: int = 0
    arduino_resets: int = 0
    com_port: str = ""
    baud_rate: int = 19200
    nominal_rate_hz: float = 5.0
    effective_rate_hz: float = 0.0
    last_raw_message: str = ""
    last_error_message: str = ""
    connection_state: ConnectionState = ConnectionState.DISCONNECTED
    source_state: str = "DISCONNESSO"
    sample_queue_size: int = 0
    sample_queue_maxsize: int = 2048
    sample_queue_hwm: int = 0
    dropped_samples: int = 0
    missed_deadlines: int = 0
    duplicate_samples: int = 0
    jitter_ms_avg: float = 0.0
    jitter_ms_max: float = 0.0
    is_stale: bool = False
    last_valid_age_s: Optional[float] = None
    interruptions_count: int = 0
