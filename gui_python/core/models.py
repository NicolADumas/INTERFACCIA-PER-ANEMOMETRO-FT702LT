"""Core domain models and enumerations for FT702LT Wind DAQ."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Optional


class DataSourceType(str, Enum):
    HARDWARE = "HARDWARE"
    SIMULATION = "SIMULATION"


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
    ARDUINO_RESET = "ARDUINO_RESET"
    TIMING_OVERRUN = "TIMING_OVERRUN"
    PARTIAL_VALID = "PARTIAL_VALID"


class ConnectionState(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    ARDUINO_CONNECTED = "ARDUINO_CONNECTED"
    WAITING_SENSOR = "WAITING_SENSOR"
    LIVE = "LIVE"
    DEGRADED = "DEGRADED"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class SessionState(str, Enum):
    IDLE = "IDLE"
    RECORDING = "RECORDING"
    FINALIZING = "FINALIZING"
    COMPLETED = "COMPLETED"
    INTERRUPTED = "INTERRUPTED"
    STORAGE_ERROR = "STORAGE_ERROR"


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
class WindSample:
    """Immutable raw/validated wind sample received from hardware or simulation."""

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
    """Extended Lookup Table row representing a scheduled interval (t_(n-1), t_n]."""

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
    """Control/metadata line prefixed with '#' from Arduino or simulator."""

    kind: str  # e.g., BOOT, CONFIG, READY, PONG, DIAG, INFO
    params: dict[str, str]
    raw_line: str
    received_monotonic_ns: int
    received_timestamp_utc: str


@dataclass
class OperatorMetadata:
    """Optional experimental metadata entered by the operator."""

    experiment_name: str = ""
    location: str = ""
    sensor_height_m: str = ""
    environmental_conditions: str = ""
    mounting_orientation: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class SessionMetadata:
    """Authoritative metadata record for a measurement session."""

    session_id: str
    start_time_utc: str
    end_time_utc: Optional[str] = None
    duration_s: float = 0.0
    sensor_model: str = "FT702LT"
    arduino_firmware_version: str = "unknown"
    app_version: str = "1.0.0"
    protocol_version: int = 1
    source: DataSourceType = DataSourceType.HARDWARE
    com_port: str = ""
    usb_baud: int = 115200
    rs485_baud: int = 19200
    listener_id: str = "01"
    talker_id: str = "WI"
    nominal_poll_ms: int = 200
    effective_poll_hz: float = 0.0
    sampling_period_s: float = 1.0
    sampling_mode: SamplingMode = SamplingMode.SNAPSHOT
    direction_offset_deg: float = 0.0
    direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE
    save_raw_enabled: bool = True
    n_samples_received: int = 0
    n_samples_valid: int = 0
    n_samples_missing: int = 0
    n_samples_invalid: int = 0
    n_lookup_rows: int = 0
    n_errors: int = 0
    termination_reason: str = ""
    session_state: SessionState = SessionState.RECORDING
    simulation_scenario: Optional[str] = None
    simulation_seed: Optional[int] = None
    operator: OperatorMetadata = field(default_factory=OperatorMetadata)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["source"] = self.source.value
        d["sampling_mode"] = self.sampling_mode.value
        d["direction_reference"] = self.direction_reference.value
        d["session_state"] = self.session_state.value
        return d


@dataclass
class DiagnosticsSnapshot:
    """Thread-safe snapshot of runtime communication, acquisition, and storage health."""

    total_queries: int = 0
    valid_responses: int = 0
    timeouts: int = 0
    checksum_errors: int = 0
    frame_errors: int = 0
    sensor_errors: int = 0
    range_errors: int = 0
    format_errors: int = 0
    talker_id_errors: int = 0
    non_ascii_errors: int = 0
    arduino_resets: int = 0
    effective_rate_hz: float = 0.0
    last_raw_message: str = ""
    last_error_message: str = ""
    connection_state: ConnectionState = ConnectionState.DISCONNECTED
    arduino_state: str = "DISCONNESSO"
    storage_state: str = "INATTIVO"
    sample_queue_size: int = 0
    sample_queue_maxsize: int = 2048
    storage_queue_size: int = 0
    storage_queue_maxsize: int = 4096
    dropped_samples: int = 0
    dropped_storage_items: int = 0
    timing_overruns: int = 0
    is_stale: bool = False
    last_valid_age_s: Optional[float] = None
