"""V1.5 Scientific & Metrological Refinement validation tests (V01 & V02).

Distinguishes strictly between analytical mathematical validation / software verification
and physical metrological validation (which remains PENDING until controlled lab trials E01..E07).
"""

from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.analysis.data_validation import apply_direction_offset, build_validated_sample
from gui_python.analysis.scientific_analysis import (
    combine_uncertainties,
    compute_circular_statistics,
    compute_direction_linear_uncertainty_deg,
    compute_lag1_autocorrelation,
    compute_resolution_uncertainty,
    compute_scalar_statistics,
    compute_type_a_uncertainty,
    compute_type_b_rectangular,
    compute_vector_wind_statistics,
    effective_sample_size_ar1,
    expanded_uncertainty,
    meteorological_uv_to_polar,
    wind_polar_to_meteorological_uv,
)
from gui_python.communication.ft702lt_direct_protocol import build_nmea_mwv_frame, parse_ft702lt_direct_frame
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    DataSourceType,
    DigitalIntegrity,
    DirectionReference,
    InstrumentalValidity,
    MetrologicalReliability,
    PhysicalSignificance,
    QualityCode,
)
from gui_python.gui.widgets.wind_compass import CircularDirectionFilter
from gui_python.gui.widgets.wind_speed_plot import WindSpeedPlotWidget
from tools.experimental_capture import CSV_COLUMNS, capture_experimental_dataset


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------------
# V01 — Analytical Mathematical Validation (Scalar, Circular, Vector, GUM, Filter)
# ---------------------------------------------------------------------------


def test_v01_scalar_statistics_analytical_and_edge_cases() -> None:
    # Known sequence [2, 4, 4, 4, 5, 5, 7, 9]: mean=5.0, s^2=32/7, s=sqrt(32/7)
    st = compute_scalar_statistics([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0])
    assert st.n_total == 8 and st.n_valid == 8 and st.n_missing == 0
    assert st.mean == pytest.approx(5.0)
    assert st.median == pytest.approx(4.5)
    assert st.min_val == pytest.approx(2.0) and st.max_val == pytest.approx(9.0)
    assert st.sample_variance == pytest.approx(32.0 / 7.0)
    assert st.sample_std == pytest.approx(math.sqrt(32.0 / 7.0))
    assert st.rms == pytest.approx(math.sqrt(232.0 / 8.0))
    assert st.cv == pytest.approx(math.sqrt(32.0 / 7.0) / 5.0)

    # Constant sequence
    sc = compute_scalar_statistics([3.5, 3.5, 3.5, 3.5])
    assert sc.mean == pytest.approx(3.5)
    assert sc.sample_variance == pytest.approx(0.0)
    assert sc.sample_std == pytest.approx(0.0)

    # Single sample -> variance/std undefined (None)
    s1 = compute_scalar_statistics([7.2])
    assert s1.n_valid == 1 and s1.mean == pytest.approx(7.2)
    assert s1.sample_variance is None and s1.sample_std is None

    # Empty & missing/NaN/Inf handling
    se = compute_scalar_statistics([])
    assert se.n_total == 0 and se.n_valid == 0 and se.mean is None

    sm = compute_scalar_statistics([1.0, None, float("nan"), float("inf"), -float("inf"), 3.0])
    assert sm.n_total == 6 and sm.n_valid == 2 and sm.n_missing == 4
    assert sm.missing_fraction == pytest.approx(4.0 / 6.0)
    assert sm.mean == pytest.approx(2.0)


