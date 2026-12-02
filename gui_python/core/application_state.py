"""Thread-safe shared application state."""

from __future__ import annotations

import threading
from typing import Optional

from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    DirectionReference,
    SamplingMode,
    SessionState,
    WindSample,
)


class ApplicationState:
    """Thread-safe container tracking live DAQ connection and session status."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connection_state: ConnectionState = ConnectionState.DISCONNECTED
        self._connection_detail: str = "Disconnesso"
        self._source_type: DataSourceType = DataSourceType.HARDWARE
        self._session_state: SessionState = SessionState.IDLE
        self._active_session_id: Optional[str] = None
        self._last_sample: Optional[WindSample] = None
        self._last_valid_sample: Optional[WindSample] = None
        self._direction_offset_deg: float = 0.0
        self._direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE
        self._sampling_period_s: float = 1.0
        self._sampling_mode: SamplingMode = SamplingMode.SNAPSHOT
        self._arduino_firmware_version: str = "unknown"
        self._rs485_baud: int = 19200
        self._nominal_poll_ms: int = 200
        self._listener_id: str = "01"
        self._talker_id: str = "WI"
        self._com_port: str = ""

    @property
    def connection_state(self) -> ConnectionState:
        with self._lock:
            return self._connection_state

    def set_connection_state(self, state: ConnectionState, detail: str = "") -> None:
        with self._lock:
            self._connection_state = state
            if detail:
                self._connection_detail = detail

    @property
    def connection_detail(self) -> str:
        with self._lock:
            return self._connection_detail

    @property
    def source_type(self) -> DataSourceType:
        with self._lock:
            return self._source_type

    def set_source_type(self, source: DataSourceType) -> None:
        with self._lock:
            self._source_type = source

    @property
    def session_state(self) -> SessionState:
        with self._lock:
            return self._session_state

    def set_session_state(self, state: SessionState, session_id: Optional[str] = None) -> None:
        with self._lock:
            self._session_state = state
            if session_id is not None:
                self._active_session_id = session_id

    @property
    def active_session_id(self) -> Optional[str]:
        with self._lock:
            return self._active_session_id

    def is_recording(self) -> bool:
        with self._lock:
            return self._session_state == SessionState.RECORDING

    @property
    def direction_offset_deg(self) -> float:
        with self._lock:
            return self._direction_offset_deg

    def set_direction_offset_deg(self, offset_deg: float) -> bool:
        """Update direction offset; returns False if locked during active session."""
        with self._lock:
            if self._session_state == SessionState.RECORDING:
                return False
            self._direction_offset_deg = float(offset_deg) % 360.0
            return True

    @property
    def direction_reference(self) -> DirectionReference:
        with self._lock:
            return self._direction_reference

    def set_direction_reference(self, ref: DirectionReference) -> bool:
        with self._lock:
            if self._session_state == SessionState.RECORDING:
                return False
            self._direction_reference = ref
            return True

    @property
    def sampling_period_s(self) -> float:
        with self._lock:
            return self._sampling_period_s

    def set_sampling_period_s(self, period_s: float) -> bool:
        with self._lock:
            if self._session_state == SessionState.RECORDING:
                return False
            self._sampling_period_s = float(period_s)
            return True

    @property
    def sampling_mode(self) -> SamplingMode:
        with self._lock:
            return self._sampling_mode

    def set_sampling_mode(self, mode: SamplingMode) -> bool:
        with self._lock:
            if self._session_state == SessionState.RECORDING:
                return False
            self._sampling_mode = mode
            return True

    def record_sample(self, sample: WindSample) -> None:
        with self._lock:
            self._last_sample = sample
            if sample.is_valid:
                self._last_valid_sample = sample

    @property
    def last_sample(self) -> Optional[WindSample]:
        with self._lock:
            return self._last_sample

    @property
    def last_valid_sample(self) -> Optional[WindSample]:
        with self._lock:
            return self._last_valid_sample

    def update_device_info(
        self,
        *,
        firmware_version: Optional[str] = None,
        rs485_baud: Optional[int] = None,
        nominal_poll_ms: Optional[int] = None,
        listener_id: Optional[str] = None,
        talker_id: Optional[str] = None,
        com_port: Optional[str] = None,
    ) -> None:
        with self._lock:
            if firmware_version is not None:
                self._arduino_firmware_version = firmware_version
            if rs485_baud is not None:
                self._rs485_baud = rs485_baud
            if nominal_poll_ms is not None:
                self._nominal_poll_ms = nominal_poll_ms
            if listener_id is not None:
                self._listener_id = listener_id
            if talker_id is not None:
                self._talker_id = talker_id
            if com_port is not None:
                self._com_port = com_port

    def device_info_snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "firmware_version": self._arduino_firmware_version,
                "rs485_baud": self._rs485_baud,
                "nominal_poll_ms": self._nominal_poll_ms,
                "listener_id": self._listener_id,
                "talker_id": self._talker_id,
                "com_port": self._com_port,
            }
