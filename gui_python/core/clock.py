"""Injectable monotonic and UTC clocks for FT702LT V1.4 — Real-Time Wind Monitoring."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Optional, Protocol


class Clock(Protocol):
    """Abstract clock interface allowing deterministic unit tests."""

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
    """Deterministic manually stepped clock for unit tests."""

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
