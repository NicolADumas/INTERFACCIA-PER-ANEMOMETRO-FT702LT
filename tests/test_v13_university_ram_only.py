"""V1.3.1 Single Hardware Source & RAM-Only University Edition dedicated tests."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import time
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.measurement_period import MeasurementPeriodManager
from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.port_manager import PortManager
from gui_python.core.clock import ManualClock, format_utc_iso
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    SamplingMode,
    SessionState,
    StatisticsSource,
)
from gui_python.gui.main_window import MainWindow
from gui_python.main import parse_args
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_v13_mem_01_zero_files_written_to_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V13-MEM-01: Full acquisition + period start/stop/reset/shutdown writes ZERO data/log files."""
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

        ctrl.start_measurement(sampling_period_s=0.2, sampling_mode=SamplingMode.INTERVAL_MEAN)
        time.sleep(0.6)
        counters = ctrl.stop_measurement(reason="USER_STOP")
        assert counters.n_lookup_rows >= 2
        ctrl.reset_measurement_period()
        ctrl.stop_connection()
    finally:
        ctrl.shutdown()

    created = list(tmp_path.rglob("*"))
    assert created == [], f"Unexpected disk artifacts created by V1.3.1 RAM-only DAQ: {created}"


def test_v13_mem_02_lut_fifo_2000_eviction_preserves_cumulative_statistics() -> None:
    """V13-MEM-02: LUT FIFO caps RAM at 2,000 rows while cumulative O(1) stats cover ALL >2,500 rows."""
    clock = ManualClock()
    cfg = AppConfig()
    assert cfg.gui.lookup_max_rows == 2000

    pm = MeasurementPeriodManager(cfg, clock=clock)
    pm.start_period(
        sampling_period_s=1.0,
        sampling_mode=SamplingMode.SNAPSHOT,
        source=DataSourceType.DIRECT_RS485,
    )

    total_intervals = 2600
    for n in range(1, total_intervals + 1):
        clock.advance_seconds(1.0)
        spd = 4.0 if n <= 1300 else 12.0
        ang = 355 if n <= 1300 else 5
        s = build_validated_sample(
            sequence_id=n,
            connection_id="V13_FIFO",
            arduino_ms=None,
            arduino_unwrapped_ms=None,
            received_monotonic_ns=clock.monotonic_ns(),
            received_timestamp_utc=format_utc_iso(clock.utc_now()),
            wind_speed_mps=spd,
            wind_dir_raw_deg=ang,
            sensor_status="A",
            checksum_ok=True,
            source=DataSourceType.DIRECT_RS485,
            valid_sensor_statuses=("A",),
        )
        pm.ingest_sample(s)

    counters = pm.stop_period(reason="FIFO_CHECK")
    rows = pm.get_lut_rows()
    assert counters.n_lookup_rows == 2600
    assert counters.n_lookup_in_ram == 2000
    assert counters.lut_capacity == 2000
    assert counters.lut_evicted_rows == 600
    assert len(rows) == 2000
    assert rows[0].sample_index == 601
    assert rows[-1].sample_index == 2600

    for basis in (StatisticsSource.RAW_VALID, StatisticsSource.LOOKUP_TABLE):
        st = pm.get_statistics(basis)
        assert st.n_valid == 2600
        assert st.speed_mean_mps == pytest.approx(8.0, abs=1e-6)
        assert st.speed_min_mps == pytest.approx(4.0, abs=1e-6)
        assert st.speed_max_mps == pytest.approx(12.0, abs=1e-6)
        assert st.mean_direction_deg is not None
        dist_north = min(st.mean_direction_deg, 360.0 - st.mean_direction_deg)
        assert dist_north < 0.01

    pm.reset_period()
    assert pm.state == SessionState.IDLE
    assert len(pm.get_lut_rows()) == 0
    assert pm.get_statistics(StatisticsSource.RAW_VALID).n_total == 0
    assert pm.get_statistics(StatisticsSource.LOOKUP_TABLE).n_total == 0


def test_v131_no_runtime_simulation_and_startup_without_sensor(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V13.1 Phase 1 & Phase 3: Zero simulation package/CLI/UI; clean startup with zero COM ports."""
    # Runtime simulation package must NOT exist
    assert importlib.util.find_spec("gui_python.simulation") is None
    assert not hasattr(DataSourceType, "SIMULATION")
    assert not hasattr(AppConfig(), "simulation")
    with pytest.raises(SystemExit):
        parse_args(["--simulate"])

    monkeypatch.setattr(PortManager, "list_available_ports", staticmethod(lambda: []))

    cfg = AppConfig()
    assert cfg.app_version == "1.3.1"
    win = MainWindow(cfg, preferences_path=tmp_path / "prefs.json")
    try:
        win.resize(1920, 1080)
        win.show()
        qapp.processEvents()

        # Phase 3 strict checklist without sensor
        assert win.connection_panel.selected_source_type == DataSourceType.DIRECT_RS485
        assert win.controller.app_state.connection_state == ConnectionState.DISCONNECTED
        assert win.controller.period_manager.state == SessionState.IDLE
        assert len(win.controller.live_buffer) == 0
        assert win.compass_widget.dial.direction_deg is None
        assert "---°" in win.compass_widget.numeric_dir_label.text()
        assert win.kpi_speed[1].text() == "--.- m/s"
        assert win.kpi_dir[1].text() == "---°"
        assert "N/D" in win.connection_panel.rate_label.text()
        assert win.lookup_widget.model.rowCount() == 0
        assert win.statistics_panel.lbl_mean_spd.text() == "N/D"
        assert win.measurement_panel.start_btn.isEnabled() is False

        # Eliminated simulation, storage, export, metadata, paging controls do not exist
        assert not hasattr(win.connection_panel, "sim_banner")
        assert not hasattr(win.connection_panel, "sim_container")
        assert not hasattr(win.connection_panel, "scenario_combo")
        assert not hasattr(win.statistics_panel, "export_std_btn")
        assert not hasattr(win.measurement_panel, "save_raw_cb")
        assert not hasattr(win.measurement_panel, "meta_btn")
        assert not hasattr(win.lookup_widget, "prev_page_btn")

        # Phase 5: DiagnosticsPanel has essential fields & N/D rate when disconnected
        win.diagnostics_panel.update_diagnostics(win.controller.get_diagnostics())
        assert win.diagnostics_panel.lbl_conn.text() == "DISCONNECTED"
        assert win.diagnostics_panel.lbl_rate.text() == "N/D"

        # Live resize during active mock Direct RS485 measurement works smoothly
        win.controller.connect_source(
            make_mock_direct_rs485_source(
                win.controller.event_queue, port="COM_V131", rate_hz=10.0, profile="SINUSOIDAL"
            )
        )
        dl = time.monotonic() + 2.5
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value)
        for w, h in ((1280, 720), (1600, 900), (1920, 1080)):
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            win._refresh_ui(force=True)
            qapp.processEvents()
        win._stop_measurement()
        win._stop_connection()
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        qapp.processEvents()
