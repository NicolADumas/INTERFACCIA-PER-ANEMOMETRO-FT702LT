"""Core domain models and enumerations for FT702LT V1.4 — Real-Time Wind Monitoring."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class DataSourceType(str, Enum):
    DIRECT_RS485 = "DIRECT_RS485"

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
    STALE = "STALE"
    QUEUE_OVERFLOW = "QUEUE_OVERFLOW"
    DISCONNECTED = "DISCONNECTED"
    TIMING_OVERRUN = "TIMING_OVERRUN"


class ConnectionState(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    WAITING_SENSOR = "WAITING_SENSOR"
    LIVE = "LIVE"
    DEGRADED = "DEGRADED"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class DirectionReference(str, Enum):
    """Directional coordinate reference system (R05).

    Default is SENSOR_RELATIVE (unverified datum). TRUE_NORTH_VERIFIED must ONLY
    be assigned after an explicit physical alignment verification procedure.
    """

    SENSOR_RELATIVE = "SENSOR_RELATIVE"
    UNVERIFIED_OFFSET = "UNVERIFIED_OFFSET"
    TRUE_NORTH_VERIFIED = "TRUE_NORTH_VERIFIED"


class DigitalIntegrity(str, Enum):
    """Q1 — Digital communication & syntactic frame integrity (R03)."""

    OK = "OK"
    CHECKSUM_ERROR = "CHECKSUM_ERROR"
    FRAME_ERROR = "FRAME_ERROR"
    TIMEOUT = "TIMEOUT"


class InstrumentalValidity(str, Enum):
    """Q2 — Instrument-reported status & documented measurement range validity (R03)."""

    VALID = "VALID"
    SENSOR_ERROR = "SENSOR_ERROR"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    UNAVAILABLE = "UNAVAILABLE"


class PhysicalSignificance(str, Enum):
    """Q3 — Physical significance of wind direction (R03/R04)."""

    DIRECTION_DEFINED = "DIRECTION_DEFINED"
    CALM_DIRECTION_INDETERMINATE = "CALM_DIRECTION_INDETERMINATE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class MetrologicalReliability(str, Enum):
    """Q4 — Calibration / traceability / uncertainty characterization status (R03)."""

    UNVERIFIED_CALIBRATION = "UNVERIFIED_CALIBRATION"
    CALIBRATION_DOCUMENTED = "CALIBRATION_DOCUMENTED"


@dataclass(frozen=True)
class MetrologicalQuality:
    """Four independent dimensions of measurement quality (R03).

    Prevents conflating digital integrity (Q1) or sensor status (Q2) with
    physical directional significance (Q3) or metrological reliability (Q4).
    """

    digital_integrity: DigitalIntegrity
    instrumental_validity: InstrumentalValidity
    physical_significance: PhysicalSignificance
    metrological_reliability: MetrologicalReliability = (
        MetrologicalReliability.UNVERIFIED_CALIBRATION
    )


def classify_metrological_quality(
    *,
    quality_code: QualityCode,
    is_valid: bool,
    checksum_ok: Optional[bool],
    metrological_reliability: MetrologicalReliability = (
        MetrologicalReliability.UNVERIFIED_CALIBRATION
    ),
) -> MetrologicalQuality:
    """Derive the 4 independent quality dimensions (Q1..Q4) from sample fields."""
    if quality_code == QualityCode.TIMEOUT:
        q1 = DigitalIntegrity.TIMEOUT
        q2 = InstrumentalValidity.UNAVAILABLE
        q3 = PhysicalSignificance.NOT_APPLICABLE
    elif quality_code == QualityCode.CHECKSUM_ERROR or checksum_ok is False:
        q1 = DigitalIntegrity.CHECKSUM_ERROR
        q2 = InstrumentalValidity.UNAVAILABLE
        q3 = PhysicalSignificance.NOT_APPLICABLE
    elif quality_code == QualityCode.FRAME_ERROR:
        q1 = DigitalIntegrity.FRAME_ERROR
        q2 = InstrumentalValidity.UNAVAILABLE
        q3 = PhysicalSignificance.NOT_APPLICABLE
    elif quality_code == QualityCode.RANGE_ERROR:
        q1 = DigitalIntegrity.OK
        q2 = InstrumentalValidity.OUT_OF_RANGE
        q3 = PhysicalSignificance.NOT_APPLICABLE
    elif quality_code == QualityCode.SENSOR_ERROR:
        q1 = DigitalIntegrity.OK
        q2 = InstrumentalValidity.SENSOR_ERROR
        q3 = PhysicalSignificance.NOT_APPLICABLE
    elif quality_code == QualityCode.CALM and is_valid:
        q1 = DigitalIntegrity.OK
        q2 = InstrumentalValidity.VALID
        q3 = PhysicalSignificance.CALM_DIRECTION_INDETERMINATE
    elif quality_code == QualityCode.VALID and is_valid:
        q1 = DigitalIntegrity.OK
        q2 = InstrumentalValidity.VALID
        q3 = PhysicalSignificance.DIRECTION_DEFINED
    else:
        q1 = DigitalIntegrity.FRAME_ERROR
        q2 = InstrumentalValidity.UNAVAILABLE
        q3 = PhysicalSignificance.NOT_APPLICABLE

    return MetrologicalQuality(
        digital_integrity=q1,
        instrumental_validity=q2,
        physical_significance=q3,
        metrological_reliability=metrological_reliability,
    )


@dataclass(frozen=True)
class RevisionSnapshot:
    """Independent domain revision counters for Zero-Work selective GUI updates."""

    acquisition_rev: int = 0
    buffer_rev: int = 0
    connection_rev: int = 0
    diagnostics_rev: int = 0


@dataclass(frozen=True)
class WindSample:
    """Immutable validated wind sample held temporarily in RAM."""

    sequence_id: int
    connection_id: str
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
    direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE
    metrological_quality: Optional[MetrologicalQuality] = None

    @property
    def quality_dimensions(self) -> MetrologicalQuality:
        """Return the 4 independent metrological quality dimensions (Q1..Q4)."""
        if self.metrological_quality is not None:
            return self.metrological_quality
        return classify_metrological_quality(
            quality_code=self.quality_code,
            is_valid=self.is_valid,
            checksum_ok=self.checksum_ok,
        )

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
class ControlMessage:
    """Control/diagnostic message emitted by DirectRS485DataSource (e.g. CUE_SENT)."""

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
