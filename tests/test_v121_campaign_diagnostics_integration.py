"""Diagnostics overhead & mixed operational GUI continuity tests (V1.3 RAM-only)."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    SamplingMode,
)
from gui_python.gui.design_system import LayoutProfile, ProfileSelectionMode, WindowMode
from gui_python.gui.main_window import MainWindow
from gui_python.gui.widgets.display_settings_dialog import DisplaySettingsSnapshot
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_c11_diagnostics_overhead_and_runtime_accuracy() -> None:
    """INT-10..15: get_diagnostics() overhead < 0.5 ms/call and accurate live state."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            ctrl.event_queue,
            port="COM_DIAG",
            rate_hz=20.0,
            profile="CONSTANT",
        )
        ctrl.connect_source(src)
        time.sleep(0.3)

        t0 = time.perf_counter()
        d = ctrl.get_diagnostics()
        for _ in range(1000):
            d = ctrl.get_diagnostics()
        dt_ms = ((time.perf_counter() - t0) * 1000.0) / 1000.0
        assert d.connection_state == ConnectionState.LIVE
        assert d.total_queries >= 2
        assert dt_ms < 0.5, f"get_diagnostics() overhead too high: {dt_ms:.3f} ms/call"
    finally:
        ctrl.shutdown()


def test_c10_mixed_operational_gui_scenario_preserves_scientific_continuity(
    qapp: QApplication, tmp_path: Path
) -> None:
    """C10.6 & INT-16: Mixed GUI actions (scale, profile, tabs, minimize/restore, dialog) during active measurement."""
    cfg = AppConfig()
    win = MainWindow(cfg, preferences_path=tmp_path / "prefs.json")
    try:
        win.resize(1920, 1080)
        win.show()
        qapp.processEvents()

        win.controller.connect_source(
            make_mock_direct_rs485_source(
                win.controller.event_queue,
                port="COM_MIX",
                rate_hz=10.0,
                profile="GUSTS",
            )
        )
        dl = time.monotonic() + 3.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)

        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value)

        # Exercise mixed operational interactions while measurement runs
        win.plot_widget.set_max_speed(35.0)
        win.plot_widget.set_autoscale_y(True)
        win.plot_widget.set_autoscale_y(False)
        win.apply_display_settings(
            DisplaySettingsSnapshot(
                "1600x900", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.STANDARD
            ),
            persist=False,
        )
        for i in range(win.tabs.count()):
            win.tabs.setCurrentIndex(i)
            qapp.processEvents()
            time.sleep(0.08)

        win.showMinimized()
        qapp.processEvents()
        time.sleep(0.25)
        win.showNormal()
        qapp.processEvents()

        # Open & close settings dialog cleanly
        dlg = win.create_display_settings_dialog()
        dlg.show()
        qapp.processEvents()
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()

        time.sleep(0.25)
        win._stop_measurement()
        win._stop_connection()
        qapp.processEvents()

        diag = win.controller.get_diagnostics()
        counters = win.controller.get_period_counters()
        assert diag.dropped_samples == 0
        assert counters.n_lookup_rows >= 3
        assert len(win.controller.period_manager.get_lut_rows()) == counters.n_lookup_rows
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        qapp.processEvents()
