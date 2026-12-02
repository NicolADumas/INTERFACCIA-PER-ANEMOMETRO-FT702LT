"""Injectable monotonic and UTC clocks plus 32-bit Arduino millis() unwrapper."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Optional, Protocol


UINT32_MOD = 1 << 32  # 4,294,967,296 ms (~49.71 days)
ROLLOVER_THRESHOLD_MS = 1 << 31  # 2,147,483,648 ms


class Clock(Protocol):
    """Abstract clock interface allowing deterministic simulation and tests."""

    def monotonic_ns(self) -> int:
        ...

    def utc_now(self) -> datetime:
        ...


class SystemClock:
    """Production clock using time.monotonic_ns() and UTC wall clock."""

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()

    def utc_now(self) -> datetime:
        return datetime.now(timezone.utc)


class ManualClock:
    """Deterministic manually stepped clock for unit and accelerated 24h tests."""

    def __init__(
        self,
        start_monotonic_ns: int = 1_000_000_000,
        start_utc: Optional[datetime] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._monotonic_ns = int(start_monotonic_ns)
        self._utc = start_utc or datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)

    def monotonic_ns(self) -> int:
        with self._lock:
            return self._monotonic_ns

    def utc_now(self) -> datetime:
        with self._lock:
            return self._utc

    def advance_seconds(self, seconds: float) -> None:
        delta_ns = int(round(seconds * 1_000_000_000))
        self.advance_ns(delta_ns)

    def advance_ns(self, delta_ns: int) -> None:
        with self._lock:
            self._monotonic_ns += int(delta_ns)
            self._utc = self._utc + timedelta(microseconds=delta_ns / 1000.0)

    def shift_wall_clock(self, delta_seconds: float) -> None:
        """Simulate NTP/DST/manual PC wall-clock jump without affecting monotonic_ns."""
        with self._lock:
            self._utc = self._utc + timedelta(seconds=delta_seconds)


def format_utc_iso(dt: datetime) -> str:
    """Format UTC datetime in canonical ISO 8601 format with millisecond precision."""
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc_dt.microsecond // 1000:03d}Z"


class ArduinoMillisUnwrapper:
    """Tracks 32-bit Arduino millis() rollover and detects unexpected MCU resets.

    Arduino and PC do NOT share a synchronized hardware clock. This class compares
    the delta of incoming 32-bit `arduino_ms` values against PC `monotonic_ns`
    elapsed time to distinguish genuine 49.71-day 32-bit wrap-around from an
    Arduino reboot (which resets `arduino_ms` near 0 while PC elapsed time is small).
    """

    def __init__(self, max_clock_drift_ratio: float = 0.25, tolerance_ms: int = 5000) -> None:
        self._last_raw_ms: Optional[int] = None
        self._last_pc_ns: Optional[int] = None
        self._wrap_count: int = 0
        self._max_drift_ratio = max_clock_drift_ratio
        self._tolerance_ms = tolerance_ms

    def reset(self) -> None:
        self._last_raw_ms = None
        self._last_pc_ns = None
        self._wrap_count = 0

    def update(self, raw_ms: int, pc_monotonic_ns: int) -> tuple[int, bool]:
        """Update with a new 32-bit arduino_ms reading.

        Returns:
            (unwrapped_ms, reset_detected)
        """
        raw_ms = int(raw_ms) & 0xFFFFFFFF

        if self._last_raw_ms is None or self._last_pc_ns is None:
            self._last_raw_ms = raw_ms
            self._last_pc_ns = pc_monotonic_ns
            return raw_ms, False

        pc_elapsed_ms = max(0.0, (pc_monotonic_ns - self._last_pc_ns) / 1_000_000.0)
        reset_detected = False

        if raw_ms >= self._last_raw_ms:
            delta_ms = raw_ms - self._last_raw_ms
            # Normal forward progression
            unwrapped = self._wrap_count * UINT32_MOD + raw_ms
            self._last_raw_ms = raw_ms
            self._last_pc_ns = pc_monotonic_ns
            return unwrapped, False

        # raw_ms < _last_raw_ms: either 32-bit rollover OR an Arduino reset!
        wrapped_delta = (UINT32_MOD - self._last_raw_ms) + raw_ms
        allowed_max = pc_elapsed_ms * (1.0 + self._max_drift_ratio) + self._tolerance_ms

        # True 32-bit rollover only occurs if last_raw_ms was near 2^32 - 1 AND
        # wrapped_delta is plausible compared to PC elapsed time.
        if (
            self._last_raw_ms >= (UINT32_MOD - 600_000)
            and wrapped_delta <= max(allowed_max, 60_000.0)
        ):
            self._wrap_count += 1
            unwrapped = self._wrap_count * UINT32_MOD + raw_ms
        else:
            # Unexpected backward jump -> Arduino reset occurred!
            reset_detected = True
            self._wrap_count = 0
            unwrapped = raw_ms

        self._last_raw_ms = raw_ms
        self._last_pc_ns = pc_monotonic_ns
        return unwrapped, reset_detected
