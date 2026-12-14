"""Crash recovery scanner for sessions interrupted by unclean shutdown."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time

from gui_python.core.clock import format_utc_iso
from gui_python.core.models import SessionState
from gui_python.storage.session_storage import (
    SessionStorage,
    write_metadata_json_atomic,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecoveredSessionInfo:
    session_id: str
    session_dir: Path
    db_path: Path
    raw_rows_preserved: int
    lookup_rows_preserved: int
    reason: str


def recover_interrupted_sessions(recordings_dir: Path) -> list[RecoveredSessionInfo]:
    """Inspect recordings directory and cleanly finalize any session left in RECORDING state.

    Preserves all rows already committed to SQLite (WAL checkpointed) and marks
    the session as INTERRUPTED with termination_reason = UNCLEAN_SHUTDOWN_RECOVERED.
    Uncommitted in-flight rows at the moment of an abrupt crash cannot be recovered.
    """
    recordings_dir = Path(recordings_dir)
    if not recordings_dir.exists():
        return []

    recovered: list[RecoveredSessionInfo] = []
    for entry in sorted(recordings_dir.iterdir()):
        if not entry.is_dir():
            continue
        db_path = entry / "session.sqlite3"
        if not db_path.exists():
            continue

        meta = None
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                meta = SessionStorage.load_metadata(db_path)
                last_exc = None
                break
            except sqlite3.OperationalError as exc:
                last_exc = exc
                if attempt < 3:
                    time.sleep(0.06 * (attempt + 1))
            except Exception as exc:
                last_exc = exc
                break
        if last_exc is not None:
            logger.warning("Unable to inspect SQLite database %s: %s", db_path, last_exc)
            continue

        if meta is None:
            continue

        if meta.session_state not in (SessionState.RECORDING, SessionState.FINALIZING):
            continue

        try:
            raw_cnt, lut_cnt = SessionStorage.count_rows(db_path)
            now_utc = format_utc_iso(datetime.now(timezone.utc))
            meta.session_state = SessionState.INTERRUPTED
            meta.termination_reason = "UNCLEAN_SHUTDOWN_RECOVERED"
            meta.end_time_utc = meta.end_time_utc or now_utc
            meta.n_samples_received = max(meta.n_samples_received, raw_cnt)
            meta.n_lookup_rows = max(meta.n_lookup_rows, lut_cnt)

            conn = sqlite3.connect(str(db_path), timeout=5.0)
            try:
                conn.execute(
                    """
                    UPDATE session_metadata
                    SET metadata_json = ?, session_state = ?, updated_at_utc = ?
                    WHERE session_id = ?
                    """,
                    (
                        json.dumps(meta.to_dict(), ensure_ascii=False),
                        meta.session_state.value,
                        now_utc,
                        meta.session_id,
                    ),
                )
                conn.commit()
                try:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                except sqlite3.Error:
                    pass
            finally:
                conn.close()

            write_metadata_json_atomic(entry / "metadata.json", meta)

            recovered.append(
                RecoveredSessionInfo(
                    session_id=meta.session_id,
                    session_dir=entry,
                    db_path=db_path,
                    raw_rows_preserved=raw_cnt,
                    lookup_rows_preserved=lut_cnt,
                    reason="UNCLEAN_SHUTDOWN_RECOVERED",
                )
            )
            logger.info(
                "Recovered interrupted session %s (raw=%d, lut=%d)",
                meta.session_id,
                raw_cnt,
                lut_cnt,
            )
        except Exception as exc:
            logger.exception("Failed recovering session %s: %s", entry.name, exc)

    return recovered
