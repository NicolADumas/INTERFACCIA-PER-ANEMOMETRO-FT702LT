"""V1.2.1 Reproducible Baseline (C02/C13) and Differential Profiling (C03) Benchmark Suite.

Modes:
  --mode baseline : Runs C02/C13 scenarios (including 3 repetitions on priority CPU scenarios,
                    60 s stationary windows, LUT consultation, diagnostics visible, export, resize,
                    profile switch) with Win32 Working Set, Private Memory, Handles, GDI/USER,
                    QWidget count, tracemalloc, jitter, and GUI refresh latency.
  --mode profile  : Runs C03 differential profiling matrix PROF-A .. PROF-J under identical
                    seed/rate/Ts/resolution/storage conditions + per-subsystem cProfile breakdown.
"""

from __future__ import annotations

import argparse
import cProfile
import ctypes
from ctypes import wintypes
import json
import os
import platform
import pstats
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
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


def sample_os_metrics() -> dict[str, Any]:
    out: dict[str, Any] = {
        "threads": threading.active_count(),
        "working_set_mb": -1.0,
        "peak_working_set_mb": -1.0,
        "private_memory_mb": -1.0,
        "os_handles": -1,
        "gdi_objects": -1,
        "user_objects": -1,
    }
    if not sys.platform.startswith("win"):
        return out
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        hproc = k32.GetCurrentProcess()

        pmc = _PROCESS_MEMORY_COUNTERS_EX()
        pmc.cb = ctypes.sizeof(pmc)
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
            out["working_set_mb"] = round(pmc.WorkingSetSize / (1024 * 1024), 2)
            out["peak_working_set_mb"] = round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
            out["private_memory_mb"] = round(pmc.PrivateUsage / (1024 * 1024), 2)

        hc = wintypes.DWORD(0)
        k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetProcessHandleCount.restype = wintypes.BOOL
        if k32.GetProcessHandleCount(hproc, ctypes.byref(hc)):
            out["os_handles"] = int(hc.value)

        u32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        u32.GetGuiResources.restype = wintypes.DWORD
        out["gdi_objects"] = int(u32.GetGuiResources(hproc, 0))
        out["user_objects"] = int(u32.GetGuiResources(hproc, 1))
    except Exception:
        pass
    return out


def _percentiles(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    s = sorted(vals)
    n = len(s)
    return {
        "mean": round(sum(s) / n, 3),
        "median": round(statistics.median(s), 3),
        "p95": round(s[min(n - 1, int(0.95 * n))], 3),
        "p99": round(s[min(n - 1, int(0.99 * n))], 3),
        "max": round(s[-1], 3),
    }


def _git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def _pump_window(app, duration_s: float) -> dict[str, float]:
    n_cores = os.cpu_count() or 1
    t0 = time.perf_counter()
    c0 = time.process_time()
    end = t0 + duration_s
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.005)
    wall = max(1e-6, time.perf_counter() - t0)
    cpu = max(0.0, time.process_time() - c0)
    cpu_1c = (cpu / wall) * 100.0
    return {
        "wall_s": round(wall, 3),
        "process_cpu_s": round(cpu, 3),
        "cpu_pct_single_core": round(cpu_1c, 2),
        "cpu_pct_total_system": round(cpu_1c / n_cores, 2),
    }


def _aggregate_reps(reps: list[dict[str, float]]) -> dict[str, Any]:
    c1 = [r["cpu_pct_single_core"] for r in reps]
    ct = [r["cpu_pct_total_system"] for r in reps]
    return {
        "repetitions": reps,
        "cpu_1core_mean": round(statistics.mean(c1), 2),
        "cpu_1core_median": round(statistics.median(c1), 2),
        "cpu_1core_min": round(min(c1), 2),
        "cpu_1core_max": round(max(c1), 2),
        "cpu_total_mean": round(statistics.mean(ct), 2),
        "cpu_total_median": round(statistics.median(ct), 2),
    }


