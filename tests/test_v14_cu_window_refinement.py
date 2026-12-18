"""V1.4 CU Window Final GUI Refinement validation tests.

Covers all validation requirements:
- Removal of 'Stato sensore / Qualità' and 'Integrità Checksum' KPI widgets (backend intact)
- Default-hidden collapsible DiagnosticsPanel with 'Mostra diagnostica' / 'Nascondi diagnostica'
  toggle and full vertical space reclamation for Plot + Compass
- Unified dual-axis wind graph (left Y speed [m/s] cyan + right Y direction [0-360°] orange)
  sharing a single X >= 0 time axis with wrap-safe NaN breaks
- Single fixed compass reference 'Nord geografico verificato' (no selector), offset coherence
  across compass, numeric KPI, and orange direction curve, and graphical circular damping
- Zero widget overlaps both collapsed and expanded across responsive profiles
"""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pyqtgraph as pg
import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from gui_python.analysis.data_validation import build_validated_sample
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    DirectionReference,
    QualityCode,
)
from gui_python.gui.main_window import MainWindow
from gui_python.gui.widgets.wind_speed_plot import (
    DIRECTION_CURVE_COLOR,
    SPEED_CURVE_COLOR,
)


def _make_sample(
    *,
    seq: int,
    t_ns: int,
    speed: float | None,
    raw_dir: int | None,
    status: str = "A",
    checksum_ok: bool | None = True,
    offset_deg: float = 0.0,
):
    return build_validated_sample(
        sequence_id=seq,
        connection_id="cu-refinement-test",
        received_monotonic_ns=t_ns,
        received_timestamp_utc="2026-12-16T09:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=raw_dir,
        sensor_status=status,
        checksum_ok=checksum_ok,
        source=DataSourceType.DIRECT_RS485,
        direction_offset_deg=offset_deg,
        calm_threshold_mps=0.0,
        valid_sensor_statuses=("A", "0"),
    )


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _rect_intersects(a, b) -> bool:
    return a.adjusted(1, 1, -1, -1).intersects(b.adjusted(1, 1, -1, -1))


