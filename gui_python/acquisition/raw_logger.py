"""Streaming raw sample tracker and online Welford/circular statistics accumulator."""

from __future__ import annotations

import math
import threading
from typing import Optional

from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.core.models import QualityCode, StatisticsSource, WindSample


class RawLogger:
    """Maintains constant-memory online statistics over raw samples in a session.

    Using Welford's online algorithm for speed and running sin/cos sums for
    circular & vector direction means allows multi-day sessions without keeping
    millions of WindSample objects in RAM!
    """

    def __init__(self, enabled: bool = True) -> None:
        self._enabled = bool(enabled)
        self._lock = threading.Lock()
        self.reset()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def reset(self) -> None:
        with self._lock:
            self._n_total = 0
            self._n_valid = 0
            self._n_invalid = 0
            self._n_calm = 0
            self._last_valid_speed: Optional[float] = None

            # Welford online accumulators for wind speed
            self._mean = 0.0
            self._m2 = 0.0
            self._min_speed: Optional[float] = None
            self._max_speed: Optional[float] = None

            # Circular & vector online accumulators (excluding invalid and CALM)
            self._n_dir = 0
            self._sum_sin = 0.0
            self._sum_cos = 0.0
            self._sum_u = 0.0
            self._sum_v = 0.0

    def record(self, sample: WindSample) -> None:
        with self._lock:
            self._n_total += 1
            if not sample.is_valid or sample.wind_speed_mps is None:
                self._n_invalid += 1
                return

            spd = float(sample.wind_speed_mps)
            self._n_valid += 1
            self._last_valid_speed = spd

            if self._min_speed is None or spd < self._min_speed:
                self._min_speed = spd
            if self._max_speed is None or spd > self._max_speed:
                self._max_speed = spd

            # Welford update
            delta = spd - self._mean
            self._mean += delta / self._n_valid
            delta2 = spd - self._mean
            self._m2 += delta * delta2

            if sample.quality_code == QualityCode.CALM:
                self._n_calm += 1
            elif sample.wind_dir_corrected_deg is not None:
                rad = math.radians(float(sample.wind_dir_corrected_deg))
                s_val = math.sin(rad)
                c_val = math.cos(rad)
                self._n_dir += 1
                self._sum_sin += s_val
                self._sum_cos += c_val
                self._sum_u += spd * s_val
                self._sum_v += spd * c_val

    def get_statistics(self, resultant_epsilon: float = 1e-6) -> WindStatistics:
        with self._lock:
            n_total = self._n_total
            n_valid = self._n_valid
            n_invalid = self._n_invalid
            n_calm = self._n_calm
            valid_pct = (100.0 * n_valid / n_total) if n_total > 0 else None

            if n_valid == 0:
                speed_mean = None
                speed_min = None
                speed_max = None
                speed_std = None
            else:
                speed_mean = self._mean
                speed_min = self._min_speed
                speed_max = self._max_speed
                speed_std = math.sqrt(self._m2 / (n_valid - 1)) if n_valid >= 2 else None

            if self._n_dir == 0:
                mean_dir = None
                r_val = None
                circ_std = None
                dir_indet = True
                vec_dir = None
                vec_spd = None
                vec_indet = True
            else:
                s_mean = self._sum_sin / self._n_dir
                c_mean = self._sum_cos / self._n_dir
                r = min(max(math.hypot(s_mean, c_mean), 0.0), 1.0)
                r_val = r
                if r <= resultant_epsilon:
                    mean_dir = None
                    circ_std = None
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
                source_basis=StatisticsSource.RAW_VALID,
                n_total=n_total,
                n_valid=n_valid,
                n_invalid=n_invalid,
                n_calm=n_calm,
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
