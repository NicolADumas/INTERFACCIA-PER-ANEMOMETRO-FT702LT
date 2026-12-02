"""Comprehensive automated test suite for GUI Refinement V1.1 (Groups A, B, C, D, E, F)."""

from __future__ import annotations

import csv
import math
import os
from pathlib import Path
import time
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.communication.port_manager import PortManager
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    QualityCode,
    SamplingMode,
    SessionState,
    WindSample,
)
from gui_python.core.preferences import GuiPreferences
from gui_python.gui.main_window import MainWindow
from gui_python.gui.theme import DARK_DAQ_STYLESHEET
from gui_python.gui.widgets.wind_compass import CompassDialCanvas, WindCompassWidget
from gui_python.gui.widgets.wind_speed_plot import (
    AUTO_SCALE_SHRINK_HOLD_TICKS,
    WindSpeedPlotWidget,
)
from gui_python.main import parse_args
from gui_python.storage.exporter import ExportProfile, export_lookup_csv


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_DAQ_STYLESHEET)
    return app


def _make_sample(
    seq: int,
    t_s: float,
    speed: float | None,
    direction: int | None,
    *,
    valid: bool = True,
    qcode: QualityCode = QualityCode.VALID,
    origin_ns: int = 10_000_000_000,
) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="test-gui",
        arduino_ms=int(t_s * 1000),
        arduino_unwrapped_ms=int(t_s * 1000),
        received_monotonic_ns=origin_ns + int(round(t_s * 1_000_000_000)),
        received_timestamp_utc="2026-12-02T15:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=float(direction) if direction is not None else None,
        sensor_status="0" if valid else "TIMEOUT",
        checksum_ok=True if valid else None,
        is_valid=valid,
        quality_code=qcode,
        source=DataSourceType.SIMULATION,
    )


def _mapped_rect(widget: QWidget, ancestor: QWidget) -> QRect:
    top_left = widget.mapTo(ancestor, widget.rect().topLeft())
    return QRect(top_left, widget.rect().size())


def _assert_no_overlap(widgets: list[QWidget], ancestor: QWidget) -> None:
    visible = [w for w in widgets if w.isVisible()]
    for i in range(len(visible)):
        ri = _mapped_rect(visible[i], ancestor)
        for j in range(i + 1, len(visible)):
            rj = _mapped_rect(visible[j], ancestor)
            assert not ri.intersects(rj), (
                f"Overlap detected between {visible[i]} ({ri}) and {visible[j]} ({rj})"
            )


def _create_window(
    qapp,
    tmp_path: Path,
    *,
    auto_simulate: bool = False,
    prefs_path: Path | None = None,
) -> MainWindow:
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    win = MainWindow(
        cfg,
        recordings_dir=tmp_path / "rec",
        preferences_path=prefs_path or (tmp_path / "gui_prefs.json"),
        auto_simulate=auto_simulate,
    )
    win.show()
    qapp.processEvents()
    return win


def _close_window(qapp, win: MainWindow) -> None:
    win._ui_timer.stop()
    win.save_gui_preferences()
    win.controller.shutdown()
    win.close()
    qapp.processEvents()


# =====================================================================
# GROUP A — LAYOUT (GUI-LAYOUT-01 .. GUI-LAYOUT-05)
# =====================================================================


