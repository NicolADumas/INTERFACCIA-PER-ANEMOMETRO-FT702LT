"""V1.2 P05 (Rendering Optimization) & P06 (Global Zero-Work Architecture) test suite."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    QualityCode,
    WindSample,
)
from gui_python.gui.main_window import MainWindow
from gui_python.gui.widgets.wind_compass import CompassDialCanvas, WindCompassWidget
from gui_python.gui.widgets.wind_speed_plot import WindSpeedPlotWidget
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _sample(seq: int, speed: float, direction: int, mono_ns: int) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="SIM_R",
        received_monotonic_ns=mono_ns,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=float(direction),
        sensor_status="00",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        source=DataSourceType.DIRECT_RS485,
    )


def test_p05_plot_skips_unchanged_buffer_revision(qapp: QApplication) -> None:
    """RENDER-01/02 & ZERO-05: Plot renders once per buffer revision and skips identical ticks."""
    plot = WindSpeedPlotWidget()
    buf = AcquisitionBuffer(max_samples=1000, max_seconds=60.0)
    t0 = 1_000_000_000
    buf.append(_sample(1, 5.5, 120, t0))
    buf.append(_sample(2, 6.2, 125, t0 + 200_000_000))

    assert plot.update_from_buffer(buf) is True
    rendered_1 = plot.rendered_updates

    for _ in range(25):
        assert plot.update_from_buffer(buf) is False

    assert plot.rendered_updates == rendered_1
    assert plot.skipped_updates >= 25

    # New sample bumps revision -> renders immediately
    buf.append(_sample(3, 7.1, 130, t0 + 400_000_000))
    assert plot.update_from_buffer(buf) is True
    assert plot.rendered_updates == rendered_1 + 1
    plot.close()


def test_p05_compass_static_pixmap_cache_hit_and_invalidation(qapp: QApplication) -> None:
    """RENDER-06..09: CompassDialCanvas caches static dial QPixmap across rotations and invalidates on resize."""
    dial = CompassDialCanvas()
    dial.resize(220, 220)
    dial.show()
    qapp.processEvents()

    # Rotate needle 15 times at constant size -> static dial built ONCE, hits >= 14
    for deg in range(0, 300, 20):
        changed = dial.set_reading(direction_deg=float(deg), is_active_valid=True, is_calm=False)
        assert changed is True
        dial.repaint()

    assert dial.static_cache_builds == 1
    assert dial.static_cache_hits >= 14

    # Identical reading -> Zero-Work skip
    assert dial.set_reading(direction_deg=280.0, is_active_valid=True, is_calm=False) is False

    # Resize invalidates static cache -> rebuilt once at new geometry
    dial.resize(280, 280)
    dial.repaint()
    assert dial.static_cache_builds == 2
    dial.close()


def test_p05_compass_widget_zero_work_guard(qapp: QApplication) -> None:
    """ZERO-06: WindCompassWidget skips redundant update_state calls with identical state."""
    w = WindCompassWidget()
    s = _sample(1, 4.2, 180, 1_000_000_000)
    assert w.update_state(
        conn_state=ConnectionState.LIVE,
        last_sample=s,
        last_valid_sample=s,
        is_stale=False,
        last_valid_age_s=0.1,
    ) is True
    for _ in range(20):
        assert w.update_state(
            conn_state=ConnectionState.LIVE,
            last_sample=s,
            last_valid_sample=s,
            is_stale=False,
            last_valid_age_s=0.1,
        ) is False
    assert w.rendered_updates == 1
    assert w.skipped_updates == 20
    w.close()


def test_p06_mainwindow_idle_zero_work_and_minimized_suspension(qapp: QApplication, tmp_path: Path) -> None:
    """ZERO-01..12: MainWindow skips idle ticks, suspends rendering when minimized, and resyncs on restore."""
    cfg = AppConfig()
    win = MainWindow(
        cfg,
        preferences_path=tmp_path / "prefs.json",
    )
    try:
        # Stop periodic timer so test drives ticks deterministically
        win._ui_timer.stop()

        rendered_initial = win.gui_rendered_ticks
        skipped_initial = win.gui_skipped_ticks

        # 50 idle disconnected ticks MUST all be skipped via fast-path!
        for _ in range(50):
            win._refresh_ui()

        assert win.gui_rendered_ticks == rendered_initial
        assert win.gui_skipped_ticks >= skipped_initial + 50

        # Active acquisition while window is minimized -> DAQ runs, GUI rendering suspended!
        win.controller.connect_source(
            make_mock_direct_rs485_source(win.controller.event_queue, port="COM_MIN", rate_hz=10.0)
        )
        time.sleep(0.35)
        win._render_suspended_minimized = True
        min_skipped_before = win.gui_minimized_skipped_ticks
        rendered_before_min = win.gui_rendered_ticks

        for _ in range(15):
            win._refresh_ui()

        assert win.gui_minimized_skipped_ticks >= min_skipped_before + 15
        assert win.gui_rendered_ticks == rendered_before_min
        # Background DAQ continued acquiring samples while GUI was minimized
        assert win.controller.live_buffer.size >= 2

        # Restore from minimized -> immediate coherent sync!
        win._render_suspended_minimized = False
        win._refresh_ui(force=True)
        assert win.gui_rendered_ticks == rendered_before_min + 1
    finally:
        win.close()
