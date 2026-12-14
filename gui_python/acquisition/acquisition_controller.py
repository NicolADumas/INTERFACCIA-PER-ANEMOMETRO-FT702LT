"""Central acquisition controller coordinating data sources, live buffer, sessions, and diagnostics."""

from __future__ import annotations

from collections import deque
import logging
from pathlib import Path
import queue
import shutil
import threading
import time
from typing import Callable, Optional

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.acquisition.campaign_manager import CampaignManager, CampaignMetadata
from gui_python.acquisition.reconnect_manager import ReconnectManager, ReconnectPolicy
from gui_python.acquisition.session_manager import SessionManager, SessionSummaryCounters
from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.communication.data_source import DataSource
from gui_python.core.application_state import ApplicationState
from gui_python.core.clock import Clock, SystemClock, format_utc_iso
from gui_python.core.config import AppConfig
from gui_python.core.events import (
    ConnectionStateEvent,
    ControlEvent,
    SampleEvent,
    SourceErrorEvent,
)
from gui_python.core.models import (
    ConnectionState,
    ControlMessage,
    DataReconciliationSnapshot,
    DataSourceType,
    DiagnosticsSnapshot,
    DirectionReference,
    FaultEvent,
    FaultSeverity,
    HealthStatus,
    LookupRow,
    OperatorMetadata,
    QualityCode,
    RevisionSnapshot,
    SamplingMode,
    SessionMetadata,
    SessionState,
    StatisticsSource,
    WindSample,
)


logger = logging.getLogger(__name__)


