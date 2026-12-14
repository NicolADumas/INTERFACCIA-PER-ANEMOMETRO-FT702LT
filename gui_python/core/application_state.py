"""Thread-safe shared application state (V1.3 RAM-only)."""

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
    """Thread-safe container tracking live DAQ connection and temporary period status."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connection_state: ConnectionState = ConnectionState.DISCONNECTED
        self._connection_detail: str = "Disconnesso"
        self._source_type: DataSourceType = DataSourceType.DIRECT_RS485
        self._period_state: SessionState = SessionState.IDLE
        self._last_sample: Optional[WindSample] = None
        self._last_valid_sample: Optional[WindSample] = None
        self._direction_offset_deg: float = 0.0
        self._direction_reference: DirectionReference = DirectionReference.SENSOR_RELATIVE
        self._sampling_period_s: float = 1.0
        self._sampling_mode: SamplingMode = SamplingMode.SNAPSHOT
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
            return self._period_state

    def set_session_state(self, state: SessionState) -> None:
        with self._lock:
            self._period_state = state

    def is_recording(self) -> bool:
        with self._lock:
            return self._period_state == SessionState.RECORDING

    @property
    def direction_offset_deg(self) -> float:
        with self._lock:
            return self._direction_offset_deg

    def set_direction_offset_deg(self, offset_deg: float) -> bool:
        """Update direction offset; returns False if locked during an active measurement period."""
        with self._lock:
            if self._period_state == SessionState.RECORDING:
                return False
            self._direction_offset_deg = float(offset_deg) % 360.0
            return True

    @property
    def direction_reference(self) -> DirectionReference:
        with self._lock:
            return self._direction_reference

    def set_direction_reference(self, ref: DirectionReference) -> bool:
        with self._lock:
            if self._period_state == SessionState.RECORDING:
                return False
            self._direction_reference = ref
            return True

    @property
    def sampling_period_s(self) -> float:
        with self._lock:
            return self._sampling_period_s

    def set_sampling_period_s(self, period_s: float) -> bool:
        with self._lock:
            if self._period_state == SessionState.RECORDING:
                return False
            self._sampling_period_s = float(period_s)
            return True

    @property
    def sampling_mode(self) -> SamplingMode:
        with self._lock:
            return self._sampling_mode

    def set_sampling_mode(self, mode: SamplingMode) -> bool:
        with self._lock:
            if self._period_state == SessionState.RECORDING:
                return False
            self._sampling_mode = mode
            return True

    def record_sample(self, sample: WindSample) -> None:
        with self._lock:
            self._last_sample = sample
            if sample.is_valid:
                self._last_valid_sample = sample

    def clear_live_samples(self) -> None:
        with self._lock:
            self._last_sample = None
            self._last_valid_sample = None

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
        rs485_baud: Optional[int] = None,
        nominal_poll_ms: Optional[int] = None,
        listener_id: Optional[str] = None,
        talker_id: Optional[str] = None,
        com_port: Optional[str] = None,
    ) -> None:
        with self._lock:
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
                "rs485_baud": self._rs485_baud,
                "nominal_poll_ms": self._nominal_poll_ms,
                "listener_id": self._listener_id,
                "talker_id": self._talker_id,
                "com_port": self._com_port,
            }