@pytest.mark.parametrize(
    "width,height",
    [
        (1280, 720),
        (1366, 768),
        (1920, 1080),
        (2560, 1440),
        (3840, 2160),
    ],
)
def test_gui_layout_resolutions_no_overlaps_and_no_clipped_buttons(
    qapp, tmp_path: Path, width: int, height: int
):
    """Covers GUI-LAYOUT-01, GUI-LAYOUT-02, GUI-LAYOUT-03, GUI-LAYOUT-04, GUI-LAYOUT-05."""
    win = _create_window(qapp, tmp_path)
    try:
        win.resize(width, height)
        win.flush_responsive_layout()
        qapp.processEvents()

        # Active lower container depends on responsive profile (tabs vs lower_splitter)
        lower_container = win.lower_splitter if win.lower_splitter.isVisible() else win.tabs

        # All primary panels visible with positive dimensions
        for panel in (
            win.connection_panel,
            win.plot_widget,
            win.compass_widget,
            win.measurement_panel,
            lower_container,
        ):
            assert panel.isVisible()
            assert panel.width() > 0 and panel.height() > 0

        # No overlap between top-level connection panel, upper plot/compass, and lower area
        _assert_no_overlap(
            [win.connection_panel, win.plot_widget, win.compass_scroll, win.measurement_panel, lower_container],
            win,
        )
        if win.lower_splitter.isVisible():
            visible_lower_panes = [
                w for w in (win.lookup_widget, win.statistics_panel, win.diagnostics_panel, win.tabs)
                if w.isVisible() and w.parent() is win.lower_splitter
            ]
            assert len(visible_lower_panes) >= 2
            _assert_no_overlap(visible_lower_panes, win)

        # No overlap among ConnectionPanel primary controls
        _assert_no_overlap(
            [
                win.connection_panel.mode_combo,
                win.connection_panel.port_combo,
                win.connection_panel.refresh_btn,
                win.connection_panel.connect_btn,
                win.connection_panel.stop_btn,
            ],
            win.connection_panel,
        )

        # No overlap among MeasurementPanel controls
        _assert_no_overlap(
            [
                win.measurement_panel.ts_preset_combo,
                win.measurement_panel.ts_spin,
                win.measurement_panel.mode_combo,
                win.measurement_panel.save_raw_cb,
                win.measurement_panel.meta_btn,
                win.measurement_panel.start_btn,
                win.measurement_panel.stop_btn,
                win.measurement_panel.reset_btn,
            ],
            win.measurement_panel,
        )

        # No overlap between plot toolbar controls and plotting canvas
        _assert_no_overlap(
            [
                win.plot_widget.window_combo,
                win.plot_widget.scale_preset_combo,
                win.plot_widget.scale_spin,
                win.plot_widget.autoscale_cb,
                win.plot_widget.live_btn,
                win.plot_widget.speed_plot,
            ],
            win.plot_widget,
        )

        # No clipped button labels (allocated width >= font text width)
        for btn in (
            win.connection_panel.refresh_btn,
            win.connection_panel.connect_btn,
            win.connection_panel.stop_btn,
            win.measurement_panel.start_btn,
            win.measurement_panel.stop_btn,
            win.measurement_panel.reset_btn,
            win.plot_widget.live_btn,
        ):
            text_w = btn.fontMetrics().horizontalAdvance(btn.text())
            assert btn.width() >= text_w, f"Button '{btn.text()}' clipped: {btn.width()} < {text_w}"
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP B — TIME AXIS (GUI-TIME-01 .. GUI-TIME-07)
# =====================================================================


