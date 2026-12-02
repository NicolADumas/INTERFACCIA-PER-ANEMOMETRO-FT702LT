"""Authoritative SQLite session storage with single dedicated writer thread."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import queue
import sqlite3
import threading
import time
from typing import Callable, Iterator, Optional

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
"""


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
        self._synchronous = synchronous
        self._on_storage_error = on_storage_error
        self._on_queue_overflow = on_queue_overflow

        self._queue: "queue.Queue[object]" = queue.Queue(maxsize=max(64, int(queue_maxsize)))
        self._writer_thread: Optional[threading.Thread] = None
        self._started = False
        self._closed = False
        self._failed = False
        self._last_error: Optional[str] = None
        self._dropped_items = 0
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

            pending_ops = 0
            last_commit = time.monotonic()

            while True:
                wait_s = max(0.02, self._commit_interval_s - (time.monotonic() - last_commit))
                try:
                    op = self._queue.get(timeout=wait_s)
                except queue.Empty:
                    if pending_ops > 0:
                        conn.commit()
                        pending_ops = 0
                        last_commit = time.monotonic()
                    continue

                if isinstance(op, _WriteRawOp):
                    self._insert_raw(conn, op.sample)
                    pending_ops += 1
                elif isinstance(op, _WriteLookupOp):
                    self._insert_lookup(conn, op.row)
                    pending_ops += 1
                elif isinstance(op, _UpdateMetadataOp):
                    self._upsert_metadata(conn, op.metadata)
                    conn.commit()
                    write_metadata_json_atomic(self._meta_path, op.metadata)
                    pending_ops = 0
                    last_commit = time.monotonic()
                elif isinstance(op, _FlushOp):
                    conn.commit()
                    pending_ops = 0
                    last_commit = time.monotonic()
                    op.done_event.set()
                elif isinstance(op, _StopOp):
                    if op.metadata is not None:
                        self._upsert_metadata(conn, op.metadata)
                    conn.commit()
                    if op.metadata is not None:
                        write_metadata_json_atomic(self._meta_path, op.metadata)
                    # Checkpoint WAL cleanly on normal close
                    try:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    except sqlite3.Error:
                        pass
                    break

                now = time.monotonic()
                if pending_ops >= self._commit_batch_size or (
                    pending_ops > 0 and (now - last_commit) >= self._commit_interval_s
                ):
                    conn.commit()
                    pending_ops = 0
                    last_commit = now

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
                LIMIT ? OFFSET ?
                """,
                (int(limit), int(offset)),
            )
            return [_row_to_lookup(r) for r in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def iter_lookup_rows(db_path: Path, batch_size: int = 1000) -> Iterator[LookupRow]:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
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
            conn.close()

    @staticmethod
    def iter_raw_samples(db_path: Path, batch_size: int = 1000) -> Iterator[WindSample]:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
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
