"""Authoritative SQLite session storage with single dedicated writer thread."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import threading
import time
from typing import Any, Callable, Iterator, Optional

from gui_python.core.models import (
    DataSourceType,
    DirectionReference,
    LookupRow,
    OperatorMetadata,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    WindSample,
)


logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS session_metadata (
    session_id TEXT PRIMARY KEY,
    metadata_json TEXT NOT NULL,
    session_state TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    sequence_id INTEGER NOT NULL,
    connection_id TEXT NOT NULL,
    arduino_ms INTEGER,
    arduino_unwrapped_ms INTEGER,
    received_monotonic_ns INTEGER NOT NULL,
    received_timestamp_utc TEXT NOT NULL,
    wind_speed_mps REAL,
    wind_dir_raw_deg INTEGER,
    wind_dir_corrected_deg REAL,
    sensor_status TEXT NOT NULL,
    checksum_ok INTEGER,
    is_valid INTEGER NOT NULL,
    quality_code TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE(session_id, sequence_id)
);

CREATE TABLE IF NOT EXISTS lookup_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    sample_index INTEGER NOT NULL,
    t_s REAL NOT NULL,
    timestamp_utc TEXT NOT NULL,
    window_start_s REAL NOT NULL,
    window_end_s REAL NOT NULL,
    arduino_ms INTEGER,
    received_timestamp_utc TEXT,
    sample_age_ms REAL,
    wind_speed_mps REAL,
    wind_dir_raw_deg REAL,
    wind_dir_corrected_deg REAL,
    sensor_status TEXT,
    checksum_ok INTEGER,
    is_valid INTEGER NOT NULL,
    quality_code TEXT NOT NULL,
    n_received INTEGER,
    n_valid INTEGER,
    n_invalid INTEGER,
    speed_min_mps REAL,
    speed_max_mps REAL,
    speed_std_mps REAL,
    direction_resultant REAL,
    source TEXT NOT NULL,
    UNIQUE(session_id, sample_index)
);

CREATE INDEX IF NOT EXISTS idx_raw_session_seq ON raw_samples(session_id, sequence_id);
CREATE INDEX IF NOT EXISTS idx_lut_session_idx ON lookup_rows(session_id, sample_index);
CREATE INDEX IF NOT EXISTS idx_lut_sample_idx ON lookup_rows(sample_index);

CREATE TABLE IF NOT EXISTS campaign_segments (
    segment_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    segment_index INTEGER NOT NULL,
    start_time_utc TEXT NOT NULL,
    end_time_utc TEXT,
    reason TEXT NOT NULL,
    n_raw_samples INTEGER NOT NULL DEFAULT 0,
    n_lookup_rows INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS interruption_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    segment_id TEXT,
    start_time_utc TEXT NOT NULL,
    end_time_utc TEXT,
    duration_s REAL,
    reason TEXT NOT NULL,
    estimated_missing_samples INTEGER,
    is_count_verified INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass(frozen=True)
class StorageMetrics:
    """Thread-safe observability snapshot for SQLite writer durability and throughput (P04/P08)."""

    rows_enqueued: int = 0
    rows_committed: int = 0
    raw_committed: int = 0
    lut_committed: int = 0
    commit_count: int = 0
    last_commit_ms: float = 0.0
    max_commit_ms: float = 0.0
    queue_size: int = 0
    queue_hwm: int = 0
    wal_checkpoints: int = 0
    db_bytes: int = 0
    wal_bytes: int = 0
    synchronous_mode: str = "NORMAL"


@dataclass(frozen=True)
class _WriteRawOp:
    sample: WindSample


@dataclass(frozen=True)
class _WriteLookupOp:
    row: LookupRow


@dataclass(frozen=True)
class _UpdateMetadataOp:
    metadata: SessionMetadata


@dataclass(frozen=True)
class _FlushOp:
    done_event: threading.Event


@dataclass(frozen=True)
class _StopOp:
    metadata: Optional[SessionMetadata] = None


def _bool_to_int(val: Optional[bool]) -> Optional[int]:
    if val is None:
        return None
    return 1 if val else 0


def _int_to_bool(val: Optional[int]) -> Optional[bool]:
    if val is None:
        return None
    return bool(val)


def write_metadata_json_atomic(path: Path, metadata: SessionMetadata) -> None:
    """Atomically write metadata.json via temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(metadata.to_dict(), indent=2, ensure_ascii=False)
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def metadata_from_dict(data: dict) -> SessionMetadata:
    op_raw = data.get("operator", {}) or {}
    op = OperatorMetadata(
        experiment_name=str(op_raw.get("experiment_name", "")),
        location=str(op_raw.get("location", "")),
        sensor_height_m=str(op_raw.get("sensor_height_m", "")),
        environmental_conditions=str(op_raw.get("environmental_conditions", "")),
        mounting_orientation=str(op_raw.get("mounting_orientation", "")),
        notes=str(op_raw.get("notes", "")),
    )
    return SessionMetadata(
        session_id=str(data["session_id"]),
        start_time_utc=str(data["start_time_utc"]),
        end_time_utc=data.get("end_time_utc"),
        duration_s=float(data.get("duration_s", 0.0)),
        sensor_model=str(data.get("sensor_model", "FT702LT")),
        arduino_firmware_version=str(data.get("arduino_firmware_version", "unknown")),
        app_version=str(data.get("app_version", "1.0.0")),
        protocol_version=int(data.get("protocol_version", 1)),
        source=DataSourceType(data.get("source", "HARDWARE")),
        com_port=str(data.get("com_port", "")),
        usb_baud=int(data.get("usb_baud", 115200)),
        rs485_baud=int(data.get("rs485_baud", 19200)),
        listener_id=str(data.get("listener_id", "01")),
        talker_id=str(data.get("talker_id", "WI")),
        nominal_poll_ms=int(data.get("nominal_poll_ms", 200)),
        effective_poll_hz=float(data.get("effective_poll_hz", 0.0)),
        sampling_period_s=float(data.get("sampling_period_s", 1.0)),
        sampling_mode=SamplingMode(data.get("sampling_mode", "SNAPSHOT")),
        direction_offset_deg=float(data.get("direction_offset_deg", 0.0)),
        direction_reference=DirectionReference(
            data.get("direction_reference", "SENSOR_RELATIVE")
        ),
        save_raw_enabled=bool(data.get("save_raw_enabled", True)),
        n_samples_received=int(data.get("n_samples_received", 0)),
        n_samples_valid=int(data.get("n_samples_valid", 0)),
        n_samples_missing=int(data.get("n_samples_missing", 0)),
        n_samples_invalid=int(data.get("n_samples_invalid", 0)),
        n_lookup_rows=int(data.get("n_lookup_rows", 0)),
        n_errors=int(data.get("n_errors", 0)),
        termination_reason=str(data.get("termination_reason", "")),
        session_state=SessionState(data.get("session_state", "COMPLETED")),
        simulation_scenario=data.get("simulation_scenario"),
        simulation_seed=data.get("simulation_seed"),
        operator=op,
    )


