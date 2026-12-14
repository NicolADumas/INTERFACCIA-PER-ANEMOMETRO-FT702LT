"""Typed thread-safe events exchanged between DataSource workers and AcquisitionController."""

from __future__ import annotations

from dataclasses import dataclass

from gui_python.core.models import (
    ConnectionState,
    ControlMessage,
    DataSourceType,
    WindSample,
)


@dataclass(frozen=True)
class SampleEvent:
    sample: WindSample
    raw_line: str = ""
    arduino_reset_detected: bool = False  # Temporary until FA05 physical gate


@dataclass(frozen=True)
class ControlEvent:
    message: ControlMessage


@dataclass(frozen=True)
class ConnectionStateEvent:
    state: ConnectionState
    detail: str = ""
    source: DataSourceType = DataSourceType.DIRECT_RS485


@dataclass(frozen=True)
class SourceErrorEvent:
    code: str
    message: str
    fatal: bool = False
    raw_line: str = ""
