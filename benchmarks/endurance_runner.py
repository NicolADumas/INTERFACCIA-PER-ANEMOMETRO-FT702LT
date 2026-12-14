"""Standalone Real-Time Endurance & Soak Runner for FT702LT Wind DAQ (V1.2.1 C10).

Exercises the full productive DAQ pipeline:
  SimulatedDataSource -> AcquisitionController -> AcquisitionBuffer ->
  SamplingScheduler -> SessionManager -> SessionStorage (SQLite WAL)
and optionally full MainWindow GUI (--gui-mode visible|minimized).

C10 Guarantees:
- Streams periodic telemetry to JSONL on disk (bounded RAM even over 7d runs).
- Computes temporal summary statistics (mean, median, P95, P99, max, first-vs-last trend).
- Low-disk-space safety cutoff (--min-disk-mb) cleanly finalizes session before disk exhaustion.
- Honest validation qualification tags (SHORT_REALTIME_SOAK / ENDURANCE_VALIDATED_10MIN / 1H / 8H / 24H / 72H / 7D).
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import shutil
import statistics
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
from gui_python.core.models import ConnectionState, SamplingMode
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


def _stats_summary(vals: list[float]) -> dict[str, float]:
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


def _qualification_tag(duration_s: float, completed_full: bool) -> str:
    if not completed_full:
        return "ABORTED_PARTIAL"
    if duration_s >= 7 * 24 * 3600:
        return "ENDURANCE_VALIDATED_7D"
    if duration_s >= 72 * 3600:
        return "ENDURANCE_VALIDATED_72H"
    if duration_s >= 24 * 3600:
        return "ENDURANCE_VALIDATED_24H"
    if duration_s >= 8 * 3600:
        return "ENDURANCE_VALIDATED_8H"
    if duration_s >= 3600:
        return "ENDURANCE_VALIDATED_1H"
    if duration_s >= 600:
        return "ENDURANCE_VALIDATED_10MIN"
    return "SMOKE_VALIDATED"


def run_endurance(
    *,
    duration_s: float,
    rate_hz: float,
    ts_s: float,
    save_raw: bool,
    sample_interval_s: float,
    scenario: str,
    seed: int,
    gui_mode: str,
    min_disk_mb: float,
    out_path: Path,
) -> dict[str, Any]:
    tmp_root = Path(tempfile.mkdtemp(prefix="ft702lt_endurance_"))
    jsonl_path = out_path.with_suffix(".telemetry.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cfg = AppConfig()

    app = None
    win = None
    if gui_mode in ("visible", "minimized"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from gui_python.gui.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        win = MainWindow(
            cfg,
            recordings_dir=tmp_root,
            preferences_path=tmp_root / "prefs.json",
            auto_simulate=False,
        )
        win.resize(1920, 1080)
        win.show()
        if gui_mode == "minimized":
            win.showMinimized()
        app.processEvents()
        ctrl = win.controller
    else:
        ctrl = AcquisitionController(cfg, recordings_dir=tmp_root)

    n_cores = os.cpu_count() or 1
    ws_series: list[float] = []
    priv_series: list[float] = []
    handle_series: list[float] = []
    thread_series: list[float] = []
    jitter_series: list[float] = []
    commit_ms_series: list[float] = []
    telemetry_count = 0
    low_disk_aborted = False

    t_start_wall = time.perf_counter()
    cpu_start = time.process_time()

    try:
        if win is not None:
            win._connect_simulation(scenario, rate_hz, seed)
            dl = time.monotonic() + 3.0
            while time.monotonic() < dl and ctrl.app_state.connection_state != ConnectionState.LIVE:
                app.processEvents()
                time.sleep(0.02)
            win._start_measurement(ts_s, SamplingMode.SNAPSHOT.value, save_raw)
        else:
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
        prev_wall_t = t_start_wall
        prev_cpu_t = cpu_start

        with jsonl_path.open("w", encoding="utf-8") as jfh:
            while time.perf_counter() < end_wall:
                if app is not None:
                    app.processEvents()
                now = time.perf_counter()
                if now >= next_sample:
                    # Disk safety guard
                    free_mb = shutil.disk_usage(tmp_root).free / (1024 * 1024)
                    if free_mb < min_disk_mb:
                        low_disk_aborted = True
                        break

                    diag = ctrl.get_diagnostics()
                    cnt = ctrl.get_session_counters()
                    pm = _win32_process_metrics()
                    cur_cpu = time.process_time()
                    dt_w = max(1e-6, now - prev_wall_t)
                    interval_cpu_1c = round(((cur_cpu - prev_cpu_t) / dt_w) * 100.0, 2)
                    prev_wall_t, prev_cpu_t = now, cur_cpu

                    rec_pt = {
                        "elapsed_s": round(now - t_start_wall, 2),
                        "expected_samples": int(round((now - t_start_wall) * rate_hz)),
                        "valid_responses": diag.valid_responses,
                        "missed_deadlines": diag.missed_deadlines,
                        "n_raw": cnt.n_raw_samples,
                        "n_lut": cnt.n_lookup_rows,
                        "rows_committed": diag.storage_rows_committed,
                        "interval_cpu_1core_pct": interval_cpu_1c,
                        "working_set_mb": pm["working_set_mb"],
                        "private_mb": pm["private_mb"],
                        "handles": pm["handles"],
                        "threads": threading.active_count(),
                        "sample_q_hwm": diag.sample_queue_hwm,
                        "storage_q_hwm": diag.storage_queue_hwm,
                        "wal_kb": round(diag.storage_wal_bytes / 1024.0, 1),
                        "db_kb": round(diag.storage_db_bytes / 1024.0, 1),
                        "last_commit_ms": diag.storage_last_commit_ms,
                        "jitter_avg_ms": round(diag.jitter_ms_avg, 2),
                        "dropped_samples": diag.dropped_samples,
                        "dropped_storage": diag.dropped_storage_items,
                        "health": diag.health_status.value,
                    }
                    jfh.write(json.dumps(rec_pt) + "\n")
                    jfh.flush()
                    telemetry_count += 1

                    # Keep bounded compact scalar series for trend/percentile analysis (skip first warm-up pt)
                    if telemetry_count > 1 and len(ws_series) < 20_000:
                        if pm["working_set_mb"] > 0:
                            ws_series.append(pm["working_set_mb"])
                        if pm["private_mb"] > 0:
                            priv_series.append(pm["private_mb"])
                        if pm["handles"] > 0:
                            handle_series.append(pm["handles"])
                        thread_series.append(float(rec_pt["threads"]))
                        jitter_series.append(float(rec_pt["jitter_avg_ms"]))
                        commit_ms_series.append(float(rec_pt["last_commit_ms"]))

                    next_sample = now + sample_interval_s
                time.sleep(0.01 if app is not None else min(0.15, max(0.01, end_wall - time.perf_counter())))

        if win is not None:
            win._stop_measurement()
            win._stop_connection()
            app.processEvents()
        else:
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
        db_final_kb = round(db_path.stat().st_size / 1024.0, 2) if (db_path and db_path.exists()) else 0.0
    finally:
        if win is not None:
            win._ui_timer.stop()
            ctrl.shutdown()
            win.close()
            app.processEvents()
        else:
            ctrl.shutdown()
        shutil.rmtree(tmp_root, ignore_errors=True)

    completed_full = (not low_disk_aborted) and (wall_total >= duration_s * 0.98) and integrity_ok
    qual = _qualification_tag(duration_s, completed_full)

    def _trend(series: list[float]) -> dict[str, float]:
        if len(series) < 4:
            return {"first_q_mean": series[0] if series else 0.0, "last_q_mean": series[-1] if series else 0.0, "delta": 0.0}
        q = max(1, len(series) // 4)
        f = statistics.mean(series[:q])
        l = statistics.mean(series[-q:])
        return {"first_q_mean": round(f, 3), "last_q_mean": round(l, 3), "delta": round(l - f, 3)}

    result: dict[str, Any] = {
        "qualification": qual,
        "gui_mode": gui_mode,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "telemetry_jsonl": str(jsonl_path),
        "telemetry_points": telemetry_count,
        "low_disk_aborted": low_disk_aborted,
        "config": {
            "duration_s": duration_s,
            "rate_hz": rate_hz,
            "sampling_period_s": ts_s,
            "save_raw": save_raw,
            "scenario": scenario,
            "seed": seed,
            "sample_interval_s": sample_interval_s,
            "min_disk_mb": min_disk_mb,
        },
        "summary": {
            "wall_s": round(wall_total, 2),
            "cpu_1core_pct": round((cpu_total / max(1e-6, wall_total)) * 100.0, 2),
            "cpu_total_pct": round((cpu_total / max(1e-6, wall_total)) * 100.0 / n_cores, 2),
            "db_final_kb": db_final_kb,
            "sqlite_integrity_ok": integrity_ok,
            "sqlite_integrity_msg": integrity_msg,
            "reconciliation": rec.__dict__,
            "final_health": diag_final.health_status.value,
            "working_set_mb": {**_stats_summary(ws_series), "trend": _trend(ws_series)},
            "private_mb": {**_stats_summary(priv_series), "trend": _trend(priv_series)},
            "handles": {**_stats_summary(handle_series), "trend": _trend(handle_series)},
            "threads": _stats_summary(thread_series),
            "jitter_avg_ms": _stats_summary(jitter_series),
            "commit_ms": _stats_summary(commit_ms_series),
        },
    }
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="FT702LT V1.2.1 Real-Time Endurance Runner")
    ap.add_argument("--preset", choices=sorted(PRESETS_S.keys()), default=None)
    ap.add_argument("--duration-s", type=float, default=60.0)
    ap.add_argument("--rate-hz", type=float, default=5.0)
    ap.add_argument("--ts-s", type=float, default=1.0)
    ap.add_argument("--no-raw", action="store_true")
    ap.add_argument("--sample-interval-s", type=float, default=5.0)
    ap.add_argument("--scenario", default="RANDOM_CONTROLLED")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--gui-mode", choices=("headless", "visible", "minimized"), default="headless")
    ap.add_argument("--min-disk-mb", type=float, default=500.0)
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
        gui_mode=args.gui_mode,
        min_disk_mb=args.min_disk_mb,
        out_path=args.out,
    )
    print(json.dumps({"qualification": res["qualification"], **res["summary"]}, indent=2))
    return 0 if res["summary"]["sqlite_integrity_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