def run_c02_baseline(
    *,
    label: str,
    stationary_s: float,
    rep_s: float,
    reps_n: int,
    qpa_platform: str,
    export_rows: int,
) -> dict[str, Any]:
    os.environ["QT_QPA_PLATFORM"] = qpa_platform
    import numpy as np
    import pyqtgraph as pg
    import PySide6
    import serial
    from PySide6.QtWidgets import QApplication, QWidget

    from gui_python.core.config import AppConfig
    from gui_python.core.models import (
        ConnectionState,
        DataSourceType,
        DirectionReference,
        LookupRow,
        QualityCode,
        SamplingMode,
        SessionMetadata,
        SessionState,
    )
    from gui_python.gui.main_window import MainWindow
    from gui_python.storage.exporter import ExportProfile, export_lookup_csv
    from gui_python.storage.session_storage import SessionStorage

    app = QApplication.instance() or QApplication([])
    tmp_path = Path(tempfile.mkdtemp(prefix="ft702lt_v121_base_"))
    cfg = AppConfig()

    tracemalloc.start()
    ts0 = time.perf_counter()
    win = MainWindow(
        cfg,
        recordings_dir=tmp_path / "rec",
        preferences_path=tmp_path / "prefs.json",
        auto_simulate=False,
    )
    win.resize(1920, 1080)
    win.show()
    app.processEvents()
    startup_ms = (time.perf_counter() - ts0) * 1000.0
    _pump_window(app, 2.0)  # warm-up

    out: dict[str, Any] = {
        "label": label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_head(),
        "environment": {
            "os": platform.platform(),
            "logical_cpus": os.cpu_count() or 1,
            "python": sys.version.split()[0],
            "pyside6": PySide6.__version__,
            "pyqtgraph": pg.__version__,
            "numpy": np.__version__,
            "pyserial": serial.__version__,
            "sqlite": sqlite3.sqlite_version,
            "qpa_platform": qpa_platform,
            "window_size_dip": "1920x1080",
        },
        "protocol": {
            "warmup_s": 2.0,
            "stationary_s": stationary_s,
            "rep_s": rep_s,
            "reps_n": reps_n,
            "export_rows": export_rows,
        },
        "startup": {
            "startup_ms": round(startup_ms, 2),
            "qwidgets_initial": len(win.findChildren(QWidget)),
            "os_metrics": sample_os_metrics(),
            "tracemalloc_mb": round(tracemalloc.get_traced_memory()[0] / (1024 * 1024), 3),
        },
    }

    try:
        # 1. Idle disconnected (stationary 60 s + 3 reps)
        idle_60 = _pump_window(app, stationary_s)
        idle_reps = [_pump_window(app, rep_s) for _ in range(reps_n)]
        out["idle_disconnected"] = {
            "stationary": idle_60,
            "priority_reps": _aggregate_reps(idle_reps),
            "os_metrics": sample_os_metrics(),
            "tracemalloc_cur_mb": round(tracemalloc.get_traced_memory()[0] / (1024 * 1024), 3),
        }

        # 2. Idle minimized
        win.showMinimized()
        app.processEvents()
        min_idle = _pump_window(app, rep_s)
        win.showNormal()
        win.resize(1920, 1080)
        app.processEvents()
        out["minimized_idle"] = min_idle

        # 3. Simulation 5 Hz Live (stationary 60 s + 3 reps + GUI refresh latency)
        win._connect_simulation("RANDOM_CONTROLLED", 5.0, 42)
        dl = time.monotonic() + 3.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            app.processEvents()
            time.sleep(0.02)
        _pump_window(app, 2.0)  # warm-up

        gui_lat_ms: list[float] = []
        orig_refresh = win._refresh_ui

        def _timed_refresh(force: bool = False):
            t0_ns = time.perf_counter_ns()
            res = orig_refresh(force=force)
            gui_lat_ms.append((time.perf_counter_ns() - t0_ns) / 1e6)
            return res

        win._ui_timer.timeout.disconnect(win._refresh_ui)
        win._ui_timer.timeout.connect(_timed_refresh)

        live_60 = _pump_window(app, stationary_s)
        live_reps = [_pump_window(app, rep_s) for _ in range(reps_n)]
        diag_live = win.controller.get_diagnostics()
        out["simulation_5hz_live"] = {
            "stationary": live_60,
            "priority_reps": _aggregate_reps(live_reps),
            "effective_rate_hz": round(diag_live.effective_rate_hz, 2),
            "jitter_avg_ms": diag_live.jitter_ms_avg,
            "jitter_max_ms": diag_live.jitter_ms_max,
            "gui_refresh_latency_ms": _percentiles(gui_lat_ms),
            "os_metrics": sample_os_metrics(),
        }

        # 4. Recording Visible 5 Hz, Ts = 1.0 s (stationary 60 s + 3 reps)
        gui_lat_rec_ms: list[float] = []
        win._ui_timer.timeout.disconnect(_timed_refresh)

        def _timed_refresh_rec(force: bool = False):
            t0_ns = time.perf_counter_ns()
            res = orig_refresh(force=force)
            gui_lat_rec_ms.append((time.perf_counter_ns() - t0_ns) / 1e6)
            return res

        win._ui_timer.timeout.connect(_timed_refresh_rec)
        win._start_measurement(1.0, SamplingMode.SNAPSHOT.value, True)
        _pump_window(app, 2.0)  # warm-up
        rec_60 = _pump_window(app, stationary_s)
        rec_reps = [_pump_window(app, rep_s) for _ in range(reps_n)]
        counters_rec = win.controller.get_session_counters()
        diag_rec = win.controller.get_diagnostics()
        out["recording_visible_5hz_ts1s"] = {
            "stationary": rec_60,
            "priority_reps": _aggregate_reps(rec_reps),
            "gui_refresh_latency_ms": _percentiles(gui_lat_rec_ms),
            "n_raw_samples": counters_rec.n_raw_samples,
            "n_lookup_rows": counters_rec.n_lookup_rows,
            "sample_queue_hwm": diag_rec.sample_queue_hwm,
            "storage_queue_hwm": diag_rec.storage_queue_hwm,
            "storage_last_commit_ms": diag_rec.storage_last_commit_ms,
            "wal_kb": round(diag_rec.storage_wal_bytes / 1024.0, 2),
            "os_metrics": sample_os_metrics(),
        }

        # 5. Recording Minimized (3 reps)
        win.showMinimized()
        app.processEvents()
        min_rec_reps = [_pump_window(app, rep_s) for _ in range(reps_n)]
        win.showNormal()
        win.resize(1920, 1080)
        app.processEvents()
        out["recording_minimized_5hz_ts1s"] = {
            "priority_reps": _aggregate_reps(min_rec_reps),
            "os_metrics": sample_os_metrics(),
        }

        # 6. Diagnostics Visible during active recording
        diag_idx = win.tabs.indexOf(win.diagnostics_panel)
        if diag_idx >= 0:
            win.tabs.setCurrentIndex(diag_idx)
            app.processEvents()
        out["diagnostics_visible_recording"] = _pump_window(app, rep_s)

        # 7. LUT Manual Consultation during active recording
        win.lookup_widget._manual_paging = True
        app.processEvents()
        out["lut_consultation_recording"] = _pump_window(app, rep_s)
        win.lookup_widget._manual_paging = False

        win._ui_timer.timeout.disconnect(_timed_refresh_rec)
        win._ui_timer.timeout.connect(win._refresh_ui)
        win._stop_measurement()
        win._stop_connection()
        app.processEvents()

        # 8 & 9. Resize & Cross-Profile Switch
        same_ms: list[float] = []
        for w, h in ((1940, 1080), (1980, 1100), (1900, 1060), (1960, 1090), (1920, 1080)):
            t0_ns = time.perf_counter_ns()
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=True)
            app.processEvents()
            same_ms.append((time.perf_counter_ns() - t0_ns) / 1e6)

        cross_ms: list[float] = []
        for w, h in ((1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160), (1920, 1080)):
            t0_ns = time.perf_counter_ns()
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            app.processEvents()
            cross_ms.append((time.perf_counter_ns() - t0_ns) / 1e6)

        out["resize_and_profile_switch"] = {
            "same_profile_ms": _percentiles(same_ms),
            "cross_profile_ms": _percentiles(cross_ms),
            "qwidgets_final": len(win.findChildren(QWidget)),
        }

        # 10. Storage Write & Streaming Export Throughput (export_rows LUT rows)
        bench_dir = tmp_path / "storage_bench"
        meta = SessionMetadata(
            session_id="bench_v121",
            start_time_utc="2026-12-04T12:00:00.000Z",
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
            save_raw_enabled=False,
            session_state=SessionState.RECORDING,
        )
        st = SessionStorage(
            session_dir=bench_dir,
            metadata=meta,
            queue_maxsize=max(4096, export_rows + 512),
            commit_interval_s=0.5,
            commit_batch_size=200,
        )
        st.start()
        tw0 = time.perf_counter()
        for idx in range(1, export_rows + 1):
            st.enqueue_lookup_row(
                LookupRow(
                    session_id="bench_v121",
                    sample_index=idx,
                    t_s=float(idx),
                    timestamp_utc="2026-12-04T12:00:00.000Z",
                    window_start_s=float(idx - 1),
                    window_end_s=float(idx),
                    arduino_ms=idx * 1000,
                    received_timestamp_utc="2026-12-04T12:00:00.000Z",
                    sample_age_ms=10.0,
                    wind_speed_mps=8.5,
                    wind_dir_raw_deg=180.0,
                    wind_dir_corrected_deg=180.0,
                    sensor_status="0",
                    checksum_ok=True,
                    is_valid=True,
                    quality_code=QualityCode.VALID,
                    n_received=5,
                    n_valid=5,
                    n_invalid=0,
                    speed_min_mps=8.1,
                    speed_max_mps=8.9,
                    speed_std_mps=0.2,
                    direction_resultant=0.99,
                    source=DataSourceType.SIMULATION,
                )
            )
        st.flush(timeout_s=30.0)
        write_s = time.perf_counter() - tw0
        st.close(meta)

        csv_out = tmp_path / "bench_export.csv"
        c_exp0 = time.process_time()
        te0 = time.perf_counter()
        export_lookup_csv(st.db_path, csv_out, profile=ExportProfile.STANDARD)
        export_s = time.perf_counter() - te0
        export_cpu_s = time.process_time() - c_exp0
        out["storage_and_export"] = {
            "rows": export_rows,
            "sqlite_write_s": round(write_s, 3),
            "sqlite_write_rows_per_s": round(export_rows / max(1e-6, write_s), 1),
            "sqlite_db_kb": round(st.db_path.stat().st_size / 1024.0, 2),
            "csv_export_s": round(export_s, 3),
            "csv_export_rows_per_s": round(export_rows / max(1e-6, export_s), 1),
            "csv_export_cpu_1core_pct": round((export_cpu_s / max(1e-6, export_s)) * 100.0, 2),
            "csv_size_kb": round(csv_out.stat().st_size / 1024.0, 2),
        }

        cur_tm, peak_tm = tracemalloc.get_traced_memory()
        out["final_os_metrics"] = sample_os_metrics()
        out["final_tracemalloc_mb"] = {
            "current": round(cur_tm / (1024 * 1024), 3),
            "peak": round(peak_tm / (1024 * 1024), 3),
        }
    finally:
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()
        tracemalloc.stop()
        shutil.rmtree(tmp_path, ignore_errors=True)

    return out


