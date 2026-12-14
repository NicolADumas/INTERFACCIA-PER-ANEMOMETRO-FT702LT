"""Strict measurement validation for FT702LT Polar wind data."""

from __future__ import annotations

import math
from typing import Optional

from gui_python.core.models import DataSourceType, QualityCode, WindSample


WIND_SPEED_MIN_MPS = 0.0
WIND_SPEED_MAX_MPS = 50.0
WIND_DIR_MIN_DEG = 0
WIND_DIR_MAX_DEG = 359

# Canonical diagnostic status strings emitted by firmware (distinct from sensor status codes)
FIRMWARE_DIAGNOSTIC_MAP: dict[str, QualityCode] = {
    "TIMEOUT": QualityCode.TIMEOUT,
    "CHECKSUM_ERROR": QualityCode.CHECKSUM_ERROR,
    "FRAME_ERROR": QualityCode.FRAME_ERROR,
    "RANGE_ERROR": QualityCode.RANGE_ERROR,
    "TALKER_ID_ERROR": QualityCode.FRAME_ERROR,
    "FORMAT_ERROR": QualityCode.FRAME_ERROR,
    "BUFFER_OVERFLOW": QualityCode.FRAME_ERROR,
}


def apply_direction_offset(raw_deg: Optional[int], offset_deg: float) -> Optional[float]:
    """Compute corrected meteorological wind direction in [0, 360)."""
    if raw_deg is None:
        return None
    corrected = (float(raw_deg) + float(offset_deg)) % 360.0
    # Avoid returning 360.0 due to floating point rounding
    if corrected >= 360.0 or math.isclose(corrected, 360.0, abs_tol=1e-9):
        corrected = 0.0
    return round(corrected, 4)


def validate_wind_speed(speed_mps: Optional[float]) -> bool:
    if speed_mps is None:
        return False
    if not isinstance(speed_mps, (int, float)) or isinstance(speed_mps, bool):
        return False
    if math.isnan(speed_mps) or math.isinf(speed_mps):
        return False
    return WIND_SPEED_MIN_MPS <= float(speed_mps) <= WIND_SPEED_MAX_MPS


def validate_wind_direction(dir_deg: Optional[int]) -> bool:
    if dir_deg is None:
        return False
    if isinstance(dir_deg, bool):
        return False
    if isinstance(dir_deg, float):
        if math.isnan(dir_deg) or math.isinf(dir_deg) or not dir_deg.is_integer():
            return False
        dir_deg = int(dir_deg)
    if not isinstance(dir_deg, int):
        return False
    return WIND_DIR_MIN_DEG <= dir_deg <= WIND_DIR_MAX_DEG


