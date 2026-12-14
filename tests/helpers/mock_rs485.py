"""Deterministic test-only serial mocks for DirectRS485DataSource (never imported at runtime)."""

from __future__ import annotations

import math
import queue
import threading
import time
from typing import Any, Callable, Optional

import serial

from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.communication.ft702lt_direct_protocol import build_nmea_mwv_frame


class PacedMockSerialPort:
    """Deterministic test-only PySerial double emitting authentic NMEA 0183 $WIMWV frames."""

    def __init__(
        self,
        *,
        rate_hz: float = 10.0,
        profile: str = "CONSTANT",
        disconnect_at_step: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        self.open_kwargs = kwargs
        self.is_open = True
        self._period_s = 1.0 / max(0.5, float(rate_hz))
        self._profile = profile.upper()
        self._disconnect_at_step = disconnect_at_step
        self._step = 0
        self._start_mono = time.monotonic()
        self._stop = threading.Event()
        self.written = bytearray()

    @property
    def in_waiting(self) -> int:
        return 0

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise serial.SerialException("Port closed")
        self.written.extend(data)
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, size: int = 1) -> bytes:
        if not self.is_open or self._stop.is_set():
            return b""

        target = self._start_mono + self._step * self._period_s
        rem = target - time.monotonic()
        if rem > 0:
            if self._stop.wait(timeout=min(rem, 0.02)):
                return b""
            if time.monotonic() < target:
                return b""

        step = self._step
        self._step += 1

        if self._disconnect_at_step is not None and step >= self._disconnect_at_step:
            raise serial.SerialException("Mock USB-RS485 disconnected")

        if self._profile == "CONSTANT":
            frame = build_nmea_mwv_frame(225, 8.5, status="A")
        elif self._profile == "CALM":
            frame = build_nmea_mwv_frame(145, 0.0, status="A")
        elif self._profile == "NORTH_CROSSING":
            direction = 355 if (step % 2 == 0) else 5
            frame = build_nmea_mwv_frame(direction, 7.5, status="A")
        elif self._profile == "GUSTS":
            direction = (60 + step * 5) % 360
            speed = 18.0 if (step % 6 == 0) else 6.0 + (step % 4) * 0.5
            frame = build_nmea_mwv_frame(direction, speed, status="A")
        elif self._profile == "SINUSOIDAL":
            direction = int((180.0 + 40.0 * math.sin(step * 0.25)) % 360)
            speed = round(8.0 + 3.0 * math.sin(step * 0.2), 1)
            frame = build_nmea_mwv_frame(direction, speed, status="A")
        elif self._profile == "CHECKSUM_ERROR" and step > 0 and (step % 4 == 0):
            good = build_nmea_mwv_frame(90, 5.0, status="A")
            bad_cs = "00" if not good.strip().endswith("*00") else "FF"
            frame = build_nmea_mwv_frame(90, 5.0, status="A", checksum_override=bad_cs)
        elif self._profile == "SENSOR_ERROR" and step > 0 and (step % 4 == 0):
            frame = build_nmea_mwv_frame(None, None, status="V")
        else:
            direction = (45 + step * 7) % 360
            speed = round(5.0 + (step % 10) * 0.6, 1)
            frame = build_nmea_mwv_frame(direction, speed, status="A")

        return frame.encode("ascii")

    def close(self) -> None:
        self.is_open = False
        self._stop.set()


def make_mock_direct_rs485_source(
    event_queue: "queue.Queue[object]",
    *,
    port: str = "COM_MOCK",
    baud_rate: int = 19200,
    rate_hz: float = 15.0,
    profile: str = "CONSTANT",
    enable_cu: bool = False,
    disconnect_at_step: Optional[int] = None,
    direction_offset_deg: float = 0.0,
    calm_threshold_mps: float = 0.0,
    on_queue_overflow: Optional[Callable[[], None]] = None,
) -> DirectRS485DataSource:
    """Create a real DirectRS485DataSource backed by a deterministic test-only mock serial port."""
    interval_s = max(0.2, min(60.0, round(1.0 / max(0.2, rate_hz), 1)))
    return DirectRS485DataSource(
        port=port,
        baud_rate=baud_rate,
        event_queue=event_queue,
        enable_cu=enable_cu,
        acquisition_interval_s=interval_s,
        direction_offset_deg=direction_offset_deg,
        calm_threshold_mps=calm_threshold_mps,
        on_queue_overflow=on_queue_overflow,
        serial_factory=lambda **kw: PacedMockSerialPort(
            rate_hz=rate_hz,
            profile=profile,
            disconnect_at_step=disconnect_at_step,
            **kw,
        ),
    )