def test_gui_time_axis_zero_origin_scrolling_pan_and_reconnect(qapp):
    """Covers GUI-TIME-01 through GUI-TIME-07."""
    plot = WindSpeedPlotWidget(default_window_s=60, default_max_speed_mps=20.0, default_autoscale_y=False)
    plot.resize(700, 360)
    plot.show()
    qapp.processEvents()

    try:
        # GUI-TIME-01: At startup, X-axis is [0, 60] (never negative!)
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(0.0, abs=1e-6)
        assert x_max == pytest.approx(60.0, abs=1e-6)

        buf = AcquisitionBuffer()
        # GUI-TIME-02: Acquisition duration < window (0..30 s) keeps xMin=0, xMax=60
        for i, t in enumerate((0.0, 10.0, 30.0), start=1):
            buf.append(_make_sample(i, t, 5.0 + i, 90))
        plot.update_from_buffer(buf)
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(0.0, abs=1e-6)
        assert x_max == pytest.approx(60.0, abs=1e-6)

        # GUI-TIME-03: Acquisition duration > window (75 s -> 15..75 s; 120 s -> 60..120 s)
        buf.append(_make_sample(4, 75.0, 8.0, 90))
        plot.update_from_buffer(buf)
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(15.0, abs=1e-6)
        assert x_max == pytest.approx(75.0, abs=1e-6)

        buf.append(_make_sample(5, 120.0, 9.0, 90))
        plot.update_from_buffer(buf)
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(60.0, abs=1e-6)
        assert x_max == pytest.approx(120.0, abs=1e-6)

        # GUI-TIME-04: Changing window W during LIVE updates X limits cleanly
        assert plot.set_window_seconds(30) is True
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(90.0, abs=1e-6)
        assert x_max == pytest.approx(120.0, abs=1e-6)

        assert plot.set_window_seconds(300) is True
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(0.0, abs=1e-6)
        assert x_max == pytest.approx(300.0, abs=1e-6)

        # GUI-TIME-05: Manual pan/zoom into negative X is clamped to xMin >= 0.0
        plot.speed_plot.setXRange(-25.0, 35.0, padding=0.0)
        plot._on_manual_pan_zoom()
        assert plot.is_live_follow is False
        x_min, _ = plot.get_x_range()
        assert x_min >= 0.0

        # GUI-TIME-07: Return to LIVE restores exact LIVE window
        plot.set_window_seconds(60)
        plot.return_to_live()
        assert plot.is_live_follow is True
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(60.0, abs=1e-6)
        assert x_max == pytest.approx(120.0, abs=1e-6)

        # GUI-TIME-06: Reconnect resets live origin back to [0, 60]
        buf.clear()
        plot.reset_origin()
        x_min, x_max = plot.get_x_range()
        assert x_min == pytest.approx(0.0, abs=1e-6)
        assert x_max == pytest.approx(60.0, abs=1e-6)
    finally:
        plot.close()


# =====================================================================
# GROUP C — SPEED SCALE (GUI-SCALE-01 .. GUI-SCALE-10)
# =====================================================================


def test_gui_speed_scale_manual_auto_hysteresis_and_out_of_scale(qapp):
    """Covers GUI-SCALE-01..07, GUI-SCALE-09, GUI-SCALE-10."""
    plot = WindSpeedPlotWidget(default_window_s=60, default_max_speed_mps=20.0, default_autoscale_y=False)
    plot.resize(700, 360)
    plot.show()
    qapp.processEvents()

    try:
        # GUI-SCALE-01 & GUI-SCALE-03: Manual presets 5, 10, 20, 50 m/s
        for target in (5.0, 10.0, 20.0, 50.0):
            assert plot.set_max_speed(target) is True
            y_min, y_max = plot.get_y_range()
            assert y_min == pytest.approx(0.0, abs=1e-6)
            assert y_max == pytest.approx(target, abs=1e-6)

        # GUI-SCALE-09: Rejects invalid scale values (0, negative, NaN, Inf, > 50)
        assert plot.set_max_speed(15.0) is True
        for bad in (0.0, -5.0, 0.05, 50.1, math.nan, math.inf, -math.inf):
            assert plot.set_max_speed(bad) is False
        assert plot.manual_max_speed_mps == pytest.approx(15.0)

        # GUI-SCALE-02 & GUI-SCALE-07: Exceeding manual scale shows indicator without altering data
        buf = AcquisitionBuffer()
        buf.append(_make_sample(1, 1.0, 18.5, 45))
        plot.set_max_speed(10.0)
        plot.update_from_buffer(buf)
        assert plot.is_out_of_scale is True
        assert plot.out_of_scale_label.isVisible() is True
        # Underlying sample is completely unaltered
        raw_data = buf.get_plot_data()
        assert float(raw_data.speed_mps[0]) == pytest.approx(18.5)
        # Manual scale is NEVER auto-changed without user request
        assert plot.get_y_range()[1] == pytest.approx(10.0)

        # Increasing manual scale above 18.5 clears the indicator immediately
        plot.set_max_speed(25.0)
        assert plot.is_out_of_scale is False
        assert plot.get_y_range()[1] == pytest.approx(25.0)

        # GUI-SCALE-04, GUI-SCALE-05, GUI-SCALE-06: Auto-scale with headroom, floor, and hysteresis
        empty_buf = AcquisitionBuffer()
        plot.set_autoscale_y(True)
        plot.update_from_buffer(empty_buf)
        assert plot.get_y_range()[0] == pytest.approx(0.0)
        assert plot.get_y_range()[1] >= 5.0  # positive floor when empty

        # Zero wind speed (calm) still preserves positive floor >= 5.0 m/s
        calm_buf = AcquisitionBuffer()
        calm_buf.append(_make_sample(1, 1.0, 0.0, 120, qcode=QualityCode.CALM))
        plot.update_from_buffer(calm_buf)
        assert plot.get_y_range()[1] >= 5.0

        # Rising speed -> immediate expansion with ~10% headroom
        rising_buf = AcquisitionBuffer()
        rising_buf.append(_make_sample(1, 1.0, 20.0, 90))
        plot.update_from_buffer(rising_buf)
        assert plot.get_y_range()[1] == pytest.approx(22.0, abs=0.1)

        # Dropping speed -> hysteresis prevents immediate jump on a single tick, shrinks after sustained ticks
        low_buf = AcquisitionBuffer()
        low_buf.append(_make_sample(2, 2.0, 6.0, 90))
        plot.update_from_buffer(low_buf)
        assert plot.get_y_range()[1] == pytest.approx(22.0, abs=0.1)
        for _ in range(AUTO_SCALE_SHRINK_HOLD_TICKS):
            plot.update_from_buffer(low_buf)
        assert plot.get_y_range()[1] == pytest.approx(6.6, abs=0.1)

        # GUI-SCALE-10: Disabling auto-scale restores last manual max speed (25.0 m/s)
        plot.set_autoscale_y(False)
        assert plot.get_y_range() == pytest.approx((0.0, 25.0), abs=1e-6)
    finally:
        plot.close()


