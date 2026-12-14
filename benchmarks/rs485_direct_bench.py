"""RS485-29: Dedicated CPU & RAM benchmark for DirectRS485DataSource (live 5 Hz & visible recording).

Uses a deterministic 5 Hz mock NMEA MWV serial stream through the real production
`DirectRS485DataSource` -> `AcquisitionController` -> `SessionStorage` -> `MainWindow`
so CPU, Working Set, Private Memory, handles, and reconciliation can be compared directly
against the V1.2.1 baseline.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import threading
import time
import tracemalloc
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.communication.ft702lt_direct_protocol import build_nmea_mwv_frame
from gui_python.core.config import AppConfig
from gui_python.core.models import SamplingMode
from gui_python.storage.session_storage import SessionStorage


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


def _win_mem_handles() -> dict[str, float]:
    k32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetProcessHandleCount.restype = wintypes.BOOL
    h = k32.GetCurrentProcess()
    pmc = _PROCESS_MEMORY_COUNTERS_EX()
    pmc.cb = ctypes.sizeof(pmc)
    psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    hc = wintypes.DWORD(0)
    k32.GetProcessHandleCount(h, ctypes.byref(hc))
    return {
        "ws_mb": round(pmc.WorkingSetSize / (1024 * 1024), 2),
        "private_mb": round(pmc.PrivateUsage / (1024 * 1024), 2),
        "handles": int(hc.value),
    }


class _TimedMockRS485Serial:
    """Emits valid NMEA MWV frames at exact 5 Hz absolute deadlines (no drift)."""

    def __init__(self, *, rate_hz: float = 5.0, **kwargs: Any) -> None:
        self.is_open = True
        self._period = 1.0 / rate_hz
        self._t0 = time.perf_counter()
        self._n = 0
        self.written = bytearray()

    @property
    def in_waiting(self) -> int:
        return 32

    def write(self, data: bytes) -> int:
        self.written.extend(data)
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, size: int = 64) -> bytes:
        if not self.is_open:
            return b""
        self._n += 1
        target = self._t0 + self._n * self._period
        rem = target - time.perf_counter()
        if rem > 0:
            time.sleep(min(rem, 0.05))
            if not self.is_open:
                return b""
            rem = target - time.perf_counter()
            if rem > 0:
                time.sleep(rem)
        if not self.is_open:
            return b""
        angle = (45 + self._n * 3) % 360
        speed = 6.0 + 4.0 * ((self._n % 20) / 20.0)
        return build_nmea_mwv_frame(angle, speed, status="A").encode("ascii")

    def close(self) -> None:
        self.is_open = False


def run_benchmark(duration_s: float = 30.0) -> dict[str, Any]:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    tmp_dir = Path(tempfile.mkdtemp(prefix="rs485_bench_"))
    cfg = AppConfig()
    win = MainWindow(
        config=cfg,
        recordings_dir=tmp_dir,
        preferences_path=tmp_dir / "prefs.json",
    )
    ctrl = win._controller
    win.resize(1920, 1080)
    win.show()
    app.processEvents()

    n_cores = os.cpu_count() or 1
    results: dict[str, Any] = {"logical_cpus": n_cores, "duration_s": duration_s}

    try:
        tracemalloc.start()
        src = DirectRS485DataSource(
            port="COM_MOCK_RS485",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            enable_cu=True,
            acquisition_interval_s=0.2,
            serial_factory=lambda **kw: _TimedMockRS485Serial(rate_hz=5.0, **kw),
        )
        ctrl.connect_source(src)
        time.sleep(0.5)
        app.processEvents()

        # Phase 1: Live 5 Hz without recording
        m0 = _win_mem_handles()
        t0 = time.perf_counter()
        c0 = time.process_time()
        while time.perf_counter() - t0 < duration_s:
            app.processEvents()
            time.sleep(0.01)
        wall1 = time.perf_counter() - t0
        cpu1 = time.process_time() - c0
        m1 = _win_mem_handles()
        results["direct_rs485_live_5hz"] = {
            "wall_s": round(wall1, 2),
            "cpu_1core_pct": round((cpu1 / wall1) * 100.0, 2),
            "cpu_total_pct": round((cpu1 / wall1) * 100.0 / n_cores, 2),
            "ws_mb": m1["ws_mb"],
            "private_mb": m1["private_mb"],
            "handles": m1["handles"],
            "delta_ws_mb": round(m1["ws_mb"] - m0["ws_mb"], 2),
        }

        # Phase 2: Visible Recording 5 Hz, Ts = 1.0 s
        ctrl.start_measurement(
            sampling_period_s=1.0,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        t0 = time.perf_counter()
        c0 = time.process_time()
        while time.perf_counter() - t0 < duration_s:
            app.processEvents()
            time.sleep(0.01)
        wall2 = time.perf_counter() - t0
        cpu2 = time.process_time() - c0
        m2 = _win_mem_handles()
        _, peak_py = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        meta = ctrl.stop_measurement(reason="BENCH_END")
        db_path = ctrl.session_manager.current_db_path
        ok_int, _ = SessionStorage.verify_integrity(db_path) if db_path else (False, "missing")
        rec = ctrl.get_reconciliation()
        diag = ctrl.get_diagnostics()
        ctrl.stop_connection()

        results["direct_rs485_visible_recording_5hz"] = {
            "wall_s": round(wall2, 2),
            "cpu_1core_pct": round((cpu2 / wall2) * 100.0, 2),
            "cpu_total_pct": round((cpu2 / wall2) * 100.0 / n_cores, 2),
            "ws_mb": m2["ws_mb"],
            "private_mb": m2["private_mb"],
            "handles": m2["handles"],
            "tracemalloc_peak_mb": round(peak_py / (1024 * 1024), 3),
            "effective_rate_hz": diag.effective_rate_hz,
            "sqlite_integrity_ok": ok_int,
            "lut_rows": meta.n_lookup_rows if meta else 0,
            "reconciliation": rec.__dict__,
        }
    finally:
        win._ui_timer.stop()
        ctrl.shutdown()
        win.close()
        app.processEvents()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return results


if __name__ == "__main__":
    out_path = Path("benchmarks/results/rs485_direct_bench.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res = run_benchmark(duration_s=30.0)
    out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
