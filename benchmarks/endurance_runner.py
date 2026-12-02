"""Standalone Real-Time Endurance & Soak Runner for FT702LT Wind DAQ (V1.2 P10).

Supports real-time continuous validation presets (10m, 1h, 8h, 24h, 72h, 7d) or custom
--duration-s runs. Collects native Win32 Working Set, Private Memory, Handle count,
Thread count, CPU%, SQLite DB/WAL size, jitter, queue HWM, and final reconciliation
+ PRAGMA integrity_check.

Usage:
    .venv/Scripts/python.exe benchmarks/endurance_runner.py --duration-s 60 --out benchmarks/results/soak_60s.json
    .venv/Scripts/python.exe benchmarks/endurance_runner.py --preset 24h --out benchmarks/results/endurance_24h.json
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import SamplingMode
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.session_storage import SessionStorage


PRESETS_S: dict[str, int] = {
    "60s": 60,
    "10m": 600,
    "1h": 3600,
    "8h": 8 * 3600,
    "24h": 24 * 3600,
    "72h": 72 * 3600,
    "7d": 7 * 24 * 3600,
}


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


def _win32_process_metrics() -> dict[str, float]:
    out = {"working_set_mb": -1.0, "private_mb": -1.0, "handles": -1.0}
    if not sys.platform.startswith("win"):
        return out
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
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
            out["private_mb"] = round(pmc.PrivateUsage / (1024 * 1024), 2)

        hc = wintypes.DWORD(0)
        k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetProcessHandleCount.restype = wintypes.BOOL
        if k32.GetProcessHandleCount(hproc, ctypes.byref(hc)):
            out["handles"] = float(hc.value)
    except Exception:
        pass
    return out


def run_endurance(
    *,
    duration_s: float,
    rate_hz: float,
    ts_s: float,
    save_raw: bool,
    sample_interval_s: float,
    scenario: str,
    seed: int,
    out_path: Path,
) -> dict[str, Any]:
    tmp_root = Path(tempfile.mkdtemp(prefix="ft702lt_endurance_"))
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_root)

    timeline: list[dict[str, Any]] = []
    t_start_wall = time.perf_counter()
    cpu_start = time.process_time()
    n_cores = os.cpu_count() or 1

    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario(scenario),
            rate_hz=rate_hz,
            seed=seed,
        )
        ctrl.connect_source(src, simulation_scenario=scenario, simulation_seed=seed)
        time.sleep(0.35)
        ctrl.start_measurement(
            sampling_period_s=ts_s,
            sampling_mode=SamplingMode.SNAPSHOT,
            save_raw=save_raw,
        )

        next_sample = time.perf_counter()
        end_wall = t_start_wall + duration_s
        while time.perf_counter() < end_wall:
            now = time.perf_counter()
            if now >= next_sample:
                diag = ctrl.get_diagnostics()
                pm = _win32_process_metrics()
                timeline.append({
                    "elapsed_s": round(now - t_start_wall, 2),
                    "working_set_mb": pm["working_set_mb"],
                    "private_mb": pm["private_mb"],
                    "handles": pm["handles"],
                    "threads": threading.active_count(),
                    "valid_responses": diag.valid_responses,
                    "missed_deadlines": diag.missed_deadlines,
                    "dropped_samples": diag.dropped_samples,
                    "dropped_storage": diag.dropped_storage_items,
                    "sample_queue_hwm": diag.sample_queue_hwm,
                    "wal_kb": round(diag.storage_wal_bytes / 1024.0, 1),
                    "db_kb": round(diag.storage_db_bytes / 1024.0, 1),
                    "jitter_avg_ms": round(diag.jitter_ms_avg, 2),
                    "health": diag.health_status.value,
                })
                next_sample = now + sample_interval_s
            time.sleep(min(0.25, max(0.01, end_wall - time.perf_counter())))

        ctrl.stop_measurement()
        ctrl.stop_connection()

        wall_total = time.perf_counter() - t_start_wall
        cpu_total = time.process_time() - cpu_start
        rec = ctrl.get_reconciliation()
        diag_final = ctrl.get_diagnostics()
        db_path = ctrl.session_manager.current_db_path
        integrity_ok, integrity_msg = (
            SessionStorage.verify_integrity(db_path)
            if (db_path is not None and db_path.exists())
            else (False, "DB missing")
        )
    finally:
        ctrl.shutdown()

    ws_vals = [p["working_set_mb"] for p in timeline if p["working_set_mb"] > 0]
    priv_vals = [p["private_mb"] for p in timeline if p["private_mb"] > 0]
    validation_class = (
        "REAL_TIME_ENDURANCE" if duration_s >= 3600 else "SHORT_REALTIME_SOAK"
    )

    result: dict[str, Any] = {
        "validation_class": validation_class,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": {
            "duration_s": duration_s,
            "rate_hz": rate_hz,
            "sampling_period_s": ts_s,
            "save_raw": save_raw,
            "scenario": scenario,
            "seed": seed,
        },
        "summary": {
            "wall_s": round(wall_total, 2),
            "cpu_1core_pct": round((cpu_total / max(1e-6, wall_total)) * 100.0, 2),
            "cpu_total_pct": round((cpu_total / max(1e-6, wall_total)) * 100.0 / n_cores, 2),
            "working_set_start_mb": ws_vals[0] if ws_vals else -1.0,
            "working_set_end_mb": ws_vals[-1] if ws_vals else -1.0,
            "working_set_delta_mb": round(ws_vals[-1] - ws_vals[0], 2) if len(ws_vals) >= 2 else 0.0,
            "private_start_mb": priv_vals[0] if priv_vals else -1.0,
            "private_end_mb": priv_vals[-1] if priv_vals else -1.0,
            "private_delta_mb": round(priv_vals[-1] - priv_vals[0], 2) if len(priv_vals) >= 2 else 0.0,
            "sqlite_integrity_ok": integrity_ok,
            "sqlite_integrity_msg": integrity_msg,
            "reconciliation": rec.__dict__,
            "final_health": diag_final.health_status.value,
        },
        "timeline": timeline,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="FT702LT V1.2 Real-Time Endurance Runner")
    ap.add_argument("--preset", choices=sorted(PRESETS_S.keys()), default=None)
    ap.add_argument("--duration-s", type=float, default=60.0)
    ap.add_argument("--rate-hz", type=float, default=5.0)
    ap.add_argument("--ts-s", type=float, default=1.0)
    ap.add_argument("--no-raw", action="store_true")
    ap.add_argument("--sample-interval-s", type=float, default=10.0)
    ap.add_argument("--scenario", default="RANDOM_CONTROLLED")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=Path("benchmarks/results/endurance_run.json"))
    args = ap.parse_args()

    dur = float(PRESETS_S[args.preset]) if args.preset else float(args.duration_s)
    res = run_endurance(
        duration_s=dur,
        rate_hz=args.rate_hz,
        ts_s=args.ts_s,
        save_raw=not args.no_raw,
        sample_interval_s=args.sample_interval_s,
        scenario=args.scenario,
        seed=args.seed,
        out_path=args.out,
    )
    print(json.dumps(res["summary"], indent=2))
    return 0 if res["summary"]["sqlite_integrity_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
