"""Experimental wind speed and direction statistics for a measurement period."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Iterable, Optional, Sequence

import numpy as np

from gui_python.analysis.circular_statistics import (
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
