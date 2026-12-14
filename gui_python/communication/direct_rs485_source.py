"""Direct USB-RS485 (DSD TECH) PySerial DataSource for FT Technologies FT702LT.

Replicates functionally the direct RS485 Continuous Update / NMEA MWV acquisition
without Arduino, without LabVIEW runtime, and without TCP/IP bridges, feeding
directly into the existing V1.2.1 DAQ Core (`AcquisitionController` -> SQLite).
"""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from typing import Any, Callable, Optional

import serial

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.data_source import DataSource
from gui_python.communication.ft702lt_direct_protocol import (
    CU_MIN_INTERVAL_S,
    FT702LTStreamFramingBuffer,
    MAX_DIRECT_FRAME_BYTES,
    MAX_DIRECT_RX_BUFFER_BYTES,
    build_ft702lt_cue_command,
    effective_cu_interval_seconds,
    parse_ft702lt_direct_frame,
)
from gui_python.communication.port_manager import PortManager
from gui_python.core.clock import Clock, SystemClock, format_utc_iso
from gui_python.core.events import (
    ConnectionStateEvent,
    ControlEvent,
    SampleEvent,
    SourceErrorEvent,
)
from gui_python.core.models import ConnectionState, ControlMessage, DataSourceType


logger = logging.getLogger(__name__)

VALID_RS485_BAUD_RATES: tuple[int, ...] = (9600, 19200, 38400)


