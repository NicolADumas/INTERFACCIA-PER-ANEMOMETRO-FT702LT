"""Structured system health and diagnostic report builder/exporter (V1.2 P08)."""

from __future__ import annotations

import json
import os
import platform
import sys
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from gui_python.core.models import (
    DataReconciliationSnapshot,
    DiagnosticsSnapshot,
    FaultEvent,
)


def build_health_report(
    *,
    diagnostics: DiagnosticsSnapshot,
    counters: Any,
    reconciliation: Optional[DataReconciliationSnapshot] = None,
    fault_events: Optional[list[FaultEvent]] = None,
    app_version: str = "1.2.0",
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Assemble a complete, JSON-serializable health and observability snapshot."""
    diag_dict = asdict(diagnostics)
    diag_dict["health_status"] = diagnostics.health_status.value

    cnt_dict = asdict(counters) if counters is not None else {}
    if "state" in cnt_dict and hasattr(cnt_dict["state"], "value"):
        cnt_dict["state"] = cnt_dict["state"].value

    rec_dict = asdict(reconciliation) if reconciliation is not None else None
    faults_list = []
    for ev in (fault_events or [])[-100:]:
        d = asdict(ev)
        d["severity"] = ev.severity.value
        faults_list.append(d)

    report: dict[str, Any] = {
        "schema_version": "1.2",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "app_version": app_version,
        "runtime": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "active_threads": threading.active_count(),
            "pid": os.getpid(),
        },
        "health_status": diagnostics.health_status.value,
        "diagnostics": diag_dict,
        "session_counters": cnt_dict,
        "reconciliation": rec_dict,
        "recent_fault_events": faults_list,
    }
    if extra:
        report["extra"] = extra
    return report


def export_health_report_json(report: dict[str, Any], dest_path: Path) -> Path:
    """Atomically write health report JSON using temporary file + os.replace."""
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    payload = json.dumps(report, indent=2, ensure_ascii=False)
    try:
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, dest)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise
    return dest