def build_validated_sample(
    *,
    sequence_id: int,
    connection_id: str,
    arduino_ms: Optional[int],
    arduino_unwrapped_ms: Optional[int],
    received_monotonic_ns: int,
    received_timestamp_utc: str,
    wind_speed_mps: Optional[float],
    wind_dir_raw_deg: Optional[int],
    sensor_status: str,
    checksum_ok: Optional[bool],
    source: DataSourceType,
    direction_offset_deg: float = 0.0,
    calm_threshold_mps: float = 0.0,
    valid_sensor_statuses: tuple[str, ...] = ("0",),
) -> WindSample:
    """Validate parsed fields and produce an immutable WindSample.

    Never converts missing values into 0.0.
    Preserves raw sensor status codes and raw direction during calm conditions.
    Supports both FT702LT Polar status ('0') and NMEA MWV valid status ('A').
    """
    status_clean = sensor_status.strip()

    # 1. Firmware/transport diagnostic status (e.g., TIMEOUT, CHECKSUM_ERROR, FRAME_ERROR, ...)
    if status_clean in FIRMWARE_DIAGNOSTIC_MAP:
        qcode = FIRMWARE_DIAGNOSTIC_MAP[status_clean]
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            wind_dir_corrected_deg=None,
            sensor_status=status_clean,
            checksum_ok=checksum_ok,
            is_valid=False,
            quality_code=qcode,
            source=source,
        )

    # 2. Explicit checksum failure
    if checksum_ok is False:
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            wind_dir_corrected_deg=None,
            sensor_status=status_clean,
            checksum_ok=False,
            is_valid=False,
            quality_code=QualityCode.CHECKSUM_ERROR,
            source=source,
        )

    # 3. Physical range check on any present numeric values (before sensor status check)
    if (wind_speed_mps is not None and not validate_wind_speed(wind_speed_mps)) or (
        wind_dir_raw_deg is not None and not validate_wind_direction(wind_dir_raw_deg)
    ):
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            wind_dir_corrected_deg=None,
            sensor_status=status_clean,
            checksum_ok=checksum_ok,
            is_valid=False,
            quality_code=QualityCode.RANGE_ERROR,
            source=source,
        )

    # 4. Sensor explicitly reports invalid status (e.g. Polar '1' or NMEA MWV 'V' with optional empty fields)
    if checksum_ok is True and status_clean and status_clean not in valid_sensor_statuses:
        speed_opt = float(wind_speed_mps) if wind_speed_mps is not None else None
        dir_opt = int(wind_dir_raw_deg) if wind_dir_raw_deg is not None else None
        corr_opt = apply_direction_offset(dir_opt, direction_offset_deg) if dir_opt is not None else None
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=speed_opt,
            wind_dir_raw_deg=dir_opt,
            wind_dir_corrected_deg=corr_opt,
            sensor_status=status_clean,
            checksum_ok=True,
            is_valid=False,
            quality_code=QualityCode.SENSOR_ERROR,
            source=source,
        )

    # 5. Missing numeric values or unverifiable checksum
    if wind_speed_mps is None or wind_dir_raw_deg is None or checksum_ok is None:
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=None,
            wind_dir_raw_deg=None,
            wind_dir_corrected_deg=None,
            sensor_status=status_clean,
            checksum_ok=checksum_ok,
            is_valid=False,
            quality_code=QualityCode.FRAME_ERROR,
            source=source,
        )

    dir_int = int(wind_dir_raw_deg)
    speed_f = float(wind_speed_mps)
    corrected_dir = apply_direction_offset(dir_int, direction_offset_deg)

    # 6. Sensor status check (defensive guard if status_clean was empty)
    if status_clean not in valid_sensor_statuses:
        return WindSample(
            sequence_id=sequence_id,
            connection_id=connection_id,
            arduino_ms=arduino_ms,
            arduino_unwrapped_ms=arduino_unwrapped_ms,
            received_monotonic_ns=received_monotonic_ns,
            received_timestamp_utc=received_timestamp_utc,
            wind_speed_mps=speed_f,
            wind_dir_raw_deg=dir_int,
            wind_dir_corrected_deg=corrected_dir,
            sensor_status=status_clean,
            checksum_ok=True,
            is_valid=False,
            quality_code=QualityCode.SENSOR_ERROR,
            source=source,
        )

    # 6. Valid measurement: distinguish CALM (speed <= threshold, default 0.0 m/s)
    # Zero wind speed is a valid physical reading; raw direction is preserved but
    # marked non-significant for directional statistics.
    if speed_f <= float(calm_threshold_mps):
        quality = QualityCode.CALM
    else:
        quality = QualityCode.VALID

    return WindSample(
        sequence_id=sequence_id,
        connection_id=connection_id,
        arduino_ms=arduino_ms,
        arduino_unwrapped_ms=arduino_unwrapped_ms,
        received_monotonic_ns=received_monotonic_ns,
        received_timestamp_utc=received_timestamp_utc,
        wind_speed_mps=speed_f,
        wind_dir_raw_deg=dir_int,
        wind_dir_corrected_deg=corrected_dir,
        sensor_status=status_clean,
        checksum_ok=True,
        is_valid=True,
        quality_code=quality,
        source=source,
    )