class SessionStorage:
    """Single-writer SQLite persistence engine for one experimental session.

    SQLite configuration:
    - journal_mode = WAL (Write-Ahead Logging): allows concurrent read queries
      from the GUI preview table and exporter while the dedicated writer thread
      appends rows, and protects committed transactions against crashes.
    - synchronous = NORMAL: good durability/performance trade-off in WAL mode
      (committed transactions survive application crashes; OS crash may lose the
      latest uncommitted/uncheckpointed WAL frame, explicitly documented).
    """

    def __init__(
        self,
        session_dir: Path,
        metadata: SessionMetadata,
        *,
        queue_maxsize: int = 4096,
        commit_interval_s: float = 1.0,
        commit_batch_size: int = 50,
        journal_mode: str = "WAL",
        synchronous: str = "NORMAL",
        checkpoint_every_commits: int = 20,
        on_storage_error: Optional[Callable[[str, Exception], None]] = None,
        on_queue_overflow: Optional[Callable[[], None]] = None,
    ) -> None:
        self._session_dir = Path(session_dir)
        self._db_path = self._session_dir / "session.sqlite3"
        self._meta_path = self._session_dir / "metadata.json"
        self._session_id = metadata.session_id
        self._initial_metadata = metadata
        self._commit_interval_s = max(0.05, float(commit_interval_s))
        self._commit_batch_size = max(1, int(commit_batch_size))
        self._journal_mode = journal_mode
        sync_clean = str(synchronous).upper()
        self._synchronous = sync_clean if sync_clean in ("NORMAL", "FULL", "EXTRA") else "NORMAL"
        self._checkpoint_every_commits = max(1, int(checkpoint_every_commits))
        self._on_storage_error = on_storage_error
        self._on_queue_overflow = on_queue_overflow

        self._queue: "queue.Queue[object]" = queue.Queue(maxsize=max(64, int(queue_maxsize)))
        self._writer_thread: Optional[threading.Thread] = None
        self._started = False
        self._closed = False
        self._failed = False
        self._last_error: Optional[str] = None
        self._dropped_items = 0
        self._rows_enqueued = 0
        self._rows_committed = 0
        self._raw_committed = 0
        self._lut_committed = 0
        self._commit_count = 0
        self._last_commit_ms = 0.0
        self._max_commit_ms = 0.0
        self._queue_hwm = 0
        self._wal_checkpoints = 0
        self._cached_db_bytes = 0
        self._cached_wal_bytes = 0
        self._lock = threading.Lock()

    @property
    def session_dir(self) -> Path:
        return self._session_dir

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def metadata_path(self) -> Path:
        return self._meta_path

    @property
    def queue_size(self) -> int:
        return self._queue.qsize()

    @property
    def queue_maxsize(self) -> int:
        return self._queue.maxsize

    @property
    def dropped_items(self) -> int:
        with self._lock:
            return self._dropped_items

    @property
    def has_failed(self) -> bool:
        with self._lock:
            return self._failed

    @property
    def last_error(self) -> Optional[str]:
        with self._lock:
            return self._last_error

    def get_metrics(self) -> StorageMetrics:
        qsz = self._queue.qsize()
        with self._lock:
            return StorageMetrics(
                rows_enqueued=self._rows_enqueued,
                rows_committed=self._rows_committed,
                raw_committed=self._raw_committed,
                lut_committed=self._lut_committed,
                commit_count=self._commit_count,
                last_commit_ms=round(self._last_commit_ms, 3),
                max_commit_ms=round(self._max_commit_ms, 3),
                queue_size=qsz,
                queue_hwm=max(self._queue_hwm, qsz),
                wal_checkpoints=self._wal_checkpoints,
                db_bytes=self._cached_db_bytes,
                wal_bytes=self._cached_wal_bytes,
                synchronous_mode=self._synchronous,
            )

    def start(self) -> None:
        """Create session directory, initialize SQLite schema, and start writer thread.

        Raises OSError / sqlite3.Error synchronously if directory cannot be created
        or already exists (preventing overwriting prior sessions).
        """
        if self._started:
            return

        # Never overwrite an existing session directory
        self._session_dir.mkdir(parents=True, exist_ok=False)

        # Synchronously verify DB creation & write access before starting worker thread
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        try:
            conn.execute(f"PRAGMA journal_mode={self._journal_mode};")
            conn.execute(f"PRAGMA synchronous={self._synchronous};")
            conn.executescript(SCHEMA_SQL)
            conn.execute(
                """
                INSERT OR REPLACE INTO session_metadata
                (session_id, metadata_json, session_state, updated_at_utc)
                VALUES (?, ?, ?, ?)
                """,
                (
                    self._initial_metadata.session_id,
                    json.dumps(self._initial_metadata.to_dict(), ensure_ascii=False),
                    self._initial_metadata.session_state.value,
                    self._initial_metadata.start_time_utc,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        write_metadata_json_atomic(self._meta_path, self._initial_metadata)

        self._started = True
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            name=f"SQLiteWriter-{self._session_id}",
            daemon=False,
        )
        self._writer_thread.start()

    def enqueue_raw_sample(self, sample: WindSample) -> bool:
        return self._enqueue(_WriteRawOp(sample=sample))

    def enqueue_lookup_row(self, row: LookupRow) -> bool:
        return self._enqueue(_WriteLookupOp(row=row))

    def enqueue_metadata_update(self, metadata: SessionMetadata) -> bool:
        return self._enqueue(_UpdateMetadataOp(metadata=metadata))

    def _enqueue(self, op: object) -> bool:
        with self._lock:
            if not self._started or self._closed or self._failed:
                return False
        try:
            self._queue.put_nowait(op)
            qsz = self._queue.qsize()
            with self._lock:
                if isinstance(op, (_WriteRawOp, _WriteLookupOp)):
                    self._rows_enqueued += 1
                if qsz > self._queue_hwm:
                    self._queue_hwm = qsz
            return True
        except queue.Full:
            with self._lock:
                self._dropped_items += 1
            logger.error("Storage queue overflow for session %s", self._session_id)
            if self._on_queue_overflow is not None:
                self._on_queue_overflow()
            return False

    def flush(self, timeout_s: float = 5.0) -> bool:
        with self._lock:
            if not self._started or self._closed or self._failed:
                return False
        ev = threading.Event()
        try:
            self._queue.put(_FlushOp(done_event=ev), timeout=timeout_s)
        except queue.Full:
            return False
        return ev.wait(timeout=timeout_s)

    def close(self, final_metadata: Optional[SessionMetadata] = None, timeout_s: float = 10.0) -> None:
        with self._lock:
            if not self._started or self._closed:
                return
            self._closed = True

        # Always try to deliver the Stop sentinel (blocking briefly if queue near full)
        try:
            self._queue.put(_StopOp(metadata=final_metadata), timeout=timeout_s)
        except queue.Full:
            logger.error("Storage queue full during close of session %s", self._session_id)

        if self._writer_thread is not None and self._writer_thread.is_alive():
            self._writer_thread.join(timeout=timeout_s)

    def _handle_writer_error(self, exc: Exception) -> None:
        logger.exception("SQLite persistence error in session %s: %s", self._session_id, exc)
        with self._lock:
            self._failed = True
            self._last_error = str(exc)
        if self._on_storage_error is not None:
            try:
                self._on_storage_error(self._session_id, exc)
            except Exception:
                logger.exception("Error inside on_storage_error callback")

    def _writer_loop(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(str(self._db_path), timeout=5.0)
            conn.execute(f"PRAGMA journal_mode={self._journal_mode};")
            conn.execute(f"PRAGMA synchronous={self._synchronous};")
            conn.execute("PRAGMA busy_timeout=5000;")

            pending_raw = 0
            pending_lut = 0
            last_commit = time.monotonic()

            def _do_commit(*, allow_checkpoint: bool = True) -> None:
                nonlocal pending_raw, pending_lut, last_commit
                pending_total = pending_raw + pending_lut
                tc0 = time.perf_counter()
                conn.commit()
                dt_ms = (time.perf_counter() - tc0) * 1000.0
                do_ckpt = False
                with self._lock:
                    self._rows_committed += pending_total
                    self._raw_committed += pending_raw
                    self._lut_committed += pending_lut
                    if pending_total > 0:
                        self._commit_count += 1
                    self._last_commit_ms = dt_ms
                    if dt_ms > self._max_commit_ms:
                        self._max_commit_ms = dt_ms
                    if (
                        allow_checkpoint
                        and self._commit_count > 0
                        and (self._commit_count % self._checkpoint_every_commits == 0)
                    ):
                        do_ckpt = True
                pending_raw = 0
                pending_lut = 0
                last_commit = time.monotonic()
                if do_ckpt:
                    try:
                        conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
                        with self._lock:
                            self._wal_checkpoints += 1
                    except sqlite3.Error:
                        pass
                # Refresh cached file sizes on the background writer thread (zero GUI stat syscalls)
                try:
                    db_b = self._db_path.stat().st_size if self._db_path.exists() else 0
                    wal_p = Path(str(self._db_path) + "-wal")
                    wal_b = wal_p.stat().st_size if wal_p.exists() else 0
                    with self._lock:
                        self._cached_db_bytes = db_b
                        self._cached_wal_bytes = wal_b
                except OSError:
                    pass

            while True:
                wait_s = max(0.02, self._commit_interval_s - (time.monotonic() - last_commit))
                try:
                    op = self._queue.get(timeout=wait_s)
                except queue.Empty:
                    if (pending_raw + pending_lut) > 0:
                        _do_commit()
                    continue

                if isinstance(op, _WriteRawOp):
                    self._insert_raw(conn, op.sample)
                    pending_raw += 1
                elif isinstance(op, _WriteLookupOp):
                    self._insert_lookup(conn, op.row)
                    pending_lut += 1
                elif isinstance(op, _UpdateMetadataOp):
                    self._upsert_metadata(conn, op.metadata)
                    _do_commit()
                    write_metadata_json_atomic(self._meta_path, op.metadata)
                elif isinstance(op, _FlushOp):
                    _do_commit()
                    op.done_event.set()
                elif isinstance(op, _StopOp):
                    if op.metadata is not None:
                        self._upsert_metadata(conn, op.metadata)
                    _do_commit(allow_checkpoint=False)
                    if op.metadata is not None:
                        write_metadata_json_atomic(self._meta_path, op.metadata)
                    # Checkpoint WAL cleanly on normal close
                    try:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                        with self._lock:
                            self._wal_checkpoints += 1
                    except sqlite3.Error:
                        pass
                    break

                now = time.monotonic()
                pending_ops = pending_raw + pending_lut
                if pending_ops >= self._commit_batch_size or (
                    pending_ops > 0 and (now - last_commit) >= self._commit_interval_s
                ):
                    _do_commit()

        except Exception as exc:
            self._handle_writer_error(exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def _insert_raw(self, conn: sqlite3.Connection, s: WindSample) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO raw_samples (
                session_id, sequence_id, connection_id,
                arduino_ms, arduino_unwrapped_ms,
                received_monotonic_ns, received_timestamp_utc,
                wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                sensor_status, checksum_ok, is_valid, quality_code, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self._session_id,
                s.sequence_id,
                s.connection_id,
                s.arduino_ms,
                s.arduino_unwrapped_ms,
                s.received_monotonic_ns,
                s.received_timestamp_utc,
                s.wind_speed_mps,
                s.wind_dir_raw_deg,
                s.wind_dir_corrected_deg,
                s.sensor_status,
                _bool_to_int(s.checksum_ok),
                1 if s.is_valid else 0,
                s.quality_code.value,
                s.source.value,
            ),
        )

    def _insert_lookup(self, conn: sqlite3.Connection, r: LookupRow) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO lookup_rows (
                session_id, sample_index, t_s, timestamp_utc,
                window_start_s, window_end_s, arduino_ms,
                received_timestamp_utc, sample_age_ms,
                wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                sensor_status, checksum_ok, is_valid, quality_code,
                n_received, n_valid, n_invalid,
                speed_min_mps, speed_max_mps, speed_std_mps,
                direction_resultant, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                r.session_id,
                r.sample_index,
                r.t_s,
                r.timestamp_utc,
                r.window_start_s,
                r.window_end_s,
                r.arduino_ms,
                r.received_timestamp_utc,
                r.sample_age_ms,
                r.wind_speed_mps,
                r.wind_dir_raw_deg,
                r.wind_dir_corrected_deg,
                r.sensor_status,
                _bool_to_int(r.checksum_ok),
                1 if r.is_valid else 0,
                r.quality_code.value,
                r.n_received,
                r.n_valid,
                r.n_invalid,
                r.speed_min_mps,
                r.speed_max_mps,
                r.speed_std_mps,
                r.direction_resultant,
                r.source.value,
            ),
        )

    def _upsert_metadata(self, conn: sqlite3.Connection, metadata: SessionMetadata) -> None:
        updated_utc = metadata.end_time_utc or metadata.start_time_utc
        conn.execute(
            """
            INSERT OR REPLACE INTO session_metadata
            (session_id, metadata_json, session_state, updated_at_utc)
            VALUES (?, ?, ?, ?)
            """,
            (
                metadata.session_id,
                json.dumps(metadata.to_dict(), ensure_ascii=False),
                metadata.session_state.value,
                updated_utc,
            ),
        )

    # ------------------------------------------------------------------
    # Read-only query helpers (safe concurrently in WAL mode)
    # ------------------------------------------------------------------

    @staticmethod
    def load_metadata(db_path: Path) -> Optional[SessionMetadata]:
        if not db_path.exists():
            return None
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            row = conn.execute(
                "SELECT metadata_json FROM session_metadata LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            return metadata_from_dict(json.loads(row[0]))
        finally:
            conn.close()

    @staticmethod
    def count_rows(db_path: Path) -> tuple[int, int]:
        """Return (raw_count, lookup_count) committed in SQLite."""
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            raw_cnt = int(conn.execute("SELECT COUNT(*) FROM raw_samples").fetchone()[0])
            lut_cnt = int(conn.execute("SELECT COUNT(*) FROM lookup_rows").fetchone()[0])
            return raw_cnt, lut_cnt
        finally:
            conn.close()

    @staticmethod
    def fetch_lookup_page(
        db_path: Path, offset: int = 0, limit: int = 1000
    ) -> list[LookupRow]:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            # Covering-index deferred join: walks only idx_lut_sample_idx (sample_index, id)
            # to skip offset rows without reading wide table pages or building a temp B-tree sort.
            cur = conn.execute(
                """
                SELECT r.session_id, r.sample_index, r.t_s, r.timestamp_utc,
                       r.window_start_s, r.window_end_s, r.arduino_ms,
                       r.received_timestamp_utc, r.sample_age_ms,
                       r.wind_speed_mps, r.wind_dir_raw_deg, r.wind_dir_corrected_deg,
                       r.sensor_status, r.checksum_ok, r.is_valid, r.quality_code,
                       r.n_received, r.n_valid, r.n_invalid,
                       r.speed_min_mps, r.speed_max_mps, r.speed_std_mps,
                       r.direction_resultant, r.source
                FROM (
                    SELECT id
                    FROM lookup_rows
                    ORDER BY sample_index ASC
                    LIMIT ? OFFSET ?
                ) AS page_ids
                JOIN lookup_rows AS r ON r.id = page_ids.id
                ORDER BY r.sample_index ASC
                """,
                (int(limit), int(offset)),
            )
            return [_row_to_lookup(r) for r in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def default_local_data_dir() -> Path:
        """Return OS-local data directory outside OneDrive for active 24/7 SQLite databases (P04.4)."""
        if os.name == "nt":
            base = os.environ.get("LOCALAPPDATA")
            if base:
                return Path(base) / "FT702LT-WindDAQ"
        return Path.home() / ".ft702lt_wind_daq"

    @staticmethod
    def verify_integrity(db_path: Path) -> tuple[bool, str]:
        """Run PRAGMA integrity_check on a SQLite database."""
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            res = conn.execute("PRAGMA integrity_check;").fetchone()
            msg = str(res[0]) if res else "unknown"
            return (msg.lower() == "ok", msg)
        finally:
            conn.close()

    @staticmethod
    def create_online_backup(src_db: Path, dest_db: Path, *, pages_per_step: int = 250) -> Path:
        """Create a crash-consistent online SQLite backup via sqlite3.Connection.backup() (P04.7)."""
        src_db = Path(src_db)
        dest_db = Path(dest_db)
        dest_db.parent.mkdir(parents=True, exist_ok=True)
        tmp_db = dest_db.with_name(dest_db.name + ".tmp")
        if tmp_db.exists():
            tmp_db.unlink()

        src_conn = sqlite3.connect(str(src_db), timeout=10.0)
        dst_conn = sqlite3.connect(str(tmp_db), timeout=10.0)
        try:
            src_conn.backup(dst_conn, pages=pages_per_step)
            dst_conn.commit()
        except Exception:
            dst_conn.close()
            src_conn.close()
            if tmp_db.exists():
                try:
                    tmp_db.unlink()
                except OSError:
                    pass
            raise
        else:
            dst_conn.close()
            src_conn.close()

        ok, msg = SessionStorage.verify_integrity(tmp_db)
        if not ok:
            tmp_db.unlink(missing_ok=True)
            raise sqlite3.DatabaseError(f"Backup integrity_check failed: {msg}")
        os.replace(tmp_db, dest_db)
        return dest_db

    @staticmethod
    def estimate_storage_planning(
        target_dir: Path,
        *,
        db_path: Optional[Path] = None,
        poll_hz: float = 5.0,
        sampling_period_s: float = 1.0,
        save_raw: bool = True,
    ) -> dict[str, Any]:
        """Estimate daily DB growth and remaining disk duration using observed or empirical row sizes (P09.6)."""
        samples_per_day = int(round(poll_hz * 86400.0)) if save_raw else 0
        lut_per_day = int(round(86400.0 / max(0.2, sampling_period_s)))

        bytes_per_raw = 180.0
        bytes_per_lut = 240.0
        based_on_observed = False
        if db_path is not None and db_path.exists():
            raw_cnt, lut_cnt = SessionStorage.count_rows(db_path)
            total_rows = raw_cnt + lut_cnt
            if total_rows >= 50:
                size_b = float(db_path.stat().st_size)
                avg_b = max(120.0, size_b / total_rows)
                bytes_per_raw = avg_b
                bytes_per_lut = avg_b * 1.2
                based_on_observed = True

        daily_bytes = samples_per_day * bytes_per_raw + lut_per_day * bytes_per_lut
        daily_mb = daily_bytes / (1024.0 * 1024.0)

        probe = target_dir if target_dir.exists() else target_dir.parent
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        usage = shutil.disk_usage(probe)
        free_mb = usage.free / (1024.0 * 1024.0)
        est_days = (free_mb / daily_mb) if daily_mb > 0 else None

        return {
            "samples_per_day": samples_per_day,
            "lut_rows_per_day": lut_per_day,
            "estimated_daily_mb": round(daily_mb, 2),
            "free_disk_mb": round(free_mb, 2),
            "estimated_remaining_days": round(est_days, 1) if est_days is not None else None,
            "based_on_observed_db": based_on_observed,
            "note": "Stima indicativa (esclude crescita log/export/backup e variazioni filesystem).",
        }

    @staticmethod
    def iter_lookup_rows(db_path: Path, batch_size: int = 250) -> Iterator[LookupRow]:
        conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        try:
            conn.execute("BEGIN DEFERRED;")
            cur = conn.execute(
                """
                SELECT session_id, sample_index, t_s, timestamp_utc,
                       window_start_s, window_end_s, arduino_ms,
                       received_timestamp_utc, sample_age_ms,
                       wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                       sensor_status, checksum_ok, is_valid, quality_code,
                       n_received, n_valid, n_invalid,
                       speed_min_mps, speed_max_mps, speed_std_mps,
                       direction_resultant, source
                FROM lookup_rows
                ORDER BY sample_index ASC
                """
            )
            while True:
                batch = cur.fetchmany(batch_size)
                if not batch:
                    break
                for r in batch:
                    yield _row_to_lookup(r)
        finally:
            try:
                conn.execute("COMMIT;")
            except sqlite3.Error:
                pass
            conn.close()

    @staticmethod
    def iter_raw_samples(db_path: Path, batch_size: int = 250) -> Iterator[WindSample]:
        conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        try:
            conn.execute("BEGIN DEFERRED;")
            cur = conn.execute(
                """
                SELECT sequence_id, connection_id,
                       arduino_ms, arduino_unwrapped_ms,
                       received_monotonic_ns, received_timestamp_utc,
                       wind_speed_mps, wind_dir_raw_deg, wind_dir_corrected_deg,
                       sensor_status, checksum_ok, is_valid, quality_code, source
                FROM raw_samples
                ORDER BY sequence_id ASC
                """
            )
            while True:
                batch = cur.fetchmany(batch_size)
                if not batch:
                    break
                for r in batch:
                    yield WindSample(
                        sequence_id=int(r[0]),
                        connection_id=str(r[1]),
                        arduino_ms=r[2],
                        arduino_unwrapped_ms=r[3],
                        received_monotonic_ns=int(r[4]),
                        received_timestamp_utc=str(r[5]),
                        wind_speed_mps=r[6],
                        wind_dir_raw_deg=r[7],
                        wind_dir_corrected_deg=r[8],
                        sensor_status=str(r[9]),
                        checksum_ok=_int_to_bool(r[10]),
                        is_valid=bool(r[11]),
                        quality_code=QualityCode(r[12]),
                        source=DataSourceType(r[13]),
                    )
        finally:
            try:
                conn.execute("COMMIT;")
            except sqlite3.Error:
                pass
            conn.close()


def _row_to_lookup(r: tuple) -> LookupRow:
    return LookupRow(
        session_id=str(r[0]),
        sample_index=int(r[1]),
        t_s=float(r[2]),
        timestamp_utc=str(r[3]),
        window_start_s=float(r[4]),
        window_end_s=float(r[5]),
        arduino_ms=r[6],
        received_timestamp_utc=r[7],
        sample_age_ms=r[8],
        wind_speed_mps=r[9],
        wind_dir_raw_deg=r[10],
        wind_dir_corrected_deg=r[11],
        sensor_status=r[12],
        checksum_ok=_int_to_bool(r[13]),
        is_valid=bool(r[14]),
        quality_code=QualityCode(r[15]),
        n_received=r[16],
        n_valid=r[17],
        n_invalid=r[18],
        speed_min_mps=r[19],
        speed_max_mps=r[20],
        speed_std_mps=r[21],
        direction_resultant=r[22],
        source=DataSourceType(r[23]),
    )
