"""V1.4 Phase 1 — Compass validation & circular graphical damping tests."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.ft702lt_direct_protocol import parse_ft702lt_direct_frame
from gui_python.core.models import ConnectionState, DataSourceType, QualityCode
from gui_python.gui.widgets.wind_compass import (
    CircularDirectionFilter,
    WindCompassWidget,
    direction_to_cardinal_it,
    shortest_angular_delta,
)


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_shortest_angular_delta_all_critical_transitions() -> None:
    assert shortest_angular_delta(350.0, 10.0) == pytest.approx(20.0)
    assert shortest_angular_delta(10.0, 350.0) == pytest.approx(-20.0)
    assert shortest_angular_delta(359.0, 0.0) == pytest.approx(1.0)
    assert shortest_angular_delta(0.0, 359.0) == pytest.approx(-1.0)
    # 180-degree reversal is deterministic and finite
    assert abs(shortest_angular_delta(0.0, 180.0)) == pytest.approx(180.0)
    assert abs(shortest_angular_delta(90.0, 270.0)) == pytest.approx(180.0)


def test_real_com4_calm_frame_pipeline_and_calm_state(qapp: QApplication) -> None:
    """Verify exact observed COM4 frame `$WIMWV,266,R,000.0,M,A*3C` triggers CALMA cleanly."""
    parsed = parse_ft702lt_direct_frame("$WIMWV,266,R,000.0,M,A*3C\r\n")
    assert parsed.ok is True
    assert parsed.checksum_ok is True
    assert parsed.wind_dir_deg == 266
    assert parsed.wind_speed_mps == pytest.approx(0.0)

    sample = build_validated_sample(
        sequence_id=987,
        connection_id="com4",
        received_monotonic_ns=1_000_000_000,
        received_timestamp_utc="2026-12-16T08:37:00Z",
        wind_speed_mps=parsed.wind_speed_mps,
        wind_dir_raw_deg=parsed.wind_dir_deg,
        sensor_status=parsed.sensor_status,
        checksum_ok=parsed.checksum_ok,
        source=DataSourceType.DIRECT_RS485,
        direction_offset_deg=0.0,
        calm_threshold_mps=0.0,
        valid_sensor_statuses=parsed.valid_sensor_statuses,
    )
    assert sample.is_valid is True
    assert sample.quality_code == QualityCode.CALM
    assert sample.wind_dir_raw_deg == 266

    w = WindCompassWidget()
    try:
        w.update_state(
            conn_state=ConnectionState.LIVE,
            last_sample=sample,
            last_valid_sample=sample,
            is_stale=False,
            last_valid_age_s=0.0,
        )
        assert w.dial.is_calm is True
        assert w.dial.display_direction_deg is None
        assert w.dial.is_animating is False
        assert "CALMA" in w.status_badge.text()
        assert "266°" in w.detail_label.text()
    finally:
        w.close()


def test_circular_damping_wraps_calm_and_disconnect_zero_work(qapp: QApplication) -> None:
    w = WindCompassWidget()
    try:
        dial = w.dial
        assert dial.damping_enabled is True

        # First valid reading snaps directly (no sweep from None)
        dial.set_reading(direction_deg=350.0, is_active_valid=True, is_calm=False)
        assert dial.direction_deg == pytest.approx(350.0)
        assert dial.display_direction_deg == pytest.approx(350.0)
        assert dial.is_animating is False

        # 350 -> 10 must rotate clockwise across North (+20 deg), NEVER backward via 180 deg!
        dial.set_reading(direction_deg=10.0, is_active_valid=True, is_calm=False)
        assert dial.direction_deg == pytest.approx(10.0)  # Exact numeric target untouched
        assert dial.is_animating is True
        dial.step_damping(alpha=0.5)
        assert dial.display_direction_deg == pytest.approx(0.0, abs=1e-6)
        for _ in range(25):
            dial.step_damping(alpha=0.5)
        assert dial.display_direction_deg == pytest.approx(10.0, abs=0.25)
        assert dial.is_animating is False  # Zero-Work: timer stops on convergence!

        # 10 -> 350 must rotate counter-clockwise across North (-20 deg)
        dial.set_reading(direction_deg=350.0, is_active_valid=True, is_calm=False)
        dial.step_damping(alpha=0.5)
        assert dial.display_direction_deg == pytest.approx(0.0, abs=1e-6)

        # 359 -> 0 and 0 -> 359
        dial.set_damping_enabled(False)
        dial.set_reading(direction_deg=359.0, is_active_valid=True, is_calm=False)
        dial.set_damping_enabled(True)
        dial.set_reading(direction_deg=0.0, is_active_valid=True, is_calm=False)
        dial.step_damping(alpha=0.5)
        assert dial.display_direction_deg == pytest.approx(359.5, abs=0.1)

        # 180-degree reversal converges cleanly without oscillation
        dial.set_damping_enabled(False)
        dial.set_reading(direction_deg=0.0, is_active_valid=True, is_calm=False)
        dial.set_damping_enabled(True)
        dial.set_reading(direction_deg=180.0, is_active_valid=True, is_calm=False)
        for _ in range(40):
            dial.step_damping(alpha=0.35)
        assert dial.display_direction_deg == pytest.approx(180.0, abs=0.25)
        assert dial.is_animating is False

        # P4: Entering CALM stops timer & hides needle (preserving last rendered angle internally);
        # exiting CALM with damping ON applies brief reappear hysteresis & smooth re-entry (no bypass snap)
        dial.set_reading(direction_deg=45.0, is_active_valid=True, is_calm=False)
        assert dial.is_animating is True
        dial.set_reading(direction_deg=45.0, is_active_valid=True, is_calm=True)
        assert dial.is_animating is False
        assert dial.needle_visible is False
        assert dial.display_direction_deg is None
        assert dial.last_display_direction_deg is not None
        # First isolated valid sample after CALM stays hidden (prevents 0.0<->0.1 m/s flash)
        dial.set_reading(direction_deg=210.0, is_active_valid=True, is_calm=False)
        assert dial.needle_visible is False
        assert dial.display_direction_deg is None
        # Second consecutive valid sample confirms sustained wind -> reappears smoothly with damping
        dial.set_reading(direction_deg=215.0, is_active_valid=True, is_calm=False)
        assert dial.needle_visible is True
        assert dial.is_animating is True
        for _ in range(40):
            dial.step_damping(alpha=0.35)
        assert dial.display_direction_deg == pytest.approx(215.0, abs=0.25)
        assert dial.is_animating is False

        # Disconnecting mid-interpolation stops timer immediately, clears needle & preserved angle
        dial.set_reading(direction_deg=300.0, is_active_valid=True, is_calm=False)
        assert dial.is_animating is True
        dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
        assert dial.is_animating is False
        assert dial.needle_visible is False
        assert dial.display_direction_deg is None
        assert dial.last_display_direction_deg is None

        # Checkbox disables damping cleanly (and disables graphical reappear hysteresis)
        w.damping_checkbox.setChecked(False)
        assert dial.damping_enabled is False
        dial.set_reading(direction_deg=90.0, is_active_valid=True, is_calm=False)
        dial.set_reading(direction_deg=270.0, is_active_valid=True, is_calm=False)
        assert dial.display_direction_deg == pytest.approx(270.0)
        assert dial.is_animating is False

        assert direction_to_cardinal_it(0.0) == "N"
        assert direction_to_cardinal_it(90.0) == "E"
        assert direction_to_cardinal_it(180.0) == "S"
        assert direction_to_cardinal_it(270.0) == "O"
    finally:
        w.close()


def test_p1_p2_p3_p4_layout_stability_calm_zerowork_and_monotonic_damping(qapp: QApplication) -> None:
    """Verify P1 (0 QPixmap rebuilds / 0 dial resizes on CALM<->VALID), P2 (0 paints in continuous CALM),
    P4 (0 needle flashes on alternating 0.0/0.1 m/s while preserving raw numeric readout), and
    P3 (exact monotonic alpha = 1 - exp(-dt / tau) circular step).
    """
    import math

    w = WindCompassWidget()
    try:
        w.resize(320, 480)
        w.show()
        qapp.processEvents()

        dial = w.dial
        from PySide6.QtCore import Qt

        assert dial.damping_tau_s == pytest.approx(0.250)
        assert dial._anim_timer.interval() == 16
        assert dial._anim_timer.timerType() == Qt.TimerType.PreciseTimer

        # Prime with initial CALM sample and let initial QPixmap build settle
        def _mk(seq: int, spd: float, raw_dir: int):
            return build_validated_sample(
                sequence_id=seq,
                connection_id="p_test",
                received_monotonic_ns=1_000_000_000 + seq * 200_000_000,
                received_timestamp_utc="2026-12-16T10:00:00Z",
                wind_speed_mps=spd,
                wind_dir_raw_deg=raw_dir,
                sensor_status="A",
                checksum_ok=True,
                source=DataSourceType.DIRECT_RS485,
                direction_offset_deg=0.0,
                calm_threshold_mps=0.0,
                valid_sensor_statuses=("A",),
            )

        s0 = _mk(1, 0.0, 266)
        w.update_state(conn_state=ConnectionState.LIVE, last_sample=s0, last_valid_sample=s0, is_stale=False, last_valid_age_s=0.0)
        qapp.processEvents()

        base_builds = dial.static_cache_builds
        base_height = dial.height()
        base_paints = dial.paint_count

        # P2: 6 consecutive CALM samples with wildly changing raw direction -> 0 dial paints!
        for idx, raw_d in enumerate((12, 188, 305, 74, 241, 15), start=2):
            sc = _mk(idx, 0.0, raw_d)
            w.update_state(conn_state=ConnectionState.LIVE, last_sample=sc, last_valid_sample=sc, is_stale=False, last_valid_age_s=0.0)
            qapp.processEvents()
            assert f"{raw_d}°" in w.detail_label.text()
        assert dial.paint_count == base_paints
        assert dial.static_cache_builds == base_builds
        assert dial.height() == base_height

        # P1 + P4: Alternating 0.0 / 0.1 m/s -> 0 QPixmap rebuilds, 0 height changes, 0 needle flashes!
        for idx, (spd, raw_d) in enumerate([(0.1, 42), (0.0, 271), (0.1, 315), (0.0, 198), (0.1, 12), (0.0, 260)], start=10):
            sa = _mk(idx, spd, raw_d)
            w.update_state(conn_state=ConnectionState.LIVE, last_sample=sa, last_valid_sample=sa, is_stale=False, last_valid_age_s=0.0)
            qapp.processEvents()
            assert dial.height() == base_height
            assert dial.static_cache_builds == base_builds
            assert dial.needle_visible is False
            if spd > 0.0:
                assert w.status_badge.text() == "LIVE"
                assert f"{raw_d:05.1f}°" in w.numeric_dir_label.text()
            else:
                assert w.status_badge.text() == "CALMA"

        # P3: Exact monotonic dt/tau formula verification
        dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
        dial.set_reading(direction_deg=350.0, is_active_valid=True, is_calm=False)
        dial.set_reading(direction_deg=10.0, is_active_valid=True, is_calm=False)
        dt_test = 0.050
        expected_alpha = 1.0 - math.exp(-dt_test / dial.damping_tau_s)
        expected_angle = (350.0 + expected_alpha * 20.0) % 360.0
        dial.step_damping(dt_s=dt_test)
        assert dial.display_direction_deg == pytest.approx(expected_angle, abs=1e-4)
    finally:
        w.close()


def test_circular_signal_filter_coherence_opposite_scatter_real_rotation_and_bypass(qapp: QApplication) -> None:
    """Verify O(1) CircularDirectionFilter:
    - Exact vector math (no per-step renormalization), monotonic timestamps, no 60 FPS re-feeding
    - Opposing directions & near-zero vectors drop R < 0.25 and hold angle without arbitrary 360 spins
    - Real progressive 360-degree rotation tracks smoothly with high R
    - Prolonged calm & disconnect reset cleanly; raw numeric readout never altered
    - Disabling damping checkbox bypasses BOTH visual filters immediately
    """
    import math

    filt = CircularDirectionFilter(tau_signal_s=0.800)
    t0 = 1_000_000_000

    # 1. Exact vector math + deduplication (same sample never re-fed)
    d1, r1, coh1 = filt.update(350.0, t0, connection_id="c1", sequence_id=1)
    assert d1 == pytest.approx(350.0)
    assert r1 == pytest.approx(1.0)
    assert coh1 is True
    assert filt.update_count == 1

    # Duplicate call with same key must NOT advance filter
    filt.update(350.0, t0, connection_id="c1", sequence_id=1)
    assert filt.update_count == 1

    # Second sample at +200 ms -> exact exponential vector average across 359/0
    d2, r2, coh2 = filt.update(10.0, t0 + 200_000_000, connection_id="c1", sequence_id=2)
    beta = 1.0 - math.exp(-0.200 / 0.800)
    ex = (1.0 - beta) * math.cos(math.radians(350.0)) + beta * math.cos(math.radians(10.0))
    ey = (1.0 - beta) * math.sin(math.radians(350.0)) + beta * math.sin(math.radians(10.0))
    assert filt.filtered_x == pytest.approx(ex, abs=1e-6)
    assert filt.filtered_y == pytest.approx(ey, abs=1e-6)
    assert r2 == pytest.approx(math.hypot(ex, ey), abs=1e-6)
    assert r2 < 1.0  # Not renormalized!
    assert d2 == pytest.approx(math.degrees(math.atan2(ey, ex)) % 360.0, abs=1e-4)
    assert coh2 is True

    # 2. Alternating opposing directions (20° <-> 200°) drop R < 0.25 and hold direction without 360 spin
    filt.reset()
    held_angles: list[float] = []
    for i in range(25):
        ang = 20.0 if i % 2 == 0 else 200.0
        fd, rv, coh = filt.update(ang, t0 + i * 200_000_000, connection_id="c2", sequence_id=i + 1)
        assert fd is not None
        held_angles.append(fd)
    assert filt.coherence_r < 0.25
    assert filt.is_coherent is False
    total_exc = sum(abs(shortest_angular_delta(held_angles[i - 1], held_angles[i])) for i in range(1, len(held_angles)))
    assert total_exc == pytest.approx(0.0, abs=1e-6)

    # 3. Real progressive 360-degree rotation (60 deg/s) is NOT blocked and preserves high R
    filt.reset()
    rot_angles: list[float] = []
    min_r = 1.0
    for i in range(35):
        ang = (i * 12.0) % 360.0
        fd, rv, coh = filt.update(ang, t0 + i * 200_000_000, connection_id="c3", sequence_id=i + 1)
        assert fd is not None and coh is True
        rot_angles.append(fd)
        min_r = min(min_r, rv)
    net_rot = sum(shortest_angular_delta(rot_angles[i - 1], rot_angles[i]) for i in range(1, len(rot_angles)))
    assert net_rot >= 350.0
    assert min_r > 0.70

    # 4. Prolonged calm (> 3.0 s) resets stale pre-calm direction cleanly
    filt.notify_calm(t0 + 40 * 200_000_000)
    filt.notify_calm(t0 + 40 * 200_000_000 + 3_500_000_000)
    fd_post, r_post, coh_post = filt.update(
        180.0, t0 + 40 * 200_000_000 + 3_700_000_000, connection_id="c3", sequence_id=100
    )
    assert fd_post == pytest.approx(180.0)
    assert r_post == pytest.approx(1.0)
    assert coh_post is True

    # 5. Full WindCompassWidget check: instability cue without layout resize & raw numeric preserved;
    #    unchecking damping bypasses BOTH visual filters immediately!
    w = WindCompassWidget()
    try:
        w.resize(320, 480)
        w.show()
        qapp.processEvents()
        base_h = w.dial.height()
        base_builds = w.dial.static_cache_builds

        def _mk(seq: int, spd: float, raw_d: int, ts_ns: int):
            return build_validated_sample(
                sequence_id=seq,
                connection_id="w_circ",
                received_monotonic_ns=ts_ns,
                received_timestamp_utc="2026-12-16T11:00:00Z",
                wind_speed_mps=spd,
                wind_dir_raw_deg=raw_d,
                sensor_status="A",
                checksum_ok=True,
                source=DataSourceType.DIRECT_RS485,
                direction_offset_deg=0.0,
                calm_threshold_mps=0.0,
                valid_sensor_statuses=("A",),
            )

        for i in range(20):
            raw_d = 20 if i % 2 == 0 else 200
            s = _mk(i + 1, 1.5, raw_d, t0 + i * 200_000_000)
            w.update_state(conn_state=ConnectionState.LIVE, last_sample=s, last_valid_sample=s, is_stale=False, last_valid_age_s=0.0)
            qapp.processEvents()
            # Raw instantaneous numeric readout and scientific LIVE badge MUST stay untouched
            assert w.status_badge.text() == "LIVE"
            assert f"{raw_d:05.1f}°" in w.numeric_dir_label.text()
            assert w.dial.height() == base_h
            assert w.dial.static_cache_builds == base_builds

        assert w.signal_filter.is_coherent is False
        assert w.dial.direction_unstable is True
        assert "Dir. instabile" in w.detail_label.text()
        assert w.signal_filter.update_count == 20  # Strictly 1 update per new sample!

        # Bypass both visual filters via checkbox OFF -> snaps immediately to exact raw 200.0°
        w.damping_checkbox.setChecked(False)
        qapp.processEvents()
        assert w.dial.direction_unstable is False
        assert w.dial.display_direction_deg == pytest.approx(200.0)
    finally:
        w.close()