def run_c03_differential_profile(*, duration_s: float, qpa_platform: str) -> dict[str, Any]:
    """Run controlled C03 PROF-A .. PROF-J differential profiling + component breakdown."""
    os.environ["QT_QPA_PLATFORM"] = qpa_platform
    from PySide6.QtWidgets import QApplication
    from gui_python.core.config import AppConfig
    from gui_python.core.models import ConnectionState, SamplingMode
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    tmp_path = Path(tempfile.mkdtemp(prefix="ft702lt_c03_prof_"))
    cfg = AppConfig()
    win = MainWindow(
        cfg,
        recordings_dir=tmp_path / "rec",
        preferences_path=tmp_path / "prefs.json",
        auto_simulate=False,
    )
    win.resize(1920, 1080)
    win.show()
    app.processEvents()

    def _run_case(
        case_id: str,
        desc: str,
        *,
        recording: bool,
        minimized: bool = False,
        show_dir: bool = False,
        tab_widget=None,
        three_pane: bool = False,
        manual_paging: bool = False,
        pre_fill_65s: bool = False,
        capture_cprofile: bool = False,
    ) -> dict[str, Any]:
        win._stop_measurement()
        win._stop_connection()
        app.processEvents()

        win.showNormal()
        win.resize(2560, 1440 if three_pane else 1080)
        if not three_pane:
            win.resize(1920, 1080)
        win.flush_responsive_layout(use_hysteresis=False)
        win.plot_widget.set_show_direction_plot(show_dir)
        win.plot_widget.set_window_seconds(60)
        win.lookup_widget._manual_paging = manual_paging
        if tab_widget is not None:
            idx = win.tabs.indexOf(tab_widget)
            if idx >= 0:
                win.tabs.setCurrentIndex(idx)
        app.processEvents()

        # Connect identical deterministic simulation
        win._connect_simulation("RANDOM_CONTROLLED", 5.0, 42)
        dl = time.monotonic() + 3.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            app.processEvents()
            time.sleep(0.02)

        # Optional pre-fill so X-axis is actively scrolling (> 60 s window)
        if pre_fill_65s:
            from gui_python.core.models import DataSourceType, QualityCode, WindSample
            buf = win.controller.live_buffer
            t_base = time.monotonic_ns() - int(65.0 * 1e9)
            buf.clear()
            for i in range(325):
                buf.append(
                    WindSample(
                        sequence_id=i + 1,
                        connection_id="PREFILL",
                        arduino_ms=i * 200,
                        arduino_unwrapped_ms=i * 200,
                        received_monotonic_ns=t_base + i * 200_000_000,
                        received_timestamp_utc="2026-12-04T12:00:00.000Z",
                        wind_speed_mps=6.0 + (i % 10) * 0.4,
                        wind_dir_raw_deg=(i * 5) % 360,
                        wind_dir_corrected_deg=float((i * 5) % 360),
                        sensor_status="00",
                        checksum_ok=True,
                        is_valid=True,
                        quality_code=QualityCode.VALID,
                        source=DataSourceType.SIMULATION,
                    )
                )

        if recording:
            win._start_measurement(1.0, SamplingMode.SNAPSHOT.value, True)
        if minimized:
            win.showMinimized()
            app.processEvents()

        _pump_window(app, 1.5)  # warm-up

        # Snapshot widget counters before
        plot_r0, plot_s0 = win.plot_widget.rendered_updates, win.plot_widget.skipped_updates
        comp_r0, comp_s0 = win.compass_widget.rendered_updates, win.compass_widget.skipped_updates
        dial_p0 = win.compass_widget.dial.paint_count
        diag_r0 = win.diagnostics_panel.rendered_updates
        gui_r0, gui_s0 = win.gui_rendered_ticks, win.gui_skipped_ticks

        pr = cProfile.Profile() if capture_cprofile else None
        if pr is not None:
            pr.enable()
        m = _pump_window(app, duration_s)
        if pr is not None:
            pr.disable()

        top_funcs: list[dict[str, Any]] = []
        if pr is not None:
            ps = pstats.Stats(pr)
            items = sorted(ps.stats.items(), key=lambda kv: kv[1][3], reverse=True)[:20]
            for (fname, line, func), (cc, nc, tt, ct, _callers) in items:
                short_f = Path(fname).name if fname else ""
                top_funcs.append({
                    "func": f"{short_f}:{line}({func})",
                    "ncalls": nc,
                    "tottime_ms": round(tt * 1000.0, 2),
                    "cumtime_ms": round(ct * 1000.0, 2),
                })

        res: dict[str, Any] = {
            "case": case_id,
            "description": desc,
            "pre_fill_65s": pre_fill_65s,
            **m,
            "gui_rendered_ticks": win.gui_rendered_ticks - gui_r0,
            "gui_skipped_ticks": win.gui_skipped_ticks - gui_s0,
            "plot_rendered": win.plot_widget.rendered_updates - plot_r0,
            "plot_skipped": win.plot_widget.skipped_updates - plot_s0,
            "compass_rendered": win.compass_widget.rendered_updates - comp_r0,
            "compass_skipped": win.compass_widget.skipped_updates - comp_s0,
            "dial_paints": win.compass_widget.dial.paint_count - dial_p0,
            "diag_rendered": win.diagnostics_panel.rendered_updates - diag_r0,
        }
        if top_funcs:
            res["cprofile_top20"] = top_funcs
        return res

    results: list[dict[str, Any]] = []
    try:
        # Compare BOTH non-scrolling (0..15s) and scrolling (>60s) to isolate X-axis scroll cost!
        results.append(_run_case("PROF-A1", "Live senza registrazione (t=0..15s, no X-scroll)", recording=False, pre_fill_65s=False, capture_cprofile=True))
        results.append(_run_case("PROF-A2", "Live senza registrazione (t>60s, con X-scroll attivo)", recording=False, pre_fill_65s=True, capture_cprofile=True))
        results.append(_run_case("PROF-B1", "Registrazione LUT visibile (t=0..15s, no X-scroll)", recording=True, pre_fill_65s=False, capture_cprofile=True))
        results.append(_run_case("PROF-B2", "Registrazione LUT visibile (t>60s, con X-scroll attivo)", recording=True, pre_fill_65s=True, capture_cprofile=True))
        results.append(_run_case("PROF-C", "Registrazione Statistiche visibili (t>60s)", recording=True, tab_widget=win.statistics_panel, pre_fill_65s=True))
        results.append(_run_case("PROF-D", "Registrazione Diagnostica visibile (t>60s)", recording=True, tab_widget=win.diagnostics_panel, pre_fill_65s=True))
        results.append(_run_case("PROF-E", "Registrazione solo grafico velocità (t>60s)", recording=True, show_dir=False, pre_fill_65s=True))
        results.append(_run_case("PROF-F", "Registrazione con grafico direzione attivo (t>60s)", recording=True, show_dir=True, pre_fill_65s=True))
        results.append(_run_case("PROF-G", "Registrazione minimizzata (t>60s)", recording=True, minimized=True, pre_fill_65s=True))
        results.append(_run_case("PROF-H", "Registrazione pannelli multipli THREE_PANE (t>60s)", recording=True, three_pane=True, pre_fill_65s=True))
        results.append(_run_case("PROF-I", "Registrazione auto-scroll LUT attivo (t>60s)", recording=True, manual_paging=False, pre_fill_65s=True))
        results.append(_run_case("PROF-J", "Registrazione consultazione manuale LUT (t>60s)", recording=True, manual_paging=True, pre_fill_65s=True))
    finally:
        win._stop_measurement()
        win._stop_connection()
        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()
        shutil.rmtree(tmp_path, ignore_errors=True)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_head(),
        "duration_per_case_s": duration_s,
        "qpa_platform": qpa_platform,
        "cases": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("baseline", "profile"), required=True)
    ap.add_argument("--label", default="V1.2.1_BEFORE")
    ap.add_argument("--stationary-s", type=float, default=60.0)
    ap.add_argument("--rep-s", type=float, default=12.0)
    ap.add_argument("--reps-n", type=int, default=3)
    ap.add_argument("--export-rows", type=int, default=10000)
    ap.add_argument("--prof-s", type=float, default=12.0)
    ap.add_argument("--platform", default="offscreen")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    if args.mode == "baseline":
        res = run_c02_baseline(
            label=args.label,
            stationary_s=args.stationary_s,
            rep_s=args.rep_s,
            reps_n=args.reps_n,
            qpa_platform=args.platform,
            export_rows=args.export_rows,
        )
    else:
        res = run_c03_differential_profile(duration_s=args.prof_s, qpa_platform=args.platform)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"Saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
