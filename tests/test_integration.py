"""End-to-end integration tests: Simulator -> Parser -> Validation -> Controller -> Storage -> GUI -> Export."""

import os
from pathlib import Path
import time
import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.clock import ManualClock
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    SamplingMode,
    SessionState,
)
from gui_python.simulation.simulated_source import SimulatedDataSource
from gui_python.simulation.wind_generator import SimulationScenario
from gui_python.storage.exporter import ExportProfile, export_full_session_bundle
from gui_python.storage.session_storage import SessionStorage


def _wait_until(predicate, timeout_s: float = 5.0, interval_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return False


def test_full_pipeline_two_independent_sessions_and_export(tmp_path: Path):
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    controller = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        sim = SimulatedDataSource(
            event_queue=controller.event_queue,
            scenario=SimulationScenario.SINUSOIDAL,
            rate_hz=20.0,
            seed=123,
            on_queue_overflow=controller.notify_sample_queue_overflow,
        )
        controller.connect_source(sim, simulation_scenario="SINUSOIDAL", simulation_seed=123)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)

        # Session 1: SNAPSHOT Ts=0.2 s
        meta1 = controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.SNAPSHOT,
            save_raw=True,
        )
        # Double-start must be rejected without duplicating sessions
        with pytest.raises(RuntimeError):
            controller.start_measurement(
                sampling_period_s=0.2,
                sampling_mode=SamplingMode.SNAPSHOT,
            )

        assert _wait_until(lambda: controller.get_session_counters().n_lookup_rows >= 3, 3.0)
        final1 = controller.stop_measurement(reason="USER_STOP")
        assert final1 is not None
        assert final1.session_state == SessionState.COMPLETED
        assert final1.n_lookup_rows >= 3
        db1 = controller.session_manager.current_db_path
        assert db1 is not None and db1.exists()

        # Export Session 1 bundle
        bundle = export_full_session_bundle(db1, final1, tmp_path / "export1", ExportProfile.STANDARD)
        assert bundle.lookup_csv.exists()
        assert bundle.raw_csv is not None and bundle.raw_csv.exists()
        assert bundle.metadata_json.exists()
        assert bundle.statistics_json.exists()

        # Reset period (must NOT delete session 1 files!)
        controller.reset_measurement_period()
        assert db1.exists()
        assert controller.session_manager.state == SessionState.IDLE

        # Session 2: independent INTERVAL_MEAN session
        meta2 = controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        assert meta2.session_id != meta1.session_id
        assert _wait_until(lambda: controller.get_session_counters().n_lookup_rows >= 2, 3.0)
        final2 = controller.stop_measurement(reason="USER_STOP")
        assert final2 is not None and final2.n_lookup_rows >= 2
        db2 = controller.session_manager.current_db_path
        assert db2 is not None and db2 != db1
        assert SessionStorage.count_rows(db2)[1] == final2.n_lookup_rows

        # Stop connection must keep Session 2 LUT available for export
        controller.stop_connection()
        assert controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert controller.session_manager.current_db_path == db2
    finally:
        controller.shutdown()


def test_arduino_reset_terminates_active_session_cleanly(tmp_path: Path):
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    controller = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        # ARDUINO_RESET scenario injects #BOOT at step 20 (at 40 Hz -> ~0.5 s)
        sim = SimulatedDataSource(
            event_queue=controller.event_queue,
            scenario=SimulationScenario.ARDUINO_RESET,
            rate_hz=40.0,
            seed=7,
        )
        controller.connect_source(sim, simulation_scenario="ARDUINO_RESET", simulation_seed=7)
        assert _wait_until(lambda: controller.app_state.connection_state == ConnectionState.LIVE, 3.0)

        controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.SNAPSHOT,
        )
        # Session must automatically terminate with INTERRUPTED on Arduino reset
        assert _wait_until(
            lambda: controller.session_manager.state == SessionState.INTERRUPTED, 4.0
        )
        meta = controller.session_manager.current_metadata
        assert meta is not None
        assert "ARDUINO_RESET" in meta.termination_reason
    finally:
        controller.shutdown()


def test_wall_clock_jump_does_not_introduce_sampling_drift(tmp_path: Path):
    clock = ManualClock()
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    controller = AcquisitionController(cfg, recordings_dir=tmp_path, clock=clock)
    try:
        # Put controller into operational state cleanly
        controller.app_state.set_connection_state(ConnectionState.LIVE, "test")
        controller.start_measurement(
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
            save_raw=False,
        )
        # Simulate NTP/DST jump of +3600 seconds on PC wall clock!
        clock.shift_wall_clock(3600.0)
        # Advance monotonic clock by only 2.0 seconds -> MUST produce exactly 2 intervals!
        clock.advance_seconds(2.0)
        rows = controller.session_manager.tick()
        assert len(rows) == 2
        assert rows[0].t_s == pytest.approx(1.0)
        assert rows[1].t_s == pytest.approx(2.0)
        meta = controller.stop_measurement()
        assert meta is not None
        assert meta.duration_s == pytest.approx(2.0, abs=0.01)
    finally:
        controller.shutdown()


def test_headless_gui_main_window_integration(tmp_path: Path):
    """Instantiate MainWindow offscreen, run live simulator + recording + close safely."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    win = MainWindow(
        cfg,
        recordings_dir=tmp_path,
        auto_simulate=False,
    )
    try:
        win.connection_panel.set_simulation_mode(True, scenario="NORTH_CROSSING", seed=99)
        win.connection_panel.sim_rate_spin.setValue(20.0)
        win._connect_simulation("NORTH_CROSSING", 20.0, 99)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.app_state.connection_state != ConnectionState.LIVE:
            app.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        # Start measurement via UI slot, pump events, stop measurement
        win._start_measurement(0.2, SamplingMode.INTERVAL_MEAN.value, True)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and win.controller.get_session_counters().n_lookup_rows < 2:
            app.processEvents()
            win._refresh_ui()
            time.sleep(0.03)

        win._refresh_ui()
        assert win.lookup_widget.model.rowCount() >= 2
        win._stop_measurement()
        win._refresh_ui()
        assert win.statistics_panel.export_std_btn.isEnabled() is True
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()


def test_sample_queue_overflow_halts_recording_without_silent_loss(tmp_path: Path):
    cfg = AppConfig()
    controller = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        controller.app_state.set_connection_state(ConnectionState.LIVE, "test")
        controller.start_measurement(
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
            save_raw=True,
        )
        # Explicitly trigger sample queue overflow notification
        controller.notify_sample_queue_overflow()
        diag = controller.get_diagnostics()
        assert diag.dropped_samples == 1
        assert controller.session_manager.state == SessionState.INTERRUPTED
        meta = controller.session_manager.current_metadata
        assert meta is not None
        assert "SAMPLE_QUEUE_OVERFLOW" in meta.termination_reason
    finally:
        controller.shutdown()