def test_v01_circular_and_vector_statistics_analytical() -> None:
    # 359° and 1° -> circular mean = 0.0°
    c_north = compute_circular_statistics([359.0, 1.0])
    assert c_north.is_indeterminate is False
    assert c_north.mean_direction_deg == pytest.approx(0.0, abs=1e-6)
    assert c_north.resultant_length == pytest.approx(math.cos(math.radians(1.0)), abs=1e-6)
    assert c_north.circular_variance == pytest.approx(1.0 - c_north.resultant_length, abs=1e-9)
    assert c_north.circular_std_deg == pytest.approx(
        math.degrees(math.sqrt(-2.0 * math.log(c_north.resultant_length))), abs=1e-6
    )

    # Opposing angles 0° and 180° -> null resultant, indeterminate (never arbitrary angle)
    c_opp = compute_circular_statistics([0.0, 180.0])
    assert c_opp.is_indeterminate is True
    assert c_opp.mean_direction_deg is None
    assert c_opp.resultant_length == pytest.approx(0.0, abs=1e-9)

    # Uniformly distributed angles 0, 90, 180, 270 -> null resultant, indeterminate
    c_unif = compute_circular_statistics([0.0, 90.0, 180.0, 270.0])
    assert c_unif.is_indeterminate is True
    assert c_unif.mean_direction_deg is None
    assert c_unif.resultant_length == pytest.approx(0.0, abs=1e-9)

    # Meteorological polar <-> (u_E, u_N) convention (R04):
    # North wind (0°): blows southward -> u_E = 0, u_N = -v
    ue, un = wind_polar_to_meteorological_uv(10.0, 0.0)
    assert ue == pytest.approx(0.0, abs=1e-9) and un == pytest.approx(-10.0, abs=1e-9)
    spd_back, dir_back = meteorological_uv_to_polar(ue, un)
    assert spd_back == pytest.approx(10.0) and dir_back == pytest.approx(0.0, abs=1e-9)

    # East wind (90°): blows westward -> u_E = -v, u_N = 0
    ue_e, un_e = wind_polar_to_meteorological_uv(5.0, 90.0)
    assert ue_e == pytest.approx(-5.0, abs=1e-9) and un_e == pytest.approx(0.0, abs=1e-9)
    spd_e, dir_e = meteorological_uv_to_polar(ue_e, un_e)
    assert spd_e == pytest.approx(5.0) and dir_e == pytest.approx(90.0, abs=1e-9)

    # Distinction: scalar mean speed != vector mean speed when directions oppose
    vw_opp = compute_vector_wind_statistics([4.0, 4.0], [0.0, 180.0])
    assert vw_opp.scalar_mean_speed_mps == pytest.approx(4.0)
    assert vw_opp.vector_mean_speed_mps == pytest.approx(0.0, abs=1e-9)
    assert vw_opp.is_indeterminate is True and vw_opp.vector_mean_direction_deg is None

    # Distinction: speed-weighted vector mean != unit circular mean
    vw_w = compute_vector_wind_statistics([10.0, 1.0], [0.0, 90.0])
    cu_w = compute_circular_statistics([0.0, 90.0])
    assert cu_w.mean_direction_deg == pytest.approx(45.0, abs=1e-6)
    assert vw_w.vector_mean_direction_deg == pytest.approx(math.degrees(math.atan2(1.0, 10.0)), abs=1e-4)


def test_v01_gum_uncertainty_autocorrelation_and_filter_analytical() -> None:
    # Type B rectangular & quantization resolution
    assert compute_type_b_rectangular(0.5) == pytest.approx(0.5 / math.sqrt(3.0))
    assert compute_resolution_uncertainty(0.1) == pytest.approx(0.1 / math.sqrt(12.0))

    # Combined & expanded uncertainty (independent + correlated with covariance)
    uc_ind = combine_uncertainties([0.3, 0.4])
    assert uc_ind == pytest.approx(0.5)
    assert expanded_uncertainty(uc_ind, 2.0) == pytest.approx(1.0)

    uc_cov = combine_uncertainties([0.3, 0.4], sensitivity_coefficients=[1.0, 1.0], covariance_pairs=[(0, 1, 0.06)])
    assert uc_cov == pytest.approx(math.sqrt(0.09 + 0.16 + 0.12))

    # Independent vs autocorrelated series (R08 / R09)
    rng = np.random.default_rng(42)
    indep = rng.normal(5.0, 0.5, size=200).tolist()
    ua_ind = compute_type_a_uncertainty(indep)
    assert ua_ind.u_a_independent == pytest.approx(ua_ind.sample_std / math.sqrt(200))

    # Strongly AR(1)-correlated series (phi = 0.85) -> r1 > 0.6 and N_eff << N
    corr = [0.0]
    for _ in range(199):
        corr.append(0.85 * corr[-1] + float(rng.normal(0.0, 0.3)))
    r1 = compute_lag1_autocorrelation(corr)
    assert r1 is not None and r1 > 0.6
    n_eff = effective_sample_size_ar1(len(corr), r1)
    assert n_eff < len(corr) * 0.4
    ua_corr = compute_type_a_uncertainty(corr)
    assert ua_corr.u_a_autocorrelated is not None and ua_corr.u_a_autocorrelated > ua_corr.u_a_independent

    # Linearized low-wind directional uncertainty u(theta) ≈ sigma / v (valid vs near-zero None)
    assert compute_direction_linear_uncertainty_deg(10.0, 0.5) == pytest.approx(math.degrees(0.05))
    assert compute_direction_linear_uncertainty_deg(0.0, 0.5) is None
    assert compute_direction_linear_uncertainty_deg(0.1, 0.5) is None  # sigma/v = 5 rad >> 0.5 rad

    # Analytical 180-deg reversal curve: R(t) = |2 exp(-t / tau) - 1|
    tau = 0.800
    f = CircularDirectionFilter(tau_signal_s=tau)
    t0 = 1_000_000_000
    f.update(0.0, t0, connection_id="an", sequence_id=1)
    for k in range(1, 10):
        t_s = k * 0.200
        _, r_meas, _ = f.update(180.0, t0 + int(t_s * 1e9), connection_id="an", sequence_id=k + 1)
        r_exact = abs(2.0 * math.exp(-t_s / tau) - 1.0)
        assert r_meas == pytest.approx(r_exact, abs=1e-6)


