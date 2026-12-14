"""Central thread-safe DAQ coordinator between DataSources, RAM buffers, and GUI (V1.3)."""

from __future__ import annotations

from collections import deque
import logging
import queue
import threading
from typing import Callable, Optional

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.acquisition.measurement_period import (
    MeasurementPeriodManager,
    PeriodCounters,
)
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
    QualityCode,
    RevisionSnapshot,
    SamplingMode,
    SessionState,
    StatisticsSource,
    WindSample,
)


logger = logging.getLogger(__name__)


class AcquisitionController:
    """Thread-safe RAM-only orchestrator between DataSource workers, buffers, and GUI.

    Concurrency architecture (3 threads total):
    - Thread 1 (GUI): PySide6 main thread reads snapshots via Zero-Work revisions.
    - Thread 2 (DataSource worker): DirectRS485 / Simulated / temporary Arduino worker
      pushes events into bounded `_event_queue`.
    - Thread 3 (Dispatcher): `_dispatch_loop` consumes events, updates `AcquisitionBuffer`,
      `MeasurementPeriodManager`, and essential diagnostics without ever blocking the GUI.
    """

    def __init__(
        self,
        config: AppConfig,
        *,
        clock: Optional[Clock] = None,
        on_log: Optional[Callable[[str], None]] = None,
        on_alert: Optional[Callable[[str, str], None]] = None,
        on_lookup_row: Optional[Callable[[LookupRow], None]] = None,
    ) -> None:
        self._config = config
        self._clock: Clock = clock or SystemClock()
        self._on_log = on_log
        self._on_alert = on_alert
        self._on_lookup_row = on_lookup_row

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
        self._period_manager = MeasurementPeriodManager(
            config=config,
            clock=self._clock,
            on_lookup_row=self._handle_lookup_row,
        )

        self._event_queue: "queue.Queue[object]" = queue.Queue(
            maxsize=config.acquisition.sample_queue_maxsize
        )
        self._source_lock = threading.RLock()
        self._source: Optional[DataSource] = None

        self._diag_lock = threading.Lock()
        self._diag = DiagnosticsSnapshot(
            sample_queue_maxsize=config.acquisition.sample_queue_maxsize,
        )
        self._rate_timestamps_ns: deque[int] = deque(maxlen=100)
        self._jitter_ms_window: deque[float] = deque(maxlen=200)
        self._last_rx_ns_for_jitter: Optional[int] = None
        self._last_sample_key: Optional[tuple[str, int, Optional[int]]] = None
        self._consecutive_errors = 0
        self._last_log_throttle_ns: dict[str, int] = {}

        # Independent revision counters for Zero-Work selective GUI rendering
        self._rev_lock = threading.Lock()
        self._acq_rev = 0
        self._conn_rev = 0
        self._diag_rev = 0

        self._stop_dispatch = threading.Event()
        self._dispatch_thread: Optional[threading.Thread] = None
        self._start_dispatcher()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def app_state(self) -> ApplicationState:
        return self._state

    @property
    def live_buffer(self) -> AcquisitionBuffer:
        return self._live_buffer

    @property
    def period_manager(self) -> MeasurementPeriodManager:
        return self._period_manager

    @property
    def event_queue(self) -> "queue.Queue[object]":
        return self._event_queue

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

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
        """Safe full shutdown: stops active period, stops source, releases RAM, joins threads."""
        self.stop_connection()
        self._stop_dispatch.set()
        if self._dispatch_thread is not None and self._dispatch_thread.is_alive():
            self._dispatch_thread.join(timeout=3.0)
        self._dispatch_thread = None

    def connect_source(self, source: DataSource) -> None:
        """Attach and start a hardware DataSource (Direct USB-RS485 or temporary legacy Arduino)."""
        with self._source_lock:
            if self._source is not None and self._source.is_running():
                self.stop_connection()

            self._clear_event_queue()
            self._live_buffer.clear()
            self._state.clear_live_samples()
            self._reset_live_diagnostics()

            self._source = source
            self._state.set_source_type(source.source_type)

            if source.source_type == DataSourceType.DIRECT_RS485:
                baud = int(getattr(source, "rs485_baud", self._config.serial.rs485_baud))
                poll_ms = int(getattr(source, "nominal_poll_ms", self._config.serial.poll_interval_ms))
                listener = str(getattr(source, "listener_id", self._config.serial.listener_id))
                talker = str(getattr(source, "talker_id", self._config.serial.talker_id))
            else:
                baud = self._config.serial.usb_baud
                rate_hz = float(getattr(source, "nominal_rate_hz", 5.0))
                poll_ms = int(round(1000.0 / max(0.1, rate_hz)))
                listener = self._config.serial.listener_id
                talker = self._config.serial.talker_id

            self._state.update_device_info(
                rs485_baud=baud,
                nominal_poll_ms=poll_ms,
                listener_id=listener,
                talker_id=talker,
                com_port=source.port_label,
            )
            with self._diag_lock:
                self._diag.com_port = source.port_label
                self._diag.baud_rate = baud
                self._diag.nominal_rate_hz = round(1000.0 / max(1, poll_ms), 2)

            self._state.set_connection_state(
                ConnectionState.CONNECTING,
                f"Connessione a {source.port_label}...",
            )
            source.set_direction_offset(self._state.direction_offset_deg)
            source.start()
            self._bump_rev(conn=True, diag=True)
            self._log(f"Avviata sorgente {source.source_type.value} ({source.port_label})")

    def stop_connection(self) -> None:
        """Stop active measurement period, stop source worker, and close COM port cleanly."""
        if self._period_manager.is_recording:
            self.stop_measurement(reason="CONNECTION_STOPPED")

        with self._source_lock:
            source = self._source
            self._source = None

        if source is not None:
            self._state.set_connection_state(ConnectionState.STOPPING, "Arresto sorgente...")
            source.stop(timeout_s=3.0)
            self._clear_event_queue()
            self._log(f"Sorgente arrestata ({source.port_label})")

        self._state.set_connection_state(ConnectionState.DISCONNECTED, "Disconnesso")
        with self._diag_lock:
            self._diag.connection_state = ConnectionState.DISCONNECTED
            self._diag.source_state = "DISCONNESSO"
            self._diag.effective_rate_hz = 0.0
            self._rate_timestamps_ns.clear()
        self._bump_rev(conn=True, diag=True)

    def is_connected_and_operational(self) -> bool:
        return self._state.connection_state in (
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
        """Send read-only command to temporary Arduino source (disabled during active period)."""
        if self._period_manager.is_recording:
            return False
        with self._source_lock:
            if self._source is None or not self._source.is_running():
                return False
            ok = self._source.send_command(command)
            if ok:
                self._log(f"Inviato comando diagnostico: {command}")
            return ok

    # ------------------------------------------------------------------
    # Temporary Measurement Period Control (RAM-only)
    # ------------------------------------------------------------------

    def start_measurement(
        self,
        *,
        sampling_period_s: float,
        sampling_mode: SamplingMode,
    ) -> str:
        if not self.is_connected_and_operational():
            raise RuntimeError(
                "Impossibile avviare la misurazione: nessuna sorgente attiva connessa."
            )
        if self._period_manager.is_recording:
            raise RuntimeError("Una misurazione è già in corso.")

        self._state.set_sampling_period_s(sampling_period_s)
        self._state.set_sampling_mode(sampling_mode)

        period_id = self._period_manager.start_period(
            sampling_period_s=sampling_period_s,
            sampling_mode=sampling_mode,
            source=self._state.source_type,
        )
        self._state.set_session_state(SessionState.RECORDING)
        self._bump_rev(diag=True)
        self._log(
            f"Avviato periodo {period_id} — Ts={sampling_period_s:g} s, modalità={sampling_mode.value} (RAM)"
        )
        return period_id

    def stop_measurement(self, reason: str = "USER_STOP") -> PeriodCounters:
        counters = self._period_manager.stop_period(reason=reason, interrupted=False)
        self._state.set_session_state(self._period_manager.state)
        self._bump_rev(diag=True)
        self._log(
            f"Periodo terminato ({reason}): {counters.n_lookup_rows} righe LUT generate "
            f"({counters.n_lookup_in_ram} in RAM), {counters.n_raw_samples} campioni grezzi."
        )
        return counters

    def reset_measurement_period(self) -> None:
        self._period_manager.reset_period()
        self._state.set_session_state(SessionState.IDLE)
        self._bump_rev(diag=True)
        self._log("Periodo di misurazione azzerato (buffer LUT e statistiche resettati).")

    def notify_sample_queue_overflow(self) -> None:
        with self._diag_lock:
            self._diag.dropped_samples += 1
            self._diag.last_error_message = "SAMPLE_QUEUE_OVERFLOW: coda eventi satura"
        if self._period_manager.is_recording:
            with self._diag_lock:
                self._diag.interruptions_count += 1
            self._period_manager.stop_period(
                reason="SAMPLE_QUEUE_OVERFLOW",
                interrupted=True,
            )
            self._state.set_session_state(self._period_manager.state)
            self._alert(
                "Overflow coda acquisizione",
                "Il periodo di misurazione è stato arrestato (INTERRUPTED) per evitare perdite silenziose.",
            )
        self._bump_rev(diag=True)
        self._log_throttled("SAMPLE_QUEUE_OVERFLOW", "ATTENZIONE: overflow coda campioni!")

    # ------------------------------------------------------------------
    # Thread-Safe Snapshots & Zero-Work Revisions
    # ------------------------------------------------------------------

    def get_revisions(self) -> RevisionSnapshot:
        with self._rev_lock:
            return RevisionSnapshot(
                acquisition_rev=self._acq_rev,
                buffer_rev=self._live_buffer.revision,
                connection_rev=self._conn_rev,
                period_rev=self._period_manager.period_rev,
                lut_rev=self._period_manager.lut_rev,
                stats_rev=self._period_manager.stats_rev,
                diagnostics_rev=self._diag_rev,
            )

    def get_diagnostics(self) -> DiagnosticsSnapshot:
        now_ns = self._clock.monotonic_ns()
        last_valid = self._state.last_valid_sample
        conn_st = self._state.connection_state

        is_stale = False
        age_s: Optional[float] = None
        if last_valid is not None:
            age_s = max(0.0, (now_ns - last_valid.received_monotonic_ns) / 1_000_000_000.0)
            if conn_st in (ConnectionState.LIVE, ConnectionState.DEGRADED):
                is_stale = age_s > self._config.acquisition.stale_timeout_s

        src_missed = 0
        with self._source_lock:
            if self._source is not None:
                src_missed = int(getattr(self._source, "missed_deadlines", 0))

        with self._diag_lock:
            rate = self._compute_rate_locked()
            qsz = self._event_queue.qsize()
            if qsz > self._diag.sample_queue_hwm:
                self._diag.sample_queue_hwm = qsz
            jitter_avg = (
                round(sum(self._jitter_ms_window) / len(self._jitter_ms_window), 2)
                if self._jitter_ms_window
                else 0.0
            )
            jitter_max = round(max(self._jitter_ms_window), 2) if self._jitter_ms_window else 0.0

            return DiagnosticsSnapshot(
                total_queries=self._diag.total_queries,
                valid_responses=self._diag.valid_responses,
                invalid_responses=self._diag.invalid_responses,
                timeouts=self._diag.timeouts,
                checksum_errors=self._diag.checksum_errors,
                frame_errors=self._diag.frame_errors,
                sensor_errors=self._diag.sensor_errors,
                range_errors=self._diag.range_errors,
                format_errors=self._diag.format_errors,
                talker_id_errors=self._diag.talker_id_errors,
                non_ascii_errors=self._diag.non_ascii_errors,
                arduino_resets=self._diag.arduino_resets,
                com_port=self._diag.com_port,
                baud_rate=self._diag.baud_rate,
                nominal_rate_hz=self._diag.nominal_rate_hz,
                effective_rate_hz=rate,
                last_raw_message=self._diag.last_raw_message,
                last_error_message=self._diag.last_error_message,
                connection_state=conn_st,
                source_state=self._diag.source_state,
                sample_queue_size=qsz,
                sample_queue_maxsize=self._event_queue.maxsize,
                sample_queue_hwm=self._diag.sample_queue_hwm,
                dropped_samples=self._diag.dropped_samples,
                missed_deadlines=max(self._diag.missed_deadlines, src_missed),
                duplicate_samples=self._diag.duplicate_samples,
                jitter_ms_avg=jitter_avg,
                jitter_ms_max=jitter_max,
                is_stale=is_stale,
                last_valid_age_s=age_s,
                interruptions_count=self._diag.interruptions_count,
            )

    def get_period_counters(self) -> PeriodCounters:
        return self._period_manager.get_counters()

    def get_period_statistics(
        self, basis: StatisticsSource = StatisticsSource.RAW_VALID
    ) -> WindStatistics:
        return self._period_manager.get_statistics(basis=basis)

    # ------------------------------------------------------------------
    # Internal Event Dispatcher
    # ------------------------------------------------------------------

    def _dispatch_loop(self) -> None:
        while not self._stop_dispatch.is_set():
            timeout_s = 0.05 if self._period_manager.is_recording else 0.5
            try:
                ev = self._event_queue.get(timeout=timeout_s)
                self._process_event(ev)
            except queue.Empty:
                pass
            except Exception as exc:
                logger.exception("Unhandled error in AcquisitionController loop: %s", exc)
                self._log_throttled("DISPATCH_ERR", f"Errore interno dispatcher: {exc}")

            if self._period_manager.is_recording:
                self._period_manager.tick()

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

        # Temporary Arduino reset handling (pending FA05 physical gate)
        if ev.arduino_reset_detected:
            with self._diag_lock:
                self._diag.arduino_resets += 1
                self._diag.interruptions_count += 1
                self._diag.last_error_message = "ARDUINO_RESET rilevato"
            self._log("ATTENZIONE: rilevato reset inatteso di Arduino.")
            if self._period_manager.is_recording:
                self._period_manager.stop_period(reason="ARDUINO_RESET", interrupted=True)
                self._state.set_session_state(self._period_manager.state)
                self._alert(
                    "Reset Arduino rilevato",
                    "Il periodo attivo è stato arrestato (INTERRUPTED) a seguito di un reset di Arduino.",
                )

        # Duplicate guard: identical consecutive physical values with distinct sequence_id are ALWAYS valid!
        with self._diag_lock:
            dup_key = (
                sample.connection_id,
                int(sample.sequence_id),
                None if sample.arduino_unwrapped_ms is None else int(sample.arduino_unwrapped_ms),
            )
            if self._last_sample_key == dup_key:
                self._diag.duplicate_samples += 1
                self._bump_rev(diag=True)
                return
            self._last_sample_key = dup_key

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
                self._diag.source_state = (
                    "LIVE (Direct RS485)"
                    if sample.source == DataSourceType.DIRECT_RS485
                    else "LIVE (Arduino legacy)"
                )
                if prev_st != ConnectionState.LIVE:
                    self._bump_rev(conn=True)
            else:
                self._diag.invalid_responses += 1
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

        if self._period_manager.is_recording:
            self._period_manager.ingest_sample(sample)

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

        if msg.kind == "CUE_SENT":
            with self._diag_lock:
                self._diag.source_state = "Direct RS485 (CU attivato)"
            self._log(f"Direct RS485 comando CU inviato: {msg.raw_line}")
        elif msg.kind in ("BOOT", "SENSOR_RESET"):
            with self._diag_lock:
                self._diag.source_state = (
                    f"RESET ({msg.params.get('reason', 'sensor')})"
                    if msg.kind == "SENSOR_RESET"
                    else f"BOOT ({msg.params.get('fw', 'arduino')})"
                )
            self._log(f"Discontinuità dispositivo ({msg.kind}): {msg.raw_line}")
            if self._period_manager.is_recording:
                reason_code = "SENSOR_RESET" if msg.kind == "SENSOR_RESET" else "ARDUINO_RESET"
                with self._diag_lock:
                    self._diag.arduino_resets += 1
                    self._diag.interruptions_count += 1
                    self._diag.last_error_message = f"{reason_code} ({msg.kind})"
                self._period_manager.stop_period(reason=reason_code, interrupted=True)
                self._state.set_session_state(self._period_manager.state)
                self._alert(
                    "Discontinuità sensore rilevata",
                    f"Ricevuto evento {msg.kind} durante la misurazione: periodo arrestato in sicurezza.",
                )
        elif msg.kind == "CONFIG":
            rs485 = int(msg.params["rs485_baud"]) if "rs485_baud" in msg.params else None
            poll = int(msg.params["poll_ms"]) if "poll_ms" in msg.params else None
            self._state.update_device_info(
                rs485_baud=rs485,
                nominal_poll_ms=poll,
                listener_id=msg.params.get("listener"),
                talker_id=msg.params.get("talker"),
            )
            self._log(f"Configurazione dispositivo: {msg.raw_line}")
        elif msg.kind == "READY":
            with self._diag_lock:
                self._diag.source_state = "PRONTO"
            self._log("Dispositivo PRONTO (#READY).")
        else:
            self._log(f"Controllo dispositivo: {msg.raw_line}")
        self._bump_rev(diag=True)

    def _handle_connection_state_event(self, ev: ConnectionStateEvent) -> None:
        self._state.set_connection_state(ev.state, ev.detail)
        with self._diag_lock:
            self._diag.connection_state = ev.state
            if ev.state == ConnectionState.DISCONNECTED:
                self._diag.source_state = "DISCONNESSO"
                self._diag.effective_rate_hz = 0.0
                self._rate_timestamps_ns.clear()
            elif ev.state == ConnectionState.ERROR:
                self._diag.source_state = "ERRORE"
        self._bump_rev(conn=True, diag=True)
        self._log(f"Stato connessione -> {ev.state.value}: {ev.detail}")

        if ev.state in (ConnectionState.DISCONNECTED, ConnectionState.ERROR):
            if self._period_manager.is_recording:
                with self._diag_lock:
                    self._diag.interruptions_count += 1
                self._period_manager.stop_period(
                    reason=f"DISCONNECTED ({ev.detail})",
                    interrupted=True,
                )
                self._state.set_session_state(self._period_manager.state)
                self._alert(
                    "Disconnessione durante la misurazione",
                    f"Il periodo di misurazione è stato arrestato (INTERRUPTED): {ev.detail}.\n"
                    "Ricollegare manualmente tramite il pulsante Connetti.",
                )

    def _handle_source_error_event(self, ev: SourceErrorEvent) -> None:
        with self._diag_lock:
            self._diag.last_error_message = f"{ev.code}: {ev.message}"
            if ev.code == "NON_ASCII":
                self._diag.non_ascii_errors += 1
            elif ev.code in ("MALFORMED_CSV", "LINE_TOO_LONG", "FRAME_ERROR"):
                self._diag.frame_errors += 1
        self._bump_rev(diag=True)
        self._log_throttled(ev.code, f"Errore sorgente [{ev.code}]: {ev.message}")

        if ev.fatal and self._period_manager.is_recording:
            with self._diag_lock:
                self._diag.interruptions_count += 1
            self._period_manager.stop_period(
                reason=f"SOURCE_ERROR: {ev.code}",
                interrupted=True,
            )
            self._state.set_session_state(self._period_manager.state)
            self._alert("Errore connessione", ev.message)

    def _handle_lookup_row(self, row: LookupRow) -> None:
        if self._on_lookup_row is not None:
            self._on_lookup_row(row)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _bump_rev(self, *, acq: bool = False, conn: bool = False, diag: bool = False) -> None:
        with self._rev_lock:
            if acq:
                self._acq_rev += 1
            if conn:
                self._conn_rev += 1
            if diag:
                self._diag_rev += 1

    def _compute_rate_locked(self) -> float:
        if len(self._rate_timestamps_ns) < 2:
            return 0.0
        dt_s = (self._rate_timestamps_ns[-1] - self._rate_timestamps_ns[0]) / 1_000_000_000.0
        if dt_s <= 0.0:
            return 0.0
        return round((len(self._rate_timestamps_ns) - 1) / dt_s, 2)

    def _reset_live_diagnostics(self) -> None:
        with self._diag_lock:
            self._diag = DiagnosticsSnapshot(
                sample_queue_maxsize=self._event_queue.maxsize,
            )
            self._rate_timestamps_ns.clear()
            self._jitter_ms_window.clear()
            self._last_rx_ns_for_jitter = None
            self._last_sample_key = None
            self._consecutive_errors = 0
            self._last_log_throttle_ns.clear()

    def _clear_event_queue(self) -> None:
        while True:
            try:
                self._event_queue.get_nowait()
            except queue.Empty:
                break

    def _log(self, message: str) -> None:
        logger.info(message)
        if self._on_log is not None:
            self._on_log(message)

    def _log_throttled(self, code: str, message: str, min_interval_s: float = 0.5) -> None:
        now_ns = self._clock.monotonic_ns()
        last_ns = self._last_log_throttle_ns.get(code, 0)
        if (now_ns - last_ns) < int(min_interval_s * 1_000_000_000):
            return
        self._last_log_throttle_ns[code] = now_ns
        self._log(message)

    def _alert(self, title: str, message: str) -> None:
        if self._on_alert is not None:
            self._on_alert(title, message)
