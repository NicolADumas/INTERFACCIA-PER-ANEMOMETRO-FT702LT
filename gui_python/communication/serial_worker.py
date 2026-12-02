"""Dedicated threaded PySerial acquisition worker for Arduino Uno R3 + FT702LT."""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from typing import Any, Callable, Optional

import serial

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.data_source import DataSource
from gui_python.communication.port_manager import PortManager
from gui_python.communication.serial_protocol import (
    MAX_LINE_BYTES,
    ParsedCsvRow,
    ParsedHeaderLine,
    ParsedProtocolError,
    SerialLineAssembler,
    parse_arduino_line,
)
from gui_python.core.clock import (
    ArduinoMillisUnwrapper,
    Clock,
    SystemClock,
    format_utc_iso,
)
from gui_python.core.events import (
    ConnectionStateEvent,
    ControlEvent,
    SampleEvent,
    SourceErrorEvent,
)
from gui_python.core.models import ConnectionState, ControlMessage, DataSourceType


logger = logging.getLogger(__name__)


class SerialDataSource(DataSource):
    """Non-blocking acquisition worker reading Arduino-PC CSV over USB serial.

    Handles:
    - Busy or missing COM ports with explicit error messages.
    - Arduino Uno auto-reset on DTR open, waiting non-blockingly for #READY.
    - Fragmented serial reads, non-ASCII bytes, overlong lines, repeated headers.
    - 32-bit millis() rollover vs unexpected Arduino reset detection.
    - Bounded output queue with explicit overflow tracking.
    """

    def __init__(
        self,
        port: str,
        baud_rate: int = 115200,
        *,
        event_queue: "queue.Queue[object]",
        clock: Optional[Clock] = None,
        ready_timeout_s: float = 5.0,
        read_timeout_s: float = 0.1,
        direction_offset_deg: float = 0.0,
        calm_threshold_mps: float = 0.0,
        on_queue_overflow: Optional[Callable[[], None]] = None,
        serial_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._port = port
        self._baud_rate = int(baud_rate)
        self._event_queue = event_queue
        self._clock: Clock = clock or SystemClock()
        self._ready_timeout_s = float(ready_timeout_s)
        self._read_timeout_s = float(read_timeout_s)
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
        self._unwrapper = ArduinoMillisUnwrapper()

    @property
    def source_type(self) -> DataSourceType:
        return DataSourceType.HARDWARE

    @property
    def connection_id(self) -> str:
        return self._connection_id

    @property
    def port_label(self) -> str:
        return self._port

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
        self._unwrapper.reset()
        self._thread = threading.Thread(
            target=self._run,
            name=f"SerialWorker-{self._port}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_s: float = 3.0) -> None:
        self._stop_event.set()
        # Close serial handle safely to unblock any pending read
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
        """Send a read-only diagnostic command (e.g. #PING, #INFO, #PROBE_BAUD)."""
        cmd = command.strip()
        if not cmd.startswith("#"):
            return False
        with self._serial_lock:
            if self._ser is None or not getattr(self._ser, "is_open", False):
                return False
            try:
                self._ser.write((cmd + "\n").encode("ascii"))
                self._ser.flush()
                return True
            except Exception as exc:
                logger.warning("Failed to send USB command %s: %s", cmd, exc)
                return False

    def _emit(self, event: object) -> None:
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            logger.error("Event queue overflow in SerialDataSource")
            if self._on_queue_overflow is not None:
                self._on_queue_overflow()

    def _run(self) -> None:
        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.CONNECTING,
                detail=f"Apertura porta {self._port} ({self._baud_rate} baud)...",
                source=DataSourceType.HARDWARE,
            )
        )

        # Check port availability when using real PySerial
        if self._serial_factory is serial.Serial and not PortManager.port_exists(self._port):
            self._emit(
                SourceErrorEvent(
                    code="PORT_NOT_FOUND",
                    message=f"Porta seriale {self._port} inesistente o scollegata. Aggiornare l'elenco porte.",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Porta {self._port} non trovata",
                    source=DataSourceType.HARDWARE,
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
            )
        except PermissionError as exc:
            self._emit(
                SourceErrorEvent(
                    code="PORT_BUSY",
                    message=f"Porta {self._port} occupata o permessi insufficienti: {exc}",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Porta {self._port} occupata",
                    source=DataSourceType.HARDWARE,
                )
            )
            return
        except serial.SerialException as exc:
            msg = str(exc)
            code = "PORT_BUSY" if ("Access" in msg or "Permission" in msg or "busy" in msg.lower()) else "PORT_OPEN_ERROR"
            self._emit(
                SourceErrorEvent(
                    code=code,
                    message=f"Impossibile aprire la porta {self._port}: {exc}",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail=f"Errore apertura {self._port}",
                    source=DataSourceType.HARDWARE,
                )
            )
            return
        except Exception as exc:
            self._emit(
                SourceErrorEvent(
                    code="PORT_OPEN_ERROR",
                    message=f"Errore imprevisto apertura {self._port}: {exc}",
                    fatal=True,
                )
            )
            self._emit(
                ConnectionStateEvent(
                    state=ConnectionState.ERROR,
                    detail="Errore connessione",
                    source=DataSourceType.HARDWARE,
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
                    detail="Connessione annullata",
                    source=DataSourceType.HARDWARE,
                )
            )
            return

        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.ARDUINO_CONNECTED,
                detail=f"Porta {self._port} aperta; attesa avvio Arduino (#READY)...",
                source=DataSourceType.HARDWARE,
            )
        )

        assembler = SerialLineAssembler(max_line_bytes=MAX_LINE_BYTES)
        opened_ns = self._clock.monotonic_ns()
        ready_received = False
        boot_seen_after_ready = False
        ready_timeout_reported = False

        try:
            while not self._stop_event.is_set():
                try:
                    waiting = getattr(ser, "in_waiting", 0)
                    chunk = ser.read(max(1, min(waiting, 512)))
                except (serial.SerialException, OSError) as exc:
                    if self._stop_event.is_set():
                        break
                    self._emit(
                        SourceErrorEvent(
                            code="DISCONNECTED",
                            message=f"Arduino scollegato o errore seriale su {self._port}: {exc}",
                            fatal=True,
                        )
                    )
                    self._emit(
                        ConnectionStateEvent(
                            state=ConnectionState.DISCONNECTED,
                            detail="Arduino scollegato",
                            source=DataSourceType.HARDWARE,
                        )
                    )
                    return

                now_ns = self._clock.monotonic_ns()
                if not chunk:
                    if not ready_received and not ready_timeout_reported:
                        elapsed_s = (now_ns - opened_ns) / 1_000_000_000.0
                        if elapsed_s >= self._ready_timeout_s:
                            ready_timeout_reported = True
                            self._emit(
                                SourceErrorEvent(
                                    code="READY_TIMEOUT",
                                    message=(
                                        f"Timeout attesa #READY da Arduino ({self._ready_timeout_s:.1f} s). "
                                        "Verificare firmware, baud rate USB (115200) o porta COM."
                                    ),
                                    fatal=False,
                                )
                            )
                            self._emit(
                                ConnectionStateEvent(
                                    state=ConnectionState.WAITING_SENSOR,
                                    detail="Attesa dati Arduino/sensore (nessun #READY ricevuto)",
                                    source=DataSourceType.HARDWARE,
                                )
                            )
                    continue

                lines = assembler.feed(chunk)
                for raw_line, was_overflow in lines:
                    rx_ns = self._clock.monotonic_ns()
                    rx_utc = format_utc_iso(self._clock.utc_now())

                    if was_overflow:
                        self._emit(
                            SourceErrorEvent(
                                code="LINE_TOO_LONG",
                                message="Riga seriale oltre il limite massimo scartata",
                                fatal=False,
                                raw_line=raw_line[:64].decode("ascii", errors="replace"),
                            )
                        )
                        continue

                    parsed = parse_arduino_line(
                        raw_line,
                        received_monotonic_ns=rx_ns,
                        received_timestamp_utc=rx_utc,
                    )
                    if parsed is None or isinstance(parsed, ParsedHeaderLine):
                        continue

                    if isinstance(parsed, ParsedProtocolError):
                        self._emit(
                            SourceErrorEvent(
                                code=parsed.code,
                                message=parsed.detail,
                                fatal=False,
                                raw_line=parsed.raw_line,
                            )
                        )
                        continue

                    if isinstance(parsed, ControlMessage):
                        if parsed.kind == "BOOT" and (ready_received or self._seq_id > 0):
                            # Unexpected Arduino reboot during active connection!
                            boot_seen_after_ready = True
                            self._unwrapper.reset()
                        elif parsed.kind == "READY":
                            if not ready_received:
                                ready_received = True
                                self._emit(
                                    ConnectionStateEvent(
                                        state=ConnectionState.WAITING_SENSOR,
                                        detail="Arduino pronto; in attesa risposta valida FT702LT...",
                                        source=DataSourceType.HARDWARE,
                                    )
                                )
                        self._emit(ControlEvent(message=parsed))
                        continue

                    if isinstance(parsed, ParsedCsvRow):
                        if not ready_received:
                            # Arduino was already running before PC connected (e.g., reset disabled)
                            ready_received = True
                            self._emit(
                                ConnectionStateEvent(
                                    state=ConnectionState.WAITING_SENSOR,
                                    detail="Flusso Arduino attivo; in attesa misura valida FT702LT...",
                                    source=DataSourceType.HARDWARE,
                                )
                            )

                        unwrapped_ms, reset_detected = self._unwrapper.update(
                            parsed.arduino_ms, rx_ns
                        )
                        if boot_seen_after_ready:
                            reset_detected = True
                            boot_seen_after_ready = False

                        self._seq_id += 1
                        with self._offset_lock:
                            offset_deg = self._direction_offset_deg

                        sample = build_validated_sample(
                            sequence_id=self._seq_id,
                            connection_id=self._connection_id,
                            arduino_ms=parsed.arduino_ms,
                            arduino_unwrapped_ms=unwrapped_ms,
                            received_monotonic_ns=rx_ns,
                            received_timestamp_utc=rx_utc,
                            wind_speed_mps=parsed.wind_speed_mps,
                            wind_dir_raw_deg=parsed.wind_dir_raw_deg,
                            sensor_status=parsed.sensor_status,
                            checksum_ok=parsed.checksum_ok,
                            source=DataSourceType.HARDWARE,
                            direction_offset_deg=offset_deg,
                            calm_threshold_mps=self._calm_threshold_mps,
                        )
                        self._emit(
                            SampleEvent(
                                sample=sample,
                                raw_line=parsed.raw_line,
                                arduino_reset_detected=reset_detected,
                            )
                        )
        finally:
            self._close_serial()
            if self._stop_event.is_set():
                self._emit(
                    ConnectionStateEvent(
                        state=ConnectionState.DISCONNECTED,
                        detail="Disconnesso",
                        source=DataSourceType.HARDWARE,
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