# ---------------------------------------------------------------------------
# V02 — Software Validation (R03 Q1-Q4, R05 Ref, R06 D0-D3, R11 Graph, R12 Export)
# ---------------------------------------------------------------------------


def test_v02_r03_r05_quality_separation_and_sensor_relative_default() -> None:
    cfg = AppConfig()
    assert cfg.acquisition.direction_reference == "SENSOR_RELATIVE"
    assert cfg.acquisition.calm_speed_threshold_mps == 0.0

    # Real COM4 calm frame: Q1=OK, Q2=VALID, Q3=CALM_DIRECTION_INDETERMINATE, Q4=UNVERIFIED_CALIBRATION
    parsed = parse_ft702lt_direct_frame("$WIMWV,266,R,000.0,M,A*3C\r\n")
    s_calm = build_validated_sample(
        sequence_id=1,
        connection_id="com4",
        received_monotonic_ns=1_000_000_000,
        received_timestamp_utc="2026-12-16T12:00:00Z",
        wind_speed_mps=parsed.wind_speed_mps,
        wind_dir_raw_deg=parsed.wind_dir_deg,
        sensor_status=parsed.sensor_status,
        checksum_ok=parsed.checksum_ok,
        source=DataSourceType.DIRECT_RS485,
        valid_sensor_statuses=parsed.valid_sensor_statuses,
    )
    assert s_calm.wind_dir_raw_deg == 266
    assert s_calm.direction_reference == DirectionReference.SENSOR_RELATIVE
    q = s_calm.quality_dimensions
    assert q.digital_integrity == DigitalIntegrity.OK
    assert q.instrumental_validity == InstrumentalValidity.VALID
    assert q.physical_significance == PhysicalSignificance.CALM_DIRECTION_INDETERMINATE
    assert q.metrological_reliability == MetrologicalReliability.UNVERIFIED_CALIBRATION

    # Non-zero offset without physical verification -> UNVERIFIED_OFFSET (never TRUE_NORTH_VERIFIED)
    s_off = build_validated_sample(
        sequence_id=2,
        connection_id="com4",
        received_monotonic_ns=1_200_000_000,
        received_timestamp_utc="2026-12-16T12:00:00.200Z",
        wind_speed_mps=3.5,
        wind_dir_raw_deg=350,
        sensor_status="A",
        checksum_ok=True,
        source=DataSourceType.DIRECT_RS485,
        direction_offset_deg=25.0,
        valid_sensor_statuses=("A",),
    )
    assert s_off.wind_dir_corrected_deg == pytest.approx(15.0)
    assert s_off.direction_reference == DirectionReference.UNVERIFIED_OFFSET
    assert s_off.quality_dimensions.physical_significance == PhysicalSignificance.DIRECTION_DEFINED
    assert s_off.quality_dimensions.metrological_reliability == MetrologicalReliability.UNVERIFIED_CALIBRATION