def test_gui_scale_change_does_not_affect_lut_stats_or_csv(qapp, tmp_path: Path):
    """Covers GUI-SCALE-08 & GUI-REGRESSION-03."""
    win = _create_window(qapp, tmp_path)
    try:
        win._connect_simulation("CONSTANT", 20.0, 42)  # Constant 8.5 m/s, 225 deg
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        # Deliberately set manual scale BELOW constant 8.5 m/s (to 5.0 m/s!)
        win.plot_widget.set_autoscale_y(False)
        win.plot_widget.set_max_speed(5.0)
        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value, True)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.get_session_counters().n_lookup_rows < 3:
            qapp.processEvents()
            win._refresh_ui()
            time.sleep(0.03)

        # Change scale mid-recording from 5 -> 30 -> 10 m/s
        win.plot_widget.set_max_speed(30.0)
        win.plot_widget.set_max_speed(10.0)
        win._refresh_ui()

        meta = win.controller.stop_measurement(reason="USER_STOP")
        assert meta is not None
        stats = win.controller.get_session_statistics()
        assert stats.speed_mean_mps == pytest.approx(8.5, abs=0.05)

        db_path = win.controller.session_manager.current_db_path
        assert db_path is not None
        csv_path = export_lookup_csv(db_path, tmp_path / "scale_check.csv", ExportProfile.STANDARD)
        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        assert len(rows) >= 4
        # Every valid exported speed is exact 8.5 m/s despite manual 5 m/s display scale!
        for r in rows[1:]:
            if r[14] == "1":
                assert float(r[9]) == pytest.approx(8.5)
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP D — COMPASS (GUI-COMPASS-01 .. GUI-COMPASS-07)
# =====================================================================


