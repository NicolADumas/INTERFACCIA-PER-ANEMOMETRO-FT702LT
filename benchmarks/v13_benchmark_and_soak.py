"""V1.3 University Edition — Uncontended Performance Benchmark & 10-Minute Software Soak.

Measures CPU (single-core & total), Windows Working Set / Private Memory / Handle Count,
active thread count, queue high-water mark, zero dropped samples, RAM-only FIFO cap, and
zero disk artifacts during live Direct USB-RS485 mock acquisition & active RAM measurement.

NOTE: Software-only validation using deterministic mock serial port (zero physical hardware).
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import platform
import queue
import sys
import tempfile
import threading
import time
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.communication.ft702lt_direct_protocol import build_nmea_mwv_frame
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState, SamplingMode, StatisticsSource
from gui_python.gui.main_window import MainWindow


class _PacedMockSerialPort:
    """Deterministic 5 Hz paced NMEA $WIMWV mock serial port (non-blocking stop)."""

    def __init__(self, *, rate_hz: float = 5.0, **kwargs: Any) -> None:
        self.open_kwargs = kwargs
        self.is_open = True
        self._period_s = 1.0 / max(0.5, float(rate_hz))
        self._step = 0
        self._start_mono = time.monotonic()
        self._stop = threading.Event()
        self.written = bytearray()

    @property
    def in_waiting(self) -> int:
        return 0

    def write(self, data: bytes) -> int:
        self.written.extend(data)
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, size: int = 1) -> bytes:
        if not self.is_open or self._stop.is_set():
            return b""
        target = self._start_mono + self._step * self._period_s
        rem = target - time.monotonic()
        if rem > 0:
            if self._stop.wait(timeout=min(rem, 0.05)):
                return b""
            if time.monotonic() < target:
                return b""
        step = self._step
        self._step += 1
        direction = (45 + (step * 3)) % 360
        speed = 6.0 + (step % 15) * 0.4
        return build_nmea_mwv_frame(direction, speed, status="A").encode("ascii")

    def close(self) -> None:
        self.is_open = False
        self._stop.set()


def _win32_process_metrics() -> dict[str, float | int]:
    if not sys.platform.startswith("win"):
        return {"handles": 0, "working_set_mb": 0.0, "private_mb": 0.0}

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
    return {
        "handles": int(hc.value),
        "working_set_mb": round(pmc.WorkingSetSize / (1024 * 1024), 2),
        "private_mb": round(pmc.PrivateUsage / (1024 * 1024), 2),
    }


def _pump_qt(app: QApplication, duration_s: float, sample_interval_s: float = 0.0) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    next_snap = sample_interval_s if sample_interval_s > 0 else duration_s + 1.0
    while True:
        elapsed = time.perf_counter() - t0
        if elapsed >= duration_s:
            break
        app.processEvents()
        time.sleep(0.015)
        if elapsed >= next_snap:
            m = _win32_process_metrics()
            timeline.append(
                {
                    "elapsed_s": round(elapsed, 1),
                    "threads": threading.active_count(),
                    **m,
                }
            )
            next_snap += sample_interval_s
    return timeline


def run_benchmark(duration_s: float = 30.0) -> dict[str, Any]:
    app = QApplication.instance() or QApplication([])
    logical_cpus = os.cpu_count() or 1
    results: dict[str, Any] = {
        "version": "1.3.1",
        "mode": "software_mock_benchmark",
        "hardware_validated": False,
        "duration_per_scenario_s": duration_s,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": logical_cpus,
        "scenarios": {},
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        old_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            cfg = AppConfig()
            t_init0 = time.perf_counter()
            win = MainWindow(config=cfg, preferences_path=tmp_path / "prefs.json")
            win.resize(1920, 1080)
            win.show()
            app.processEvents()
            init_ms = (time.perf_counter() - t_init0) * 1000.0
            results["mainwindow_init_ms"] = round(init_ms, 2)

            try:
                # Warm-up 2 s
                _pump_qt(app, 2.0)

                # 1. Idle Disconnected
                m0 = _win32_process_metrics()
                cpu0 = time.process_time()
                wall0 = time.perf_counter()
                _pump_qt(app, duration_s)
                wall_dt = time.perf_counter() - wall0
                cpu_dt = time.process_time() - cpu0
                m1 = _win32_process_metrics()
                results["scenarios"]["idle_disconnected"] = {
                    "wall_s": round(wall_dt, 2),
                    "cpu_single_core_pct": round((cpu_dt / wall_dt) * 100.0, 2),
                    "cpu_total_pct": round((cpu_dt / (wall_dt * logical_cpus)) * 100.0, 2),
                    "threads": threading.active_count(),
                    "handles": m1["handles"],
                    "working_set_mb": m1["working_set_mb"],
                    "private_mb": m1["private_mb"],
                    "private_delta_mb": round(m1["private_mb"] - m0["private_mb"], 2),
                }

                # 2. Live 5 Hz Direct RS485 Mock (no active period)
                src = DirectRS485DataSource(
                    port="COM_BENCH",
                    baud_rate=19200,
                    event_queue=win.controller.event_queue,
                    enable_cu=True,
                    acquisition_interval_s=0.2,
                    serial_factory=lambda **kw: _PacedMockSerialPort(rate_hz=5.0, **kw),
                )
                win.controller.connect_source(src)
                dl = time.monotonic() + 3.0
                while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
                    app.processEvents()
                    time.sleep(0.02)
                _pump_qt(app, 1.5)

                m0 = _win32_process_metrics()
                cpu0 = time.process_time()
                wall0 = time.perf_counter()
                _pump_qt(app, duration_s)
                wall_dt = time.perf_counter() - wall0
                cpu_dt = time.process_time() - cpu0
                m1 = _win32_process_metrics()
                diag_live = win.controller.get_diagnostics()
                results["scenarios"]["live_direct_rs485_5hz"] = {
                    "wall_s": round(wall_dt, 2),
                    "cpu_single_core_pct": round((cpu_dt / wall_dt) * 100.0, 2),
                    "cpu_total_pct": round((cpu_dt / (wall_dt * logical_cpus)) * 100.0, 2),
                    "threads": threading.active_count(),
                    "handles": m1["handles"],
                    "working_set_mb": m1["working_set_mb"],
                    "private_mb": m1["private_mb"],
                    "private_delta_mb": round(m1["private_mb"] - m0["private_mb"], 2),
                    "effective_rate_hz": round(diag_live.effective_rate_hz, 2),
                    "valid_responses": diag_live.valid_responses,
                    "dropped_samples": diag_live.dropped_samples,
                    "queue_hwm": diag_live.sample_queue_hwm,
                }

                # 3. Active RAM Measurement Period (5 Hz Direct RS485, Ts=1 s, INTERVAL_MEAN, visible GUI)
                win._start_measurement(1.0, SamplingMode.INTERVAL_MEAN.value)
                m0 = _win32_process_metrics()
                cpu0 = time.process_time()
                wall0 = time.perf_counter()
                _pump_qt(app, duration_s)
                wall_dt = time.perf_counter() - wall0
                cpu_dt = time.process_time() - cpu0
                m1 = _win32_process_metrics()
                counters = win.controller.stop_measurement(reason="BENCH_DONE")
                diag_rec = win.controller.get_diagnostics()
                stats = win.controller.get_period_statistics(StatisticsSource.RAW_VALID)
                results["scenarios"]["active_ram_measurement_5hz_ts1s"] = {
                    "wall_s": round(wall_dt, 2),
                    "cpu_single_core_pct": round((cpu_dt / wall_dt) * 100.0, 2),
                    "cpu_total_pct": round((cpu_dt / (wall_dt * logical_cpus)) * 100.0, 2),
                    "threads": threading.active_count(),
                    "handles": m1["handles"],
                    "working_set_mb": m1["working_set_mb"],
                    "private_mb": m1["private_mb"],
                    "private_delta_mb": round(m1["private_mb"] - m0["private_mb"], 2),
                    "n_raw_samples": counters.n_raw_samples,
                    "n_lookup_rows": counters.n_lookup_rows,
                    "n_lookup_in_ram": counters.n_lookup_in_ram,
                    "dropped_samples": diag_rec.dropped_samples,
                    "queue_hwm": diag_rec.sample_queue_hwm,
                    "speed_mean_mps": None if stats.speed_mean_mps is None else round(stats.speed_mean_mps, 3),
                }
                win._stop_connection()
            finally:
                win._ui_timer.stop()
                win.controller.shutdown()
                win.close()
                app.processEvents()

            # Verify zero data/db/csv/log files written (only prefs.json if explicitly saved)
            stray = [
                str(p.relative_to(tmp_path))
                for p in tmp_path.rglob("*")
                if p.is_file() and p.name != "prefs.json"
            ]
            results["stray_disk_files"] = stray
        finally:
            os.chdir(old_cwd)
    return results


def run_soak(duration_s: float = 600.0) -> dict[str, Any]:
    app = QApplication.instance() or QApplication([])
    logical_cpus = os.cpu_count() or 1
    out: dict[str, Any] = {
        "version": "1.3.1",
        "mode": "software_mock_soak_ram_only",
        "hardware_validated": False,
        "target_duration_s": duration_s,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": logical_cpus,
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        old_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            cfg = AppConfig()
            win = MainWindow(config=cfg, preferences_path=tmp_path / "prefs.json")
            win.resize(1920, 1080)
            win.show()
            app.processEvents()
            try:
                src = DirectRS485DataSource(
                    port="COM_SOAK",
                    baud_rate=19200,
                    event_queue=win.controller.event_queue,
                    enable_cu=True,
                    acquisition_interval_s=0.2,
                    serial_factory=lambda **kw: _PacedMockSerialPort(rate_hz=5.0, **kw),
                )
                win.controller.connect_source(src)
                dl = time.monotonic() + 3.0
                while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
                    app.processEvents()
                    time.sleep(0.02)
                win._start_measurement(1.0, SamplingMode.INTERVAL_MEAN.value)
                _pump_qt(app, 2.0)

                m_start = _win32_process_metrics()
                threads_start = threading.active_count()
                cpu0 = time.process_time()
                wall0 = time.perf_counter()
                timeline = _pump_qt(app, duration_s, sample_interval_s=30.0)
                wall_dt = time.perf_counter() - wall0
                cpu_dt = time.process_time() - cpu0
                m_end = _win32_process_metrics()
                threads_end = threading.active_count()

                counters = win.controller.stop_measurement(reason="SOAK_10M_DONE")
                diag = win.controller.get_diagnostics()
                raw_stats = win.controller.get_period_statistics(StatisticsSource.RAW_VALID)
                lut_stats = win.controller.get_period_statistics(StatisticsSource.LOOKUP_TABLE)
                win._stop_connection()

                out.update(
                    {
                        "wall_s": round(wall_dt, 2),
                        "cpu_single_core_pct": round((cpu_dt / wall_dt) * 100.0, 2),
                        "cpu_total_pct": round((cpu_dt / (wall_dt * logical_cpus)) * 100.0, 2),
                        "threads_start": threads_start,
                        "threads_end": threads_end,
                        "handles_start": m_start["handles"],
                        "handles_end": m_end["handles"],
                        "handles_delta": int(m_end["handles"]) - int(m_start["handles"]),
                        "working_set_start_mb": m_start["working_set_mb"],
                        "working_set_end_mb": m_end["working_set_mb"],
                        "working_set_delta_mb": round(m_end["working_set_mb"] - m_start["working_set_mb"], 2),
                        "private_start_mb": m_start["private_mb"],
                        "private_end_mb": m_end["private_mb"],
                        "private_delta_mb": round(m_end["private_mb"] - m_start["private_mb"], 2),
                        "total_queries": diag.total_queries,
                        "valid_responses": diag.valid_responses,
                        "invalid_responses": diag.invalid_responses,
                        "dropped_samples": diag.dropped_samples,
                        "queue_hwm": diag.sample_queue_hwm,
                        "effective_rate_hz": round(diag.effective_rate_hz, 2),
                        "n_raw_samples": counters.n_raw_samples,
                        "n_lookup_rows": counters.n_lookup_rows,
                        "n_lookup_in_ram": counters.n_lookup_in_ram,
                        "lut_evicted_rows": counters.lut_evicted_rows,
                        "raw_mean_speed_mps": None if raw_stats.speed_mean_mps is None else round(raw_stats.speed_mean_mps, 3),
                        "lut_mean_speed_mps": None if lut_stats.speed_mean_mps is None else round(lut_stats.speed_mean_mps, 3),
                        "timeline": timeline,
                    }
                )
            finally:
                win._ui_timer.stop()
                win.controller.shutdown()
                win.close()
                app.processEvents()

            stray = [
                str(p.relative_to(tmp_path))
                for p in tmp_path.rglob("*")
                if p.is_file() and p.name != "prefs.json"
            ]
            out["stray_disk_files"] = stray
        finally:
            os.chdir(old_cwd)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="FT702LT V1.3 Benchmark & Soak Runner")
    parser.add_argument("--mode", choices=("bench", "soak"), required=True)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    if args.mode == "bench":
        data = run_benchmark(duration_s=args.duration or 30.0)
    else:
        data = run_soak(duration_s=args.duration or 600.0)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
