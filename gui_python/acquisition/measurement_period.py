"""RAM-only measurement period manager with fixed 2,000-row LUT FIFO and O(1) cumulative stats."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import logging
import threading
from typing import Callable, Optional
import uuid

from gui_python.acquisition.period_lookup_recorder import PeriodLookupRecorder
from gui_python.acquisition.sampling_scheduler import SamplingScheduler
from gui_python.analysis.wind_statistics import OnlineWindStatistics, WindStatistics
from gui_python.core.clock import Clock, SystemClock
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionState,
    StatisticsSource,
    WindSample,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PeriodCounters:
    """Thread-safe summary counters for the temporary in-RAM measurement period."""

    period_id: Optional[str]
    state: SessionState
    duration_s: float
    n_lookup_rows: int
    n_lookup_in_ram: int
    lut_capacity: int
    lut_evicted_rows: int
    n_raw_samples: int
    n_valid_samples: int
    n_missing_lut: int
    n_invalid_samples: int
    late_samples: int
    termination_reason: str


class MeasurementPeriodManager:
    """Manages a purely in-RAM measurement period (zero database, zero disk export).

    Memory guarantees:
    - Lookup Table rows are stored in a fixed-capacity FIFO `deque(maxlen=2000)`.
    - Cumulative RAW and LUT statistics use constant-memory O(1) `OnlineWindStatistics`
      accumulators representing the ENTIRE active period even after older rows exit
      the 2,000-row LUT FIFO.
    - All temporary measurement data is released on Reset or application exit.
    """

    def __init__(
        self,
        config: AppConfig,
        *,
        clock: Optional[Clock] = None,
        on_lookup_row: Optional[Callable[[LookupRow], None]] = None,
    ) -> None:
        self._config = config
        self._clock: Clock = clock or SystemClock()
        self._on_lookup_row = on_lookup_row

        self._lock = threading.RLock()
        self._state: SessionState = SessionState.IDLE
        self._period_id: Optional[str] = None
        self._scheduler: Optional[SamplingScheduler] = None
        self._recorder: Optional[PeriodLookupRecorder] = None

        # Two independent O(1) cumulative statistics accumulators (RAW valid vs LUT)
        self._raw_stats = OnlineWindStatistics(StatisticsSource.RAW_VALID)
        self._lut_stats = OnlineWindStatistics(StatisticsSource.LOOKUP_TABLE)

        self._t0_ns: Optional[int] = None
        self._end_ns: Optional[int] = None

        self._lut_capacity = max(100, int(config.gui.lookup_max_rows))
        self._lut_rows: deque[LookupRow] = deque(maxlen=self._lut_capacity)

        self._n_raw_received = 0
        self._n_raw_valid = 0
        self._n_raw_invalid = 0
        self._n_lookup_rows = 0
        self._n_lookup_missing = 0
        self._n_lookup_invalid = 0
        self._termination_reason = ""
        self._period_rev = 0
        self._lut_rev = 0
        self._stats_rev = 0

    @property
    def state(self) -> SessionState:
        with self._lock:
            return self._state

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._state == SessionState.RECORDING

    @property
    def period_id(self) -> Optional[str]:
        with self._lock:
            return self._period_id

    @property
    def lut_capacity(self) -> int:
        return self._lut_capacity

    @property
    def period_rev(self) -> int:
        with self._lock:
            return self._period_rev

    @property
    def lut_rev(self) -> int:
        with self._lock:
            return self._lut_rev

    @property
    def stats_rev(self) -> int:
        with self._lock:
            return self._stats_rev

    def start_period(
        self,
        *,
        sampling_period_s: float,
        sampling_mode: SamplingMode,
        source: DataSourceType,
    ) -> str:
        """Start a new temporary in-RAM measurement period anchored to monotonic t0."""
        with self._lock:
            if self._state == SessionState.RECORDING:
                raise RuntimeError("Un periodo di misurazione è già attivo.")

            now_utc = self._clock.utc_now()
            t0_ns = self._clock.monotonic_ns()
            period_id = f"P_{now_utc.strftime('%H%M%S')}_{uuid.uuid4().hex[:4]}"

            scheduler = SamplingScheduler(
                sampling_period_s=sampling_period_s,
                t0_monotonic_ns=t0_ns,
                t0_utc=now_utc,
            )

            self._period_id = period_id
            self._scheduler = scheduler
            self._recorder = PeriodLookupRecorder(
                session_id=period_id,
                sampling_mode=sampling_mode,
                source=source,
            )
            self._raw_stats.reset()
            self._lut_stats.reset()
            self._lut_rows.clear()

            self._t0_ns = t0_ns
            self._end_ns = None
            self._n_raw_received = 0
            self._n_raw_valid = 0
            self._n_raw_invalid = 0
            self._n_lookup_rows = 0
            self._n_lookup_missing = 0
            self._n_lookup_invalid = 0
            self._termination_reason = ""
            self._state = SessionState.RECORDING
            self._period_rev += 1
            self._lut_rev += 1
            self._stats_rev += 1

            logger.info(
                "Started temporary measurement period %s (Ts=%.3fs, mode=%s, source=%s)",
                period_id,
                sampling_period_s,
                sampling_mode.value,
                source.value,
            )
            return period_id

    def ingest_sample(self, sample: WindSample) -> list[LookupRow]:
        """Process an incoming WindSample during an active measurement period."""
        new_rows: list[LookupRow] = []
        with self._lock:
            if self._state != SessionState.RECORDING:
                return new_rows
            if self._scheduler is None or self._recorder is None:
                return new_rows
            if self._t0_ns is not None and sample.received_monotonic_ns <= self._t0_ns:
                return new_rows

            self._n_raw_received += 1
            if sample.is_valid:
                self._n_raw_valid += 1
            else:
                self._n_raw_invalid += 1

            self._raw_stats.record_sample(sample)
            self._stats_rev += 1

            self._scheduler.add_sample(sample)
            new_rows = self._drain_completed_intervals_locked(sample.received_monotonic_ns)

        for row in new_rows:
            if self._on_lookup_row is not None:
                self._on_lookup_row(row)
        return new_rows

    def tick(self, now_monotonic_ns: Optional[int] = None) -> list[LookupRow]:
        """Advance scheduler to current monotonic time so silence produces MISSING rows."""
        now_ns = self._clock.monotonic_ns() if now_monotonic_ns is None else int(now_monotonic_ns)
        new_rows: list[LookupRow] = []
        with self._lock:
            if self._state != SessionState.RECORDING:
                return new_rows
            new_rows = self._drain_completed_intervals_locked(now_ns)

        for row in new_rows:
            if self._on_lookup_row is not None:
                self._on_lookup_row(row)
        return new_rows

    def _drain_completed_intervals_locked(self, now_ns: int) -> list[LookupRow]:
        if self._scheduler is None or self._recorder is None:
            return []

        intervals = self._scheduler.advance_to(now_ns)
        emitted: list[LookupRow] = []
        for interval in intervals:
            row = self._recorder.build_row(interval)
            self._n_lookup_rows += 1
            if row.quality_code == QualityCode.MISSING:
                self._n_lookup_missing += 1
            if not row.is_valid:
                self._n_lookup_invalid += 1
            self._lut_stats.record_lookup_row(row)
            self._lut_rows.append(row)
            self._lut_rev += 1
            self._stats_rev += 1
            emitted.append(row)
        return emitted

    def stop_period(
        self,
        reason: str = "USER_STOP",
        *,
        interrupted: bool = False,
    ) -> PeriodCounters:
        """Finalize complete intervals and freeze temporary LUT/statistics for inspection."""
        final_rows: list[LookupRow] = []
        with self._lock:
            if self._state != SessionState.RECORDING:
                return self.get_counters()

            now_ns = self._clock.monotonic_ns()
            self._end_ns = now_ns
            final_rows = self._drain_completed_intervals_locked(now_ns)

            self._termination_reason = reason
            self._scheduler = None
            self._recorder = None
            self._state = SessionState.INTERRUPTED if interrupted else SessionState.COMPLETED
            self._period_rev += 1
            counters = self.get_counters()

        for row in final_rows:
            if self._on_lookup_row is not None:
                self._on_lookup_row(row)

        logger.info(
            "Stopped period %s -> %s (reason=%s, lut=%d, raw=%d)",
            counters.period_id or "?",
            counters.state.value,
            reason,
            counters.n_lookup_rows,
            counters.n_raw_samples,
        )
        return counters

    def reset_period(self) -> None:
        """Stop active period if running, then clear all temporary LUT rows and statistics."""
        if self.is_recording:
            self.stop_period(reason="RESET_BY_USER", interrupted=False)

        with self._lock:
            self._lut_rows.clear()
            self._raw_stats.reset()
            self._lut_stats.reset()
            self._n_raw_received = 0
            self._n_raw_valid = 0
            self._n_raw_invalid = 0
            self._n_lookup_rows = 0
            self._n_lookup_missing = 0
            self._n_lookup_invalid = 0
            self._t0_ns = None
            self._end_ns = None
            self._termination_reason = ""
            self._period_id = None
            self._state = SessionState.IDLE
            self._period_rev += 1
            self._lut_rev += 1
            self._stats_rev += 1

    def get_lut_rows(self) -> list[LookupRow]:
        """Return a snapshot list of the temporary Lookup Table rows held in RAM."""
        with self._lock:
            return list(self._lut_rows)

    def get_counters(self) -> PeriodCounters:
        with self._lock:
            if self._t0_ns is None:
                dur = 0.0
            elif self._state == SessionState.RECORDING:
                dur = max(0.0, (self._clock.monotonic_ns() - self._t0_ns) / 1_000_000_000.0)
            elif self._end_ns is not None:
                dur = max(0.0, (self._end_ns - self._t0_ns) / 1_000_000_000.0)
            else:
                dur = 0.0

            late = self._scheduler.late_samples_count if self._scheduler is not None else 0
            in_ram = len(self._lut_rows)
            evicted = max(0, self._n_lookup_rows - in_ram)
            return PeriodCounters(
                period_id=self._period_id,
                state=self._state,
                duration_s=dur,
                n_lookup_rows=self._n_lookup_rows,
                n_lookup_in_ram=in_ram,
                lut_capacity=self._lut_capacity,
                lut_evicted_rows=evicted,
                n_raw_samples=self._n_raw_received,
                n_valid_samples=self._n_raw_valid,
                n_missing_lut=self._n_lookup_missing,
                n_invalid_samples=self._n_raw_invalid,
                late_samples=late,
                termination_reason=self._termination_reason,
            )

    def get_statistics(
        self, basis: StatisticsSource = StatisticsSource.RAW_VALID
    ) -> WindStatistics:
        with self._lock:
            if basis == StatisticsSource.LOOKUP_TABLE:
                return self._lut_stats.get_statistics()
            return self._raw_stats.get_statistics()
