"""Circular statistics for meteorological wind direction analysis."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Optional, Sequence

import numpy as np


DEFAULT_RESULTANT_EPSILON = 1e-6


@dataclass(frozen=True)
class CircularStats:
    """Result of circular directional statistics."""

    n_samples: int
    mean_direction_deg: Optional[float]
    resultant_length: Optional[float]
    circular_std_deg: Optional[float]
    is_indeterminate: bool


@dataclass(frozen=True)
class VectorWindStats:
    """Speed-weighted vector mean wind statistics (distinct from unit circular mean)."""

    n_samples: int
    vector_mean_direction_deg: Optional[float]
    vector_mean_speed_mps: Optional[float]
    is_indeterminate: bool


def compute_circular_statistics(
    angles_deg: Sequence[float] | Iterable[float],
    resultant_epsilon: float = DEFAULT_RESULTANT_EPSILON,
) -> CircularStats:
    """Compute unit-vector circular mean, resultant length R, and circular std.

    Uses:
        S = mean(sin(radians(angles)))
        C = mean(cos(radians(angles)))
        R = sqrt(S^2 + C^2)
        mean_direction = degrees(atan2(S, C)) % 360

    When R <= resultant_epsilon (e.g., opposing directions 0 deg and 180 deg),
    mean_direction_deg is None and is_indeterminate is True.
    """
    arr = np.asarray(list(angles_deg), dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)

    if n == 0:
        return CircularStats(
            n_samples=0,
            mean_direction_deg=None,
            resultant_length=None,
            circular_std_deg=None,
            is_indeterminate=True,
        )

    rad = np.deg2rad(arr)
    sin_mean = float(np.mean(np.sin(rad)))
    cos_mean = float(np.mean(np.cos(rad)))
    r = float(math.hypot(sin_mean, cos_mean))
    # Clamp numerical overshoot slightly above 1.0
    r_clamped = min(max(r, 0.0), 1.0)

    if r_clamped <= resultant_epsilon:
        return CircularStats(
            n_samples=n,
            mean_direction_deg=None,
            resultant_length=r_clamped,
            circular_std_deg=None,
            is_indeterminate=True,
        )

    mean_deg = float(math.degrees(math.atan2(sin_mean, cos_mean)) % 360.0)
    if math.isclose(mean_deg, 360.0, abs_tol=1e-9):
        mean_deg = 0.0

    # Circular standard deviation (Mardia / Yamartino standard definition): sqrt(-2 ln R)
    if r_clamped >= 1.0:
        circ_std_deg = 0.0
    else:
        circ_std_rad = math.sqrt(max(0.0, -2.0 * math.log(r_clamped)))
        circ_std_deg = float(math.degrees(circ_std_rad))

    return CircularStats(
        n_samples=n,
        mean_direction_deg=mean_deg,
        resultant_length=r_clamped,
        circular_std_deg=circ_std_deg,
        is_indeterminate=False,
    )


def compute_vector_mean_wind(
    speeds_mps: Sequence[float] | Iterable[float],
    angles_deg: Sequence[float] | Iterable[float],
    epsilon_mps: float = 1e-6,
) -> VectorWindStats:
    """Compute speed-weighted vector mean wind direction and magnitude.

    Clearly distinguished from simple unit-vector circular mean.
    """
    spd = np.asarray(list(speeds_mps), dtype=np.float64)
    ang = np.asarray(list(angles_deg), dtype=np.float64)

    if spd.size != ang.size or spd.size == 0:
        return VectorWindStats(
            n_samples=0,
            vector_mean_direction_deg=None,
            vector_mean_speed_mps=None,
            is_indeterminate=True,
        )

    mask = np.isfinite(spd) & np.isfinite(ang) & (spd >= 0.0)
    spd = spd[mask]
    ang = ang[mask]
    n = int(spd.size)
    if n == 0:
        return VectorWindStats(
            n_samples=0,
            vector_mean_direction_deg=None,
            vector_mean_speed_mps=None,
            is_indeterminate=True,
        )

    rad = np.deg2rad(ang)
    # Meteorological wind vector components (from direction)
    u_mean = float(np.mean(spd * np.sin(rad)))
    v_mean = float(np.mean(spd * np.cos(rad)))
    mag = float(math.hypot(u_mean, v_mean))

    if mag <= epsilon_mps:
        return VectorWindStats(
            n_samples=n,
            vector_mean_direction_deg=None,
            vector_mean_speed_mps=mag,
            is_indeterminate=True,
        )

    vec_dir = float(math.degrees(math.atan2(u_mean, v_mean)) % 360.0)
    if math.isclose(vec_dir, 360.0, abs_tol=1e-9):
        vec_dir = 0.0

    return VectorWindStats(
        n_samples=n,
        vector_mean_direction_deg=vec_dir,
        vector_mean_speed_mps=mag,
        is_indeterminate=False,
    )
