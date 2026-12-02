"""Common abstract DataSource interface shared by hardware serial and simulator."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Optional

from gui_python.core.events import (
    ConnectionStateEvent,
    ControlEvent,
    SampleEvent,
    SourceErrorEvent,
)
from gui_python.core.models import DataSourceType


EventCallback = Callable[[object], None]


class DataSource(ABC):
    """Unified source interface so hardware and simulation follow identical pipelines."""

    @property
    @abstractmethod
    def source_type(self) -> DataSourceType:
        ...

    @property
    @abstractmethod
    def connection_id(self) -> str:
        ...

    @property
    @abstractmethod
    def port_label(self) -> str:
        ...

    @abstractmethod
    def start(self) -> None:
        ...

    @abstractmethod
    def stop(self, timeout_s: float = 3.0) -> None:
        ...

    @abstractmethod
    def is_running(self) -> bool:
        ...

    @abstractmethod
    def set_direction_offset(self, offset_deg: float) -> None:
        ...

    def send_command(self, command: str) -> bool:
        """Optional read-only diagnostic command to device (e.g. #PING, #PROBE_BAUD)."""
        return False