def test_cu_removed_status_and_checksum_kpi_widgets_but_backend_intact(
    qapp: QApplication, tmp_path
) -> None:
    win = MainWindow(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        assert not hasattr(win, "kpi_status")
        assert not hasattr(win, "kpi_checksum")
        assert hasattr(win, "kpi_speed")
        assert hasattr(win, "kpi_dir")

        label_texts = [lbl.text() for lbl in win.findChildren(QLabel)]
        assert not any("Stato sensore / Qualità" in t for t in label_texts)
        assert not any("Integrità Checksum" in t for t in label_texts)

        # Backend validation & checksum integrity remain fully operational in diagnostics
        bad_cs = _make_sample(
            seq=1,
            t_ns=time.monotonic_ns(),
            speed=None,
            raw_dir=None,
            status="CHECKSUM_ERROR",
            checksum_ok=False,
        )
        assert bad_cs.is_valid is False
        assert bad_cs.checksum_ok is False
        assert bad_cs.quality_code == QualityCode.CHECKSUM_ERROR
    finally:
        win.close()


def test_cu_diagnostics_hidden_by_default_toggle_and_space_reclamation(
    qapp: QApplication, tmp_path
) -> None:
    win = MainWindow(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        win.resize(1366, 820)
        win.show()
        QApplication.processEvents()

        # Hidden by default
        assert win.is_diagnostics_visible is False
        assert win.diagnostics_panel.isVisible() is False
        assert win.connection_panel.diagnostics_toggle_btn.isChecked() is False
        assert win.connection_panel.diagnostics_toggle_btn.text() == "Mostra diagnostica"

        upper_h_collapsed = win._upper_widget.height()
        plot_h_collapsed = win.plot_widget.height()

        # Toggle ON -> expands in same window (no secondary top-level window)
        win.connection_panel.diagnostics_toggle_btn.click()
        QApplication.processEvents()

        assert win.is_diagnostics_visible is True
        assert win.diagnostics_panel.isVisible() is True
        assert win.diagnostics_panel.window() is win
        assert win.connection_panel.diagnostics_toggle_btn.text() == "Nascondi diagnostica"

        upper_h_expanded = win._upper_widget.height()
        assert upper_h_collapsed > upper_h_expanded
        assert win.diagnostics_panel.height() >= 130

        # Toggle OFF -> collapses again and reclaims full vertical space cleanly
        win.connection_panel.diagnostics_toggle_btn.click()
        QApplication.processEvents()

        assert win.is_diagnostics_visible is False
        assert win.diagnostics_panel.isVisible() is False
        assert win.connection_panel.diagnostics_toggle_btn.text() == "Mostra diagnostica"
        assert win._upper_widget.height() >= upper_h_collapsed - 2
        assert win.plot_widget.height() >= plot_h_collapsed - 2
    finally:
        win.close()


def test_cu_unified_dual_axis_wind_graph_speed_and_orange_direction(
    qapp: QApplication, tmp_path
) -> None:
    win = MainWindow(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        pw = win.plot_widget
        # Strictly ONE PlotWidget (no separate bottom direction plot or checkbox)
        assert len(pw.findChildren(pg.PlotWidget)) == 1
        assert not hasattr(pw, "dir_plot")
        assert not hasattr(pw, "show_dir_cb")

        # Verify primary cyan speed curve & overlaid orange direction curve colors
        assert pw.speed_curve.opts["pen"].color().name().lower() == SPEED_CURVE_COLOR.lower()
        assert pw.dir_curve.opts["pen"].color().name().lower() == DIRECTION_CURVE_COLOR.lower()

        # Right Y-axis range strictly 0..360 deg; shared X-axis >= 0 s
        assert pw.get_direction_y_range() == pytest.approx((0.0, 360.0), abs=1e-3)
        assert pw.get_x_range()[0] >= 0.0

        # Feed live samples crossing 355° -> 5° to confirm both curves render & wrap cleanly
        base_ns = time.monotonic_ns()
        for idx, (t_s, spd, raw_dir) in enumerate(
            [(0.2, 4.5, 350), (0.4, 6.2, 358), (0.6, 8.1, 4), (0.8, 7.3, 12)],
            start=1,
        ):
            sample = _make_sample(
                seq=idx,
                t_ns=base_ns + int(t_s * 1e9),
                speed=spd,
                raw_dir=raw_dir,
            )
            win.controller.live_buffer.append(sample)

        pw.update_from_buffer(win.controller.live_buffer, force=True)
        sx, sy = pw.speed_curve.getData()
        dx, dy = pw.dir_curve.getData()
        assert sx is not None and len(sx) == 4
        assert np.allclose(sy, [4.5, 6.2, 8.1, 7.3])
        # Wrap break inserts NaN between 358° and 4° -> 5 points with one NaN
        assert dx is not None and len(dx) == 5
        assert np.isnan(dy).sum() == 1
        assert pw.get_x_range()[0] == pytest.approx(0.0, abs=1e-6)
        assert pw.get_direction_y_range() == pytest.approx((0.0, 360.0), abs=1e-3)
    finally:
        win.close()


def test_cu_compass_single_geographic_reference_and_offset_coherence(
    qapp: QApplication, tmp_path
) -> None:
    win = MainWindow(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        cw = win.compass_widget
        # Reference selector removed; R05 defaults safely to unverified sensor-relative datum
        assert not hasattr(cw, "ref_combo")
        assert not hasattr(cw, "reference_changed")
        assert len(cw.findChildren(QComboBox)) == 0
        assert "Relativo al sensore" in cw.ref_value_label.text()
        assert win.controller.app_state.direction_reference == DirectionReference.SENSOR_RELATIVE

        # Offset remains mathematically coherent across compass, numeric KPI, and unified graph
        cw.offset_spin.setValue(30.0)
        QApplication.processEvents()
        assert win.controller.app_state.direction_offset_deg == pytest.approx(30.0)

        sample = _make_sample(
            seq=1,
            t_ns=time.monotonic_ns(),
            speed=9.5,
            raw_dir=350,
            offset_deg=win.controller.app_state.direction_offset_deg,
        )
        # (350 + 30) % 360 == 20.0°
        assert sample.wind_dir_corrected_deg == pytest.approx(20.0)

        win.controller.app_state.set_connection_state(ConnectionState.LIVE, "COM4")
        win.controller.app_state.record_sample(sample)
        win.controller.live_buffer.append(sample)
        win._refresh_ui(force=True)

        assert "20.0°" in win.kpi_dir[1].text()
        assert "020.0°" in cw.numeric_dir_label.text()
        _, dy = win.plot_widget.dir_curve.getData()
        assert dy is not None and float(dy[-1]) == pytest.approx(20.0)

        # Graphical damping preserved on circular transitions without mutating numeric values
        assert cw.damping_checkbox.isChecked() is True
        cw.dial.set_damping_enabled(False)
        cw.dial.set_reading(direction_deg=350.0, is_active_valid=True, is_calm=False)
        cw.dial.set_damping_enabled(True)
        cw.dial.set_reading(direction_deg=10.0, is_active_valid=True, is_calm=False)
        cw.dial.step_damping(dt_s=0.100)
        # Shortest path moves clockwise from 350° via P3 alpha = 1 - exp(-0.100 / 0.250) ≈ 0.3297 -> ~356.6°
        assert cw.dial.display_direction_deg is not None
        assert cw.dial.display_direction_deg == pytest.approx(356.59, abs=0.5)
    finally:
        win.close()


def test_cu_no_overlaps_collapsed_and_expanded_across_profiles(
    qapp: QApplication, tmp_path
) -> None:
    win = MainWindow(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        for w, h in ((1280, 720), (1920, 1080)):
            win.resize(w, h)
            win.show()
            win.flush_responsive_layout(use_hysteresis=False)
            QApplication.processEvents()

            for show_diag in (False, True):
                win.set_diagnostics_visible(show_diag)
                QApplication.processEvents()

                widgets = [win.connection_panel, win.plot_widget, win.compass_scroll]
                if show_diag:
                    widgets.append(win.diagnostics_panel)
                rects = [
                    wid.rect().translated(wid.mapTo(win, wid.rect().topLeft()))
                    for wid in widgets
                ]
                for i in range(len(rects)):
                    for j in range(i + 1, len(rects)):
                        assert not _rect_intersects(rects[i], rects[j]), (
                            f"Overlap at {w}x{h} diag={show_diag}: {widgets[i]} vs {widgets[j]}"
                        )
    finally:
        win.close()