def test_gui_compass_four_areas_circularity_and_states(qapp):
    """Covers GUI-COMPASS-01 through GUI-COMPASS-07."""
    compass = WindCompassWidget()
    compass.resize(340, 420)
    compass.show()
    qapp.processEvents()

    try:
        # GUI-COMPASS-03 & GUI-COMPASS-04: Strict vertical ordering and zero overlap
        r_hdr = _mapped_rect(compass.header_area, compass)
        r_dial = _mapped_rect(compass.dial, compass)
        r_read = _mapped_rect(compass.readout_area, compass)
        r_cfg = _mapped_rect(compass.config_area, compass)

        assert r_hdr.bottom() <= r_dial.top()
        assert r_dial.bottom() <= r_read.top()
        assert r_read.bottom() <= r_cfg.top()
        _assert_no_overlap(
            [compass.header_area, compass.dial, compass.readout_area, compass.config_area],
            compass,
        )

        # GUI-COMPASS-06: Disconnected / no measurement shows dashes, no active needle
        compass.update_state(
            conn_state=ConnectionState.DISCONNECTED,
            last_sample=None,
            last_valid_sample=None,
            is_stale=False,
            last_valid_age_s=None,
        )
        assert compass.dial.direction_deg is None
        assert compass.dial.is_active_valid is False
        assert "---°" in compass.numeric_dir_label.text()

        # GUI-COMPASS-01: Render 0°, 90°, 180°, 270° cleanly via QPixmap
        for deg, expected_card in ((0, "N"), (90, "E"), (180, "S"), (270, "O")):
            s = _make_sample(1, 1.0, 7.2, deg)
            compass.update_state(
                conn_state=ConnectionState.LIVE,
                last_sample=s,
                last_valid_sample=s,
                is_stale=False,
                last_valid_age_s=0.0,
            )
            assert expected_card in compass.numeric_dir_label.text()
            pm = QPixmap(compass.dial.size())
            compass.dial.render(pm)
            assert not pm.isNull()

        # GUI-COMPASS-02 & GUI-COMPASS-05: Circularity inside wide and tall rectangular containers
        dial = CompassDialCanvas()
        for w, h in ((480, 180), (180, 480), (260, 260)):
            dial.resize(w, h)
            cx, cy, radius, pad = dial.compute_dial_geometry()
            assert cx == pytest.approx(w / 2.0)
            assert cy == pytest.approx(h / 2.0)
            # Circle + label margin must stay completely within widget bounds
            assert cx - radius - pad >= -2.0
            assert cx + radius + pad <= w + 2.0
            assert cy - radius - pad >= -2.0
            assert cy + radius + pad <= h + 2.0
            pm = QPixmap(dial.size())
            dial.render(pm)
            assert not pm.isNull()
        dial.close()

        # GUI-COMPASS-07: CALM, STALE, and ERROR states
        calm_s = _make_sample(2, 2.0, 0.0, 145, qcode=QualityCode.CALM)
        compass.update_state(
            conn_state=ConnectionState.LIVE,
            last_sample=calm_s,
            last_valid_sample=calm_s,
            is_stale=False,
            last_valid_age_s=0.0,
        )
        assert compass.dial.is_calm is True
        assert "CALMA" in compass.numeric_dir_label.text()

        valid_s = _make_sample(3, 3.0, 5.0, 90)
        compass.update_state(
            conn_state=ConnectionState.DEGRADED,
            last_sample=valid_s,
            last_valid_sample=valid_s,
            is_stale=True,
            last_valid_age_s=4.2,
        )
        assert compass.dial.is_active_valid is False
        assert "STALE" in compass.status_badge.text()

        err_s = _make_sample(4, 4.0, None, None, valid=False, qcode=QualityCode.TIMEOUT)
        compass.update_state(
            conn_state=ConnectionState.DEGRADED,
            last_sample=err_s,
            last_valid_sample=valid_s,
            is_stale=False,
            last_valid_age_s=1.0,
        )
        assert compass.dial.direction_deg is None
        assert "TIMEOUT" in compass.status_badge.text()
    finally:
        compass.close()


# =====================================================================
# GROUP E — APPLICATION STARTUP & PREFERENCES (APP-START-01 .. APP-START-08)
# =====================================================================


