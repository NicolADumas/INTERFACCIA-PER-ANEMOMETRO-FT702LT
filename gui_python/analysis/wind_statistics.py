"""Experimental wind speed and direction statistics (batch and O(1) online)."""

from __future__ import annotations

from dataclasses import dataclass, asdict
import math
import threading
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from gui_python.analysis.circular_statistics import (
    DEFAULT_RESULTANT_EPSILON,
    compute_circular_statistics,
    compute_vector_mean_wind,
)
from gui_python.core.models import (
    LookupRow,
    QualityCode,
    StatisticsSource,
    WindSample,
)


@dataclass(frozen=True)
class WindStatistics:
    """Summary statistics over a measurement period.

    Note:
        `speed_max_mps` is the maximum recorded wind speed in the dataset and
        must NOT be interpreted as a standardized WMO meteorological gust
        without an appropriate gust averaging window (e.g., 3-second moving mean).
    """

    source_basis: StatisticsSource
    n_total: int
    n_valid: int
    n_invalid: int
    n_calm: int
    valid_percent: Optional[float]

    last_valid_speed_mps: Optional[float]
    speed_mean_mps: Optional[float]
    speed_min_mps: Optional[float]
    speed_max_mps: Optional[float]
    speed_std_mps: Optional[float]

    n_direction_samples: int
    mean_direction_deg: Optional[float]
    direction_resultant: Optional[float]
    circular_std_deg: Optional[float]
    direction_indeterminate: bool

    vector_mean_direction_deg: Optional[float]
    vector_mean_speed_mps: Optional[float]
    vector_direction_indeterminate: bool

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["source_basis"] = self.source_basis.value
        return d


class OnlineWindStatistics:
    """Constant-memory O(1) cumulative statistics accumulator (Welford + circular/vector).

    Maintains exact cumulative statistics over the entire active measurement period
    even after older samples exit the fixed-size plot ring buffer or 2,000-row LUT FIFO.
    Used independently for RAW valid samples and Lookup Table rows.
    """

    def __init__(self, source_basis: StatisticsSource = StatisticsSource.RAW_VALID) -> None:
        self._source_basis = source_basis
        self._lock = threading.Lock()
        self.reset()

    @property
    def source_basis(self) -> StatisticsSource:
        return self._source_basis

    def reset(self) -> None:
        with self._lock:
            self._n_total = 0
            self._n_valid = 0
            self._n_invalid = 0
            self._n_calm = 0
            self._last_valid_speed: Optional[float] = None

            # Welford online accumulators for linear wind speed statistics
            self._mean = 0.0
            self._m2 = 0.0
            self._min_speed: Optional[float] = None
            self._max_speed: Optional[float] = None

            # Circular & speed-weighted vector accumulators (excluding invalid and CALM)
            self._n_dir = 0
            self._sum_sin = 0.0
            self._sum_cos = 0.0
            self._sum_u = 0.0
            self._sum_v = 0.0

    def record_sample(self, sample: WindSample) -> None:
        self._record_values(
            is_valid=sample.is_valid,
            speed_mps=sample.wind_speed_mps,
            dir_corrected_deg=sample.wind_dir_corrected_deg,
            is_calm=(sample.quality_code == QualityCode.CALM),
        )

    def record_lookup_row(self, row: LookupRow) -> None:
        self._record_values(
            is_valid=row.is_valid,
            speed_mps=row.wind_speed_mps,
            dir_corrected_deg=row.wind_dir_corrected_deg,
            is_calm=(row.quality_code == QualityCode.CALM),
        )

    def _record_values(
        self,
        *,
        is_valid: bool,
        speed_mps: Optional[float],
        dir_corrected_deg: Optional[float],
        is_calm: bool,
    ) -> None:
        with self._lock:
            self._n_total += 1
            if not is_valid or speed_mps is None:
                self._n_invalid += 1
                return

            spd = float(speed_mps)
            self._n_valid += 1
            self._last_valid_speed = spd

            if self._min_speed is None or spd < self._min_speed:
                self._min_speed = spd
            if self._max_speed is None or spd > self._max_speed:
                self._max_speed = spd

            # Welford online mean & variance update
            delta = spd - self._mean
            self._mean += delta / self._n_valid
            self._m2 += delta * (spd - self._mean)

            if is_calm:
                self._n_calm += 1
            elif dir_corrected_deg is not None:
                rad = math.radians(float(dir_corrected_deg))
                s_val = math.sin(rad)
                c_val = math.cos(rad)
                self._n_dir += 1
                self._sum_sin += s_val
                self._sum_cos += c_val
                self._sum_u += spd * s_val
                self._sum_v += spd * c_val

    def get_statistics(
        self, resultant_epsilon: float = DEFAULT_RESULTANT_EPSILON
    ) -> WindStatistics:
        with self._lock:
            n_total = self._n_total
            n_valid = self._n_valid
            n_invalid = self._n_invalid
            n_calm = self._n_calm
            valid_pct = (100.0 * n_valid / n_total) if n_total > 0 else None

            if n_valid == 0:
                speed_mean = speed_min = speed_max = speed_std = None
            else:
                speed_mean = self._mean
                speed_min = self._min_speed
                speed_max = self._max_speed
                speed_std = math.sqrt(self._m2 / (n_valid - 1)) if n_valid >= 2 else None

            if self._n_dir == 0:
                mean_dir = r_val = circ_std = vec_dir = vec_spd = None
                dir_indet = vec_indet = True
            else:
                s_mean = self._sum_sin / self._n_dir
                c_mean = self._sum_cos / self._n_dir
                r = min(max(math.hypot(s_mean, c_mean), 0.0), 1.0)
                r_val = r
                if r <= resultant_epsilon:
                    mean_dir = circ_std = None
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
                source_basis=self._source_basis,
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


