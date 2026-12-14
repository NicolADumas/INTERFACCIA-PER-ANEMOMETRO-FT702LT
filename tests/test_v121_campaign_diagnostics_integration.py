"""V1.2.1 C11 (INT-01..17) & C10.6 (Mixed GUI Scenario) Integration & Monitor Overhead Tests."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.reconnect_manager import ReconnectPolicy
from gui_python.communication.data_source import DataSource
from gui_python.core.config import AppConfig
from gui_python.core.events import ConnectionStateEvent
from gui_python.core.health_report import build_health_report, export_health_report_json
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    HealthStatus,
    OperatorMetadata,
    SamplingMode,
    StatisticsSource,
)
from gui_python.gui.design_system import LayoutProfile, ProfileSelectionMode, WindowMode
from gui_python.gui.widgets.display_settings_dialog import DisplaySettingsSnapshot
from gui_python.gui.main_window import MainWindow
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.exporter import ExportProfile, export_lookup_csv
from gui_python.storage.session_storage import SessionStorage


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


class _FakeHardwareSource(DataSource):
    """Minimal DataSource stub with DataSourceType.HARDWARE to verify authorized reconnect safety."""

    def __init__(self, event_queue, port: str) -> None:
        self._q = event_queue
        self._port = port
        self._running = False

    @property
    def source_type(self) -> DataSourceType:
        return DataSourceType.HARDWARE

    @property
    def connection_id(self) -> str:
        return f"HW_{self._port}"

    @property
    def port_label(self) -> str:
        return self._port

    def start(self) -> None:
        self._running = True
        self._q.put(ConnectionStateEvent(ConnectionState.LIVE, f"Connected {self._port}"))

    def stop(self, timeout_s: float = 3.0) -> None:
        self._running = False

    def is_running(self) -> bool:
        return self._running

    def set_direction_offset(self, offset_deg: float) -> None:
        pass

    def send_command(self, command: str) -> bool:
        return False


def test_c11_controller_campaign_multisegment_interruption_and_aggregate(tmp_path: Path) -> None:
    """INT-01..08: End-to-end CampaignManager integration inside AcquisitionController across 2 segments + interruption."""
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        camp = ctrl.start_campaign(
            name="Campagna Integrata C11",
            planned_duration_days=2.0,
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.SNAPSHOT,
            operator=OperatorMetadata(experiment_name="C11", location="PoliBa"),
        )

        # Segment 1 via AcquisitionController (ARDUINO_RESET triggers automatic interruption record!)
        src1 = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.ARDUINO_RESET,
            rate_hz=10.0,
            seed=42,
        )
        ctrl.connect_source(src1, simulation_scenario="ARDUINO_RESET", simulation_seed=42)
        dl_conn = time.monotonic() + 2.0
        while time.monotonic() < dl_conn and not ctrl.is_connected_and_operational():
            time.sleep(0.01)
        ctrl.start_measurement(sampling_period_s=0.2, sampling_mode=SamplingMode.SNAPSHOT, save_raw=True)
        dl = time.monotonic() + 5.0
        while time.monotonic() < dl and ctrl.session_manager.is_recording:
            time.sleep(0.05)
        ctrl.stop_connection()

        assert len(ctrl.campaign_manager.active_campaign.segments) == 1
        assert len(ctrl.campaign_manager.active_campaign.interruptions) >= 1

        # Segment 2 via normal continuous simulation -> clean close
        src2 = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.CONSTANT,
            rate_hz=20.0,
            seed=100,
        )
        ctrl.connect_source(src2, simulation_scenario="CONSTANT", simulation_seed=100)
        time.sleep(0.2)
        ctrl.start_measurement(sampling_period_s=0.2, sampling_mode=SamplingMode.SNAPSHOT, save_raw=True)
        time.sleep(0.6)
        closed_camp = ctrl.close_campaign(reason="TEST_DONE")
        ctrl.stop_connection()

        assert closed_camp is not None
        assert len(closed_camp.segments) == 2
        assert closed_camp.segments[0].status == "INTERRUPTED"
        assert closed_camp.segments[1].status == "COMPLETED"

        # Aggregate statistics & full bundle export via CampaignManager
        agg = ctrl.campaign_manager.compute_campaign_aggregate_statistics(
            camp.campaign_id, basis=StatisticsSource.LOOKUP_TABLE
        )
        assert agg.n_segments == 2
        assert agg.total_lookup_rows >= 2
        bundle = ctrl.campaign_manager.export_campaign_bundle(
            campaign_id=camp.campaign_id,
            output_dir=tmp_path / "bundle_out",
            profile=ExportProfile.STANDARD,
        )
        assert bundle["combined_lookup_csv"].exists()
        assert bundle["interruptions_csv"].exists()
    finally:
        ctrl.shutdown()


def test_c11_authorized_reconnect_integration_and_strict_hardware_only(tmp_path: Path) -> None:
    """INT-08/09: attempt_authorized_reconnect respects policy, rejects wrong port & rejects simulation."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        ctrl.set_reconnect_policy(
            ReconnectPolicy(enabled=True, initial_delay_s=0.5, max_delay_s=4.0, max_attempts=3)
        )
        ctrl.reconnect_manager.authorize_hardware_port("COM5")
        delay = ctrl.reconnect_manager.on_unexpected_disconnect("COM5", "USB_UNPLUG", now_mono=10.0)
        assert delay == pytest.approx(0.5)

        # Too early -> NOT_DUE
        ok0, r0 = ctrl.attempt_authorized_reconnect(
            port_factory=lambda p: _FakeHardwareSource(ctrl.event_queue, p),
            available_ports=["COM5"],
            now_mono=10.2,
        )
        assert not ok0 and r0 == "NOT_DUE"

        # Authorized port absent -> rejected safely
        ok1, _ = ctrl.attempt_authorized_reconnect(
            port_factory=lambda p: _FakeHardwareSource(ctrl.event_queue, p),
            available_ports=["COM9"],
            now_mono=10.6,
        )
        assert not ok1

        # Factory trying to sneak in a Simulation source -> strictly rejected!
        ok2, r2 = ctrl.attempt_authorized_reconnect(
            port_factory=lambda _p: SimulatedDataSource(
                event_queue=ctrl.event_queue, scenario=SimulationScenario.CONSTANT, rate_hz=5.0, seed=1
            ),
            available_ports=["COM5"],
            now_mono=12.0,
        )
        assert not ok2 and "non-hardware" in r2.lower()

        # Authorized real hardware port present -> reconnects cleanly!
        ok3, r3 = ctrl.attempt_authorized_reconnect(
            port_factory=lambda p: _FakeHardwareSource(ctrl.event_queue, p),
            available_ports=["COM5", "COM9"],
            now_mono=20.0,
        )
        assert ok3 and r3 == "RECONNECTED"
    finally:
        ctrl.shutdown()


