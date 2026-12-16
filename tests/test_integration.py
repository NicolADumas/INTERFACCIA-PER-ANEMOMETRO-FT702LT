"""End-to-end integration tests: Mock Direct RS485 -> NMEA Parser -> Validation -> Controller -> RingBuffer -> GUI."""

from __future__ import annotations

import os
from pathlib import Path
import time

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


def _wait_until(predicate, timeout_s: float = 5.0, interval_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return False


def test_full_pipeline_live_monitoring_and_reconnect() -> None:
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        src1 = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_INT1",
            rate_hz=20.0,
            profile="SINUSOIDAL",
            on_queue_overflow=controller.notify_sample_queue_overflow,
        )
        controller.connect_source(src1)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)
        assert _wait_until(lambda: len(controller.live_buffer) >= 10, 3.0)

        diag1 = controller.get_diagnostics()
        assert diag1.valid_responses >= 10
        assert diag1.dropped_samples == 0

        controller.stop_connection()
        assert controller.app_state.connection_state == ConnectionState.DISCONNECTED

        # Clean manual reconnect starts fresh monitoring stream
        src2 = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_INT1",
            rate_hz=20.0,
            profile="CONSTANT",
        )
        controller.connect_source(src2)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)
        assert _wait_until(lambda: len(controller.live_buffer) >= 5, 3.0)
        controller.stop_connection()
    finally:
        controller.shutdown()


def test_source_discontinuity_transitions_cleanly_to_error_without_crash() -> None:
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_DROP",
            rate_hz=25.0,
            profile="CONSTANT",
            disconnect_at_step=15,
        )
        controller.connect_source(src)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)
        assert _wait_until(
            lambda: controller.app_state.connection_state in (ConnectionState.ERROR, ConnectionState.DISCONNECTED),
            4.0,
        )
        diag = controller.get_diagnostics()
        assert diag.valid_responses >= 10
        assert len(controller.live_buffer) >= 10
    finally:
        controller.shutdown()


def test_headless_gui_main_window_integration(tmp_path: Path) -> None:
    """Instantiate MainWindow offscreen, attach mock Direct RS485, verify plots/compass/diagnostics & close."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = AppConfig()
    win = MainWindow(cfg, preferences_path=tmp_path / "prefs.json")
    win.show()
    app.processEvents()
    try:
        src = make_mock_direct_rs485_source(
            win.controller.event_queue,
            port="COM_GUI",
            rate_hz=20.0,
            profile="NORTH_CROSSING",
        )
        win.controller.connect_source(src)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.app_state.connection_state != ConnectionState.LIVE:
            app.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and len(win.controller.live_buffer) < 10:
            app.processEvents()
            win._refresh_ui(force=True)
            time.sleep(0.03)

        win._refresh_ui(force=True)
        x_data, _ = win.plot_widget.speed_curve.getData()
        assert x_data is not None and len(x_data) >= 10
        # Diagnostics hidden by default and expandable via toggle
        assert win.diagnostics_panel.isVisible() is False
        win.set_diagnostics_visible(True)
        app.processEvents()
        assert win.diagnostics_panel.isVisible() is True
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()


def test_sample_queue_overflow_recorded_without_silent_loss() -> None:
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        controller.app_state.set_connection_state(ConnectionState.LIVE, "test")
        controller.notify_sample_queue_overflow()
        diag = controller.get_diagnostics()
        assert diag.dropped_samples == 1
        assert "SAMPLE_QUEUE_OVERFLOW" in diag.last_error_message
    finally:
        controller.shutdown()
