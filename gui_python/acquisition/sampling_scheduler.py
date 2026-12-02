"""Drift-free absolute monotonic interval scheduler for Lookup Table acquisition."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from gui_python.core.clock import format_utc_iso
from gui_python.core.models import WindSample


MIN_SAMPLING_PERIOD_S = 0.2
MAX_SAMPLING_PERIOD_S = 3600.0
NS_PER_SECOND = 1_000_000_000


@dataclass(frozen=True)
class CompletedInterval:
    """A closed sampling interval (window_start_s, window_end_s] with its samples."""

    sample_index: int
    window_start_s: float
    window_end_s: float
    window_start_ns: int
    window_end_ns: int
    scheduled_timestamp_utc: str
    samples: tuple[WindSample, ...]


class SamplingScheduler:
    """Schedules non-overlapping sampling windows (t_(n-1), t_n] relative to t0.

    Key guarantees:
    - Uses integer nanosecond arithmetic anchored to `t0_monotonic_ns`:
      `t_n_ns = t0_ns + round(n * Ts * 1e9)` -> zero cumulative drift even over 24h+.
    - Half-open intervals `(t_(n-1), t_n]`:
      * Samples arriving at or before `t0` (pre-existing readings) are NOT duplicated
        into interval 1.
      * A sample arriving exactly on boundary `t_n` belongs to interval `n`.
      * Late samples belonging to an already closed interval are rejected/counted
        rather than corrupting future intervals.
    """

    def __init__(
        self,
        sampling_period_s: float,
        t0_monotonic_ns: int,
        t0_utc: datetime,
    ) -> None:
        ts = float(sampling_period_s)
        if ts < MIN_SAMPLING_PERIOD_S or ts > MAX_SAMPLING_PERIOD_S:
            raise ValueError(
                f"Tempo di campionamento Ts={ts} s fuori intervallo "
                f"[{MIN_SAMPLING_PERIOD_S}, {MAX_SAMPLING_PERIOD_S}] s"
            )

        self._ts_s = ts
        self._ts_ns = int(round(ts * NS_PER_SECOND))
        self._t0_ns = int(t0_monotonic_ns)
        self._t0_utc = t0_utc.astimezone(timezone.utc)

        # Next interval index to close (1-based: n = 1, 2, 3, ...)
        self._next_index: int = 1
        # Active open interval bucket for intervals not yet closed
        self._buckets: dict[int, list[WindSample]] = {}
        self._late_samples_count: int = 0
        self._pre_start_samples_count: int = 0

    @property
    def sampling_period_s(self) -> float:
        return self._ts_s

    @property
    def t0_monotonic_ns(self) -> int:
        return self._t0_ns

    @property
    def next_index(self) -> int:
        return self._next_index

    @property
    def late_samples_count(self) -> int:
        return self._late_samples_count

    @property
    def pre_start_samples_count(self) -> int:
        return self._pre_start_samples_count

    def boundary_ns(self, index: int) -> int:
        """Exact monotonic timestamp t_n = t0 + n * Ts (anchored to t0, zero drift)."""
        return self._t0_ns + int(round(index * self._ts_s * NS_PER_SECOND))

    def boundary_s(self, index: int) -> float:
        return round(index * self._ts_s, 6)

    def scheduled_utc(self, index: int) -> str:
        dt = self._t0_utc + timedelta(seconds=index * self._ts_s)
        return format_utc_iso(dt)

    def add_sample(self, sample: WindSample) -> bool:
        """Assign an incoming sample to its exact interval (t_(n-1), t_n].

        Returns True if accepted into an open interval, False if pre-start or late.
        """
        rx_ns = sample.received_monotonic_ns
        if rx_ns <= self._t0_ns:
            # Sample arrived at or before t0: do not duplicate into interval 1
            self._pre_start_samples_count += 1
            return False

        rel_ns = rx_ns - self._t0_ns
        # Ceiling division so rel_ns in ( (n-1)*Ts, n*Ts ] maps to index n
        # Example: Ts=1.0s (1e9 ns), rel_ns=1e9 -> (1e9 - 1)//1e9 + 1 = 1 -> interval 1!
        #          rel_ns=1e9+1 -> (1e9)//1e9 + 1 = 2 -> interval 2!
        interval_idx = ((rel_ns - 1) // self._ts_ns) + 1

        # Verify against exact float-rounded boundary to guard sub-nanosecond rounding
        while interval_idx > 1 and rx_ns <= self.boundary_ns(interval_idx - 1):
            interval_idx -= 1
        while rx_ns > self.boundary_ns(interval_idx):
            interval_idx += 1

        if interval_idx < self._next_index:
            # Sample arrived after its interval was already closed
            self._late_samples_count += 1
            return False

        self._buckets.setdefault(interval_idx, []).append(sample)
        return True

    def advance_to(self, now_monotonic_ns: int) -> list[CompletedInterval]:
        """Close and return all intervals whose end boundary t_n <= now_monotonic_ns."""
        completed: list[CompletedInterval] = []

        while self.boundary_ns(self._next_index) <= now_monotonic_ns:
            idx = self._next_index
            start_ns = self.boundary_ns(idx - 1)
            end_ns = self.boundary_ns(idx)
            bucket = self._buckets.pop(idx, [])
            completed.append(
                CompletedInterval(
                    sample_index=idx,
                    window_start_s=self.boundary_s(idx - 1),
                    window_end_s=self.boundary_s(idx),
                    window_start_ns=start_ns,
                    window_end_ns=end_ns,
                    scheduled_timestamp_utc=self.scheduled_utc(idx),
                    samples=tuple(bucket),
                )
            )
            self._next_index += 1

        return completed

    def get_incomplete_tail_samples(self) -> list[WindSample]:
        """Return samples buffered in the currently open, incomplete final interval."""
        tail: list[WindSample] = []
        for idx in sorted(self._buckets.keys()):
            if idx >= self._next_index:
                tail.extend(self._buckets[idx])
        return tail
