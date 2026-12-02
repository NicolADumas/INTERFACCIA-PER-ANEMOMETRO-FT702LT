#!/usr/bin/env python3
"""Standalone Arduino-PC FT702LT serial stream simulator.

Emits protocol-identical `#BOOT`, `#CONFIG`, `#READY`, and 5-column CSV lines
to stdout or to a real/virtual serial port (e.g., com0com pair on Windows or
socat PTY pair on Linux).

Usage examples:
    python tools/serial_simulator.py --scenario SINUSOIDAL --rate 5 --seed 42
    python tools/serial_simulator.py --port COM10 --baud 115200 --scenario FULL_ROTATION
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
from typing import Optional

# Ensure repository root is on sys.path when executed directly
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import serial

from gui_python.simulation.fault_generator import FaultActionType, FaultGenerator
from gui_python.simulation.wind_generator import SimulationScenario, WindGenerator


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FT702LT Arduino-PC standalone serial protocol simulator"
    )
    parser.add_argument(
        "--port",
        type=str,
        default=None,
        help="Porta seriale target (es. COM10 o /dev/pts/3). Se omesso scrive su stdout.",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=115200,
        help="Baud rate seriale USB (default: 115200)",
    )
    parser.add_argument(
        "--scenario",
        type=str,
        default=SimulationScenario.SINUSOIDAL.value,
        choices=[s.value for s in SimulationScenario],
        help="Scenario simulato",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=5.0,
        help="Frequenza di emissione in Hz (default: 5.0)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Seed PRNG per simulazione riproducibile (default: 42)",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=0,
        help="Numero massimo di campioni da emettere (0 = infinito)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    scenario = SimulationScenario(args.scenario)
    period_s = 1.0 / max(0.5, float(args.rate))
    poll_ms = int(round(period_s * 1000.0))

    wind_gen = WindGenerator(scenario=scenario, seed=args.seed)
    fault_gen = FaultGenerator(scenario=scenario, seed=args.seed)

    ser: Optional[serial.Serial] = None
    if args.port:
        ser = serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            write_timeout=1.0,
        )

    def write_line(text: str) -> None:
        line = text + "\r\n"
        if ser is not None:
            ser.write(line.encode("ascii"))
            ser.flush()
        else:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()

    try:
        write_line("#BOOT,protocol=1,fw=1.0.0-sim-cli")
        write_line(f"#CONFIG,rs485_baud=19200,poll_ms={poll_ms},listener=01,talker=WI")
        write_line("#READY")

        step = 0
        start_wall = time.monotonic()
        ms_base = fault_gen.initial_arduino_ms_offset()
        reset_origin = 0

        while args.count <= 0 or step < args.count:
            target = start_wall + step * period_s
            wait = target - time.monotonic()
            if wait > 0:
                time.sleep(wait)

            elapsed_s = step * period_s
            arduino_ms = (ms_base + int(round((step - reset_origin) * period_s * 1000.0))) & 0xFFFFFFFF
            wind = wind_gen.next_state(step, elapsed_s)
            directive = fault_gen.generate_output(step, arduino_ms, wind)

            if directive.action == FaultActionType.DISCONNECT:
                break
            if directive.action == FaultActionType.ARDUINO_RESET:
                ms_base = 0
                reset_origin = step
                for line in directive.lines:
                    write_line(line)
            elif directive.action == FaultActionType.DROP_SILENTLY:
                pass
            else:
                for line in directive.lines:
                    write_line(line)

            step += 1

    except KeyboardInterrupt:
        pass
    finally:
        if ser is not None:
            ser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
