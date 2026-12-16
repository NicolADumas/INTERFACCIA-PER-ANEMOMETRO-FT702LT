"""V1.4 CU-Only Benchmark & 10-Minute (600 s) Software Soak Test.

Measures CPU (single-core & total), Windows Working Set / Private Memory / Handle Count,
active thread count, errors, dropped samples, and ring-buffer integrity across:
1. Idle CU (MainWindow disconnected)
2. CU Live Monitoring (DirectRS485 mock at 5 Hz)
3. Software Soak Test >= 600 s (10 real minutes at 5 Hz CU live monitoring)

NOTE: Software-only validation using deterministic mock serial ports (FA05 hardware PENDING).
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import platform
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


def run_v14_suite(*, bench_duration_s: float = 15.0, soak_duration_s: float = 600.0) -> dict[str, Any]:
    app = QApplication.instance() or QApplication([])
    logical_cpus = os.cpu_count() or 1
    cfg = AppConfig.load()

    report: dict[str, Any] = {
        "version": cfg.app_version,
        "mode": "v14_software_benchmark_and_soak",
        "hardware_validated": False,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": logical_cpus,
        "scenarios": {},
        "soak_600s": {},
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        prefs_path = Path(tmpdir) / "v14_bench_prefs.json"

        # 1. Idle CU (MainWindow disconnected)
        win_cu = MainWindow(config=cfg, preferences_path=prefs_path)
        win_cu.show()
        _pump_qt(app, 1.0)
        cpu0, t0 = time.process_time(), time.perf_counter()
        _pump_qt(app, bench_duration_s)
        dt = time.perf_counter() - t0
        dcpu = time.process_time() - cpu0
        m = _win32_process_metrics()
        report["scenarios"]["idle_cu"] = {
            "duration_s": round(dt, 2),
            "cpu_single_core_pct": round((dcpu / dt) * 100.0, 2),
            "cpu_total_pct": round((dcpu / dt) * 100.0 / logical_cpus, 2),
            "threads": threading.active_count(),
            **m,
        }
        win_cu._ui_timer.stop()
        win_cu.controller.shutdown()
        win_cu.close()
        app.processEvents()

        # 2. CU Live Monitoring Short Benchmark + 10-Minute (600 s) Software Soak
        win_soak = MainWindow(config=cfg, preferences_path=prefs_path)
        win_soak.show()
        ctrl = win_soak.controller
        try:
            src = DirectRS485DataSource(
                port="COM_SOAK",
                baud_rate=19200,
                event_queue=ctrl.event_queue,
                enable_cu=False,
                acquisition_interval_s=0.2,
                serial_factory=lambda **kw: _PacedMockSerialPort(rate_hz=5.0, **kw),
            )
            ctrl.connect_source(src)
            _pump_qt(app, 1.0)

            # Short CU live monitoring benchmark slice
            t_b0, cpu_b0 = time.perf_counter(), time.process_time()
            _pump_qt(app, bench_duration_s)
            dt_b = time.perf_counter() - t_b0
            dcpu_b = time.process_time() - cpu_b0
            m_b = _win32_process_metrics()
            diag_b = ctrl.get_diagnostics()
            report["scenarios"]["cu_live_monitoring_5hz"] = {
                "duration_s": round(dt_b, 2),
                "cpu_single_core_pct": round((dcpu_b / dt_b) * 100.0, 2),
                "cpu_total_pct": round((dcpu_b / dt_b) * 100.0 / logical_cpus, 2),
                "threads": threading.active_count(),
                "effective_rate_hz": round(diag_b.effective_rate_hz, 2),
                "dropped_samples": diag_b.dropped_samples,
                **m_b,
            }

            # Start clean 600 s continuous CU monitoring soak window
            diag_s0 = ctrl.get_diagnostics()
            start_m = _win32_process_metrics()
            start_threads = threading.active_count()
            cpu0, t0 = time.process_time(), time.perf_counter()
            timeline = _pump_qt(app, soak_duration_s, sample_interval_s=60.0)
            dt_soak = time.perf_counter() - t0
            dcpu_soak = time.process_time() - cpu0

            end_m = _win32_process_metrics()
            end_threads = threading.active_count()
            diag_end = ctrl.get_diagnostics()

            peak_ws = max(
                [start_m["working_set_mb"], end_m["working_set_mb"]]
                + [x["working_set_mb"] for x in timeline]
            )
            peak_priv = max(
                [start_m["private_mb"], end_m["private_mb"]]
                + [x["private_mb"] for x in timeline]
            )
            errors_total = (
                diag_end.checksum_errors
                + diag_end.frame_errors
                + diag_end.non_ascii_errors
                + diag_end.range_errors
                + diag_end.sensor_errors
                + diag_end.dropped_samples
            )

            report["soak_600s"] = {
                "requested_duration_s": soak_duration_s,
                "actual_duration_s": round(dt_soak, 2),
                "cpu_single_core_pct": round((dcpu_soak / dt_soak) * 100.0, 2),
                "cpu_total_pct": round((dcpu_soak / dt_soak) * 100.0 / logical_cpus, 2),
                "threads_start": start_threads,
                "threads_end": end_threads,
                "working_set_start_mb": start_m["working_set_mb"],
                "working_set_end_mb": end_m["working_set_mb"],
                "working_set_peak_mb": peak_ws,
                "working_set_delta_mb": round(end_m["working_set_mb"] - start_m["working_set_mb"], 2),
                "private_start_mb": start_m["private_mb"],
                "private_end_mb": end_m["private_mb"],
                "private_peak_mb": peak_priv,
                "private_delta_mb": round(end_m["private_mb"] - start_m["private_mb"], 2),
                "handles_start": start_m["handles"],
                "handles_end": end_m["handles"],
                "effective_rate_hz": round(diag_end.effective_rate_hz, 2),
                "samples_received_during_soak": diag_end.total_queries - diag_s0.total_queries,
                "valid_responses_during_soak": diag_end.valid_responses - diag_s0.valid_responses,
                "ring_buffer_size": ctrl.live_buffer.size,
                "errors_total": errors_total,
                "dropped_samples": diag_end.dropped_samples,
                "sample_queue_hwm": diag_end.sample_queue_hwm,
                "timeline": timeline,
            }
            win_soak._stop_connection()
        finally:
            win_soak._ui_timer.stop()
            ctrl.shutdown()
            win_soak.close()
            app.processEvents()

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="V1.4 Benchmark & 10-Min Soak Test")
    parser.add_argument("--bench-seconds", type=float, default=15.0)
    parser.add_argument("--soak-seconds", type=float, default=600.0)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "benchmarks" / "results" / "v14_benchmark_and_soak_600s.json",
    )
    args = parser.parse_args()
    data = run_v14_suite(
        bench_duration_s=args.bench_seconds,
        soak_duration_s=args.soak_seconds,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"SAVED: {args.out}")
    print(json.dumps(data["scenarios"], indent=2))
    print(json.dumps({k: v for k, v in data["soak_600s"].items() if k != "timeline"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