def compute_wind_statistics_from_samples(
    samples: Sequence[WindSample] | Iterable[WindSample],
) -> WindStatistics:
    """Compute statistics from raw WindSample records (default experimental basis).

    - Speed statistics include all valid samples (including CALM 0.0 m/s).
    - Direction statistics exclude invalid samples AND CALM samples.
    - Sample standard deviation uses ddof=1 and is None if n_valid < 2.
    """
    sample_list = list(samples)
    n_total = len(sample_list)

    valid_speeds: list[float] = []
    dir_angles: list[float] = []
    dir_speeds: list[float] = []
    n_calm = 0
    last_valid_speed: Optional[float] = None

    for s in sample_list:
        if s.is_valid and s.wind_speed_mps is not None:
            valid_speeds.append(float(s.wind_speed_mps))
            last_valid_speed = float(s.wind_speed_mps)
            if s.quality_code == QualityCode.CALM:
                n_calm += 1
            elif s.wind_dir_corrected_deg is not None:
                dir_angles.append(float(s.wind_dir_corrected_deg))
                dir_speeds.append(float(s.wind_speed_mps))

    return _build_statistics(
        source_basis=StatisticsSource.RAW_VALID,
        n_total=n_total,
        valid_speeds=valid_speeds,
        last_valid_speed=last_valid_speed,
        n_calm=n_calm,
        dir_angles=dir_angles,
        dir_speeds=dir_speeds,
    )


def compute_wind_statistics_from_lookup(
    rows: Sequence[LookupRow] | Iterable[LookupRow],
) -> WindStatistics:
    """Compute statistics from Lookup Table rows."""
    row_list = list(rows)
    n_total = len(row_list)

    valid_speeds: list[float] = []
    dir_angles: list[float] = []
    dir_speeds: list[float] = []
    n_calm = 0
    last_valid_speed: Optional[float] = None

    for r in row_list:
        if r.is_valid and r.wind_speed_mps is not None:
            valid_speeds.append(float(r.wind_speed_mps))
            last_valid_speed = float(r.wind_speed_mps)
            if r.quality_code == QualityCode.CALM:
                n_calm += 1
            elif r.wind_dir_corrected_deg is not None:
                dir_angles.append(float(r.wind_dir_corrected_deg))
                dir_speeds.append(float(r.wind_speed_mps))

    return _build_statistics(
        source_basis=StatisticsSource.LOOKUP_TABLE,
        n_total=n_total,
        valid_speeds=valid_speeds,
        last_valid_speed=last_valid_speed,
        n_calm=n_calm,
        dir_angles=dir_angles,
        dir_speeds=dir_speeds,
    )


def _build_statistics(
    *,
    source_basis: StatisticsSource,
    n_total: int,
    valid_speeds: list[float],
    last_valid_speed: Optional[float],
    n_calm: int,
    dir_angles: list[float],
    dir_speeds: list[float],
) -> WindStatistics:
    n_valid = len(valid_speeds)
    n_invalid = max(0, n_total - n_valid)
    valid_pct = (100.0 * n_valid / n_total) if n_total > 0 else None

    if n_valid == 0:
        speed_mean = None
        speed_min = None
        speed_max = None
        speed_std = None
    else:
        arr = np.asarray(valid_speeds, dtype=np.float64)
        speed_mean = float(np.mean(arr))
        speed_min = float(np.min(arr))
        speed_max = float(np.max(arr))
        speed_std = float(np.std(arr, ddof=1)) if n_valid >= 2 else None

    circ = compute_circular_statistics(dir_angles)
    vec = compute_vector_mean_wind(dir_speeds, dir_angles)

    return WindStatistics(
        source_basis=source_basis,
        n_total=n_total,
        n_valid=n_valid,
        n_invalid=n_invalid,
        n_calm=n_calm,
        valid_percent=valid_pct,
        last_valid_speed_mps=last_valid_speed,
        speed_mean_mps=speed_mean,
        speed_min_mps=speed_min,
        speed_max_mps=speed_max,
        speed_std_mps=speed_std,
        n_direction_samples=circ.n_samples,
        mean_direction_deg=circ.mean_direction_deg,
        direction_resultant=circ.resultant_length,
        circular_std_deg=circ.circular_std_deg,
        direction_indeterminate=circ.is_indeterminate,
        vector_mean_direction_deg=vec.vector_mean_direction_deg,
        vector_mean_speed_mps=vec.vector_mean_speed_mps,
        vector_direction_indeterminate=vec.is_indeterminate,
    )