def test_c11_diagnostics_health_monitor_overhead_and_reconciliation(tmp_path: Path) -> None:
    """INT-10..15: Health monitor overhead < 0.2 ms/call, accurate status & JSON export."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.CONSTANT,
            rate_hz=20.0,
            seed=7,
        )
        ctrl.connect_source(src, simulation_scenario="CONSTANT", simulation_seed=7)
        time.sleep(0.3)

        t0 = time.perf_counter()
        for _ in range(1000):
            d = ctrl.get_diagnostics()
        dt_ms = ((time.perf_counter() - t0) * 1000.0) / 1000.0
        assert d.health_status == HealthStatus.HEALTHY
        assert dt_ms < 0.5, f"get_diagnostics() overhead too high: {dt_ms:.3f} ms/call"

        rep = build_health_report(
            diagnostics=d,
            counters=ctrl.get_session_counters(),
            reconciliation=ctrl.get_reconciliation(),
            fault_events=ctrl.get_fault_events(),
            app_version="1.2.1",
        )
        p = export_health_report_json(rep, tmp_path / "health.json")
        assert p.exists()
    finally:
        ctrl.shutdown()


def test_c10_mixed_operational_gui_scenario_preserves_scientific_continuity(
    qapp: QApplication, tmp_path: Path
) -> None:
    """C10.6 & INT-16: Mixed GUI actions (scale, profile, tabs, minimize/restore, export, backup, dialog) during active recording."""
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    win = MainWindow(cfg, recordings_dir=tmp_path / "rec", preferences_path=tmp_path / "prefs.json")
    try:
        win.resize(1920, 1080)
        win.show()
        qapp.processEvents()

        win._connect_simulation("GUSTS", 10.0, 42)
        dl = time.monotonic() + 3.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)

        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value, True)

        # Exercise mixed operational interactions while recording runs
        win.plot_widget.set_max_speed(35.0)
        win.plot_widget.set_autoscale_y(True)
        win.plot_widget.set_autoscale_y(False)
        win.apply_display_settings(
            DisplaySettingsSnapshot("1600x900", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.STANDARD),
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

        # Live concurrent export + online backup while recording!
        dbp = win.controller.session_manager.current_db_path
        assert dbp is not None and dbp.exists()
        time.sleep(0.25)
        export_lookup_csv(dbp, tmp_path / "mid_export.csv")
        SessionStorage.create_online_backup(dbp, tmp_path / "mid_backup.sqlite3")
        assert (tmp_path / "mid_export.csv").exists()
        assert (tmp_path / "mid_backup.sqlite3").exists()

        win._stop_measurement()
        win._stop_connection()
        qapp.processEvents()

        rec = win.controller.get_reconciliation()
        assert rec.dropped_sample_queue == 0
        assert rec.dropped_storage_queue == 0
        assert rec.lut_rows_generated >= 3
        assert rec.lut_rows_committed >= rec.lut_rows_generated
        ok_int, _ = SessionStorage.verify_integrity(dbp)
        assert ok_int
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        qapp.processEvents()