class DirectRS485DataSource(DataSource):
    """Non-blocking PySerial acquisition worker for FT702LT via DSD TECH USB-RS485.

    Operating modes:
    - Passive listening (`enable_cu=False`, default): opens COM port without writing
      any configuration commands and parses incoming NMEA MWV (or Polar WVP) stream.
    - Explicit Continuous Update activation (`enable_cu=True`): transmits the
      documented `$aa,CUEsssss*xx\\r\\n` command once upon connection using multiples
      of 0.2 s, then receives continuous frames without sending WV? polling queries.

    Guarantees:
    - Never runs on the GUI thread.
    - Never simulates Arduino timestamps (`arduino_ms = None`, `arduino_unwrapped_ms = None`).
    - Never modifies sensor baud rate or persistent settings automatically.
    - Never falls back to simulated data on port errors or timeouts.
    - Enforces bounded RX framing buffer and bounded output queue.
    """

    def __init__(
        self,
        port: str,
        baud_rate: int = 19200,
        *,
        event_queue: "queue.Queue[object]",
        enable_cu: bool = False,
        acquisition_interval_s: float = CU_MIN_INTERVAL_S,
        listener_id: str = "01",
        talker_id: str = "WI",
        use_real_checksum: bool = True,
        allow_polar_wvp: bool = True,
        clock: Optional[Clock] = None,
        read_timeout_s: Optional[float] = None,
        sensor_timeout_s: Optional[float] = None,
        read_chunk_bytes: int = 64,
        direction_offset_deg: float = 0.0,
        calm_threshold_mps: float = 0.0,
        on_queue_overflow: Optional[Callable[[], None]] = None,
        serial_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._port = port
        self._baud_rate = int(baud_rate)
        self._event_queue = event_queue
        self._enable_cu = bool(enable_cu)
        self._acquisition_interval_s = effective_cu_interval_seconds(acquisition_interval_s)
        self._listener_id = str(listener_id)
        self._talker_id = str(talker_id)
        self._use_real_checksum = bool(use_real_checksum)
        self._allow_polar_wvp = bool(allow_polar_wvp)
        self._clock: Clock = clock or SystemClock()

        # Short serial read timeout keeps stop() responsive; sensor silence timeout is tracked separately
        self._read_timeout_s = (
            float(read_timeout_s)
            if read_timeout_s is not None
            else min(0.1, max(0.02, self._acquisition_interval_s / 4.0))
        )
        self._sensor_timeout_s = (
            float(sensor_timeout_s)
            if sensor_timeout_s is not None
            else max(2.0, self._acquisition_interval_s * 3.0)
        )
        self._read_chunk_bytes = max(1, min(256, int(read_chunk_bytes)))
        self._direction_offset_deg = float(direction_offset_deg)
        self._calm_threshold_mps = float(calm_threshold_mps)
        self._on_queue_overflow = on_queue_overflow
        self._serial_factory = serial_factory or serial.Serial

        self._connection_id = uuid.uuid4().hex[:8]
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._serial_lock = threading.Lock()
        self._ser: Any = None
        self._offset_lock = threading.Lock()
        self._seq_id = 0
        self._cu_command_sent: Optional[str] = None

    @property
    def source_type(self) -> DataSourceType:
        return DataSourceType.DIRECT_RS485

    @property
    def connection_id(self) -> str:
        return self._connection_id

    @property
    def port_label(self) -> str:
        return self._port

    @property
    def baud_rate(self) -> int:
        return self._baud_rate

    @property
    def rs485_baud(self) -> int:
        return self._baud_rate

    @property
    def acquisition_interval_s(self) -> float:
        return self._acquisition_interval_s

    @property
    def nominal_poll_ms(self) -> int:
        return int(round(self._acquisition_interval_s * 1000.0))

    @property
    def nominal_rate_hz(self) -> float:
        return round(1.0 / self._acquisition_interval_s, 4) if self._acquisition_interval_s > 0 else 0.0

    @property
    def enable_cu(self) -> bool:
        return self._enable_cu

    @property
    def listener_id(self) -> str:
        return self._listener_id

    @property
    def talker_id(self) -> str:
        return self._talker_id

    @property
    def cu_command_sent(self) -> Optional[str]:
        return self._cu_command_sent

    def set_direction_offset(self, offset_deg: float) -> None:
        with self._offset_lock:
            self._direction_offset_deg = float(offset_deg) % 360.0

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running():
            return
        self._stop_event.clear()
        self._seq_id = 0
        self._cu_command_sent = None
        self._thread = threading.Thread(
            target=self._run,
            name=f"DirectRS485Worker-{self._port}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_s: float = 3.0) -> None:
        self._stop_event.set()
        with self._serial_lock:
            if self._ser is not None:
                try:
                    self._ser.close()
                except Exception:
                    pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)
        self._thread = None

    def send_command(self, command: str) -> bool:
        """Diagnostic pass-through is disabled in Direct RS485 Continuous Update mode."""
        return False

    def _emit(self, event: object) -> None:
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            logger.error("Event queue overflow in DirectRS485DataSource")
            if self._on_queue_overflow is not None:
                self._on_queue_overflow()

    def _run(self) -> None:
        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.CONNECTING,
                detail=f"Apertura Direct USB-RS485 {self._port} ({self._baud_rate} baud, 8N1)...",
                source=DataSourceType.DIRECT_RS485,
            )
        )

        # Verify port exists when using real PySerial
        if self._serial_factory is serial.Serial and not PortManager.port_exists(self._port):
            self._emit(
                SourceErrorEvent(
                    code="PORT_NOT_FOUND",
                    message=(
                        f"Porta RS485 {self._port} inesistente o convertitore scollegato. "
                        "Aggiornare l'elenco porte."
                    ),
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Porta {self._port} non trovata",
                    source=DataSourceType.DIRECT_RS485,
                )
            )
            return

        try:
            ser = self._serial_factory(
                port=self._port,
                baudrate=self._baud_rate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=self._read_timeout_s,
                write_timeout=1.0,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
            )
        except PermissionError as exc:
            self._emit(
                SourceErrorEvent(
                    code="PORT_BUSY",
                    message=(
                        f"Porta {self._port} occupata (verificare che LabVIEW o altri tool "
                        f"non la stiano usando): {exc}"
                    ),
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Porta {self._port} occupata",
                    source=DataSourceType.DIRECT_RS485,
                )
            )
            return
        except serial.SerialException as exc:
            msg = str(exc)
            code = (
                "PORT_BUSY"
                if ("Access" in msg or "Permission" in msg or "busy" in msg.lower())
                else "PORT_OPEN_ERROR"
            )
            self._emit(
                SourceErrorEvent(
                    code=code,
                    message=f"Impossibile aprire la porta RS485 {self._port}: {exc}",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Errore apertura {self._port}",
                    source=DataSourceType.DIRECT_RS485,
                )
            )
            return
        except Exception as exc:
            self._emit(
                SourceErrorEvent(
                    code="PORT_OPEN_ERROR",
                    message=f"Errore imprevisto apertura RS485 {self._port}: {exc}",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail="Errore connessione RS485",
                    source=DataSourceType.DIRECT_RS485,
                )
            )
            return

        with self._serial_lock:
            self._ser = ser

        if self._stop_event.is_set():
            self._close_serial()
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.DISCONNECTED,
                    detail="Connessione RS485 annullata",
                    source=DataSourceType.DIRECT_RS485,
                )
            )
            return

        # Optional explicit Continuous Update activation (ONLY when explicitly enabled by user)
        if self._enable_cu:
            try:
                cmd = build_ft702lt_cue_command(
                    interval_s=self._acquisition_interval_s,
                    listener_id=self._listener_id,
                    use_real_checksum=self._use_real_checksum,
                )
                ser.write(cmd.encode("ascii"))
                ser.flush()
                self._cu_command_sent = cmd
                now_ns = self._clock.monotonic_ns()
                now_utc = format_utc_iso(self._clock.utc_now())
                self._emit(
                    ControlEvent(
                        message=ControlMessage(
                            kind="CUE_SENT",
                            params={
                                "cmd": cmd.strip(),
                                "interval_s": f"{self._acquisition_interval_s:g}",
                                "baud": str(self._baud_rate),
                            },
                            raw_line=cmd.strip(),
                            received_monotonic_ns=now_ns,
                            received_timestamp_utc=now_utc,
                        )
                    )
                )
                wait_detail = (
                    f"Direct RS485 {self._port} ({self._baud_rate} baud): "
                    f"inviato {cmd.strip()}, attesa stream FT702LT..."
                )
            except (serial.SerialException, OSError, ValueError) as exc:
                self._emit(
                    SourceErrorEvent(
                        code="CUE_WRITE_ERROR",
                        message=f"Impossibile inviare comando CUE su {self._port}: {exc}",
                        fatal=True,
                    )
                )
                self._emit(
                    ConnectionStateEvent(
                        state=ConnectionState.ERROR,
                        detail="Errore invio comando CUE",
                        source=DataSourceType.DIRECT_RS485,
                    )
                )
                self._close_serial()
                return
        else:
            wait_detail = (
                f"Direct RS485 {self._port} ({self._baud_rate} baud): "
                "ascolto passivo stream FT702LT..."
            )

        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.WAITING_SENSOR,
                detail=wait_detail,
                source=DataSourceType.DIRECT_RS485,
            )
        )

        framer = FT702LTStreamFramingBuffer(
            max_frame_bytes=MAX_DIRECT_FRAME_BYTES,
            max_buffer_bytes=MAX_DIRECT_RX_BUFFER_BYTES,
        )
        last_activity_ns = self._clock.monotonic_ns()

        try:
            while not self._stop_event.is_set():
                try:
                    waiting = int(getattr(ser, "in_waiting", 0) or 0)
                    to_read = max(1, min(waiting, self._read_chunk_bytes)) if waiting > 0 else self._read_chunk_bytes
                    chunk = ser.read(to_read)
                except (serial.SerialException, OSError) as exc:
                    if self._stop_event.is_set():
                        break
                    self._emit(
                        SourceErrorEvent(
                            code="DISCONNECTED",
                            message=f"Convertitore USB-RS485 scollegato o errore seriale su {self._port}: {exc}",
                            fatal=True,
                        )
                    )
                    self._emit(
                        ConnectionStateEvent(
                            state=ConnectionState.DISCONNECTED,
                            detail="Convertitore RS485 scollegato",
                            source=DataSourceType.DIRECT_RS485,
                        )
                    )
                    return

                now_ns = self._clock.monotonic_ns()
                if not chunk:
                    elapsed_s = (now_ns - last_activity_ns) / 1_000_000_000.0
                    if elapsed_s >= self._sensor_timeout_s:
                        last_activity_ns = now_ns
                        rx_utc = format_utc_iso(self._clock.utc_now())
                        self._seq_id += 1
                        timeout_sample = build_validated_sample(
                            sequence_id=self._seq_id,
                            connection_id=self._connection_id,
                            arduino_ms=None,
                            arduino_unwrapped_ms=None,
                            received_monotonic_ns=now_ns,
                            received_timestamp_utc=rx_utc,
                            wind_speed_mps=None,
                            wind_dir_raw_deg=None,
                            sensor_status="TIMEOUT",
                            checksum_ok=None,
                            source=DataSourceType.DIRECT_RS485,
                            valid_sensor_statuses=("A",),
                        )
                        self._emit(
                            SampleEvent(
                                sample=timeout_sample,
                                raw_line="",
                                arduino_reset_detected=False,
                            )
                        )
                    continue

                extracted = framer.feed(chunk)
                for item in extracted:
                    rx_ns = self._clock.monotonic_ns()
                    rx_utc = format_utc_iso(self._clock.utc_now())
                    last_activity_ns = rx_ns

                    if item.error_code is not None:
                        self._emit(
                            SourceErrorEvent(
                                code=item.error_code,
                                message=item.error_detail,
                                fatal=False,
                                raw_line=item.raw_preview,
                            )
                        )
                        continue

                    if item.frame_text is None:
                        continue

                    parsed = parse_ft702lt_direct_frame(
                        item.frame_text,
                        expected_talker_id=self._talker_id,
                        allow_polar_wvp=self._allow_polar_wvp,
                    )

                    self._seq_id += 1
                    with self._offset_lock:
                        offset_deg = self._direction_offset_deg

                    sample = build_validated_sample(
                        sequence_id=self._seq_id,
                        connection_id=self._connection_id,
                        arduino_ms=None,
                        arduino_unwrapped_ms=None,
                        received_monotonic_ns=rx_ns,
                        received_timestamp_utc=rx_utc,
                        wind_speed_mps=parsed.wind_speed_mps,
                        wind_dir_raw_deg=parsed.wind_dir_deg,
                        sensor_status=parsed.sensor_status,
                        checksum_ok=parsed.checksum_ok,
                        source=DataSourceType.DIRECT_RS485,
                        direction_offset_deg=offset_deg,
                        calm_threshold_mps=self._calm_threshold_mps,
                        valid_sensor_statuses=parsed.valid_sensor_statuses,
                    )
                    self._emit(
                        SampleEvent(
                            sample=sample,
                            raw_line=parsed.raw_frame,
                            arduino_reset_detected=False,
                        )
                    )
        finally:
            self._close_serial()
            if self._stop_event.is_set():
                self._emit(
                    ConnectionStateEvent(
                        state=ConnectionState.DISCONNECTED,
                        detail="Disconnesso",
                        source=DataSourceType.DIRECT_RS485,
                    )
                )

    def _close_serial(self) -> None:
        with self._serial_lock:
            if self._ser is not None:
                try:
                    self._ser.close()
                except Exception:
                    pass
                self._ser = None