def test_app_startup_hardware_disconnected_and_no_fallback(qapp, tmp_path: Path, monkeypatch):
    """Covers APP-START-01, APP-START-02, APP-START-03, APP-START-04, APP-START-08."""
    # Simulate machine with ZERO COM ports available
    monkeypatch.setattr(PortManager, "list_available_ports", staticmethod(lambda: []))

    # Default CLI args do not enable simulation
    cli_args = parse_args([])
    assert cli_args.simulate is False
    sim_args = parse_args(["--simulate"])
    assert sim_args.simulate is True

    win = _create_window(qapp, tmp_path, auto_simulate=False)
    try:
        # APP-START-01: Hardware, Disconnected, IDLE
        assert win.connection_panel.selected_source_type == DataSourceType.HARDWARE
        assert win.controller.app_state.source_type == DataSourceType.HARDWARE
        assert win.controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert win.controller.session_manager.state == SessionState.IDLE
        assert win.connection_panel.sim_banner.isVisible() is False

        # APP-START-02 & APP-START-03 & APP-START-04: No COM port opened, no simulated data, no fake 0.0 m/s
        time.sleep(0.25)
        qapp.processEvents()
        assert len(win.controller.live_buffer) == 0
        assert win.controller.get_diagnostics().total_queries == 0
        assert win.kpi_speed[1].text() == "--.- m/s"
        assert win.kpi_dir[1].text() == "---°"
        assert win.lookup_widget.model.rowCount() == 0
        assert win.statistics_panel.lbl_mean_spd.text() == "N/D"

        # APP-START-08: Hardware error (e.g. non-existent COM99) must NOT fall back to simulation
        win._connect_hardware("COM99_NONEXISTENT")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.app_state.connection_state != ConnectionState.ERROR:
            qapp.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.ERROR
        assert win.controller.app_state.source_type == DataSourceType.HARDWARE
        assert win.connection_panel.selected_source_type == DataSourceType.HARDWARE
    finally:
        _close_window(qapp, win)


def test_app_startup_explicit_simulate_and_restart_returns_to_hardware(qapp, tmp_path: Path):
    """Covers APP-START-05, APP-START-06, APP-START-07, and GuiPreferences persistence/recovery."""
    prefs_file = tmp_path / "gui_preferences.json"

    # 1. Start with explicit --simulate (APP-START-06), customize visual prefs, close
    win1 = _create_window(qapp, tmp_path, auto_simulate=True, prefs_path=prefs_file)
    try:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win1.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        assert win1.controller.app_state.source_type == DataSourceType.SIMULATION
        win1.plot_widget.set_window_seconds(120)
        win1.plot_widget.set_max_speed(30.0)
        win1.plot_widget.set_autoscale_y(False)
    finally:
        _close_window(qapp, win1)

    assert prefs_file.exists()

    # 2. Restart ordinarily WITHOUT --simulate (APP-START-07):
    #    MUST start in HARDWARE DISCONNECTED, while safely restoring plot window & max speed!
    win2 = _create_window(qapp, tmp_path, auto_simulate=False, prefs_path=prefs_file)
    try:
        assert win2.connection_panel.selected_source_type == DataSourceType.HARDWARE
        assert win2.controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert win2.controller.session_manager.state == SessionState.IDLE
        assert win2.plot_widget.window_s == 120
        assert win2.plot_widget.manual_max_speed_mps == pytest.approx(30.0)
        assert win2.plot_widget.autoscale_y is False

        # APP-START-05: Deliberate user selection of Simulation mode works cleanly
        win2.connection_panel.set_simulation_mode(True, scenario="CONSTANT", seed=5)
        win2.connection_panel.sim_rate_spin.setValue(20.0)
        win2.connection_panel._on_connect_clicked()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win2.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        assert win2.controller.app_state.source_type == DataSourceType.SIMULATION
        assert win2.controller.app_state.connection_state == ConnectionState.LIVE
    finally:
        _close_window(qapp, win2)

    # 3. Corrupt or out-of-range preferences file safely falls back to defaults
    bad_prefs = tmp_path / "corrupt.json"
    bad_prefs.write_text("{not valid json!!!", encoding="utf-8")
    loaded_bad = GuiPreferences.load(bad_prefs)
    assert loaded_bad.plot_window_s == 60
    assert loaded_bad.manual_max_speed_mps == pytest.approx(20.0)

    oob_prefs = tmp_path / "oob.json"
    oob_prefs.write_text(
        '{"plot_window_s": 9999, "manual_max_speed_mps": -50, "window_width": 50}',
        encoding="utf-8",
    )
    loaded_oob = GuiPreferences.load(oob_prefs)
    assert loaded_oob.plot_window_s == 60
    assert loaded_oob.manual_max_speed_mps == pytest.approx(20.0)
    assert loaded_oob.window_width >= 960
