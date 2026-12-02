"""Central acquisition controller coordinating data sources, live buffer, sessions, and diagnostics."""

from __future__ import annotations

from collections import deque
import logging
from pathlib import Path
import queue
import threading
from typing import Callable, Optional

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.acquisition.session_manager import SessionManager, SessionSummaryCounters
from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.communication.data_source import DataSource
from gui_python.core.application_state import ApplicationState
from gui_python.core.clock import Clock, SystemClock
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
    DataSourceType,
    DiagnosticsSnapshot,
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
        self._consecutive_errors = 0
        self._sim_scenario: Optional[str] = None
        self._sim_seed: Optional[int] = None

        self._start_dispatcher()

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
            self._state.update_device_info(com_port=source.port_label)
            self._state.set_connection_state(
                ConnectionState.CONNECTING,
                f"Connessione a {source.port_label}...",
            )
            source.set_direction_offset(self._state.direction_offset_deg)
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
        with self._diag_lock:
            self._diag.storage_state = f"REGISTRAZIONE ({meta.session_id})"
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
        with self._diag_lock:
            self._diag.storage_state = f"COMPLETATA ({meta.session_id})" if meta else "INATTIVO"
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
        self._log("Periodo di misurazione resettato (i file delle sessioni salvate restano su disco).")

    def notify_sample_queue_overflow(self) -> None:
        """Called by DataSource when bounded event queue is saturated."""
        with self._diag_lock:
            self._diag.dropped_samples += 1
            self._diag.last_error_message = "QUEUE_OVERFLOW: coda campioni satura"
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

    def get_diagnostics(self) -> DiagnosticsSnapshot:
        now_ns = self._clock.monotonic_ns()
        last_valid = self._state.last_valid_sample
        stale_timeout = self._config.acquisition.stale_timeout_s

        age_s: Optional[float] = None
        is_stale = False
        if last_valid is not None:
            age_s = max(0.0, (now_ns - last_valid.received_monotonic_ns) / 1_000_000_000.0)
            if self._state.connection_state in (
                ConnectionState.LIVE,
                ConnectionState.DEGRADED,
                ConnectionState.WAITING_SENSOR,
            ):
                is_stale = age_s > stale_timeout

        with self._diag_lock:
            rate = self._compute_rate_hz_locked(now_ns)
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
                connection_state=self._state.connection_state,
                arduino_state=self._diag.arduino_state,
                storage_state=self._diag.storage_state,
                sample_queue_size=self._event_queue.qsize(),
                sample_queue_maxsize=self._event_queue.maxsize,
                storage_queue_size=self._session_manager.storage_queue_size,
                storage_queue_maxsize=self._config.acquisition.storage_queue_maxsize,
                dropped_samples=self._diag.dropped_samples,
                dropped_storage_items=self._session_manager.storage_dropped_items,
                timing_overruns=self._diag.timing_overruns,
                is_stale=is_stale,
                last_valid_age_s=age_s,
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
            try:
                ev = self._event_queue.get(timeout=0.05)
                self._process_event(ev)
            except queue.Empty:
                pass
            except Exception as exc:
                logger.exception("Unhandled error in AcquisitionController dispatch loop: %s", exc)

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

        self._state.record_sample(sample)
        self._live_buffer.append(sample)

        with self._diag_lock:
            self._diag.total_queries += 1
            self._diag.last_raw_message = ev.raw_line
            self._rate_timestamps_ns.append(sample.received_monotonic_ns)

            if sample.is_valid:
                self._diag.valid_responses += 1
                self._consecutive_errors = 0
                self._state.set_connection_state(ConnectionState.LIVE, "Acquisizione LIVE")
                self._diag.arduino_state = "ATTIVO"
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

        else:
            self._log(f"Controllo dispositivo: {msg.raw_line}")

    def _handle_connection_state_event(self, ev: ConnectionStateEvent) -> None:
        self._state.set_connection_state(ev.state, ev.detail)
        with self._diag_lock:
            self._diag.connection_state = ev.state
            if ev.state == ConnectionState.DISCONNECTED:
                self._diag.arduino_state = "DISCONNESSO"
            elif ev.state == ConnectionState.ERROR:
                self._diag.arduino_state = "ERRORE"
        self._log(f"Stato connessione -> {ev.state.value}: {ev.detail}")

        if ev.state in (ConnectionState.DISCONNECTED, ConnectionState.ERROR):
            if self._session_manager.is_recording:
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
            elif ev.code in ("MALFORMED_CSV", "LINE_TOO_LONG"):
                self._diag.frame_errors += 1
        self._log(f"Errore sorgente [{ev.code}]: {ev.message}")

        if ev.fatal and self._session_manager.is_recording:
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
            self._consecutive_errors = 0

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
