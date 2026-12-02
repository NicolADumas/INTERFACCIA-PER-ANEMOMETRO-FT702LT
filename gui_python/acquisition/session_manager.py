"""Measurement session lifecycle manager with SQLite persistence and LUT scheduling."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import logging
import math
from pathlib import Path
import threading
from typing import Callable, Optional
import uuid

from gui_python.acquisition.period_lookup_recorder import PeriodLookupRecorder
from gui_python.acquisition.raw_logger import RawLogger
from gui_python.acquisition.sampling_scheduler import SamplingScheduler
from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.core.clock import Clock, SystemClock, format_utc_iso
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    DataSourceType,
    DirectionReference,
    LookupRow,
    OperatorMetadata,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    StatisticsSource,
    WindSample,
)
from gui_python.storage.session_storage import SessionStorage, StorageMetrics


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SessionSummaryCounters:
    session_id: Optional[str]
    state: SessionState
    duration_s: float
    n_lookup_rows: int
    n_raw_samples: int
    n_valid_samples: int
    n_missing_lut: int
    n_invalid_samples: int
    late_samples: int
    termination_reason: str


class _OnlineLutStats:
    """Constant-memory online statistics accumulator for Lookup Table rows."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._n_total = 0
        self._n_valid = 0
        self._n_invalid = 0
        self._n_calm = 0
        self._last_valid_speed: Optional[float] = None
        self._mean = 0.0
        self._m2 = 0.0
        self._min_speed: Optional[float] = None
        self._max_speed: Optional[float] = None
        self._n_dir = 0
        self._sum_sin = 0.0
        self._sum_cos = 0.0
        self._sum_u = 0.0
        self._sum_v = 0.0

    def record(self, row: LookupRow) -> None:
        self._n_total += 1
        if not row.is_valid or row.wind_speed_mps is None:
            self._n_invalid += 1
            return

        spd = float(row.wind_speed_mps)
        self._n_valid += 1
        self._last_valid_speed = spd
        if self._min_speed is None or spd < self._min_speed:
            self._min_speed = spd
        if self._max_speed is None or spd > self._max_speed:
            self._max_speed = spd

        delta = spd - self._mean
        self._mean += delta / self._n_valid
        self._m2 += delta * (spd - self._mean)

        if row.quality_code == QualityCode.CALM:
            self._n_calm += 1
        elif row.wind_dir_corrected_deg is not None:
            rad = math.radians(float(row.wind_dir_corrected_deg))
            s_val = math.sin(rad)
            c_val = math.cos(rad)
            self._n_dir += 1
            self._sum_sin += s_val
            self._sum_cos += c_val
            self._sum_u += spd * s_val
            self._sum_v += spd * c_val

    def get_statistics(self, resultant_epsilon: float = 1e-6) -> WindStatistics:
        valid_pct = (100.0 * self._n_valid / self._n_total) if self._n_total > 0 else None
        if self._n_valid == 0:
            speed_mean = speed_min = speed_max = speed_std = None
        else:
            speed_mean = self._mean
            speed_min = self._min_speed
            speed_max = self._max_speed
            speed_std = (
                math.sqrt(self._m2 / (self._n_valid - 1)) if self._n_valid >= 2 else None
            )

        if self._n_dir == 0:
            mean_dir = r_val = circ_std = vec_dir = vec_spd = None
            dir_indet = vec_indet = True
        else:
            s_mean = self._sum_sin / self._n_dir
            c_mean = self._sum_cos / self._n_dir
            r = min(max(math.hypot(s_mean, c_mean), 0.0), 1.0)
            r_val = r
            if r <= resultant_epsilon:
                mean_dir = circ_std = None
                dir_indet = True
            else:
                md = math.degrees(math.atan2(s_mean, c_mean)) % 360.0
                mean_dir = 0.0 if math.isclose(md, 360.0, abs_tol=1e-9) else md
                circ_std = (
                    0.0
                    if r >= 1.0
                    else math.degrees(math.sqrt(max(0.0, -2.0 * math.log(r))))
                )
                dir_indet = False

            u_mean = self._sum_u / self._n_dir
            v_mean = self._sum_v / self._n_dir
            vmag = math.hypot(u_mean, v_mean)
            vec_spd = vmag
            if vmag <= resultant_epsilon:
                vec_dir = None
                vec_indet = True
            else:
                vd = math.degrees(math.atan2(u_mean, v_mean)) % 360.0
                vec_dir = 0.0 if math.isclose(vd, 360.0, abs_tol=1e-9) else vd
                vec_indet = False

        return WindStatistics(
            source_basis=StatisticsSource.LOOKUP_TABLE,
            n_total=self._n_total,
            n_valid=self._n_valid,
            n_invalid=self._n_invalid,
            n_calm=self._n_calm,
            valid_percent=valid_pct,
            last_valid_speed_mps=self._last_valid_speed,
            speed_mean_mps=speed_mean,
            speed_min_mps=speed_min,
            speed_max_mps=speed_max,
            speed_std_mps=speed_std,
            n_direction_samples=self._n_dir,
            mean_direction_deg=mean_dir,
            direction_resultant=r_val,
            circular_std_deg=circ_std,
            direction_indeterminate=dir_indet,
            vector_mean_direction_deg=vec_dir,
            vector_mean_speed_mps=vec_spd,
            vector_direction_indeterminate=vec_indet,
        )


