"""End-to-end integration tests: Mock Direct RS485 -> NMEA Parser -> Validation -> Controller -> RAM LUT -> GUI."""

from __future__ import annotations

import os
from pathlib import Path
import time
import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.clock import ManualClock
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    SamplingMode,
    SessionState,
)
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


def _wait_until(predicate, timeout_s: float = 5.0, interval_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return False


def test_full_pipeline_two_independent_ram_periods() -> None:
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_INT1",
            rate_hz=20.0,
            profile="SINUSOIDAL",
            on_queue_overflow=controller.notify_sample_queue_overflow,
        )
        controller.connect_source(src)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)

        # Period 1: SNAPSHOT Ts=0.2 s
        pid1 = controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.SNAPSHOT,
        )
        with pytest.raises(RuntimeError):
            controller.start_measurement(
                sampling_period_s=0.2,
                sampling_mode=SamplingMode.SNAPSHOT,
            )

        assert _wait_until(lambda: controller.get_period_counters().n_lookup_rows >= 3, 3.0)
        final1 = controller.stop_measurement(reason="USER_STOP")
        assert controller.period_manager.state == SessionState.COMPLETED
        assert final1.n_lookup_rows >= 3
        assert len(controller.period_manager.get_lut_rows()) == final1.n_lookup_rows

        controller.reset_measurement_period()
        assert controller.period_manager.state == SessionState.IDLE
        assert len(controller.period_manager.get_lut_rows()) == 0

        # Period 2: independent INTERVAL_MEAN period
        pid2 = controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
        )
        assert pid2 != pid1
        assert _wait_until(lambda: controller.get_period_counters().n_lookup_rows >= 2, 3.0)
        final2 = controller.stop_measurement(reason="USER_STOP")
        assert final2.n_lookup_rows >= 2
        assert len(controller.period_manager.get_lut_rows()) == final2.n_lookup_rows

        # Stop connection preserves Period 2 RAM LUT for consultation until reset/close
        controller.stop_connection()
        assert controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert len(controller.period_manager.get_lut_rows()) == final2.n_lookup_rows
    finally:
        controller.shutdown()


def test_source_discontinuity_terminates_active_period_cleanly_and_preserves_ram_data() -> None:
    """Disconnect during measurement marks period INTERRUPTED while preserving acquired RAM rows."""
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_DROP",
            rate_hz=25.0,
            profile="CONSTANT",
            disconnect_at_step=20,
        )
        controller.connect_source(src)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)

        controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.SNAPSHOT,
        )
        assert _wait_until(
            lambda: controller.period_manager.state == SessionState.INTERRUPTED, 4.0
        )
        counters = controller.get_period_counters()
        assert "DISCONNECTED" in counters.termination_reason.upper()
        # Data acquired before disconnect is preserved in RAM
        assert counters.n_raw_samples >= 1
        assert len(controller.period_manager.get_lut_rows()) == counters.n_lookup_in_ram
    finally:
        controller.shutdown()


def test_wall_clock_jump_does_not_introduce_sampling_drift() -> None:
    clock = ManualClock()
    cfg = AppConfig()
    controller = AcquisitionController(cfg, clock=clock)
    try:
        controller.app_state.set_connection_state(ConnectionState.LIVE, "test")
        controller.start_measurement(
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
        )
        clock.shift_wall_clock(3600.0)
        clock.advance_seconds(2.0)
        rows = controller.period_manager.tick()
        assert len(rows) == 2
        assert rows[0].t_s == pytest.approx(1.0)
        assert rows[1].t_s == pytest.approx(2.0)
        counters = controller.stop_measurement()
        assert counters.duration_s == pytest.approx(2.0, abs=0.01)
    finally:
        controller.shutdown()


def test_headless_gui_main_window_integration(tmp_path: Path) -> None:
    """Instantiate MainWindow offscreen, attach mock Direct RS485 + RAM period + close safely."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = AppConfig()
    win = MainWindow(cfg, preferences_path=tmp_path / "prefs.json")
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

        win._start_measurement(0.2, SamplingMode.INTERVAL_MEAN.value)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.get_period_counters().n_lookup_rows < 2:
            app.processEvents()
            win._refresh_ui()
            time.sleep(0.03)

        win._refresh_ui()
        assert win.lookup_widget.model.rowCount() >= 2
        win._stop_measurement()
        win._refresh_ui()
        assert win.controller.period_manager.state == SessionState.COMPLETED
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()


def test_sample_queue_overflow_halts_period_without_silent_loss() -> None:
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        controller.app_state.set_connection_state(ConnectionState.LIVE, "test")
        controller.start_measurement(
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
        )
        controller.notify_sample_queue_overflow()
        diag = controller.get_diagnostics()
        assert diag.dropped_samples == 1
        assert controller.period_manager.state == SessionState.INTERRUPTED
        assert "SAMPLE_QUEUE_OVERFLOW" in controller.get_period_counters().termination_reason
    finally:
        controller.shutdown()