def test_v02_r06_r11_ring_buffer_preserves_calm_raw_dir_and_lossless_plot(qapp: QApplication) -> None:
    buf = AcquisitionBuffer(max_samples=12000, max_seconds=600.0)
    t0 = 1_000_000_000

    # Insert CALM sample (raw_dir=266 preserved in D0, masked NaN in D3 plot) + VALID sample
    s_calm = build_validated_sample(
        sequence_id=10,
        connection_id="r06",
        received_monotonic_ns=t0,
        received_timestamp_utc="2026-12-16T12:00:00Z",
        wind_speed_mps=0.0,
        wind_dir_raw_deg=266,
        sensor_status="A",
        checksum_ok=True,
        source=DataSourceType.DIRECT_RS485,
        valid_sensor_statuses=("A",),
    )
    s_val = build_validated_sample(
        sequence_id=11,
        connection_id="r06",
        received_monotonic_ns=t0 + 200_000_000,
        received_timestamp_utc="2026-12-16T12:00:00.200Z",
        wind_speed_mps=2.4,
        wind_dir_raw_deg=120,
        sensor_status="A",
        checksum_ok=True,
        source=DataSourceType.DIRECT_RS485,
        direction_offset_deg=10.0,
        valid_sensor_statuses=("A",),
    )
    buf.append(s_calm)
    buf.append(s_val)

    raw_snap = buf.get_raw_snapshot()
    assert raw_snap.sequence_id.tolist() == [10, 11]
    assert raw_snap.raw_direction_deg[0] == pytest.approx(266.0)  # R06: NOT lost in CALMA!
    assert raw_snap.calm_mask.tolist() == [True, False]
    assert raw_snap.corrected_direction_deg[1] == pytest.approx(130.0)

    plot_data = buf.get_plot_data()
    assert math.isnan(float(plot_data.direction_deg[0]))  # D3 masks CALM direction for graph
    assert float(plot_data.direction_deg[1]) == pytest.approx(130.0)

    # R11: separate direction extrema preservation when explicit decimation is invoked
    t_arr = np.arange(100, dtype=np.float64) * 0.2
    spd_const = np.full(100, 5.0, dtype=np.float64)
    dir_spike = np.full(100, 90.0, dtype=np.float64)
    dir_spike[50] = 270.0  # Direction spike while speed is strictly constant!
    val_mask = np.ones(100, dtype=bool)
    _, _, d_dec, _ = AcquisitionBuffer.downsample_peak_preserving(
        t_arr, spd_const, dir_spike, val_mask, max_points=25
    )
    assert 270.0 in d_dec  # Direction extremum MUST survive even when speed is flat!

    # R11: default WindSpeedPlotWidget max_points >= 3000 (lossless 600 s @ 5 Hz)
    pw = WindSpeedPlotWidget()
    try:
        assert pw.max_points >= 3000
    finally:
        pw.close()


def test_v02_r12_standalone_experimental_capture_csv_and_metadata(tmp_path: Path) -> None:
    frames = [
        build_nmea_mwv_frame(266, 0.0, status="A").encode("ascii"),
        build_nmea_mwv_frame(45, 3.2, status="A").encode("ascii"),
        build_nmea_mwv_frame(50, 3.4, status="A").encode("ascii"),
    ]

    class _MockSer:
        def __init__(self, **kwargs):
            self.is_open = True
            self._idx = 0
            self._t0 = time.monotonic()

        @property
        def in_waiting(self) -> int:
            return 32 if self._idx < len(frames) else 0

        def read(self, size: int = 64) -> bytes:
            if self._idx < len(frames):
                out = frames[self._idx]
                self._idx += 1
                time.sleep(0.05)
                return out
            time.sleep(0.02)
            return b""

        def write(self, data: bytes) -> int:
            return len(data)

        def flush(self) -> None:
            pass

        def close(self) -> None:
            self.is_open = False

    out_csv = tmp_path / "e01_test.csv"
    meta = capture_experimental_dataset(
        port="COM_MOCK",
        duration_s=0.45,
        output_csv=out_csv,
        trial_id="E01_UNIT_TEST",
        sensor_id="FT702LT_TEST",
        conditions="Mock controlled verification",
        serial_factory=lambda **kw: _MockSer(**kw),
    )
    assert out_csv.exists()
    meta_path = out_csv.with_suffix(".meta.json")
    assert meta_path.exists()
    assert meta["rows_written"] == 3
    assert meta["valid_rows"] == 3
    assert meta["calm_rows"] == 1

    with out_csv.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == CSV_COLUMNS
        rows = list(reader)
    assert len(rows) == 3
    # Row 0: CALM preserves original raw_dir=266, Q3=CALM_DIRECTION_INDETERMINATE, no filtered_dir
    assert rows[0]["raw_dir_deg"] == "266"
    assert rows[0]["q3_physical_significance"] == "CALM_DIRECTION_INDETERMINATE"
    assert rows[0]["q4_metrological_reliability"] == "UNVERIFIED_CALIBRATION"
    assert rows[0]["filtered_dir_deg"] == ""
    # Row 2: VALID has separate raw_dir and filtered_dir
    assert rows[2]["raw_dir_deg"] == "50"
    assert rows[2]["filtered_dir_deg"] != ""
    assert json.loads(meta_path.read_text(encoding="utf-8"))["trial_id"] == "E01_UNIT_TEST"
