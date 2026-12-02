"""Fault injection engine for testing FT702LT communication & DAQ resilience."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import random
from typing import Optional

from gui_python.communication.serial_protocol import (
    build_ft702lt_wvp_frame,
    format_arduino_csv_row,
    parse_ft702lt_wvp_frame,
)
from gui_python.simulation.wind_generator import GeneratedWindState, SimulationScenario


class FaultActionType(str, Enum):
    NORMAL = "NORMAL"
    EMIT_RAW_LINE = "EMIT_RAW_LINE"
    DROP_SILENTLY = "DROP_SILENTLY"
    DISCONNECT = "DISCONNECT"
    ARDUINO_RESET = "ARDUINO_RESET"


@dataclass(frozen=True)
class FaultDirective:
    action: FaultActionType
    lines: tuple[str, ...] = ()
    detail: str = ""


class FaultGenerator:
    """Produces protocol-accurate Arduino-PC lines with deterministic fault injection.

    For normal readings, builds a genuine FT702LT Polar frame (`$WI,WVP=...*XX`),
    validates it with `parse_ft702lt_wvp_frame`, and emits the resulting 5-column
    Arduino CSV row so simulation exercises the complete protocol contract.
    """

    def __init__(
        self,
        scenario: SimulationScenario,
        seed: int = 42,
    ) -> None:
        self._scenario = scenario
        self._seed = int(seed)
        self._rng = random.Random(self._seed + 1000)

    def initial_arduino_ms_offset(self) -> int:
        if self._scenario == SimulationScenario.MILLIS_ROLLOVER:
            # Start 3 seconds before uint32 overflow (4,294,967,296 ms)
            return (1 << 32) - 3000
        return 0

    def generate_output(
        self,
        step_index: int,
        arduino_ms: int,
        wind: GeneratedWindState,
    ) -> FaultDirective:
        sc = self._scenario
        ms32 = int(arduino_ms) & 0xFFFFFFFF

        if sc == SimulationScenario.TIMEOUT and step_index > 0 and (step_index % 5 == 0):
            return FaultDirective(
                action=FaultActionType.EMIT_RAW_LINE,
                lines=(format_arduino_csv_row(ms32, None, None, "TIMEOUT", None),),
                detail="Timeout simulato",
            )

        if sc == SimulationScenario.SENSOR_ERROR and step_index > 0 and (step_index % 4 == 0):
            # Build genuine WVP frame with status='1' and valid checksum
            frame = build_ft702lt_wvp_frame(wind.speed_mps, wind.direction_deg, sensor_status="1")
            parsed = parse_ft702lt_wvp_frame(frame)
            return FaultDirective(
                action=FaultActionType.EMIT_RAW_LINE,
                lines=(
                    format_arduino_csv_row(
                        ms32,
                        parsed.wind_speed_mps,
                        parsed.wind_dir_deg,
                        parsed.sensor_status,
                        parsed.checksum_ok,
                    ),
                ),
                detail="Status sensore non valido simulato (status=1)",
            )

        if sc == SimulationScenario.CHECKSUM_ERROR and step_index > 0 and (step_index % 4 == 0):
            # Force bad checksum on raw FT702LT frame -> firmware emits CHECKSUM_ERROR,0
            bad_frame = build_ft702lt_wvp_frame(
                wind.speed_mps, wind.direction_deg, sensor_status="0", checksum_override="FF"
            )
            parsed = parse_ft702lt_wvp_frame(bad_frame)
            err_label = parsed.diagnostic_error or "CHECKSUM_ERROR"
            return FaultDirective(
                action=FaultActionType.EMIT_RAW_LINE,
                lines=(format_arduino_csv_row(ms32, None, None, err_label, False),),
                detail="Checksum errato simulato",
            )

        if sc == SimulationScenario.MALFORMED_PACKET and step_index > 0 and (step_index % 4 == 0):
            # Alternate between firmware-flagged FRAME_ERROR and corrupted USB line
            if (step_index // 4) % 2 == 1:
                return FaultDirective(
                    action=FaultActionType.EMIT_RAW_LINE,
                    lines=(format_arduino_csv_row(ms32, None, None, "FRAME_ERROR", None),),
                    detail="Frame RS485 malformato simulato",
                )
            return FaultDirective(
                action=FaultActionType.EMIT_RAW_LINE,
                lines=("CORRUPT_LINE_MISSING_COLS,123",),
                detail="Riga USB corrotta simulata",
            )

        if sc == SimulationScenario.MISSING_SAMPLES and (10 <= (step_index % 25) <= 17):
            # Silent gap (~1.6 s at 5 Hz) so LUT scheduler emits MISSING rows
            return FaultDirective(
                action=FaultActionType.DROP_SILENTLY,
                detail="Gap silenzioso simulato",
            )

        if sc == SimulationScenario.DISCONNECT and step_index == 20:
            return FaultDirective(
                action=FaultActionType.DISCONNECT,
                detail="Disconnessione hardware simulata",
            )

        if sc == SimulationScenario.ARDUINO_RESET and step_index == 20:
            return FaultDirective(
                action=FaultActionType.ARDUINO_RESET,
                lines=(
                    "#BOOT,protocol=1,fw=1.0.0-sim",
                    "#CONFIG,rs485_baud=19200,poll_ms=200,listener=01,talker=WI",
                    "#READY",
                ),
                detail="Reset Arduino simulato",
            )

        # Normal path: build genuine FT702LT Polar frame -> validate -> emit Arduino CSV
        wvp = build_ft702lt_wvp_frame(
            wind.speed_mps, wind.direction_deg, sensor_status=wind.sensor_status
        )
        parsed = parse_ft702lt_wvp_frame(wvp)
        csv_line = format_arduino_csv_row(
            ms32,
            parsed.wind_speed_mps,
            parsed.wind_dir_deg,
            parsed.sensor_status,
            parsed.checksum_ok,
        )
        return FaultDirective(action=FaultActionType.NORMAL, lines=(csv_line,))