class SessionManager:
    """Manages measurement sessions, LUT generation, raw persistence, and period reset."""

    def __init__(
        self,
        config: AppConfig,
        *,
        recordings_dir: Optional[Path] = None,
        clock: Optional[Clock] = None,
        on_lookup_row: Optional[Callable[[LookupRow], None]] = None,
        on_storage_error: Optional[Callable[[str, Exception], None]] = None,
        on_queue_overflow: Optional[Callable[[], None]] = None,
    ) -> None:
        self._config = config
        self._recordings_dir = Path(recordings_dir or config.storage.recordings_dir)
        self._clock: Clock = clock or SystemClock()
        self._on_lookup_row = on_lookup_row
        self._on_storage_error = on_storage_error
        self._on_queue_overflow = on_queue_overflow

        self._lock = threading.RLock()
        self._state: SessionState = SessionState.IDLE
        self._metadata: Optional[SessionMetadata] = None
        self._storage: Optional[SessionStorage] = None
        self._scheduler: Optional[SamplingScheduler] = None
        self._recorder: Optional[PeriodLookupRecorder] = None
        self._raw_logger = RawLogger(enabled=config.acquisition.save_raw_by_default)
        self._lut_stats = _OnlineLutStats()

        self._t0_ns: Optional[int] = None
        self._end_ns: Optional[int] = None
        self._last_db_path: Optional[Path] = None
        self._last_session_dir: Optional[Path] = None

        self._preview_limit = max(100, int(config.gui.lookup_preview_limit))
        self._preview_rows: deque[LookupRow] = deque(maxlen=self._preview_limit)
        self._n_raw_received = 0
        self._n_raw_valid = 0
        self._n_raw_invalid = 0
        self._n_lookup_rows = 0
        self._n_lookup_missing = 0
        self._n_lookup_invalid = 0
        self._termination_reason = ""
        self._last_storage_metrics = StorageMetrics()
        self._session_rev = 0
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
    def current_metadata(self) -> Optional[SessionMetadata]:
        with self._lock:
            return self._metadata

    @property
    def current_db_path(self) -> Optional[Path]:
        with self._lock:
            return self._last_db_path

    @property
    def current_session_dir(self) -> Optional[Path]:
        with self._lock:
            return self._last_session_dir

    @property
    def storage_queue_size(self) -> int:
        with self._lock:
            return self._storage.queue_size if self._storage is not None else 0

    @property
    def storage_dropped_items(self) -> int:
        with self._lock:
            return self._storage.dropped_items if self._storage is not None else 0

    def get_storage_metrics(self) -> StorageMetrics:
        with self._lock:
            st = self._storage
            cached = self._last_storage_metrics
        return st.get_metrics() if st is not None else cached

    @property
    def session_rev(self) -> int:
        with self._lock:
            return self._session_rev

    @property
    def lut_rev(self) -> int:
        with self._lock:
            return self._lut_rev

    @property
    def stats_rev(self) -> int:
        with self._lock:
            return self._stats_rev

    def flush_storage(self, timeout_s: float = 5.0) -> bool:
        """Wait until all currently queued SQLite writes are committed to disk."""
        with self._lock:
            storage = self._storage
        if storage is None:
            return True
        return storage.flush(timeout_s=timeout_s)

    def start_session(
        self,
        *,
        sampling_period_s: float,
        sampling_mode: SamplingMode,
        source: DataSourceType,
        direction_offset_deg: float,
        direction_reference: DirectionReference,
        save_raw: bool = True,
        com_port: str = "",
        arduino_firmware_version: str = "unknown",
        rs485_baud: int = 19200,
        nominal_poll_ms: int = 200,
        listener_id: str = "01",
        talker_id: str = "WI",
        simulation_scenario: Optional[str] = None,
        simulation_seed: Optional[int] = None,
        operator_metadata: Optional[OperatorMetadata] = None,
    ) -> SessionMetadata:
        """Start a new independent measurement session.

        Raises RuntimeError if a session is already active.
        Raises ValueError if Ts is invalid.
        Raises OSError / sqlite3.Error if storage cannot be initialized.
        """
        with self._lock:
            if self._state in (SessionState.RECORDING, SessionState.FINALIZING):
                raise RuntimeError("Una sessione di misurazione è già attiva.")

            now_utc = self._clock.utc_now()
            t0_ns = self._clock.monotonic_ns()
            short_uid = uuid.uuid4().hex[:4]
            session_id = f"{now_utc.strftime('%Y%m%d_%H%M%S')}_{short_uid}"
            session_dir = self._recordings_dir / session_id

            # Validate scheduler parameters before touching disk
            scheduler = SamplingScheduler(
                sampling_period_s=sampling_period_s,
                t0_monotonic_ns=t0_ns,
                t0_utc=now_utc,
            )

            meta = SessionMetadata(
                session_id=session_id,
                start_time_utc=format_utc_iso(now_utc),
                sensor_model=self._config.sensor_model,
                arduino_firmware_version=arduino_firmware_version,
                app_version=self._config.app_version,
                protocol_version=self._config.protocol_version,
                source=source,
                com_port=com_port,
                usb_baud=self._config.serial.usb_baud,
                rs485_baud=rs485_baud,
                listener_id=listener_id,
                talker_id=talker_id,
                nominal_poll_ms=nominal_poll_ms,
                sampling_period_s=float(sampling_period_s),
                sampling_mode=sampling_mode,
                direction_offset_deg=float(direction_offset_deg) % 360.0,
                direction_reference=direction_reference,
                save_raw_enabled=bool(save_raw),
                session_state=SessionState.RECORDING,
                simulation_scenario=simulation_scenario,
                simulation_seed=simulation_seed,
                operator=operator_metadata or OperatorMetadata(),
            )

            storage = SessionStorage(
                session_dir=session_dir,
                metadata=meta,
                queue_maxsize=self._config.acquisition.storage_queue_maxsize,
                commit_interval_s=self._config.storage.commit_interval_s,
                commit_batch_size=self._config.storage.commit_batch_size,
                journal_mode=self._config.storage.sqlite_journal_mode,
                synchronous=self._config.storage.sqlite_synchronous,
                on_storage_error=self._handle_async_storage_error,
                on_queue_overflow=self._handle_storage_queue_overflow,
            )

            # Initialize storage synchronously so disk/permission errors fail immediately
            try:
                storage.start()
            except Exception:
                self._state = SessionState.STORAGE_ERROR
                raise

            # Commit state transition
            self._storage = storage
            self._metadata = meta
            self._scheduler = scheduler
            self._recorder = PeriodLookupRecorder(
                session_id=session_id,
                sampling_mode=sampling_mode,
                source=source,
            )
            self._raw_logger.set_enabled(save_raw)
            self._raw_logger.reset()
            self._lut_stats.reset()

            self._t0_ns = t0_ns
            self._end_ns = None
            self._last_db_path = storage.db_path
            self._last_session_dir = session_dir
            self._preview_rows.clear()
            self._n_raw_received = 0
            self._n_raw_valid = 0
            self._n_raw_invalid = 0
            self._n_lookup_rows = 0
            self._n_lookup_missing = 0
            self._n_lookup_invalid = 0
            self._termination_reason = ""
            self._state = SessionState.RECORDING
            self._session_rev += 1
            self._lut_rev += 1
            self._stats_rev += 1

            logger.info(
                "Started session %s (Ts=%.3fs, mode=%s, source=%s)",
                session_id,
                sampling_period_s,
                sampling_mode.value,
                source.value,
            )
            return meta

    def ingest_sample(self, sample: WindSample) -> list[LookupRow]:
        """Process an incoming WindSample during an active session.

        Returns any newly completed LookupRows triggered up to sample's timestamp.
        """
        new_rows: list[LookupRow] = []
        with self._lock:
            if self._state != SessionState.RECORDING:
                return new_rows
            if self._scheduler is None or self._recorder is None or self._storage is None:
                return new_rows

            # Ignore samples that arrived at or before session start t0
            if self._t0_ns is not None and sample.received_monotonic_ns <= self._t0_ns:
                return new_rows

            self._n_raw_received += 1
            if sample.is_valid:
                self._n_raw_valid += 1
            else:
                self._n_raw_invalid += 1

            self._raw_logger.record(sample)
            self._stats_rev += 1
            if self._raw_logger.enabled:
                self._storage.enqueue_raw_sample(sample)

            self._scheduler.add_sample(sample)
            new_rows = self._drain_completed_intervals_locked(sample.received_monotonic_ns)

        for row in new_rows:
            if self._on_lookup_row is not None:
                self._on_lookup_row(row)
        return new_rows

    def tick(self, now_monotonic_ns: Optional[int] = None) -> list[LookupRow]:
        """Advance scheduler to current monotonic time to emit MISSING rows on silence."""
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
        if self._scheduler is None or self._recorder is None or self._storage is None:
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
            self._lut_stats.record(row)
            self._preview_rows.append(row)
            self._storage.enqueue_lookup_row(row)
            self._lut_rev += 1
            self._stats_rev += 1
            emitted.append(row)
        return emitted

    def stop_session(
        self,
        reason: str = "USER_STOP",
        *,
        interrupted: bool = False,
        storage_error: bool = False,
        effective_poll_hz: float = 0.0,
    ) -> Optional[SessionMetadata]:
        """Finalize complete intervals, preserve tail raw samples, and close storage."""
        final_rows: list[LookupRow] = []
        with self._lock:
            if self._state != SessionState.RECORDING:
                return self._metadata

            self._state = SessionState.FINALIZING
            now_ns = self._clock.monotonic_ns()
            now_utc = self._clock.utc_now()
            self._end_ns = now_ns

            # Finalize ONLY intervals whose boundary t_n <= now_ns.
            # Any samples in the trailing incomplete interval are already saved in raw_samples
            # and intentionally do NOT produce a partial LUT row.
            if not storage_error:
                final_rows = self._drain_completed_intervals_locked(now_ns)

            duration_s = (
                max(0.0, (now_ns - self._t0_ns) / 1_000_000_000.0)
                if self._t0_ns is not None
                else 0.0
            )
            self._termination_reason = reason

            final_state = (
                SessionState.STORAGE_ERROR
                if storage_error
                else (SessionState.INTERRUPTED if interrupted else SessionState.COMPLETED)
            )

            meta = self._metadata
            if meta is not None:
                meta.end_time_utc = format_utc_iso(now_utc)
                meta.duration_s = round(duration_s, 3)
                meta.effective_poll_hz = round(float(effective_poll_hz), 3)
                meta.n_samples_received = self._n_raw_received
                meta.n_samples_valid = self._n_raw_valid
                meta.n_samples_missing = self._n_lookup_missing
                meta.n_samples_invalid = self._n_raw_invalid
                meta.n_lookup_rows = self._n_lookup_rows
                meta.n_errors = self._n_raw_invalid
                meta.termination_reason = reason
                meta.session_state = final_state

            storage = self._storage
            self._storage = None
            self._scheduler = None
            self._recorder = None
            self._state = final_state

        for row in final_rows:
            if self._on_lookup_row is not None:
                self._on_lookup_row(row)

        if storage is not None:
            storage.close(final_metadata=meta)
            with self._lock:
                self._last_storage_metrics = storage.get_metrics()
                self._session_rev += 1

        logger.info(
            "Finalized session %s -> %s (reason=%s, lut=%d, raw=%d)",
            meta.session_id if meta else "?",
            final_state.value,
            reason,
            self._n_lookup_rows,
            self._n_raw_received,
        )
        return meta

    def reset_period(self, effective_poll_hz: float = 0.0) -> None:
        """Finalize active session if recording, then clear in-memory preview & indicators.

        Never deletes saved session files on disk.
        """
        if self.is_recording:
            self.stop_session(
                reason="RESET_BY_USER",
                interrupted=False,
                effective_poll_hz=effective_poll_hz,
            )

        with self._lock:
            self._preview_rows.clear()
            self._raw_logger.reset()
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
            self._metadata = None
            self._last_db_path = None
            self._last_session_dir = None
            self._state = SessionState.IDLE
            self._session_rev += 1
            self._lut_rev += 1
            self._stats_rev += 1

    def get_preview_rows(self) -> list[LookupRow]:
        with self._lock:
            return list(self._preview_rows)

    def get_counters(self) -> SessionSummaryCounters:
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
            return SessionSummaryCounters(
                session_id=self._metadata.session_id if self._metadata else None,
                state=self._state,
                duration_s=dur,
                n_lookup_rows=self._n_lookup_rows,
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
            return self._raw_logger.get_statistics()

    def _handle_async_storage_error(self, session_id: str, exc: Exception) -> None:
        logger.error("Stopping session %s due to storage failure: %s", session_id, exc)
        self.stop_session(reason=f"STORAGE_ERROR: {exc}", storage_error=True)
        if self._on_storage_error is not None:
            self._on_storage_error(session_id, exc)

    def _handle_storage_queue_overflow(self) -> None:
        logger.error("Storage queue saturated; halting recording safely to prevent silent loss")
        self.stop_session(reason="STORAGE_QUEUE_OVERFLOW", interrupted=True)
        if self._on_queue_overflow is not None:
            self._on_queue_overflow()
