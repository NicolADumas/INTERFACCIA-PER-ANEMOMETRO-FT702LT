"""Reproducible P00 Performance Baseline & Comparative Benchmark Suite (V1.1 vs V1.2).

Collects genuine OS native process metrics (Windows Win32 Working Set, Private Memory,
OS Handles, GDI/USER objects), Python tracemalloc, CPU normalized both per-core and
across total logical CPUs, threads, QWidgets, acquisition jitter, SQLite DB/WAL size,
and streaming export throughput.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ------------------------------------------------------------------
# Native Windows OS Process Metrics (zero external dependencies)
# ------------------------------------------------------------------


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


def sample_os_process_metrics() -> dict[str, float | int]:
    """Capture real OS Working Set, Private Bytes, Handles, GDI/USER objects, and threads."""
    out: dict[str, float | int] = {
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
        k32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        u32 = ctypes.windll.user32

        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetProcessHandleCount.restype = wintypes.BOOL
        u32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        u32.GetGuiResources.restype = wintypes.DWORD

        hproc = k32.GetCurrentProcess()

        pmc = _PROCESS_MEMORY_COUNTERS_EX()
        pmc.cb = ctypes.sizeof(pmc)
        if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
            out["working_set_mb"] = round(pmc.WorkingSetSize / (1024 * 1024), 2)
            out["peak_working_set_mb"] = round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
            out["private_memory_mb"] = round(pmc.PrivateUsage / (1024 * 1024), 2)

        handles = wintypes.DWORD(0)
        if k32.GetProcessHandleCount(hproc, ctypes.byref(handles)):
            out["os_handles"] = int(handles.value)

        out["gdi_objects"] = int(u32.GetGuiResources(hproc, 0))   # GR_GDIOBJECTS
        out["user_objects"] = int(u32.GetGuiResources(hproc, 1))  # GR_USEROBJECTS
    except Exception:
        pass
    return out


def _get_git_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _measure_cpu_window(app, duration_s: float, tick_sleep_s: float = 0.01) -> dict[str, float]:
    """Run Qt event loop for `duration_s` and report CPU normalized both 1-core and total-CPU."""
    n_cpus = max(1, os.cpu_count() or 1)
    p0 = time.process_time()
    w0 = time.perf_counter()
    while (time.perf_counter() - w0) < duration_s:
        app.processEvents()
        time.sleep(tick_sleep_s)
    wall_s = time.perf_counter() - w0
    cpu_s = time.process_time() - p0
    pct_one_core = 100.0 * cpu_s / max(1e-9, wall_s)
    pct_all_cores = pct_one_core / n_cpus
    return {
        "wall_s": round(wall_s, 3),
        "process_cpu_s": round(cpu_s, 3),
        "cpu_pct_single_core": round(pct_one_core, 2),
        "cpu_pct_total_system": round(pct_all_cores, 2),
    }


def _percentiles(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    s = sorted(vals)
    n = len(s)
    return {
        "mean": round(sum(s) / n, 3),
        "median": round(statistics.median(s), 3),
        "p95": round(s[min(n - 1, int(0.95 * (n - 1)))], 3),
        "p99": round(s[min(n - 1, int(0.99 * (n - 1)))], 3),
        "max": round(s[-1], 3),
    }


def run_baseline(
    *,
    label: str,
    idle_s: float,
    sim_s: float,
    rec_s: float,
    min_s: float,
    export_rows: int,
    qpa_platform: str,
) -> dict:
    os.environ["QT_QPA_PLATFORM"] = qpa_platform

    import numpy as np
    import pyqtgraph
    import PySide6
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    import serial
    import sqlite3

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
    from gui_python.gui.theme import DARK_DAQ_STYLESHEET
    from gui_python.storage.exporter import ExportProfile, export_lookup_csv
    from gui_python.storage.session_storage import SessionStorage

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_DAQ_STYLESHEET)

    results: dict = {
        "label": label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _get_git_commit(),
        "environment": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "pyside6": PySide6.__version__,
            "pyqtgraph": pyqtgraph.__version__,
            "numpy": np.__version__,
            "pyserial": serial.__version__,
            "sqlite": sqlite3.sqlite_version,
            "qpa_platform": qpa_platform,
            "window_size_dip": "1920x1080",
            "sim_rate_hz": 5.0,
            "lut_period_s": 1.0,
        },
        "protocol": {
            "warmup_s": 2.0,
            "idle_duration_s": idle_s,
            "sim_5hz_duration_s": sim_s,
            "recording_duration_s": rec_s,
            "minimized_duration_s": min_s,
            "export_rows": export_rows,
        },
    }

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        cfg = AppConfig()
        cfg.storage.commit_interval_s = 1.0

        # 1. Startup timing
        tracemalloc.start()
        t0 = time.perf_counter_ns()
        win = MainWindow(
            cfg,
            recordings_dir=tmp_path / "rec",
            preferences_path=tmp_path / "prefs.json",
            auto_simulate=False,
        )
        win.resize(1920, 1080)
        win.show()
        win.flush_responsive_layout(use_hysteresis=False)
        app.processEvents()
        startup_ms = (time.perf_counter_ns() - t0) / 1e6

        # Warm-up 2 s
        _measure_cpu_window(app, 2.0)

        results["startup"] = {
            "startup_ms": round(startup_ms, 2),
            "qwidgets_initial": len(win.findChildren(QWidget)),
            "os_metrics": sample_os_process_metrics(),
            "tracemalloc_mb": round(tracemalloc.get_traced_memory()[0] / (1024 * 1024), 3),
        }

        # 2. Hardware Disconnected Idle (stable 60 s)
        idle_cpu = _measure_cpu_window(app, idle_s)
        idle_mem = sample_os_process_metrics()
        results["idle_disconnected"] = {
            **idle_cpu,
            "os_metrics": idle_mem,
            "tracemalloc_cur_mb": round(tracemalloc.get_traced_memory()[0] / (1024 * 1024), 3),
            "tracemalloc_peak_mb": round(tracemalloc.get_traced_memory()[1] / (1024 * 1024), 3),
        }

        # 3. Minimized Idle
        win.showMinimized()
        app.processEvents()
        min_idle_cpu = _measure_cpu_window(app, min_s)
        win.showNormal()
        win.resize(1920, 1080)
        app.processEvents()
        results["minimized_idle"] = min_idle_cpu

        # 4. Simulated 5 Hz Live Acquisition (stable 60 s) + GUI refresh latency & jitter
        win._connect_simulation("SINUSOIDAL", 5.0, 42)
        dl = time.monotonic() + 3.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            app.processEvents()
            time.sleep(0.02)

        # Measure GUI _refresh_ui() latency over 30 calls
        gui_lat_ms: list[float] = []
        for _ in range(30):
            tg0 = time.perf_counter_ns()
            win._refresh_ui()
            gui_lat_ms.append((time.perf_counter_ns() - tg0) / 1e6)
            app.processEvents()
            time.sleep(0.05)

        sim_cpu = _measure_cpu_window(app, sim_s)
        diag_sim = win.controller.get_diagnostics()
        buf_data = win.controller.live_buffer.get_plot_data()
        jitter_ms: list[float] = []
        if buf_data.time_s.size >= 10:
            diffs_ms = np.diff(buf_data.time_s) * 1000.0
            jitter_ms = [abs(float(d) - 200.0) for d in diffs_ms]

        results["simulation_5hz_live"] = {
            **sim_cpu,
            "effective_rate_hz": diag_sim.effective_rate_hz,
            "total_queries": diag_sim.total_queries,
            "valid_responses": diag_sim.valid_responses,
            "dropped_samples": diag_sim.dropped_samples,
            "jitter_from_200ms_ms": _percentiles(jitter_ms),
            "gui_refresh_latency_ms": _percentiles(gui_lat_ms),
            "os_metrics": sample_os_process_metrics(),
            "tracemalloc_cur_mb": round(tracemalloc.get_traced_memory()[0] / (1024 * 1024), 3),
        }

        # 5. Simulated 5 Hz + Active Recording (Ts=1.0 s, SQLite WAL)
        win._start_measurement(1.0, SamplingMode.SNAPSHOT.value, True)
        rec_cpu = _measure_cpu_window(app, rec_s)
        counters = win.controller.get_session_counters()
        db_path = win.controller.session_manager.current_db_path
        db_bytes = db_path.stat().st_size if (db_path and db_path.exists()) else 0
        wal_path = Path(str(db_path) + "-wal") if db_path else None
        wal_bytes = wal_path.stat().st_size if (wal_path and wal_path.exists()) else 0

        # Minimized while recording
        win.showMinimized()
        app.processEvents()
        min_rec_cpu = _measure_cpu_window(app, min_s)
        win.showNormal()
        win.resize(1920, 1080)
        app.processEvents()

        win._stop_measurement()
        app.processEvents()
        db_bytes_post = db_path.stat().st_size if (db_path and db_path.exists()) else 0
        wal_bytes_post = wal_path.stat().st_size if (wal_path and wal_path.exists()) else 0

        results["recording_5hz_ts1s"] = {
            **rec_cpu,
            "minimized_recording": min_rec_cpu,
            "n_raw_samples": counters.n_raw_samples,
            "n_lookup_rows": counters.n_lookup_rows,
            "db_kb_active": round(db_bytes / 1024.0, 2),
            "wal_kb_active": round(wal_bytes / 1024.0, 2),
            "db_kb_post_close": round(db_bytes_post / 1024.0, 2),
            "wal_kb_post_close": round(wal_bytes_post / 1024.0, 2),
            "os_metrics": sample_os_process_metrics(),
        }

        win._stop_connection()
        app.processEvents()

        # 6. Resize Stress (same-profile + cross-profile)
        same_ms: list[float] = []
        win.resize(1920, 1080)
        win.flush_responsive_layout(use_hysteresis=False)
        app.processEvents()
        for w, h in ((1940, 1080), (1980, 1100), (2040, 1120), (1900, 1060), (1960, 1090)):
            tr0 = time.perf_counter_ns()
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=True)
            app.processEvents()
            same_ms.append((time.perf_counter_ns() - tr0) / 1e6)

        cross_ms: list[float] = []
        for w, h in ((1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160), (1920, 1080)):
            tr0 = time.perf_counter_ns()
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            app.processEvents()
            cross_ms.append((time.perf_counter_ns() - tr0) / 1e6)

        results["resize_stress"] = {
            "same_profile_ms": _percentiles(same_ms),
            "cross_profile_ms": _percentiles(cross_ms),
            "qwidgets_final": len(win.findChildren(QWidget)),
        }

        # 7. Storage Write Batch & Streaming Export Throughput (export_rows LUT rows)
        bench_dir = tmp_path / "storage_bench"
        meta = SessionMetadata(
            session_id="bench_0001",
            start_time_utc="2026-12-02T12:00:00.000Z",
            sensor_model="FT702LT",
            arduino_firmware_version="1.0.0",
            app_version=cfg.app_version,
            protocol_version=1,
            source=DataSourceType.SIMULATION,
            com_port="SIM",
            usb_baud=115200,
            rs485_baud=19200,
            listener_id="01",
            talker_id="WI",
            nominal_poll_ms=200,
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.SNAPSHOT,
            direction_offset_deg=0.0,
            direction_reference=DirectionReference.SENSOR_RELATIVE,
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
                    session_id="bench_0001",
                    sample_index=idx,
                    t_s=float(idx),
                    timestamp_utc="2026-12-02T12:00:00.000Z",
                    window_start_s=float(idx - 1),
                    window_end_s=float(idx),
                    arduino_ms=idx * 1000,
                    received_timestamp_utc="2026-12-02T12:00:00.000Z",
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
        st.close()

        te0 = time.perf_counter()
        csv_out = export_lookup_csv(st.db_path, tmp_path / "bench_export.csv", ExportProfile.STANDARD)
        export_s = time.perf_counter() - te0

        results["storage_and_export"] = {
            "rows": export_rows,
            "sqlite_write_s": round(write_s, 3),
            "sqlite_write_rows_per_s": round(export_rows / max(1e-6, write_s), 1),
            "sqlite_db_kb": round(st.db_path.stat().st_size / 1024.0, 2),
            "csv_export_s": round(export_s, 3),
            "csv_export_rows_per_s": round(export_rows / max(1e-6, export_s), 1),
            "csv_size_kb": round(csv_out.stat().st_size / 1024.0, 2),
        }

        results["final_os_metrics"] = sample_os_process_metrics()
        cur_m, peak_m = tracemalloc.get_traced_memory()
        results["final_tracemalloc_mb"] = {
            "current": round(cur_m / (1024 * 1024), 3),
            "peak": round(peak_m / (1024 * 1024), 3),
        }
        tracemalloc.stop()

        win._ui_timer.stop()
        win.controller.shutdown()
        win.close()
        app.processEvents()

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="FT702LT V1.2 Performance Baseline")
    parser.add_argument("--label", default="V1.1_BASELINE")
    parser.add_argument("--idle-s", type=float, default=60.0)
    parser.add_argument("--sim-s", type=float, default=60.0)
    parser.add_argument("--rec-s", type=float, default=20.0)
    parser.add_argument("--min-s", type=float, default=10.0)
    parser.add_argument("--export-rows", type=int, default=10000)
    parser.add_argument("--platform", default="offscreen")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    res = run_baseline(
        label=args.label,
        idle_s=args.idle_s,
        sim_s=args.sim_s,
        rec_s=args.rec_s,
        min_s=args.min_s,
        export_rows=args.export_rows,
        qpa_platform=args.platform,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
