"""Integrated hardware-free DataSource traversing the full Arduino-PC parser pipeline."""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from typing import Callable, Optional

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.data_source import DataSource
from gui_python.communication.serial_protocol import (
    ParsedCsvRow,
    ParsedHeaderLine,
    ParsedProtocolError,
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
from gui_python.simulation.fault_generator import FaultActionType, FaultGenerator
from gui_python.simulation.wind_generator import SimulationScenario, WindGenerator


logger = logging.getLogger(__name__)


class SimulatedDataSource(DataSource):
    """Hardware-free FT702LT+Arduino simulator sharing the exact DataSource contract.

    Produces protocol-identical `#BOOT`, `#CONFIG`, `#READY`, and 5-column CSV lines
    and parses every line through `parse_arduino_line()` and `build_validated_sample()`.
    """

    def __init__(
        self,
        *,
        event_queue: "queue.Queue[object]",
        scenario: SimulationScenario = SimulationScenario.SINUSOIDAL,
        rate_hz: float = 5.0,
        seed: int = 42,
        clock: Optional[Clock] = None,
        direction_offset_deg: float = 0.0,
        calm_threshold_mps: float = 0.0,
        on_queue_overflow: Optional[Callable[[], None]] = None,
    ) -> None:
        self._event_queue = event_queue
        self._scenario = scenario
        self._rate_hz = max(0.5, float(rate_hz))
        self._seed = int(seed)
        self._clock: Clock = clock or SystemClock()
        self._direction_offset_deg = float(direction_offset_deg)
        self._calm_threshold_mps = float(calm_threshold_mps)
        self._on_queue_overflow = on_queue_overflow

        self._connection_id = f"sim-{uuid.uuid4().hex[:6]}"
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset_lock = threading.Lock()
        self._wind_gen = WindGenerator(scenario=scenario, seed=seed)
        self._fault_gen = FaultGenerator(scenario=scenario, seed=seed)
        self._unwrapper = ArduinoMillisUnwrapper()
        self._seq_id = 0
        self._missed_deadlines = 0
        self._total_attempts = 0

    @property
    def source_type(self) -> DataSourceType:
        return DataSourceType.SIMULATION

    @property
    def connection_id(self) -> str:
        return self._connection_id

    @property
    def port_label(self) -> str:
        return f"SIMULATORE ({self._scenario.value}, seed={self._seed})"

    @property
    def scenario(self) -> SimulationScenario:
        return self._scenario

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def missed_deadlines(self) -> int:
        return self._missed_deadlines

    @property
    def total_attempts(self) -> int:
        return self._total_attempts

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
        self._missed_deadlines = 0
        self._total_attempts = 0
        self._wind_gen.reset()
        self._unwrapper.reset()
        self._thread = threading.Thread(
            target=self._run,
            name=f"SimSource-{self._scenario.value}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_s: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)
        self._thread = None

    def send_command(self, command: str) -> bool:
        cmd = command.strip()
        if cmd == "#PING":
            self._ingest_raw_line(f"#PONG,ms={int(time.monotonic() * 1000) & 0xFFFFFFFF}")
            return True
        if cmd == "#PROBE_BAUD":
            self._ingest_raw_line("#DIAG,probe_baud=START")
            self._ingest_raw_line("#DIAG,baud=19200,frame=1,valid=1")
            self._ingest_raw_line("#DIAG,baud=9600,frame=0,valid=0")
            self._ingest_raw_line("#DIAG,probe_baud=DONE")
            return True
        return False

    def _emit(self, event: object) -> None:
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            logger.error("Event queue overflow in SimulatedDataSource")
            if self._on_queue_overflow is not None:
                self._on_queue_overflow()

    def _ingest_raw_line(self, line_text: str, force_reset_flag: bool = False) -> None:
        rx_ns = self._clock.monotonic_ns()
        rx_utc = format_utc_iso(self._clock.utc_now())
        parsed = parse_arduino_line(
            line_text.encode("ascii", errors="replace"),
            received_monotonic_ns=rx_ns,
            received_timestamp_utc=rx_utc,
        )
        if parsed is None or isinstance(parsed, ParsedHeaderLine):
            return

        if isinstance(parsed, ParsedProtocolError):
            self._emit(
                SourceErrorEvent(
                    code=parsed.code,
                    message=parsed.detail,
                    fatal=False,
                    raw_line=parsed.raw_line,
                )
            )
            return

        if isinstance(parsed, ControlMessage):
            self._emit(ControlEvent(message=parsed))
            return

        if isinstance(parsed, ParsedCsvRow):
            unwrapped_ms, reset_detected = self._unwrapper.update(parsed.arduino_ms, rx_ns)
            if force_reset_flag:
                reset_detected = True
            self._seq_id += 1
            with self._offset_lock:
                offset = self._direction_offset_deg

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
                source=DataSourceType.SIMULATION,
                direction_offset_deg=offset,
                calm_threshold_mps=self._calm_threshold_mps,
            )
            self._emit(
                SampleEvent(
                    sample=sample,
                    raw_line=parsed.raw_line,
                    arduino_reset_detected=reset_detected,
                )
            )

    def _run(self) -> None:
        period_s = 1.0 / self._rate_hz
        poll_ms = int(round(period_s * 1000.0))

        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.ARDUINO_CONNECTED,
                detail="Avvio simulatore integrato FT702LT...",
                source=DataSourceType.SIMULATION,
            )
        )
        self._ingest_raw_line("#BOOT,protocol=1,fw=1.0.0-sim")
        self._ingest_raw_line(
            f"#CONFIG,rs485_baud=19200,poll_ms={poll_ms},listener=01,talker=WI"
        )
        self._ingest_raw_line("#READY")
        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.WAITING_SENSOR,
                detail=f"Simulatore pronto ({self._scenario.value})...",
                source=DataSourceType.SIMULATION,
            )
        )

        step = 0
        start_wall = time.monotonic()
        arduino_ms_base = self._fault_gen.initial_arduino_ms_offset()
        reset_step_origin = 0

        while not self._stop_event.is_set():
            target_wall = start_wall + step * period_s
            now_wall = time.monotonic()
            remaining = target_wall - now_wall
            if remaining > 0:
                if self._stop_event.wait(timeout=remaining):
                    break
            elif (-remaining) >= period_s:
                # P01.3 anti-burst policy: skip expired deadlines rather than firing catch-up bursts
                skipped = int((-remaining) // period_s)
                if skipped > 0:
                    self._missed_deadlines += skipped
                    step += skipped
                    target_wall = start_wall + step * period_s
                    rem2 = target_wall - time.monotonic()
                    if rem2 > 0 and self._stop_event.wait(timeout=rem2):
                        break

            self._total_attempts += 1
            elapsed_s = step * period_s
            arduino_ms = (arduino_ms_base + int(round((step - reset_step_origin) * period_s * 1000.0))) & 0xFFFFFFFF
            wind = self._wind_gen.next_state(step, elapsed_s)
            directive = self._fault_gen.generate_output(step, arduino_ms, wind)

            if directive.action == FaultActionType.DISCONNECT:
                self._emit(
                    SourceErrorEvent(
                        code="DISCONNECTED",
                        message=directive.detail,
                        fatal=True,
                    )
                )
                self._emit(
                    ConnectionStateEvent(
                        state=ConnectionState.DISCONNECTED,
                        detail=directive.detail,
                        source=DataSourceType.SIMULATION,
                    )
                )
                return

            if directive.action == FaultActionType.ARDUINO_RESET:
                arduino_ms_base = 0
                reset_step_origin = step
                self._unwrapper.reset()
                for line in directive.lines:
                    self._ingest_raw_line(line)
            elif directive.action == FaultActionType.DROP_SILENTLY:
                pass
            else:
                for line in directive.lines:
                    self._ingest_raw_line(line)

            step += 1

        self._emit(
            ConnectionStateEvent(
                state=ConnectionState.DISCONNECTED,
                detail="Simulatore arrestato",
                source=DataSourceType.SIMULATION,
            )
        )
