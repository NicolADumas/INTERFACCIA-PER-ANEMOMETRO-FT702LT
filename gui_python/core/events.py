"""Typed event envelopes exchanged across acquisition, storage, and GUI layers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from gui_python.core.models import (
    ConnectionState,
    ControlMessage,
    DataSourceType,
    SessionState,
    WindSample,
)


@dataclass(frozen=True)
class SampleEvent:
    sample: WindSample
    raw_line: str
    arduino_reset_detected: bool = False


@dataclass(frozen=True)
class ControlEvent:
    message: ControlMessage


@dataclass(frozen=True)
class ConnectionStateEvent:
    state: ConnectionState
    detail: str = ""
    source: DataSourceType = DataSourceType.HARDWARE


@dataclass(frozen=True)
class SourceErrorEvent:
    code: str
    message: str
    fatal: bool = False
    raw_line: str = ""


@dataclass(frozen=True)
class StorageErrorEvent:
    session_id: str
    message: str
    exception_type: str = ""


@dataclass(frozen=True)
class SessionStateEvent:
    session_id: Optional[str]
    state: SessionState
    reason: str = ""
