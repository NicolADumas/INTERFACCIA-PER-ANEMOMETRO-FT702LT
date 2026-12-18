"""Offline scientific statistics, circular/vector wind analysis, and GUM/VIM uncertainty tools (V1.5).

Pure mathematical functions (O(N), zero GUI/Qt imports, zero runtime overhead during live CU monitoring).
Designed for reproducible offline analysis of FT702LT experimental datasets (R07, R08, R09).

References:
- JCGM 100:2008 (GUM) & JCGM GUM-1:2023
- JCGM 200:2012 (VIM)
- WMO-No. 8 (Guide to Instruments and Methods of Observation)
- Mardia & Jupp (2000), Directional Statistics
- Yamartino (1984), J. Climate Appl. Meteor. 23(9), 1362-1366
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Optional, Sequence

import numpy as np


DEFAULT_RESULTANT_EPSILON = 1e-6


# ---------------------------------------------------------------------------
# R07 — Scalar Statistics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScalarStatistics:
    """Scalar descriptive statistics with explicit missing-data accounting."""

    n_total: int
    n_valid: int
    n_missing: int
    missing_fraction: float
    mean: Optional[float]
    median: Optional[float]
    min_val: Optional[float]
    max_val: Optional[float]
    sample_variance: Optional[float]   # s^2 = sum((x - mu)^2) / (N - 1), None if N < 2
    sample_std: Optional[float]        # s = sqrt(s^2), None if N < 2
    rms: Optional[float]               # sqrt(mean(x^2))
    cv: Optional[float]                # s / mean when mean > 0 and N >= 2
    p05: Optional[float]
    p25: Optional[float]
    p50: Optional[float]
    p75: Optional[float]
    p95: Optional[float]


def compute_scalar_statistics(values: Sequence[Optional[float]] | Iterable[Optional[float]]) -> ScalarStatistics:
    """Compute scalar statistics over finite numeric samples, explicitly tracking missing/NaN/Inf entries."""
    raw_list = list(values)
    n_total = len(raw_list)
    clean: list[float] = []
    for v in raw_list:
        if v is None or isinstance(v, bool):
            continue
        fv = float(v)
        if math.isfinite(fv):
            clean.append(fv)

    n_valid = len(clean)
    n_missing = n_total - n_valid
    miss_frac = (n_missing / n_total) if n_total > 0 else 0.0

    if n_valid == 0:
        return ScalarStatistics(
            n_total=n_total,
            n_valid=0,
            n_missing=n_missing,
            missing_fraction=miss_frac,
            mean=None,
            median=None,
            min_val=None,
            max_val=None,
            sample_variance=None,
            sample_std=None,
            rms=None,
            cv=None,
            p05=None,
            p25=None,
            p50=None,
            p75=None,
            p95=None,
        )

    arr = np.asarray(clean, dtype=np.float64)
    mean_v = float(np.mean(arr))
    med_v = float(np.median(arr))
    min_v = float(np.min(arr))
    max_v = float(np.max(arr))
    rms_v = float(math.sqrt(float(np.mean(arr * arr))))

    if n_valid >= 2:
        var_v = float(np.var(arr, ddof=1))
        std_v = float(math.sqrt(max(0.0, var_v)))
        cv_v = (std_v / mean_v) if mean_v > 0.0 else None
    else:
        var_v = None
        std_v = None
        cv_v = None

    q05, q25, q50, q75, q95 = (float(x) for x in np.percentile(arr, [5, 25, 50, 75, 95]))
    return ScalarStatistics(
        n_total=n_total,
        n_valid=n_valid,
        n_missing=n_missing,
        missing_fraction=miss_frac,
        mean=mean_v,
        median=med_v,
        min_val=min_v,
        max_val=max_v,
        sample_variance=var_v,
        sample_std=std_v,
        rms=rms_v,
        cv=cv_v,
        p05=q05,
        p25=q25,
        p50=q50,
        p75=q75,
        p95=q95,
    )


# ---------------------------------------------------------------------------
# R07 — Circular & Meteorological Vector Wind Statistics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CircularStatistics:
    """Unit-vector circular directional statistics (Mardia & Jupp)."""

    n_valid: int
    cos_mean: Optional[float]            # C = sum(cos(theta)) / N
    sin_mean: Optional[float]            # S = sum(sin(theta)) / N
    resultant_length: Optional[float]    # R = sqrt(C^2 + S^2) in [0, 1]
    mean_direction_deg: Optional[float]  # atan2(S, C) mod 360, None when R <= epsilon
    circular_variance: Optional[float]   # V_circ = 1 - R in [0, 1]
    circular_std_deg: Optional[float]    # s_circ = degrees(sqrt(-2 ln R))
    is_indeterminate: bool


@dataclass(frozen=True)
class VectorWindStatistics:
    """Meteorological vector wind statistics (strictly distinct from scalar speed & unit circular mean).

    Uses meteorological wind-origin convention (R04):
        u_E = -v * sin(theta)
        u_N = -v * cos(theta)
        theta_vec = atan2(-u_E_mean, -u_N_mean) mod 360
    """

    n_valid: int
    scalar_mean_speed_mps: Optional[float]
    u_east_mean_mps: Optional[float]
    u_north_mean_mps: Optional[float]
    vector_mean_speed_mps: Optional[float]
    vector_mean_direction_deg: Optional[float]
    constancy_ratio: Optional[float]  # |mean(vec)| / mean(|vec|) in [0, 1]
    is_indeterminate: bool


def wind_polar_to_meteorological_uv(speed_mps: float, direction_deg: float) -> tuple[float, float]:
    """Convert meteorological wind (speed v, origin azimuth theta) to (u_E, u_N) components."""
    rad = math.radians(float(direction_deg))
    v = float(speed_mps)
    return (-v * math.sin(rad), -v * math.cos(rad))


def meteorological_uv_to_polar(
    u_east_mps: float,
    u_north_mps: float,
    epsilon_mps: float = DEFAULT_RESULTANT_EPSILON,
) -> tuple[float, Optional[float]]:
    """Convert meteorological (u_E, u_N) components to (speed_mps, origin_azimuth_deg or None)."""
    speed = math.hypot(float(u_east_mps), float(u_north_mps))
    if speed <= epsilon_mps:
        return speed, None
    theta = math.degrees(math.atan2(-float(u_east_mps), -float(u_north_mps))) % 360.0
    if math.isclose(theta, 360.0, abs_tol=1e-9):
        theta = 0.0
    return speed, theta


def compute_circular_statistics(
    angles_deg: Sequence[Optional[float]] | Iterable[Optional[float]],
    resultant_epsilon: float = DEFAULT_RESULTANT_EPSILON,
) -> CircularStatistics:
    """Compute unit-vector circular mean, resultant length R, V_circ = 1 - R, and s_circ = sqrt(-2 ln R).

    Never returns an arbitrary mean direction when R <= resultant_epsilon (null resultant / opposing angles).
    """
    clean = [float(a) for a in angles_deg if a is not None and not isinstance(a, bool) and math.isfinite(float(a))]
    n = len(clean)
    if n == 0:
        return CircularStatistics(0, None, None, None, None, None, None, True)

    rad = np.deg2rad(np.asarray(clean, dtype=np.float64))
    c_mean = float(np.mean(np.cos(rad)))
    s_mean = float(np.mean(np.sin(rad)))
    r = min(max(float(math.hypot(c_mean, s_mean)), 0.0), 1.0)
    v_circ = 1.0 - r

    if r <= resultant_epsilon:
        return CircularStatistics(
            n_valid=n,
            cos_mean=c_mean,
            sin_mean=s_mean,
            resultant_length=r,
            mean_direction_deg=None,
            circular_variance=v_circ,
            circular_std_deg=None,
            is_indeterminate=True,
        )

    mean_deg = float(math.degrees(math.atan2(s_mean, c_mean)) % 360.0)
    if math.isclose(mean_deg, 360.0, abs_tol=1e-9):
        mean_deg = 0.0

    s_circ_deg = 0.0 if r >= 1.0 else float(math.degrees(math.sqrt(max(0.0, -2.0 * math.log(r)))))
    return CircularStatistics(
        n_valid=n,
        cos_mean=c_mean,
        sin_mean=s_mean,
        resultant_length=r,
        mean_direction_deg=mean_deg,
        circular_variance=v_circ,
        circular_std_deg=s_circ_deg,
        is_indeterminate=False,
    )


def compute_vector_wind_statistics(
    speeds_mps: Sequence[Optional[float]] | Iterable[Optional[float]],
    angles_deg: Sequence[Optional[float]] | Iterable[Optional[float]],
    epsilon_mps: float = DEFAULT_RESULTANT_EPSILON,
) -> VectorWindStatistics:
    """Compute meteorological vector mean wind from paired (speed, direction) observations."""
    spd_list = list(speeds_mps)
    ang_list = list(angles_deg)
    if len(spd_list) != len(ang_list) or len(spd_list) == 0:
        return VectorWindStatistics(0, None, None, None, None, None, None, True)

    valid_pairs: list[tuple[float, float]] = []
    for s, a in zip(spd_list, ang_list):
        if s is None or a is None or isinstance(s, bool) or isinstance(a, bool):
            continue
        fs, fa = float(s), float(a)
        if math.isfinite(fs) and math.isfinite(fa) and fs >= 0.0:
            valid_pairs.append((fs, fa))

    n = len(valid_pairs)
    if n == 0:
        return VectorWindStatistics(0, None, None, None, None, None, None, True)

    spd = np.asarray([p[0] for p in valid_pairs], dtype=np.float64)
    rad = np.deg2rad(np.asarray([p[1] for p in valid_pairs], dtype=np.float64))
    u_e = -spd * np.sin(rad)
    u_n = -spd * np.cos(rad)

    scalar_mean = float(np.mean(spd))
    ue_mean = float(np.mean(u_e))
    un_mean = float(np.mean(u_n))
    vec_mag, vec_dir = meteorological_uv_to_polar(ue_mean, un_mean, epsilon_mps=epsilon_mps)
    constancy = (vec_mag / scalar_mean) if scalar_mean > epsilon_mps else None

    return VectorWindStatistics(
        n_valid=n,
        scalar_mean_speed_mps=scalar_mean,
        u_east_mean_mps=ue_mean,
        u_north_mean_mps=un_mean,
        vector_mean_speed_mps=vec_mag,
        vector_mean_direction_deg=vec_dir,
        constancy_ratio=min(1.0, max(0.0, constancy)) if constancy is not None else None,
        is_indeterminate=(vec_dir is None),
    )


# ---------------------------------------------------------------------------
# R09 — Temporal Autocorrelation & Effective Sample Size
# ---------------------------------------------------------------------------


def compute_lag1_autocorrelation(values: Sequence[float]) -> Optional[float]:
    """Compute sample lag-1 autocorrelation r_1 for a stationary evenly-spaced series (N >= 3)."""
    arr = np.asarray([float(v) for v in values if v is not None and math.isfinite(float(v))], dtype=np.float64)
    if arr.size < 3:
        return None
    centered = arr - float(np.mean(arr))
    denom = float(np.dot(centered, centered))
    if denom <= 1e-15:
        return None
    num = float(np.dot(centered[:-1], centered[1:]))
    return max(-1.0, min(1.0, num / denom))


def effective_sample_size_ar1(n_samples: int, lag1_r: Optional[float]) -> float:
    """Compute effective independent sample count N_eff = N * (1 - r_1) / (1 + r_1) for r_1 > 0.

    Applies only to stationary series consistent with AR(1) temporal correlation;
    for r_1 <= 0 or None, returns float(n_samples).
    """
    if n_samples <= 0:
        return 0.0
    if lag1_r is None or lag1_r <= 0.0:
        return float(n_samples)
    r = min(0.9999, float(lag1_r))
    n_eff = float(n_samples) * (1.0 - r) / (1.0 + r)
    return max(1.0, min(float(n_samples), n_eff))


# ---------------------------------------------------------------------------
# R08 — GUM / VIM Measurement Uncertainty Primitives (Offline Analysis Only)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TypeAUncertaintyResult:
    """Type A standard uncertainty of the mean with optional AR(1) autocorrelation adjustment."""

    n_samples: int
    sample_std: Optional[float]
    u_a_independent: Optional[float]
    lag1_autocorrelation: Optional[float]
    n_effective: float
    u_a_autocorrelated: Optional[float]


def compute_type_a_uncertainty(values: Sequence[Optional[float]]) -> TypeAUncertaintyResult:
    """Compute GUM Type A standard uncertainty u_A = s / sqrt(N) and autocorrelation-adjusted u_A,eff."""
    clean = [float(v) for v in values if v is not None and not isinstance(v, bool) and math.isfinite(float(v))]
    n = len(clean)
    if n < 2:
        return TypeAUncertaintyResult(n, None, None, None, float(n), None)
    s = float(np.std(np.asarray(clean, dtype=np.float64), ddof=1))
    u_indep = s / math.sqrt(n)
    r1 = compute_lag1_autocorrelation(clean)
    n_eff = effective_sample_size_ar1(n, r1)
    u_corr = s / math.sqrt(n_eff) if n_eff > 0.0 else None
    return TypeAUncertaintyResult(n, s, u_indep, r1, n_eff, u_corr)


def compute_type_b_rectangular(half_width_a: float) -> float:
    """GUM Type B standard uncertainty for symmetric bounds +/- a with rectangular distribution: a / sqrt(3)."""
    if half_width_a < 0.0 or not math.isfinite(half_width_a):
        raise ValueError("half_width_a must be finite and non-negative")
    return float(half_width_a) / math.sqrt(3.0)


def compute_resolution_uncertainty(step_q: float) -> float:
    """GUM uniform quantization uncertainty for digital step q: q / sqrt(12).

    Note: avoid double counting if resolution is already included in manufacturer accuracy bounds.
    """
    if step_q < 0.0 or not math.isfinite(step_q):
        raise ValueError("step_q must be finite and non-negative")
    return float(step_q) / math.sqrt(12.0)


def combine_uncertainties(
    standard_uncertainties: Sequence[float],
    sensitivity_coefficients: Optional[Sequence[float]] = None,
    covariance_pairs: Optional[Sequence[tuple[int, int, float]]] = None,
) -> float:
    """GUM law of propagation of uncertainty: u_c = sqrt(sum((c_i u_i)^2) + 2 sum_{i<j} c_i c_j u(x_i, x_j))."""
    u = [float(x) for x in standard_uncertainties]
    c = [1.0] * len(u) if sensitivity_coefficients is None else [float(x) for x in sensitivity_coefficients]
    if len(u) != len(c):
        raise ValueError("standard_uncertainties and sensitivity_coefficients must have equal length")
    var_sum = sum((ci * ui) ** 2 for ci, ui in zip(c, u))
    if covariance_pairs:
        for i, j, cov_ij in covariance_pairs:
            var_sum += 2.0 * c[i] * c[j] * float(cov_ij)
    if var_sum < 0.0:
        raise ValueError("Combined variance is negative; check covariance inputs")
    return math.sqrt(var_sum)


def expanded_uncertainty(u_combined: float, coverage_factor_k: float) -> float:
    """GUM expanded uncertainty U = k * u_c (explicitly parameterized by k; never assumes k=2 => 95%)."""
    if u_combined < 0.0 or coverage_factor_k <= 0.0:
        raise ValueError("u_combined must be >= 0 and coverage_factor_k > 0")
    return float(coverage_factor_k) * float(u_combined)


def compute_direction_linear_uncertainty_deg(
    speed_mps: float,
    component_sigma_mps: float,
    max_valid_rad: float = 0.5,
) -> Optional[float]:
    """Linearized isotropic low-wind directional uncertainty u(theta) ≈ sigma / v (R04).

    Returns degrees ONLY within the valid linear regime (v > 0 and sigma / v <= max_valid_rad);
    returns None near zero wind speed where the linear approximation breaks down.
    """
    v = float(speed_mps)
    sig = float(component_sigma_mps)
    if not (math.isfinite(v) and math.isfinite(sig)) or v <= 0.0 or sig < 0.0:
        return None
    u_rad = sig / v
    if u_rad > max_valid_rad:
        return None
    return math.degrees(u_rad)
