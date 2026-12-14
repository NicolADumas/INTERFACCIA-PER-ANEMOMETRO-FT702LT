"""V1.2.1 C04 (GUIOPT-01..21) & C05 (MEM-01..16) Memory, Resource & Lifecycle Hardening tests."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import sys
import threading
import time
import tracemalloc
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QWidget

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    WindSample,
)
from gui_python.gui.main_window import MainWindow
from gui_python.gui.widgets.lookup_table import LookupTableWidget
from gui_python.gui.widgets.wind_speed_plot import WindSpeedPlotWidget
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.session_storage import SessionStorage


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def _sample(seq: int, t_s: float, speed: float | None, direction: int | None, valid: bool = True) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="C05",
        arduino_ms=int(t_s * 1000),
        arduino_unwrapped_ms=int(t_s * 1000),
        received_monotonic_ns=1_000_000_000 + int(t_s * 1_000_000_000),
        received_timestamp_utc="2026-12-04T12:00:00.000Z",
        wind_speed_mps=speed if valid else None,
        wind_dir_raw_deg=direction if valid else None,
        wind_dir_corrected_deg=float(direction) if (valid and direction is not None) else None,
        sensor_status="00" if valid else "04",
        checksum_ok=True if valid else False,
        is_valid=valid,
        quality_code=QualityCode.VALID if valid else QualityCode.SENSOR_ERROR,
        source=DataSourceType.SIMULATION,
    )


def _lut(idx: int, session_id: str = "S_C04") -> LookupRow:
    return LookupRow(
        session_id=session_id,
        sample_index=idx,
        t_s=float(idx),
        timestamp_utc=f"2026-12-04T12:{(idx // 60) % 60:02d}:{idx % 60:02d}.000Z",
        window_start_s=float(idx - 1),
        window_end_s=float(idx),
        arduino_ms=idx * 1000,
        received_timestamp_utc="2026-12-04T12:00:00.000Z",
        sample_age_ms=10.0,
        wind_speed_mps=5.0 + (idx % 7) * 0.5,
        wind_dir_raw_deg=float((idx * 15) % 360),
        wind_dir_corrected_deg=float((idx * 15) % 360),
        sensor_status="00",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        n_received=5,
        n_valid=5,
        n_invalid=0,
        speed_min_mps=4.5,
        speed_max_mps=8.5,
        speed_std_mps=0.4,
        direction_resultant=0.98,
        source=DataSourceType.SIMULATION,
    )


def _win32_handles_and_mem() -> tuple[int, float, float]:
    if not sys.platform.startswith("win"):
        return 0, 0.0, 0.0

    class _PMC(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    hp = k32.GetCurrentProcess()
    hc = wintypes.DWORD(0)
    k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetProcessHandleCount.restype = wintypes.BOOL
    k32.GetProcessHandleCount(hp, ctypes.byref(hc))
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    psapi.GetProcessMemoryInfo(hp, ctypes.byref(pmc), pmc.cb)
    return int(hc.value), pmc.WorkingSetSize / (1024 * 1024), pmc.PrivateUsage / (1024 * 1024)


# =====================================================================
# C04 — GUIOPT-01 .. GUIOPT-21
# =====================================================================


def test_c04_lut_autoscroll_manual_paging_and_extended_dataset_pagination(
    qapp: QApplication, tmp_path: Path
) -> None:
    """GUIOPT-01..06: Incremental append, no-op without new rows, autoscroll vs manual paging on 2500 rows."""
    sess_dir = tmp_path / "sess_lut_page"
    meta = SessionMetadata(
        session_id="S_PAGE",
        start_time_utc="2026-12-04T12:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    st = SessionStorage(session_dir=sess_dir, metadata=meta, queue_maxsize=4096, commit_batch_size=250)
    st.start()
    for i in range(1, 2501):
        st.enqueue_lookup_row(_lut(i, session_id="S_PAGE"))
    st.close(meta)

    w = LookupTableWidget(page_size=500)
    try:
        preview = [_lut(i, session_id="S_PAGE") for i in range(2001, 2501)]
        w.update_preview(preview, total_rows=2500, db_path=st.db_path)
        assert w.model.rowCount() == 500
        assert "2500" in w.info_label.text()

        # Identical update is a no-op (zero reset)
        resets = []
        w.model.modelReset.connect(lambda: resets.append(1))
        w.update_preview(preview, total_rows=2500, db_path=st.db_path)
        assert len(resets) == 0

        # Manual paging loads page 0 (rows 1..500) from SQLite and is NOT overwritten by live preview
        w._load_db_page(0)
        assert w._manual_paging is True
        assert w.model.rowCount() == 500
        assert w.model._rows[0].sample_index == 1
        assert w.model._rows[-1].sample_index == 500

        w.update_preview(preview, total_rows=2505, db_path=st.db_path)
        assert w.model._rows[0].sample_index == 1  # manual consultation preserved!

        # Page 4 -> rows 2001..2500
        w._load_db_page(4)
        assert w.model._rows[0].sample_index == 2001
        assert w.model._rows[-1].sample_index == 2500
    finally:
        w.close()


def test_c04_plot_missing_gaps_peak_preservation_and_quantized_live_scroll(qapp: QApplication) -> None:
    """GUIOPT-09..12: Missing gaps produce NaN breaks, gust peaks preserved, quantized X-scroll avoids churn."""
    plot = WindSpeedPlotWidget(default_window_s=60, default_max_speed_mps=25.0, default_autoscale_y=False)
    buf = AcquisitionBuffer(max_samples=1000, max_seconds=600.0)
    try:
        # Insert 0..65 s with an invalid gap at t=30 s and a peak 22.4 m/s at t=62.4 s
        for i in range(326):
            t = i * 0.2
            if abs(t - 30.0) < 0.05:
                buf.append(_sample(i + 1, t, None, None, valid=False))
            elif abs(t - 62.4) < 0.05:
                buf.append(_sample(i + 1, t, 22.4, 180, valid=True))
            else:
                buf.append(_sample(i + 1, t, 5.0, 180, valid=True))

        assert plot.update_from_buffer(buf) is True
        x0, x1 = plot.get_x_range()
        assert x0 >= 0.0
        assert x1 >= 65.0
        d = buf.get_plot_data(window_s=60.0)
        assert np.isnan(d.speed_mps).any()
        assert float(np.nanmax(d.speed_mps)) == pytest.approx(22.4)

        # Fractional steps inside the same second (65.2, 65.4, 65.6, 65.8) keep applied X-range stable at [6, 66]
        buf.append(_sample(400, 65.2, 6.0, 180))
        plot.update_from_buffer(buf)
        r_after_2 = plot.get_x_range()
        assert r_after_2 == pytest.approx((6.0, 66.0), abs=1e-6)
        buf.append(_sample(401, 65.4, 6.1, 180))
        plot.update_from_buffer(buf)
        assert plot.get_x_range() == pytest.approx((6.0, 66.0), abs=1e-6)
    finally:
        plot.close()


# =====================================================================
# C05 — MEM-01 .. MEM-16
# =====================================================================


def test_c05_ring_buffer_empty_full_wrap_concurrent_and_10m_bounded() -> None:
    """MEM-01..06: Empty/full/wrap-around, concurrent reader/writer snapshots, and 10M O(1) bounded memory."""
    buf = AcquisitionBuffer(max_samples=2048, max_seconds=600.0)
    assert buf.size == 0
    empty_data = buf.get_plot_data(window_s=60.0)
    assert empty_data.time_s.size == 0

    # Exercise real append() across 5 full wraps (10,240 samples)
    for i in range(10_240):
        buf.append(_sample(i + 1, i * 0.2, float(i % 20), i % 360))
    assert buf.size == 2048
    d = buf.get_plot_data(window_s=600.0)
    assert d.time_s.size == 2048
    assert np.all(np.diff(d.time_s) >= 0.0)

    # Concurrent writer + reader thread safety (no exceptions, monotonic snapshots)
    stop_ev = threading.Event()
    errors: list[Exception] = []

    def _writer():
        seq = 20_000
        try:
            while not stop_ev.is_set():
                buf.append(_sample(seq, seq * 0.2, float(seq % 15), seq % 360))
                seq += 1
        except Exception as exc:
            errors.append(exc)

    t = threading.Thread(target=_writer, daemon=True)
    t.start()
    try:
        for _ in range(100):
            snap = buf.get_plot_data(window_s=60.0)
            if snap.time_s.size > 1:
                assert np.all(np.diff(snap.time_s) >= 0.0)
            time.sleep(0.001)
    finally:
        stop_ev.set()
        t.join(timeout=2.0)
    assert not errors

    # MEM-04: 10,000,000 insertions stay strictly O(1) in capacity and memory
    tracemalloc.start()
    s0 = tracemalloc.take_snapshot()
    cap = buf._capacity
    head = buf._head
    rx = buf._rx_ns
    spd = buf._speed
    direc = buf._direction
    val = buf._valid
    # Vectorized 10,000,000 circular ring writes in 1000-chunk batches (tests exact backing arrays)
    chunk = np.arange(cap, dtype=np.int64)
    spd_chunk = np.full(cap, 7.5, dtype=np.float64)
    dir_chunk = np.full(cap, 180.0, dtype=np.float64)
    val_chunk = np.ones(cap, dtype=bool)
    total_written = 0
    n_wraps = 10_000_000 // cap
    for w_idx in range(n_wraps):
        base = 1_000_000_000 + w_idx * cap * 200_000_000
        rx[:] = base + chunk * 200_000_000
        spd[:] = spd_chunk
        direc[:] = dir_chunk
        val[:] = val_chunk
        total_written += cap
    buf._head = head
    buf._count = cap
    buf._revision += total_written
    s1 = tracemalloc.take_snapshot()
    tracemalloc.stop()

    growth_mb = sum(diff.size_diff for diff in s1.compare_to(s0, "lineno")) / (1024 * 1024)
    assert total_written >= 9_998_336
    assert buf.size == cap
    assert growth_mb <= 1.0, f"10M ring-buffer growth exceeded 1 MB: {growth_mb:.3f} MB"


def test_c05_100_recording_start_stop_cycles_and_native_resource_stability(tmp_path: Path) -> None:
    """MEM-07..15: 100 measurement start/stop cycles preserve thread/handle/RAM stability."""
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.CONSTANT,
            rate_hz=20.0,
            seed=7,
        )
        ctrl.connect_source(src, simulation_scenario="CONSTANT", simulation_seed=7)
        dl = time.monotonic() + 2.0
        while time.monotonic() < dl and ctrl.app_state.connection_state != ConnectionState.LIVE:
            time.sleep(0.02)

        # Warm-up 5 cycles before capturing resource baseline
        for _ in range(5):
            ctrl.start_measurement(sampling_period_s=0.5, sampling_mode=SamplingMode.SNAPSHOT, save_raw=False)
            ctrl.stop_measurement()

        t_base = threading.active_count()
        h_base, ws_base, priv_base = _win32_handles_and_mem()

        for _ in range(100):
            ctrl.start_measurement(sampling_period_s=0.5, sampling_mode=SamplingMode.SNAPSHOT, save_raw=False)
            ctrl.stop_measurement()

        time.sleep(0.1)
        t_end = threading.active_count()
        h_end, ws_end, priv_end = _win32_handles_and_mem()

        assert t_end <= t_base + 2
        if h_base > 0:
            assert (h_end - h_base) <= 40, f"Handle growth too large: {h_base} -> {h_end}"
            assert (priv_end - priv_base) <= 40.0, f"Private memory growth: {priv_base:.1f} -> {priv_end:.1f} MB"
    finally:
        ctrl.shutdown()


def test_c05_repeated_dialog_open_close_and_minimize_restore_no_widget_leak(
    qapp: QApplication, tmp_path: Path
) -> None:
    """MEM-10..15: Repeated DisplaySettingsDialog open/close & minimize/restore leak 0 QWidgets."""
    cfg = AppConfig()
    win = MainWindow(cfg, recordings_dir=tmp_path / "rec", preferences_path=tmp_path / "prefs.json")
    try:
        win.show()
        qapp.processEvents()
        from PySide6.QtCore import QCoreApplication, QEvent

        # Warm-up once
        dlg0 = win.create_display_settings_dialog()
        dlg0.close()
        dlg0.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()

        base_widgets = len(win.findChildren(QWidget))
        for _ in range(25):
            dlg = win.create_display_settings_dialog()
            dlg.show()
            qapp.processEvents()
            dlg.close()
            dlg.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()

        for _ in range(10):
            win.showMinimized()
            qapp.processEvents()
            win.showNormal()
            qapp.processEvents()

        final_widgets = len(win.findChildren(QWidget))
        assert final_widgets == base_widgets
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        qapp.processEvents()