class AcquisitionController:
    """Thread-safe orchestrator sitting between DataSource workers, Storage, and GUI.

    Responsibilities:
    - Owns the bounded event queue consumed by a dedicated dispatcher thread.
    - Updates ApplicationState, live AcquisitionBuffer, SessionManager, and Diagnostics.
    - Tracks effective sample rate (sliding window), stale-data age, and consecutive
      error count (LIVE <-> DEGRADED state transitions).
    - Guarantees Arduino reset / disconnect / queue overflow / storage errors safely
      terminate any active measurement session without silent data loss.
    """

    def __init__(
        self,
        config: AppConfig,
        *,
        recordings_dir: Optional[Path] = None,
        clock: Optional[Clock] = None,
        on_log_message: Optional[Callable[[str], None]] = None,
        on_lookup_row: Optional[Callable[[LookupRow], None]] = None,
        on_session_alert: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._config = config
        self._clock: Clock = clock or SystemClock()
        self._state = ApplicationState()
        self._state.set_direction_offset_deg(config.acquisition.direction_offset_deg)
        self._state.set_direction_reference(
            DirectionReference(config.acquisition.direction_reference)
        )
        self._state.set_sampling_period_s(config.acquisition.default_sampling_period_s)
        self._state.set_sampling_mode(SamplingMode(config.acquisition.default_sampling_mode))

        self._live_buffer = AcquisitionBuffer(
            max_samples=config.acquisition.live_buffer_max_samples,
            max_seconds=config.acquisition.live_buffer_max_seconds,
        )

        self._on_log_message = on_log_message
        self._on_lookup_row = on_lookup_row
        self._on_session_alert = on_session_alert
        self._recordings_dir = Path(recordings_dir or config.storage.recordings_dir)

        self._session_manager = SessionManager(
            config=config,
            recordings_dir=recordings_dir,
            clock=self._clock,
            on_lookup_row=self._handle_lookup_row,
            on_storage_error=self._handle_storage_error,
            on_queue_overflow=self._handle_storage_queue_overflow,
        )

        self._event_queue: "queue.Queue[object]" = queue.Queue(
            maxsize=max(64, int(config.acquisition.sample_queue_maxsize))
        )
        self._source: Optional[DataSource] = None
        self._source_lock = threading.RLock()

        self._stop_dispatch = threading.Event()
        self._dispatch_thread: Optional[threading.Thread] = None

        self._diag_lock = threading.Lock()
        self._diag = DiagnosticsSnapshot(
            sample_queue_maxsize=self._event_queue.maxsize,
            storage_queue_maxsize=config.acquisition.storage_queue_maxsize,
        )
        self._rate_timestamps_ns: deque[int] = deque(maxlen=64)
        self._jitter_ms_window: deque[float] = deque(maxlen=64)
        self._last_rx_ns_for_jitter: Optional[int] = None
        self._last_sample_key: Optional[tuple[str, int]] = None
        self._consecutive_errors = 0
        self._sim_scenario: Optional[str] = None
        self._sim_seed: Optional[int] = None

        # V1.2 revision counters (P06), fault log (P07), health & watchdog (P08)
        self._rev_lock = threading.Lock()
        self._acquisition_rev = 0
        self._connection_rev = 0
        self._diagnostics_rev = 0

        self._fault_events: deque[FaultEvent] = deque(maxlen=500)
        self._fault_last_ts: dict[str, float] = {}
        self._fault_suppressed_count = 0
        self._last_worker_activity_ns: int = self._clock.monotonic_ns()
        self._cached_disk_free_mb: Optional[float] = None
        self._last_disk_check_mono: float = 0.0
        self._reconnect_manager = ReconnectManager(ReconnectPolicy(enabled=False))
        self._campaign_manager = CampaignManager(self._recordings_dir)

        self._start_dispatcher()

    @property
    def campaign_manager(self) -> CampaignManager:
        return self._campaign_manager

    @property
    def reconnect_manager(self) -> ReconnectManager:
        return self._reconnect_manager

    def set_reconnect_policy(self, policy: ReconnectPolicy) -> None:
        """Configure opt-in hardware reconnect policy (NEVER enables simulation fallback)."""
        self._reconnect_manager.set_policy(policy)

    def start_campaign(
        self,
        *,
        name: str,
        planned_duration_days: float = 1.0,
        sampling_period_s: float = 1.0,
        sampling_mode: SamplingMode = SamplingMode.SNAPSHOT,
        save_raw_enabled: bool = True,
        operator: Optional[OperatorMetadata] = None,
    ) -> CampaignMetadata:
        """Create and activate a long-running multi-segment campaign linked to this controller (C11)."""
        meta, _ = self._campaign_manager.create_campaign(
            name=name,
            planned_duration_days=planned_duration_days,
            sampling_period_s=sampling_period_s,
            sampling_mode=sampling_mode,
            save_raw_enabled=save_raw_enabled,
            direction_offset_deg=self._state.direction_offset_deg,
            direction_reference=self._state.direction_reference,
            operator=operator,
        )
        self._log(f"Campagna attivata: {meta.campaign_id} ({meta.name})")
        return meta

    def close_campaign(self, reason: str = "USER_STOP") -> Optional[CampaignMetadata]:
        """Finalize any active measurement and close the active campaign cleanly (C11)."""
        if self._session_manager.is_recording:
            self.stop_measurement(reason=reason)
        closed = self._campaign_manager.close_campaign(status="COMPLETED", reason=reason)
        if closed is not None:
            self._log(f"Campagna chiusa: {closed.campaign_id}")
        return closed

    def attempt_authorized_reconnect(
        self,
        *,
        port_factory: Callable[[str], DataSource],
        available_ports: Optional[list[str]] = None,
        now_mono: Optional[float] = None,
    ) -> tuple[bool, str]:
        """Execute one opt-in authorized hardware reconnect step if scheduled and safe (C11)."""
        if not self._reconnect_manager.should_attempt_now(now_mono=now_mono):
            return False, "NOT_DUE"
        target_port = self._reconnect_manager.authorized_port or ""
        ok_port, reason = self._reconnect_manager.validate_candidate_port(
            target_port, available_ports=available_ports
        )
        if not ok_port:
            self._reconnect_manager.record_attempt_result(
                succeeded=False, reason=reason, now_mono=now_mono
            )
            self._record_fault(
                "RECONNECT_REJECTED",
                "ReconnectManager",
                reason,
                FaultSeverity.WARNING,
            )
            return False, reason
        try:
            src = port_factory(target_port)
            if not src.source_type.is_hardware:
                raise ValueError("Reconnect strictly forbids non-hardware data sources.")
            self.connect_source(src)
            self._reconnect_manager.record_attempt_result(
                succeeded=True, reason="RECONNECTED", now_mono=now_mono
            )
            self._log(f"Riconnessione hardware autorizzata completata su {target_port}.")
            return True, "RECONNECTED"
        except Exception as exc:
            self._reconnect_manager.record_attempt_result(
                succeeded=False, reason=str(exc), now_mono=now_mono
            )
            self._record_fault(
                "RECONNECT_FAILED",
                "ReconnectManager",
                f"Tentativo riconnessione su {target_port} fallito: {exc}",
                FaultSeverity.RECOVERABLE,
            )
            return False, str(exc)

    @property
    def app_state(self) -> ApplicationState:
        return self._state

    @property
    def live_buffer(self) -> AcquisitionBuffer:
        return self._live_buffer

    @property
    def session_manager(self) -> SessionManager:
        return self._session_manager

    @property
    def event_queue(self) -> "queue.Queue[object]":
        return self._event_queue

    def _start_dispatcher(self) -> None:
        if self._dispatch_thread is not None and self._dispatch_thread.is_alive():
            return
        self._stop_dispatch.clear()
        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop,
            name="AcquisitionControllerLoop",
            daemon=True,
        )
        self._dispatch_thread.start()

    def shutdown(self) -> None:
        """Safe full shutdown: stops active session, stops data source, joins threads."""
        self.stop_connection()
        self._stop_dispatch.set()
        if self._dispatch_thread is not None and self._dispatch_thread.is_alive():
            self._dispatch_thread.join(timeout=3.0)
        self._dispatch_thread = None

    def connect_source(
        self,
        source: DataSource,
        *,
        simulation_scenario: Optional[str] = None,
        simulation_seed: Optional[int] = None,
    ) -> None:
        """Attach and start a DataSource (hardware serial or integrated simulator)."""
        with self._source_lock:
            if self._source is not None and self._source.is_running():
                self.stop_connection()

            self._clear_event_queue()
            self._live_buffer.clear()
            self._reset_live_diagnostics()

            self._source = source
            self._sim_scenario = simulation_scenario
            self._sim_seed = simulation_seed

            self._state.set_source_type(source.source_type)
            if source.source_type == DataSourceType.DIRECT_RS485:
                self._state.update_device_info(
                    firmware_version="Direct USB-RS485",
                    rs485_baud=int(getattr(source, "rs485_baud", self._config.serial.rs485_baud)),
                    nominal_poll_ms=int(
                        getattr(source, "nominal_poll_ms", self._config.serial.poll_interval_ms)
                    ),
                    listener_id=str(getattr(source, "listener_id", self._config.serial.listener_id)),
                    talker_id=str(getattr(source, "talker_id", self._config.serial.talker_id)),
                    com_port=source.port_label,
                )
            else:
                self._state.update_device_info(
                    firmware_version="unknown",
                    rs485_baud=self._config.serial.rs485_baud,
                    nominal_poll_ms=self._config.serial.poll_interval_ms,
                    listener_id=self._config.serial.listener_id,
                    talker_id=self._config.serial.talker_id,
                    com_port=source.port_label,
                )
            self._state.set_connection_state(
                ConnectionState.CONNECTING,
                f"Connessione a {source.port_label}...",
            )
            source.set_direction_offset(self._state.direction_offset_deg)
            if source.source_type.is_hardware and source.port_label:
                self._reconnect_manager.authorize_hardware_port(source.port_label)
            else:
                self._reconnect_manager.revoke()
            source.start()
            self._log(
                f"Avviata sorgente {source.source_type.value} ({source.port_label})"
            )

    def stop_connection(self) -> None:
        """Stop button procedure:
        1. Finalize any active measurement session (preserving LUT and SQLite).
        2. Stop worker source and close serial port.
        3. Update connection state to DISCONNECTED.
        4. Preserve acquired Lookup Table for subsequent export.
        """
        with self._source_lock:
            self._reconnect_manager.revoke()
            if self._session_manager.is_recording:
                self._session_manager.stop_session(
                    reason="STOP_CONNECTION",
                    interrupted=False,
                    effective_poll_hz=self.get_diagnostics().effective_rate_hz,
                )
                self._state.set_session_state(self._session_manager.state)

            source = self._source
            self._source = None

        if source is not None:
            self._state.set_connection_state(ConnectionState.STOPPING, "Arresto in corso...")
            source.stop(timeout_s=3.0)
            self._log(f"Sorgente arrestata ({source.port_label})")

        self._state.set_connection_state(ConnectionState.DISCONNECTED, "Disconnesso")
        with self._diag_lock:
            self._diag.connection_state = ConnectionState.DISCONNECTED
            self._diag.arduino_state = "DISCONNESSO"
            self._diag.effective_rate_hz = 0.0
            self._rate_timestamps_ns.clear()
        self._bump_rev(conn=True, diag=True)

    def is_connected_and_operational(self) -> bool:
        st = self._state.connection_state
        return st in (
            ConnectionState.LIVE,
            ConnectionState.DEGRADED,
            ConnectionState.WAITING_SENSOR,
            ConnectionState.ARDUINO_CONNECTED,
        )

    def set_direction_offset(self, offset_deg: float) -> bool:
        if not self._state.set_direction_offset_deg(offset_deg):
            return False
        with self._source_lock:
            if self._source is not None:
                self._source.set_direction_offset(self._state.direction_offset_deg)
        return True

    def set_direction_reference(self, ref: DirectionReference) -> bool:
        return self._state.set_direction_reference(ref)

    def send_diagnostic_command(self, command: str) -> bool:
        """Send read-only diagnostic command when no measurement session is recording."""
        if self._session_manager.is_recording:
            self._log("Comando diagnostico bloccato durante una sessione attiva.")
            return False
        with self._source_lock:
            if self._source is None or not self._source.is_running():
                return False
            ok = self._source.send_command(command)
            if ok:
                self._log(f"Inviato comando diagnostico: {command}")
            return ok

    def start_measurement(
        self,
        *,
        sampling_period_s: float,
        sampling_mode: SamplingMode,
        save_raw: bool = True,
        operator_metadata: Optional[OperatorMetadata] = None,
    ) -> SessionMetadata:
        if not self.is_connected_and_operational():
            raise RuntimeError(
                "Impossibile avviare la misurazione: nessuna sorgente attiva connessa."
            )
        if self._session_manager.is_recording:
            raise RuntimeError("Una misurazione è già in corso.")

        self._state.set_sampling_period_s(sampling_period_s)
        self._state.set_sampling_mode(sampling_mode)

        dev = self._state.device_info_snapshot()
        meta = self._session_manager.start_session(
            sampling_period_s=sampling_period_s,
            sampling_mode=sampling_mode,
            source=self._state.source_type,
            direction_offset_deg=self._state.direction_offset_deg,
            direction_reference=self._state.direction_reference,
            save_raw=save_raw,
            com_port=str(dev["com_port"]),
            arduino_firmware_version=str(dev["firmware_version"]),
            rs485_baud=int(dev["rs485_baud"]),
            nominal_poll_ms=int(dev["nominal_poll_ms"]),
            listener_id=str(dev["listener_id"]),
            talker_id=str(dev["talker_id"]),
            simulation_scenario=self._sim_scenario
            if self._state.source_type == DataSourceType.SIMULATION
            else None,
            simulation_seed=self._sim_seed
            if self._state.source_type == DataSourceType.SIMULATION
            else None,
            operator_metadata=operator_metadata,
        )
        self._state.set_session_state(SessionState.RECORDING, meta.session_id)
        if (
            self._campaign_manager.active_campaign is not None
            and self._session_manager.current_db_path is not None
        ):
            self._campaign_manager.open_segment(
                session_id=meta.session_id,
                db_path=self._session_manager.current_db_path,
                source=self._state.source_type,
                sampling_period_s=sampling_period_s,
                sampling_mode=sampling_mode,
            )
        with self._diag_lock:
            self._diag.storage_state = f"REGISTRAZIONE ({meta.session_id})"
        self._bump_rev(diag=True)
        self._log(
            f"Avviata misurazione {meta.session_id} — Ts={sampling_period_s}s, modalità={sampling_mode.value}"
        )
        return meta

    def stop_measurement(self, reason: str = "USER_STOP") -> Optional[SessionMetadata]:
        meta = self._session_manager.stop_session(
            reason=reason,
            interrupted=False,
            effective_poll_hz=self.get_diagnostics().effective_rate_hz,
        )
        self._state.set_session_state(self._session_manager.state)
        if meta is not None and self._campaign_manager.active_campaign is not None:
            self._campaign_manager.close_active_segment(
                status="COMPLETED",
                reason=reason,
                n_raw_samples=meta.n_samples_received,
                n_lookup_rows=meta.n_lookup_rows,
                n_valid_samples=meta.n_samples_valid,
                n_missing_lut=meta.n_samples_missing,
            )
        with self._diag_lock:
            self._diag.storage_state = f"COMPLETATA ({meta.session_id})" if meta else "INATTIVO"
        self._bump_rev(diag=True)
        if meta is not None:
            self._log(
                f"Misurazione {meta.session_id} terminata ({reason}): "
                f"{meta.n_lookup_rows} righe LUT, {meta.n_samples_received} campioni grezzi."
            )
        return meta

    def reset_measurement_period(self) -> None:
        self._session_manager.reset_period(
            effective_poll_hz=self.get_diagnostics().effective_rate_hz
        )
        self._state.set_session_state(SessionState.IDLE)
        with self._diag_lock:
            self._diag.storage_state = "INATTIVO"
        self._bump_rev(diag=True)
        self._log("Periodo di misurazione resettato (i file delle sessioni salvate restano su disco).")

    def notify_sample_queue_overflow(self) -> None:
        """Called by DataSource when bounded event queue is saturated."""
        with self._diag_lock:
            self._diag.dropped_samples += 1
            self._diag.last_error_message = "QUEUE_OVERFLOW: coda campioni satura"
        self._record_fault(
            "SAMPLE_QUEUE_OVERFLOW",
            "AcquisitionController",
            "Saturazione coda campioni: perdita dati rilevata",
            FaultSeverity.CRITICAL,
        )
        self._bump_rev(diag=True)
        self._log("ERRORE CRITICO: saturazione coda campioni (perdita dati rilevata).")
        if self._session_manager.is_recording:
            self._session_manager.stop_session(
                reason="SAMPLE_QUEUE_OVERFLOW",
                interrupted=True,
                effective_poll_hz=self.get_diagnostics().effective_rate_hz,
            )
            self._state.set_session_state(self._session_manager.state)
            self._alert(
                "Coda acquisizione satura",
                "La registrazione è stata interrotta in sicurezza perché la coda di acquisizione si è saturata.",
            )

    def get_revisions(self) -> RevisionSnapshot:
        """Return independent domain revision counters for Zero-Work GUI polling (P06)."""
        with self._rev_lock:
            acq = self._acquisition_rev
            conn = self._connection_rev
            diag = self._diagnostics_rev
        return RevisionSnapshot(
            acquisition_rev=acq,
            buffer_rev=self._live_buffer.revision,
            connection_rev=conn,
            session_rev=self._session_manager.session_rev,
            lut_rev=self._session_manager.lut_rev,
            stats_rev=self._session_manager.stats_rev,
            diagnostics_rev=diag,
        )

    def get_fault_events(self, limit: int = 100) -> list[FaultEvent]:
        with self._diag_lock:
            items = list(self._fault_events)
        return items[-max(1, int(limit)):]

    def _record_fault(
        self,
        code: str,
        origin: str,
        description: str,
        severity: FaultSeverity,
        *,
        context: str = "",
        recovery_status: str = "NONE",
        rate_limit_s: float = 1.0,
    ) -> None:
        now_m = time.monotonic()
        with self._diag_lock:
            prev = self._fault_last_ts.get(code, 0.0)
            if rate_limit_s > 0.0 and (now_m - prev) < rate_limit_s and severity in (
                FaultSeverity.INFO,
                FaultSeverity.WARNING,
                FaultSeverity.RECOVERABLE,
            ):
                self._fault_suppressed_count += 1
                return
            self._fault_last_ts[code] = now_m
            ev = FaultEvent(
                code=code,
                origin=origin,
                timestamp_utc=format_utc_iso(self._clock.utc_now()),
                monotonic_ns=self._clock.monotonic_ns(),
                description=description,
                severity=severity,
                context=context,
                session_id=self._state.active_session_id,
                recovery_status=recovery_status,
            )
            self._fault_events.append(ev)

    def _bump_rev(self, *, acq: bool = False, conn: bool = False, diag: bool = False) -> None:
        with self._rev_lock:
            if acq:
                self._acquisition_rev += 1
            if conn:
                self._connection_rev += 1
            if diag:
                self._diagnostics_rev += 1

    def check_watchdog(self, stall_threshold_s: float = 10.0) -> bool:
        """Return True if controller/source is healthy or legitimately idle; False if stalled (P07.5)."""
        conn_st = self._state.connection_state
        if conn_st in (ConnectionState.DISCONNECTED, ConnectionState.ERROR, ConnectionState.STOPPING):
            return True
        if self._dispatch_thread is None or not self._dispatch_thread.is_alive():
            return False
        age_s = (self._clock.monotonic_ns() - self._last_worker_activity_ns) / 1_000_000_000.0
        return age_s <= max(2.0, float(stall_threshold_s))

    def _get_disk_free_mb_cached(self) -> Optional[float]:
        now = time.monotonic()
        if self._cached_disk_free_mb is not None and (now - self._last_disk_check_mono) < 10.0:
            return self._cached_disk_free_mb
        try:
            probe = self._recordings_dir if self._recordings_dir.exists() else Path.cwd()
            free_mb = round(shutil.disk_usage(probe).free / (1024.0 * 1024.0), 1)
            self._cached_disk_free_mb = free_mb
            self._last_disk_check_mono = now
            return free_mb
        except OSError:
            return self._cached_disk_free_mb

    def get_reconciliation(self) -> DataReconciliationSnapshot:
        """Mutually-exclusive count reconciliation from source attempts to committed SQLite rows (P10.7)."""
        st_m = self._session_manager.get_storage_metrics()
        counters = self._session_manager.get_counters()
        src_attempts = 0
        src_missed = 0
        with self._source_lock:
            if self._source is not None:
                src_attempts = int(getattr(self._source, "total_attempts", 0))
                src_missed = int(getattr(self._source, "missed_deadlines", 0))
        with self._diag_lock:
            total_q = self._diag.total_queries
            valid_r = self._diag.valid_responses
            invalid_r = max(0, total_q - valid_r)
            dups = self._diag.duplicate_samples
            missed = max(self._diag.missed_deadlines, src_missed)
            drop_s = self._diag.dropped_samples
            intr = self._diag.interruptions_count
        return DataReconciliationSnapshot(
            total_attempts=max(src_attempts, total_q),
            responses_received=total_q,
            valid_samples=valid_r,
            invalid_samples=invalid_r,
            duplicate_samples=dups,
            missed_deadlines=missed,
            dropped_sample_queue=drop_s,
            dropped_storage_queue=self._session_manager.storage_dropped_items,
            raw_enqueued_storage=counters.n_raw_samples,
            raw_committed_storage=st_m.raw_committed,
            lut_rows_generated=counters.n_lookup_rows,
            lut_rows_committed=st_m.lut_committed,
            interruptions_count=intr,
        )

    def get_diagnostics(self) -> DiagnosticsSnapshot:
        now_ns = self._clock.monotonic_ns()
        last_valid = self._state.last_valid_sample
        stale_timeout = self._config.acquisition.stale_timeout_s

        age_s: Optional[float] = None
        is_stale = False
        conn_st = self._state.connection_state
        if last_valid is not None:
            age_s = max(0.0, (now_ns - last_valid.received_monotonic_ns) / 1_000_000_000.0)
            if conn_st in (
                ConnectionState.LIVE,
                ConnectionState.DEGRADED,
                ConnectionState.WAITING_SENSOR,
            ):
                is_stale = age_s > stale_timeout

        st_m = self._session_manager.get_storage_metrics()
        sess_st = self._session_manager.state
        disk_free_mb = self._get_disk_free_mb_cached()
        wd_ok = self.check_watchdog()

        src_missed = 0
        with self._source_lock:
            if self._source is not None:
                src_missed = int(getattr(self._source, "missed_deadlines", 0))

        with self._diag_lock:
            rate = self._compute_rate_hz_locked(now_ns)
            qsz = self._event_queue.qsize()
            if qsz > self._diag.sample_queue_hwm:
                self._diag.sample_queue_hwm = qsz
            jitter_avg = (
                round(sum(self._jitter_ms_window) / len(self._jitter_ms_window), 2)
                if self._jitter_ms_window
                else 0.0
            )
            jitter_max = round(max(self._jitter_ms_window), 2) if self._jitter_ms_window else 0.0
            missed_total = max(self._diag.missed_deadlines, src_missed)

            if (
                sess_st == SessionState.STORAGE_ERROR
                or self._diag.dropped_samples > 0
                or self._session_manager.storage_dropped_items > 0
                or conn_st == ConnectionState.ERROR
                or not wd_ok
                or (disk_free_mb is not None and disk_free_mb < 50.0)
            ):
                health = HealthStatus.CRITICAL
            elif conn_st == ConnectionState.DISCONNECTED:
                health = HealthStatus.OFFLINE
            elif (
                conn_st == ConnectionState.DEGRADED
                or is_stale
                or (disk_free_mb is not None and disk_free_mb < 250.0)
            ):
                health = HealthStatus.DEGRADED
            else:
                health = HealthStatus.HEALTHY

            return DiagnosticsSnapshot(
                total_queries=self._diag.total_queries,
                valid_responses=self._diag.valid_responses,
                timeouts=self._diag.timeouts,
                checksum_errors=self._diag.checksum_errors,
                frame_errors=self._diag.frame_errors,
                sensor_errors=self._diag.sensor_errors,
                range_errors=self._diag.range_errors,
                format_errors=self._diag.format_errors,
                talker_id_errors=self._diag.talker_id_errors,
                non_ascii_errors=self._diag.non_ascii_errors,
                arduino_resets=self._diag.arduino_resets,
                effective_rate_hz=rate,
                last_raw_message=self._diag.last_raw_message,
                last_error_message=self._diag.last_error_message,
                connection_state=conn_st,
                arduino_state=self._diag.arduino_state,
                storage_state=self._diag.storage_state,
                sample_queue_size=qsz,
                sample_queue_maxsize=self._event_queue.maxsize,
                storage_queue_size=st_m.queue_size,
                storage_queue_maxsize=self._config.acquisition.storage_queue_maxsize,
                dropped_samples=self._diag.dropped_samples,
                dropped_storage_items=self._session_manager.storage_dropped_items,
                timing_overruns=self._diag.timing_overruns,
                is_stale=is_stale,
                last_valid_age_s=age_s,
                missed_deadlines=missed_total,
                duplicate_samples=self._diag.duplicate_samples,
                jitter_ms_avg=jitter_avg,
                jitter_ms_max=jitter_max,
                sample_queue_hwm=self._diag.sample_queue_hwm,
                storage_queue_hwm=st_m.queue_hwm,
                storage_rows_enqueued=st_m.rows_enqueued,
                storage_rows_committed=st_m.rows_committed,
                storage_last_commit_ms=st_m.last_commit_ms,
                storage_wal_bytes=st_m.wal_bytes,
                storage_db_bytes=st_m.db_bytes,
                health_status=health,
                watchdog_ok=wd_ok,
                interruptions_count=self._diag.interruptions_count,
                disk_free_mb=disk_free_mb,
            )

    def get_session_counters(self) -> SessionSummaryCounters:
        return self._session_manager.get_counters()

    def get_session_statistics(
        self, basis: StatisticsSource = StatisticsSource.RAW_VALID
    ) -> WindStatistics:
        return self._session_manager.get_statistics(basis=basis)

    # ------------------------------------------------------------------
    # Internal dispatcher loop
    # ------------------------------------------------------------------

    def _dispatch_loop(self) -> None:
        while not self._stop_dispatch.is_set():
            timeout_s = 0.05 if self._session_manager.is_recording else 0.5
            try:
                ev = self._event_queue.get(timeout=timeout_s)
                self._last_worker_activity_ns = self._clock.monotonic_ns()
                self._process_event(ev)
            except queue.Empty:
                pass
            except Exception as exc:
                logger.exception("Unhandled error in AcquisitionController dispatch loop: %s", exc)
                self._record_fault(
                    "DISPATCH_EXCEPTION",
                    "AcquisitionController",
                    str(exc),
                    FaultSeverity.CRITICAL,
                )

            # Advance session scheduler periodically so silence still produces MISSING LUT rows
            if self._session_manager.is_recording:
                self._session_manager.tick()

    def _process_event(self, ev: object) -> None:
        if isinstance(ev, SampleEvent):
            self._handle_sample_event(ev)
        elif isinstance(ev, ControlEvent):
            self._handle_control_event(ev.message)
        elif isinstance(ev, ConnectionStateEvent):
            self._handle_connection_state_event(ev)
        elif isinstance(ev, SourceErrorEvent):
            self._handle_source_error_event(ev)

    def _handle_sample_event(self, ev: SampleEvent) -> None:
        sample = ev.sample

        # Check for unexpected Arduino reset during active measurement
        if ev.arduino_reset_detected:
            with self._diag_lock:
                self._diag.arduino_resets += 1
                self._diag.last_error_message = "ARDUINO_RESET rilevato"
            self._log("ATTENZIONE: rilevato reset inatteso di Arduino.")
            if self._session_manager.is_recording:
                self._notify_campaign_interruption("ARDUINO_RESET")
                self._session_manager.stop_session(
                    reason="ARDUINO_RESET",
                    interrupted=True,
                    effective_poll_hz=self.get_diagnostics().effective_rate_hz,
                )
                self._state.set_session_state(self._session_manager.state)
                self._alert(
                    "Reset Arduino rilevato",
                    "La sessione attiva è stata terminata (INTERRUPTED) a seguito di un reset di Arduino.",
                )

        # Duplicate detection by (connection_id, sequence_id) or (connection_id, arduino_unwrapped_ms)
        # Note: identical wind speed/direction with distinct sequence_id & timestamp are ALWAYS valid!
        is_duplicate = False
        with self._diag_lock:
            dup_key = (
                sample.connection_id,
                int(sample.sequence_id),
                None if sample.arduino_unwrapped_ms is None else int(sample.arduino_unwrapped_ms),
            )
            if self._last_sample_key == dup_key:
                self._diag.duplicate_samples += 1
                is_duplicate = True
            else:
                self._last_sample_key = dup_key

        if is_duplicate:
            self._record_fault(
                "DUPLICATE_SAMPLE",
                "AcquisitionController",
                f"Campione duplicato ignorato (seq={sample.sequence_id})",
                FaultSeverity.WARNING,
            )
            self._bump_rev(diag=True)
            return

        self._state.record_sample(sample)
        self._live_buffer.append(sample)

        with self._diag_lock:
            self._diag.total_queries += 1
            self._diag.last_raw_message = ev.raw_line
            self._rate_timestamps_ns.append(sample.received_monotonic_ns)

            if self._last_rx_ns_for_jitter is not None:
                dt_ms = (sample.received_monotonic_ns - self._last_rx_ns_for_jitter) / 1_000_000.0
                nom_ms = float(self._state.device_info_snapshot().get("nominal_poll_ms", 200))
                if nom_ms > 0 and 0.0 <= dt_ms < (nom_ms * 10.0):
                    self._jitter_ms_window.append(abs(dt_ms - nom_ms))
            self._last_rx_ns_for_jitter = sample.received_monotonic_ns

            qsz = self._event_queue.qsize()
            if qsz > self._diag.sample_queue_hwm:
                self._diag.sample_queue_hwm = qsz

            if sample.is_valid:
                self._diag.valid_responses += 1
                self._consecutive_errors = 0
                prev_st = self._state.connection_state
                self._state.set_connection_state(ConnectionState.LIVE, "Acquisizione LIVE")
                self._diag.arduino_state = (
                    "ATTIVO (Direct RS485)"
                    if sample.source == DataSourceType.DIRECT_RS485
                    else "ATTIVO"
                )
                if prev_st != ConnectionState.LIVE:
                    self._bump_rev(conn=True)
            else:
                self._consecutive_errors += 1
                self._record_sample_error_locked(sample)
                if (
                    self._state.connection_state == ConnectionState.LIVE
                    and self._consecutive_errors >= self._config.acquisition.degraded_error_threshold
                ):
                    self._state.set_connection_state(
                        ConnectionState.DEGRADED,
                        f"Comunicazione degradata ({sample.quality_code.value})",
                    )
                    self._bump_rev(conn=True)

        self._bump_rev(acq=True, diag=True)

        if self._session_manager.is_recording:
            self._session_manager.ingest_sample(sample)

    def _record_sample_error_locked(self, sample: WindSample) -> None:
        st = sample.sensor_status
        qc = sample.quality_code
        if qc == QualityCode.TIMEOUT:
            self._diag.timeouts += 1
        elif qc == QualityCode.CHECKSUM_ERROR:
            self._diag.checksum_errors += 1
        elif qc == QualityCode.SENSOR_ERROR:
            self._diag.sensor_errors += 1
        elif qc == QualityCode.RANGE_ERROR:
            self._diag.range_errors += 1
        elif st == "TALKER_ID_ERROR":
            self._diag.talker_id_errors += 1
            self._diag.frame_errors += 1
        elif st == "FORMAT_ERROR":
            self._diag.format_errors += 1
            self._diag.frame_errors += 1
        else:
            self._diag.frame_errors += 1
        self._diag.last_error_message = f"{qc.value} (status={st})"

    def _notify_campaign_interruption(self, reason: str) -> None:
        if self._campaign_manager.active_campaign is None:
            return
        cnt = self._session_manager.get_counters()
        self._campaign_manager.record_interruption(
            reason=reason,
            n_raw_samples=cnt.n_raw_samples,
            n_lookup_rows=cnt.n_lookup_rows,
            n_valid_samples=cnt.n_valid_samples,
            n_missing_lut=cnt.n_missing_lut,
        )

    def _handle_control_event(self, msg: ControlMessage) -> None:
        with self._diag_lock:
            self._diag.last_raw_message = msg.raw_line

        if msg.kind == "BOOT":
            fw = msg.params.get("fw", "unknown")
            self._state.update_device_info(firmware_version=fw)
            with self._diag_lock:
                self._diag.arduino_state = f"BOOT (fw {fw})"
            self._log(f"Arduino BOOT: {msg.raw_line}")

            # If a recording session is already active, a new #BOOT indicates an MCU reset!
            if self._session_manager.is_recording:
                with self._diag_lock:
                    self._diag.arduino_resets += 1
                    self._diag.last_error_message = "ARDUINO_RESET (#BOOT)"
                self._notify_campaign_interruption("ARDUINO_RESET")
                self._session_manager.stop_session(
                    reason="ARDUINO_RESET",
                    interrupted=True,
                    effective_poll_hz=self.get_diagnostics().effective_rate_hz,
                )
                self._state.set_session_state(self._session_manager.state)
                self._alert(
                    "Reset Arduino rilevato",
                    "Ricevuto #BOOT durante la registrazione: sessione terminata in sicurezza.",
                )

        elif msg.kind == "CONFIG":
            rs485 = int(msg.params["rs485_baud"]) if "rs485_baud" in msg.params else None
            poll = int(msg.params["poll_ms"]) if "poll_ms" in msg.params else None
            listener = msg.params.get("listener")
            talker = msg.params.get("talker")
            self._state.update_device_info(
                rs485_baud=rs485,
                nominal_poll_ms=poll,
                listener_id=listener,
                talker_id=talker,
            )
            self._log(f"Configurazione Arduino: {msg.raw_line}")

        elif msg.kind == "READY":
            with self._diag_lock:
                self._diag.arduino_state = "PRONTO"
            self._log("Arduino PRONTO (#READY).")

        elif msg.kind == "CUE_SENT":
            with self._diag_lock:
                self._diag.arduino_state = "Direct RS485 (CU attivato)"
            self._log(f"Direct RS485 comando CU inviato: {msg.raw_line}")

        else:
            self._log(f"Controllo dispositivo: {msg.raw_line}")

    def _handle_connection_state_event(self, ev: ConnectionStateEvent) -> None:
        self._state.set_connection_state(ev.state, ev.detail)
        self._bump_rev(conn=True, diag=True)
        with self._diag_lock:
            self._diag.connection_state = ev.state
            if ev.state == ConnectionState.DISCONNECTED:
                self._diag.arduino_state = "DISCONNESSO"
            elif ev.state == ConnectionState.ERROR:
                self._diag.arduino_state = "ERRORE"
        self._log(f"Stato connessione -> {ev.state.value}: {ev.detail}")

        if ev.state in (ConnectionState.DISCONNECTED, ConnectionState.ERROR):
            if self._session_manager.is_recording:
                with self._diag_lock:
                    self._diag.interruptions_count += 1
                self._record_fault(
                    "CONNECTION_LOST",
                    "DataSource",
                    ev.detail,
                    FaultSeverity.RECOVERABLE,
                    recovery_status="SESSION_INTERRUPTED",
                )
                self._notify_campaign_interruption(f"DISCONNECTED ({ev.detail})")
                self._session_manager.stop_session(
                    reason=f"DISCONNECTED ({ev.detail})",
                    interrupted=True,
                    effective_poll_hz=self.get_diagnostics().effective_rate_hz,
                )
                self._state.set_session_state(self._session_manager.state)
                self._alert(
                    "Disconnessione durante la misurazione",
                    f"La sessione è stata finalizzata (INTERRUPTED): {ev.detail}",
                )

    def _handle_source_error_event(self, ev: SourceErrorEvent) -> None:
        with self._diag_lock:
            self._diag.last_error_message = f"{ev.code}: {ev.message}"
            if ev.code == "NON_ASCII":
                self._diag.non_ascii_errors += 1
            elif ev.code in ("MALFORMED_CSV", "LINE_TOO_LONG", "FRAME_ERROR"):
                self._diag.frame_errors += 1
        self._record_fault(
            ev.code,
            "DataSource",
            ev.message,
            FaultSeverity.CRITICAL if ev.fatal else FaultSeverity.WARNING,
        )
        self._log(f"Errore sorgente [{ev.code}]: {ev.message}")

        if ev.code == "DISCONNECTED" and self._state.source_type.is_hardware:
            port = str(self._state.device_info_snapshot().get("com_port", "") or "")
            if port:
                self._reconnect_manager.on_unexpected_disconnect(port, reason=ev.message)

        if ev.fatal and self._session_manager.is_recording:
            self._notify_campaign_interruption(f"SOURCE_ERROR: {ev.code}")
            self._session_manager.stop_session(
                reason=f"SOURCE_ERROR: {ev.code}",
                interrupted=True,
                effective_poll_hz=self.get_diagnostics().effective_rate_hz,
            )
            self._state.set_session_state(self._session_manager.state)
            self._alert("Errore connessione", ev.message)

    def _handle_lookup_row(self, row: LookupRow) -> None:
        if self._on_lookup_row is not None:
            self._on_lookup_row(row)

    def _handle_storage_error(self, session_id: str, exc: Exception) -> None:
        self._state.set_session_state(SessionState.STORAGE_ERROR)
        with self._diag_lock:
            self._diag.storage_state = f"ERRORE STORAGE: {exc}"
            self._diag.last_error_message = f"STORAGE_ERROR: {exc}"
        self._log(f"ERRORE STORAGE sessione {session_id}: {exc}")
        self._alert(
            "Errore salvataggio su disco",
            f"La registrazione della sessione {session_id} è stata arrestata: {exc}",
        )

    def _handle_storage_queue_overflow(self) -> None:
        self._state.set_session_state(SessionState.INTERRUPTED)
        with self._diag_lock:
            self._diag.storage_state = "CODA STORAGE SATURA"
            self._diag.last_error_message = "STORAGE_QUEUE_OVERFLOW"
        self._log("ERRORE: coda persistenza SQLite satura; sessione interrotta.")
        self._alert(
            "Saturazione coda storage",
            "La coda di scrittura su disco si è saturata. La sessione è stata interrotta in sicurezza.",
        )

    def _compute_rate_hz_locked(self, now_ns: int) -> float:
        if len(self._rate_timestamps_ns) < 2:
            return 0.0
        # If no sample for > 3 seconds, rate drops to 0
        if (now_ns - self._rate_timestamps_ns[-1]) > 3_000_000_000:
            return 0.0
        span_s = (self._rate_timestamps_ns[-1] - self._rate_timestamps_ns[0]) / 1_000_000_000.0
        if span_s <= 0.0:
            return 0.0
        return round((len(self._rate_timestamps_ns) - 1) / span_s, 2)

    def _reset_live_diagnostics(self) -> None:
        with self._diag_lock:
            self._diag = DiagnosticsSnapshot(
                sample_queue_maxsize=self._event_queue.maxsize,
                storage_queue_maxsize=self._config.acquisition.storage_queue_maxsize,
            )
            self._rate_timestamps_ns.clear()
            self._jitter_ms_window.clear()
            self._last_rx_ns_for_jitter = None
            self._last_sample_key = None
            self._consecutive_errors = 0
        self._bump_rev(conn=True, diag=True)

    def _clear_event_queue(self) -> None:
        while True:
            try:
                self._event_queue.get_nowait()
            except queue.Empty:
                break

    def _log(self, msg: str) -> None:
        logger.info(msg)
        if self._on_log_message is not None:
            try:
                self._on_log_message(msg)
            except Exception:
                pass

    def _alert(self, title: str, message: str) -> None:
        if self._on_session_alert is not None:
            try:
                self._on_session_alert(title, message)
            except Exception:
                pass
