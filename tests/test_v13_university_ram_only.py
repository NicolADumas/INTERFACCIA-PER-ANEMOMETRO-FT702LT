"""V1.4 Wind Monitoring & Sensor Control: RAM-only, no statistical DAQ, no runtime simulation tests."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import time
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.communication.port_manager import PortManager, normalize_port_name
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState, DataSourceType
from gui_python.gui.main_window import MainWindow
from gui_python.main import parse_args
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_v14_zero_files_written_to_disk_during_live_monitoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live CU monitoring writes ZERO measurement/database/log files on disk."""
    monkeypatch.chdir(tmp_path)
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            ctrl.event_queue,
            port="COM_RAM",
            rate_hz=20.0,
            profile="SINUSOIDAL",
        )
        ctrl.connect_source(src)
        dl = time.monotonic() + 2.0
        while time.monotonic() < dl and ctrl.app_state.connection_state != ConnectionState.LIVE:
            time.sleep(0.02)
        assert ctrl.app_state.connection_state == ConnectionState.LIVE
        time.sleep(0.4)
        assert len(ctrl.live_buffer) >= 5
        ctrl.stop_connection()
    finally:
        ctrl.shutdown()

    created = list(tmp_path.rglob("*"))
    assert created == [], f"Unexpected disk artifacts created by V1.4 RAM-only monitoring: {created}"


def test_v14_no_statistical_daq_no_simulation_and_clean_startup_without_sensor(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify removed statistical DAQ modules, zero runtime simulation, COM normalization, and clean startup."""
    for removed_mod in (
        "gui_python.simulation",
        "gui_python.communication.serial_protocol",
        "gui_python.communication.serial_worker",
        "gui_python.acquisition.sampling_scheduler",
        "gui_python.acquisition.period_lookup_recorder",
        "gui_python.acquisition.measurement_period",
        "gui_python.analysis.wind_statistics",
        "gui_python.analysis.circular_statistics",
        "gui_python.gui.widgets.measurement_panel",
        "gui_python.gui.widgets.lookup_table",
        "gui_python.gui.widgets.statistics_panel",
    ):
        assert importlib.util.find_spec(removed_mod) is None

    assert not hasattr(DataSourceType, "SIMULATION")
    assert not hasattr(DataSourceType, "HARDWARE")
    assert not hasattr(AppConfig(), "simulation")
    with pytest.raises(SystemExit):
        parse_args(["--simulate"])

    # COM name normalization handles Windows friendly strings & manual typing
    assert normalize_port_name("USB Serial Port (COM4)") == "COM4"
    assert normalize_port_name("com4") == "COM4"
    assert normalize_port_name("COM12 — FTDI") == "COM12"
    assert normalize_port_name("Nessuna porta COM rilevata") == ""

    monkeypatch.setattr(PortManager, "list_available_ports", staticmethod(lambda: []))

    cfg = AppConfig()
    assert cfg.app_version == "1.4.0"
    win = MainWindow(cfg, preferences_path=tmp_path / "prefs.json")
    try:
        win.resize(1920, 1080)
        win.show()
        qapp.processEvents()

        assert win.connection_panel.selected_source_type == DataSourceType.DIRECT_RS485
        assert win.controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert len(win.controller.live_buffer) == 0
        assert win.compass_widget.dial.direction_deg is None
        assert "---°" in win.compass_widget.numeric_dir_label.text()
        assert win.kpi_speed[1].text() == "--.- m/s"
        assert win.kpi_dir[1].text() == "---°"
        assert "N/D" in win.connection_panel.rate_label.text()
        assert win.diagnostics_panel.isVisible() is False
        win.set_diagnostics_visible(True)
        qapp.processEvents()
        assert win.diagnostics_panel.isVisible() is True

        # Eliminated DAQ/simulation widgets & tabs do not exist
        for attr in ("measurement_panel", "lookup_widget", "statistics_panel", "tabs", "lower_splitter"):
            assert not hasattr(win, attr)
        assert not hasattr(win.connection_panel, "sim_banner")

        # DiagnosticsPanel reports DISCONNECTED & N/D rate cleanly
        win.diagnostics_panel.update_diagnostics(win.controller.get_diagnostics())
        assert win.diagnostics_panel.lbl_conn.text() == "DISCONNECTED"
        assert win.diagnostics_panel.lbl_rate.text() == "N/D"

        # Live resize across profiles during mock Direct RS485 streaming works smoothly
        win.controller.connect_source(
            make_mock_direct_rs485_source(
                win.controller.event_queue, port="COM_V14", rate_hz=10.0, profile="SINUSOIDAL"
            )
        )
        dl = time.monotonic() + 2.5
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        for w, h in ((1280, 720), (1600, 900), (1920, 1080)):
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            win._refresh_ui(force=True)
            qapp.processEvents()
        win._stop_connection()
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        qapp.processEvents()
