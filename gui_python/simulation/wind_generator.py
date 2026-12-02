"""Deterministic wind signal generator covering all 16 simulation scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import random


class SimulationScenario(str, Enum):
    CONSTANT = "CONSTANT"                  # 1. Vento costante
    SINUSOIDAL = "SINUSOIDAL"              # 2. Vento variabile sinusoidale
    RANDOM_CONTROLLED = "RANDOM_CONTROLLED"  # 3. Vento casuale controllato
    RAMP = "RAMP"                          # 4. Incremento progressivo velocità
    GUSTS = "GUSTS"                        # 5. Picchi improvvisi
    FULL_ROTATION = "FULL_ROTATION"        # 6. Rotazione completa 0-360°
    NORTH_CROSSING = "NORTH_CROSSING"      # 7. Attraversamento 359° -> 0°
    CALM = "CALM"                          # 8. Calma (0.0 m/s)
    TIMEOUT = "TIMEOUT"                    # 9. Timeout sensore
    SENSOR_ERROR = "SENSOR_ERROR"          # 10. Status sensore non valido
    CHECKSUM_ERROR = "CHECKSUM_ERROR"      # 11. Checksum errato
    MALFORMED_PACKET = "MALFORMED_PACKET"  # 12. Pacchetto malformato
    MISSING_SAMPLES = "MISSING_SAMPLES"    # 13. Campioni mancanti (silenzio)
    DISCONNECT = "DISCONNECT"              # 14. Disconnessione simulata
    ARDUINO_RESET = "ARDUINO_RESET"        # 15. Reset Arduino simulato
    MILLIS_ROLLOVER = "MILLIS_ROLLOVER"    # 16. Rollover millis() 32-bit


SCENARIO_LABELS_IT: dict[SimulationScenario, str] = {
    SimulationScenario.CONSTANT: "1. Vento costante",
    SimulationScenario.SINUSOIDAL: "2. Vento variabile sinusoidale",
    SimulationScenario.RANDOM_CONTROLLED: "3. Vento casuale controllato",
    SimulationScenario.RAMP: "4. Incremento progressivo velocità",
    SimulationScenario.GUSTS: "5. Picchi improvvisi",
    SimulationScenario.FULL_ROTATION: "6. Rotazione completa direzione",
    SimulationScenario.NORTH_CROSSING: "7. Attraversamento 359° → 0°",
    SimulationScenario.CALM: "8. Calma (0.0 m/s)",
    SimulationScenario.TIMEOUT: "9. Timeout intermittente",
    SimulationScenario.SENSOR_ERROR: "10. Status sensore non valido",
    SimulationScenario.CHECKSUM_ERROR: "11. Checksum errato",
    SimulationScenario.MALFORMED_PACKET: "12. Pacchetto malformato",
    SimulationScenario.MISSING_SAMPLES: "13. Campioni mancanti",
    SimulationScenario.DISCONNECT: "14. Disconnessione simulata",
    SimulationScenario.ARDUINO_RESET: "15. Reset Arduino simulato",
    SimulationScenario.MILLIS_ROLLOVER: "16. Rollover millis() 32-bit",
}


@dataclass(frozen=True)
class GeneratedWindState:
    speed_mps: float
    direction_deg: int
    sensor_status: str = "0"


class WindGenerator:
    """Reproducible physical wind signal generator (seeded PRNG)."""

    def __init__(
        self,
        scenario: SimulationScenario = SimulationScenario.SINUSOIDAL,
        seed: int = 42,
    ) -> None:
        self._scenario = scenario
        self._seed = int(seed)
        self._rng = random.Random(self._seed)
        self._rw_speed = 6.5
        self._rw_dir = 120.0

    @property
    def scenario(self) -> SimulationScenario:
        return self._scenario

    @property
    def seed(self) -> int:
        return self._seed

    def reset(self) -> None:
        self._rng = random.Random(self._seed)
        self._rw_speed = 6.5
        self._rw_dir = 120.0

    def next_state(self, step_index: int, elapsed_s: float) -> GeneratedWindState:
        sc = self._scenario

        if sc == SimulationScenario.CONSTANT:
            return GeneratedWindState(speed_mps=8.5, direction_deg=225)

        if sc == SimulationScenario.SINUSOIDAL:
            speed = 7.5 + 4.0 * math.sin(2.0 * math.pi * elapsed_s / 30.0)
            direction = (180.0 + 45.0 * math.sin(2.0 * math.pi * elapsed_s / 45.0)) % 360.0
            return GeneratedWindState(
                speed_mps=round(max(0.0, min(50.0, speed)), 1),
                direction_deg=int(round(direction)) % 360,
            )

        if sc == SimulationScenario.RANDOM_CONTROLLED:
            self._rw_speed = max(0.5, min(28.0, self._rw_speed + self._rng.gauss(0.0, 0.35)))
            self._rw_dir = (self._rw_dir + self._rng.gauss(0.0, 4.5)) % 360.0
            return GeneratedWindState(
                speed_mps=round(self._rw_speed, 1),
                direction_deg=int(round(self._rw_dir)) % 360,
            )

        if sc == SimulationScenario.RAMP:
            # Progressive ramp 0.0 -> 30.0 m/s over 60 seconds, then repeats
            cycle = (elapsed_s % 60.0) / 60.0
            speed = 30.0 * cycle
            return GeneratedWindState(speed_mps=round(speed, 1), direction_deg=90)

        if sc == SimulationScenario.GUSTS:
            # Base wind ~5.5 m/s with sudden short spikes to ~22 m/s every 12 s
            phase = elapsed_s % 12.0
            if 5.0 <= phase <= 6.2:
                speed = 21.5 + self._rng.uniform(-1.0, 2.0)
                direction = (270 + int(self._rng.uniform(-12, 12))) % 360
            else:
                speed = 5.5 + self._rng.uniform(-0.4, 0.4)
                direction = (255 + int(self._rng.uniform(-4, 4))) % 360
            return GeneratedWindState(
                speed_mps=round(max(0.0, min(50.0, speed)), 1),
                direction_deg=direction,
            )

        if sc == SimulationScenario.FULL_ROTATION:
            # Smooth 360 deg rotation every 36 seconds (10 deg/s)
            direction = int((elapsed_s * 10.0) % 360.0)
            speed = 9.0 + 1.5 * math.sin(2.0 * math.pi * elapsed_s / 18.0)
            return GeneratedWindState(speed_mps=round(speed, 1), direction_deg=direction)

        if sc == SimulationScenario.NORTH_CROSSING:
            # Oscillates smoothly across North (345 deg .. 359 deg -> 0 deg .. 15 deg)
            offset = 15.0 * math.sin(2.0 * math.pi * elapsed_s / 16.0)
            direction = int(round(offset % 360.0)) % 360
            speed = 6.0 + 0.5 * math.cos(2.0 * math.pi * elapsed_s / 16.0)
            return GeneratedWindState(speed_mps=round(speed, 1), direction_deg=direction)

        if sc == SimulationScenario.CALM:
            # Zero wind speed with arbitrary residual angle (must be flagged CALM)
            arbitrary_dir = (step_index * 37) % 360
            return GeneratedWindState(speed_mps=0.0, direction_deg=arbitrary_dir)

        # Fault scenarios still use realistic underlying wind when healthy
        speed = 6.0 + 2.0 * math.sin(2.0 * math.pi * elapsed_s / 20.0)
        direction = int((45.0 + 20.0 * math.cos(2.0 * math.pi * elapsed_s / 25.0)) % 360.0)
        return GeneratedWindState(speed_mps=round(speed, 1), direction_deg=direction)
