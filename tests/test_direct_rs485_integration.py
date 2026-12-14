"""Comprehensive test suite for Direct USB-RS485 (DSD TECH) FT702LT integration (RS485-01..28).

All tests use deterministic mock serial ports (never requiring physical hardware) and
explicitly validate protocol parsing, framing, Continuous Update (CUE/CUD), DAQ Core
integration, SQLite persistence, CSV export, authorized reconnect, and GUI widgets.
"""

from __future__ import annotations

import os
import queue
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

import pytest
import serial

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.reconnect_manager import ReconnectPolicy
from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.communication.ft702lt_direct_protocol import (
    FT702LTStreamFramingBuffer,
    build_ft702lt_cud_command,
    build_ft702lt_cue_command,
    build_nmea_mwv_frame,
    effective_cu_interval_seconds,
    interval_seconds_to_cu_steps,
    parse_ft702lt_direct_frame,
    parse_nmea_mwv_frame,
)
from gui_python.communication.serial_protocol import build_ft702lt_wvp_frame
from gui_python.core.clock import ManualClock
from gui_python.core.config import AppConfig
from gui_python.core.events import ConnectionStateEvent, ControlEvent, SampleEvent, SourceErrorEvent
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    QualityCode,
    SamplingMode,
    StatisticsSource,
)
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.exporter import (
    ExportProfile,
    export_full_session_bundle,
    export_lookup_csv,
)
from gui_python.storage.session_storage import SessionStorage


# ---------------------------------------------------------------------------
# Deterministic Mock Serial Port (supports chunks, disconnects, busy errors)
# ---------------------------------------------------------------------------


class _MockSerialPort:
    def __init__(
        self,
        *,
        port: str,
        baudrate: int,
        bytesize: int,
        parity: str,
        stopbits: int,
        timeout: float,
        write_timeout: float,
        xonxoff: bool = False,
        rtscts: bool = False,
        dsrdtr: bool = False,
        rx_chunks: Optional[list[bytes | Exception | float]] = None,
        chunk_delay_s: float = 0.0,
    ) -> None:
        self.open_kwargs = {
            "port": port,
            "baudrate": baudrate,
            "bytesize": bytesize,
            "parity": parity,
            "stopbits": stopbits,
            "timeout": timeout,
            "write_timeout": write_timeout,
            "xonxoff": xonxoff,
            "rtscts": rtscts,
            "dsrdtr": dsrdtr,
        }
        self.written: bytearray = bytearray()
        self.is_open = True
        self._lock = threading.Lock()
        self._rx_queue: "queue.Queue[bytes | Exception | float]" = queue.Queue()
        self._chunk_delay_s = float(chunk_delay_s)
        for item in rx_chunks or []:
            self._rx_queue.put(item)

    @property
    def in_waiting(self) -> int:
        return 0 if self._rx_queue.empty() else 64

    def push_rx(self, data: bytes | Exception | float) -> None:
        self._rx_queue.put(data)

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise serial.SerialException("Port closed")
        with self._lock:
            self.written.extend(data)
        return len(data)

    def flush(self) -> None:
        pass

    def read(self, size: int = 1) -> bytes:
        if not self.is_open:
            raise serial.SerialException("Port closed")
        if self._chunk_delay_s > 0:
            time.sleep(self._chunk_delay_s)
        try:
            item = self._rx_queue.get(timeout=min(0.05, max(0.005, self.open_kwargs["timeout"])))
        except queue.Empty:
            return b""
        if isinstance(item, Exception):
            raise item
        if isinstance(item, float):
            time.sleep(item)
            return b""
        return item

    def close(self) -> None:
        self.is_open = False


def _drain_events(q: "queue.Queue[object]", timeout_s: float = 1.5, predicate: Optional[Callable[[list[object]], bool]] = None) -> list[object]:
    events: list[object] = []
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            events.append(q.get(timeout=0.02))
            if predicate is not None and predicate(events):
                return events
        except queue.Empty:
            if predicate is not None and predicate(events):
                return events
    return events


# ---------------------------------------------------------------------------
# RS485-07, RS485-09, RS485-10, RS485-11, RS485-12, RS485-13, RS485-14, RS485-20
# Protocol, Checksum, CU Conversion, and Bounded Framing Tests
# ---------------------------------------------------------------------------


def test_rs485_07_cu_interval_conversion_and_commands() -> None:
    """RS485-07: Exact 0.2 s step conversion for FT702LT CUE and documented CUD builder."""
    assert interval_seconds_to_cu_steps(0.2) == 1
    assert interval_seconds_to_cu_steps(1.0) == 5
    assert interval_seconds_to_cu_steps(10.0) == 50
    assert interval_seconds_to_cu_steps(11999.8) == 59999
    assert effective_cu_interval_seconds(0.2) == 0.2
    assert effective_cu_interval_seconds(1.0) == 1.0

    # Real checksum vs wildcard checksum
    cmd_5hz_real = build_ft702lt_cue_command(0.2, listener_id="01", use_real_checksum=True)
    assert cmd_5hz_real.startswith("$01,CUE00001*")
    assert cmd_5hz_real.endswith("\r\n")
    assert len(cmd_5hz_real.strip().split("*")[1]) == 2

    cmd_10s_wc = build_ft702lt_cue_command(10.0, listener_id="01", use_real_checksum=False)
    assert cmd_10s_wc == "$01,CUE00050*//\r\n"

    cmd_cud = build_ft702lt_cud_command(listener_id="01", use_real_checksum=False)
    assert cmd_cud == "$01,CUD*//\r\n"

    # Out-of-range and invalid listener ID rejected
    with pytest.raises(ValueError):
        interval_seconds_to_cu_steps(0.05)
    with pytest.raises(ValueError):
        interval_seconds_to_cu_steps(20000.0)
    with pytest.raises(ValueError):
        build_ft702lt_cue_command(0.2, listener_id="//")


def test_rs485_09_10_11_12_nmea_mwv_parsing_checksum_and_invalid_status() -> None:
    """RS485-09, 10, 11, 12: Reference $WIMWV parsing, XOR checksum, units, ranges, and status V."""
    # RS485-09 & RS485-10: exact reference sentence from specification
    p = parse_nmea_mwv_frame("$WIMWV,045,R,020.0,M,A*3D\r\n")
    assert p.ok is True
    assert p.protocol == "NMEA_MWV"
    assert p.talker_id == "WI"
    assert p.wind_dir_deg == 45
    assert p.reference == "R"
    assert p.wind_speed_mps == pytest.approx(20.0)
    assert p.units == "M"
    assert p.sensor_status == "A"
    assert p.checksum_ok is True
    assert p.diagnostic_error is None

    # Lowercase hex checksum also valid
    p_lo = parse_nmea_mwv_frame("$WIMWV,045,R,020.0,M,A*3d")
    assert p_lo.ok is True and p_lo.checksum_ok is True

    # RS485-11: wrong checksum rejected strictly
    bad_cs = parse_nmea_mwv_frame("$WIMWV,045,R,020.0,M,A*3E")
    assert bad_cs.ok is False
    assert bad_cs.checksum_ok is False
    assert bad_cs.diagnostic_error == "CHECKSUM_ERROR"
    assert bad_cs.wind_speed_mps is None
    assert bad_cs.wind_dir_deg is None

    # RS485-12: invalid sensor status 'V' (both with values and with empty NMEA fields)
    inv_vals = parse_nmea_mwv_frame(build_nmea_mwv_frame(45, 12.5, status="V"))
    assert inv_vals.ok is False
    assert inv_vals.checksum_ok is True
    assert inv_vals.sensor_status == "V"
    assert inv_vals.diagnostic_error is None

    inv_empty = parse_nmea_mwv_frame(build_nmea_mwv_frame(None, None, status="V"))
    assert inv_empty.ok is False
    assert inv_empty.checksum_ok is True
    assert inv_empty.sensor_status == "V"
    # Never convert missing values to 0!
    assert inv_empty.wind_speed_mps is None
    assert inv_empty.wind_dir_deg is None

    # Non-m/s units ('N' knots, 'K' km/h) strictly rejected
    knots = parse_nmea_mwv_frame(build_nmea_mwv_frame(90, 10.0, units="N"))
    assert knots.ok is False and knots.diagnostic_error == "FORMAT_ERROR"

    # Out-of-range values rejected
    hi_spd = parse_nmea_mwv_frame(build_nmea_mwv_frame(90, 55.0))
    assert hi_spd.ok is False and hi_spd.diagnostic_error == "RANGE_ERROR"
    hi_dir = parse_nmea_mwv_frame(build_nmea_mwv_frame(360, 5.0))
    assert hi_dir.ok is False and hi_dir.diagnostic_error == "RANGE_ERROR"

    # Optional Polar WVP sentence reuse via unified direct parser
    wvp = parse_ft702lt_direct_frame(build_ft702lt_wvp_frame(12.3, 180, "0"))
    assert wvp.ok is True and wvp.protocol == "POLAR_WVP"
    assert wvp.wind_speed_mps == pytest.approx(12.3) and wvp.wind_dir_deg == 180


def test_rs485_13_14_20_framing_incomplete_concatenated_non_ascii_and_bounded_buffer() -> None:
    """RS485-13, 14, 20: Fragmented reads, concatenated frames, non-ASCII rejection, bounded buffer."""
    framer = FT702LTStreamFramingBuffer(max_frame_bytes=128, max_buffer_bytes=512)
    f1 = build_nmea_mwv_frame(45, 20.0)
    f2 = build_nmea_mwv_frame(180, 7.5)
    f3 = build_nmea_mwv_frame(315, 0.0)

    # RS485-13: incomplete frame split into 3 tiny chunks
    raw1 = f1.encode("ascii")
    assert framer.feed(raw1[:7]) == []
    assert framer.feed(raw1[7:15]) == []
    done = framer.feed(raw1[15:])
    assert len(done) == 1 and done[0].frame_text == f1.strip()

    # RS485-14: concatenated frames in a single chunk (both CRLF and back-to-back without CRLF)
    concat = (f1 + f2.strip() + f3).encode("ascii")
    out = framer.feed(concat)
    texts = [x.frame_text for x in out if x.frame_text is not None]
    assert texts == [f1.strip(), f2.strip(), f3.strip()]

    # Non-ASCII bytes NEVER silently stripped with errors="ignore"
    bad_ascii = b"$WIMWV,045,R,\xff\xfe,M,A*3D\r\n" + f2.encode("ascii")
    out_na = framer.feed(bad_ascii)
    assert any(x.error_code == "NON_ASCII" for x in out_na)
    assert any(x.frame_text == f2.strip() for x in out_na)

    # RS485-20: 100 KB runaway noise keeps buffer strictly bounded <= 512 B and resyncs!
    noise = b"X" * 100_000
    out_noise = framer.feed(noise)
    assert framer.buffered_bytes <= 512
    assert any(x.error_code == "LINE_TOO_LONG" for x in out_noise)

    # Immediate resync after garbage
    out_resync = framer.feed(f1.encode("ascii"))
    assert any(x.frame_text == f1.strip() for x in out_resync)


# ---------------------------------------------------------------------------
# RS485-02, 03, 04, 05, 06, 08, 15, 16, 17, 18, 19: DirectRS485DataSource + DAQ
# ---------------------------------------------------------------------------


def test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive() -> None:
    """RS485-02, 03, 04, 06, 08: Connect, 19200/9600 8N1, explicit CU vs passive listening, disconnect."""
    created_ports: list[_MockSerialPort] = []

    def _factory(**kwargs: Any) -> _MockSerialPort:
        p = _MockSerialPort(
            rx_chunks=[
                b"$WIMWV,045,R,020.0,M,A*3D\r\n",
                build_nmea_mwv_frame(90, 5.2).encode("ascii"),
            ],
            **kwargs,
        )
        created_ports.append(p)
        return p

    # 1) Explicit CU activation at 19200 baud, 1.0 s interval -> CUE00005
    q1: "queue.Queue[object]" = queue.Queue(maxsize=128)
    src_cu = DirectRS485DataSource(
        port="COM7",
        baud_rate=19200,
        event_queue=q1,
        enable_cu=True,
        acquisition_interval_s=1.0,
        serial_factory=_factory,
    )
    src_cu.start()
    evs1 = _drain_events(
        q1,
        timeout_s=2.0,
        predicate=lambda es: sum(1 for e in es if isinstance(e, SampleEvent)) >= 2,
    )
    src_cu.stop(timeout_s=2.0)

    assert not src_cu.is_running()
    p1 = created_ports[0]
    assert p1.open_kwargs["port"] == "COM7"
    assert p1.open_kwargs["baudrate"] == 19200
    assert p1.open_kwargs["bytesize"] == serial.EIGHTBITS
    assert p1.open_kwargs["parity"] == serial.PARITY_NONE
    assert p1.open_kwargs["stopbits"] == serial.STOPBITS_ONE
    assert p1.open_kwargs["xonxoff"] is False
    assert p1.open_kwargs["rtscts"] is False
    assert p1.open_kwargs["dsrdtr"] is False
    assert p1.is_open is False

    # Exactly ONE CUE command written, ZERO WV? queries!
    written_txt = p1.written.decode("ascii")
    assert written_txt.startswith("$01,CUE00005*")
    assert written_txt.endswith("\r\n")
    assert "WV?" not in written_txt
    assert any(isinstance(e, ControlEvent) and e.message.kind == "CUE_SENT" for e in evs1)

    samples1 = [e.sample for e in evs1 if isinstance(e, SampleEvent)]
    assert len(samples1) == 2
    assert samples1[0].wind_speed_mps == pytest.approx(20.0)
    assert samples1[0].wind_dir_raw_deg == 45
    assert samples1[0].source == DataSourceType.DIRECT_RS485
    assert samples1[0].arduino_ms is None
    assert samples1[0].arduino_unwrapped_ms is None

    # 2) Passive listening at 9600 baud (RS485-08): ZERO bytes transmitted!
    q2: "queue.Queue[object]" = queue.Queue(maxsize=128)
    src_passive = DirectRS485DataSource(
        port="COM8",
        baud_rate=9600,
        event_queue=q2,
        enable_cu=False,
        acquisition_interval_s=0.2,
        serial_factory=_factory,
    )
    src_passive.start()
    evs2 = _drain_events(
        q2,
        timeout_s=2.0,
        predicate=lambda es: sum(1 for e in es if isinstance(e, SampleEvent)) >= 2,
    )
    src_passive.stop(timeout_s=2.0)

    p2 = created_ports[1]
    assert p2.open_kwargs["baudrate"] == 9600
    assert len(p2.written) == 0  # Strictly passive!
    assert sum(1 for e in evs2 if isinstance(e, SampleEvent) and e.sample.is_valid) == 2


def test_rs485_05_busy_port_never_falls_back_to_simulation(tmp_path: Path) -> None:
    """RS485-05: Busy COM port emits PORT_BUSY + ERROR and NEVER activates simulation."""
    ctrl = AcquisitionController(AppConfig(), recordings_dir=tmp_path)
    try:
        def _busy_factory(**_kwargs: Any) -> Any:
            raise PermissionError("Access is denied on COM5 (port busy in LabVIEW)")

        src = DirectRS485DataSource(
            port="COM5",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            serial_factory=_busy_factory,
        )
        ctrl.connect_source(src)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and ctrl.app_state.connection_state != ConnectionState.ERROR:
            time.sleep(0.02)

        assert ctrl.app_state.connection_state == ConnectionState.ERROR
        assert ctrl.app_state.source_type == DataSourceType.DIRECT_RS485
        assert ctrl.app_state.source_type != DataSourceType.SIMULATION
        faults = ctrl.get_fault_events()
        assert any(f.code == "PORT_BUSY" for f in faults)
    finally:
        ctrl.shutdown()


def test_rs485_15_16_17_18_timeout_identical_samples_timestamps_and_effective_rate(
    tmp_path: Path,
) -> None:
    """RS485-15, 16, 17, 18: Silence timeout, consecutive identical readings preserved, real PC timestamps & rate."""
    ctrl = AcquisitionController(AppConfig(), recordings_dir=tmp_path)
    try:
        # Push 6 identical valid frames at ~20 Hz (50 ms spacing), then go silent to trigger TIMEOUT
        same_frame = b"$WIMWV,045,R,020.0,M,A*3D\r\n"
        captured_samples: list[Any] = []
        orig_handle = ctrl._handle_sample_event

        def _spy_handle(ev: SampleEvent) -> None:
            captured_samples.append(ev.sample)
            orig_handle(ev)

        ctrl._handle_sample_event = _spy_handle  # type: ignore[method-assign]
        port_holder: list[_MockSerialPort] = []

        def _factory(**kwargs: Any) -> _MockSerialPort:
            p = _MockSerialPort(
                rx_chunks=[same_frame] * 6,
                chunk_delay_s=0.05,
                **kwargs,
            )
            port_holder.append(p)
            return p

        src = DirectRS485DataSource(
            port="COM9",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            enable_cu=False,
            acquisition_interval_s=0.2,
            read_timeout_s=0.02,
            sensor_timeout_s=0.25,
            serial_factory=_factory,
        )
        ctrl.connect_source(src)

        # Wait until 6 valid samples + at least 1 TIMEOUT sample arrive
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            d = ctrl.get_diagnostics()
            if d.valid_responses >= 6 and d.timeouts >= 1:
                break
            time.sleep(0.02)

        d = ctrl.get_diagnostics()
        valid_buf = [s for s in captured_samples if s.is_valid]
        timeout_buf = [s for s in captured_samples if s.quality_code == QualityCode.TIMEOUT]

        # RS485-16: all 6 consecutive identical measurements preserved, zero duplicate drops!
        assert len(valid_buf) == 6
        assert d.duplicate_samples == 0
        assert [s.sequence_id for s in valid_buf] == [1, 2, 3, 4, 5, 6]
        assert all(s.wind_speed_mps == pytest.approx(20.0) and s.wind_dir_raw_deg == 45 for s in valid_buf)

        # RS485-17: real PC timestamps, NO simulated Arduino timestamp
        for s in valid_buf:
            assert s.arduino_ms is None
            assert s.arduino_unwrapped_ms is None
            assert s.received_monotonic_ns > 0
            assert s.received_timestamp_utc.endswith("Z")
            assert s.source == DataSourceType.DIRECT_RS485

        # RS485-18: effective rate derived from real received timestamps (not hardcoded 5 Hz)
        assert d.effective_rate_hz > 0.0

        # RS485-15: timeout sample emitted without converting missing data to 0
        assert d.timeouts >= 1
        assert len(timeout_buf) >= 1
        assert timeout_buf[0].wind_speed_mps is None
        assert timeout_buf[0].wind_dir_raw_deg is None
        assert timeout_buf[0].is_valid is False
    finally:
        ctrl.shutdown()


def test_rs485_19_authorized_reconnect_after_unexpected_disconnect(tmp_path: Path) -> None:
    """RS485-19: Opt-in authorized reconnect works for Direct RS485 on same COM port and forbids simulation."""
    ctrl = AcquisitionController(AppConfig(), recordings_dir=tmp_path)
    try:
        ctrl.reconnect_manager.set_policy(
            ReconnectPolicy(
                enabled=True,
                initial_delay_s=0.05,
                max_delay_s=0.2,
                backoff_factor=2.0,
                max_attempts=3,
                require_same_port=True,
            )
        )

        def _drop_factory(**kwargs: Any) -> _MockSerialPort:
            return _MockSerialPort(
                rx_chunks=[
                    b"$WIMWV,045,R,020.0,M,A*3D\r\n",
                    serial.SerialException("USB-RS485 unplugged"),
                ],
                chunk_delay_s=0.02,
                **kwargs,
            )

        src1 = DirectRS485DataSource(
            port="COM11",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            serial_factory=_drop_factory,
        )
        ctrl.connect_source(src1)

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not ctrl.reconnect_manager.is_pending:
            time.sleep(0.02)
        assert ctrl.reconnect_manager.is_pending is True
        assert ctrl.reconnect_manager.authorized_port == "COM11"

        # Wait backoff and reconnect with Simulation -> MUST be rejected!
        time.sleep(0.08)
        ok_sim, _ = ctrl.attempt_authorized_reconnect(
            port_factory=lambda _p: SimulatedDataSource(
                event_queue=ctrl.event_queue,
                scenario=SimulationScenario.CONSTANT,
                rate_hz=5.0,
            ),
            available_ports=["COM11"],
        )
        assert ok_sim is False

        # Reconnect with DirectRS485DataSource on exact authorized COM11 -> SUCCEEDS!
        time.sleep(0.12)
        ok_hw, reason = ctrl.attempt_authorized_reconnect(
            port_factory=lambda p: DirectRS485DataSource(
                port=p,
                baud_rate=19200,
                event_queue=ctrl.event_queue,
                serial_factory=lambda **kw: _MockSerialPort(
                    rx_chunks=[b"$WIMWV,090,R,010.0,M,A*38\r\n"], **kw
                ),
            ),
            available_ports=["COM11"],
        )
        assert ok_hw is True and reason == "RECONNECTED"
    finally:
        ctrl.shutdown()


# ---------------------------------------------------------------------------
# RS485-25, RS485-26, RS485-28: SQLite Persistence, Export & Prolonged Stream
# ---------------------------------------------------------------------------


def test_rs485_25_26_28_sqlite_persistence_export_and_prolonged_mock_recording(
    tmp_path: Path,
) -> None:
    """RS485-25, 26, 28: Authoritative SQLite (zero parallel CSV), export, and 500-frame sustained stream."""
    ctrl = AcquisitionController(AppConfig(), recordings_dir=tmp_path)
    try:
        # 500 frames @ 200 Hz (~2.5 s) -> equivalent to 100 s @ 5 Hz, mixed valid + calm + 1 invalid V
        frames: list[bytes] = []
        for i in range(500):
            if i == 100:
                frames.append(build_nmea_mwv_frame(None, None, status="V").encode("ascii"))
            elif i == 200:
                frames.append(build_nmea_mwv_frame(120, 0.0, status="A").encode("ascii"))
            else:
                frames.append(
                    build_nmea_mwv_frame((45 + i) % 360, 5.0 + (i % 10) * 0.5, status="A").encode("ascii")
                )

        # Deliver in 5-frame bursts to exercise concatenated framing under sustained load
        chunks = [b"".join(frames[j : j + 5]) for j in range(0, len(frames), 5)]

        src = DirectRS485DataSource(
            port="COM12",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            enable_cu=True,
            acquisition_interval_s=0.2,
            serial_factory=lambda **kw: _MockSerialPort(
                rx_chunks=chunks, chunk_delay_s=0.012, **kw
            ),
        )
        ctrl.connect_source(src)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not ctrl.is_connected_and_operational():
            time.sleep(0.01)

        meta_start = ctrl.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        assert meta_start.source == DataSourceType.DIRECT_RS485

        # Wait until all 500 frames processed
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and ctrl.get_diagnostics().total_queries < 500:
            time.sleep(0.02)

        # No parallel CSV files created during active recording!
        assert list(tmp_path.rglob("*.csv")) == []

        meta_end = ctrl.stop_measurement(reason="USER_STOP")
        ctrl.stop_connection()
        assert meta_end is not None
        assert meta_end.source == DataSourceType.DIRECT_RS485
        assert meta_end.rs485_baud == 19200

        db_path = ctrl.session_manager.current_db_path
        assert db_path is not None and db_path.exists()
        ok_int, msg_int = SessionStorage.verify_integrity(db_path)
        assert ok_int is True, msg_int

        # Verify SQLite metadata, source column, and NULL arduino_ms (never fabricated!)
        loaded_meta = SessionStorage.load_metadata(db_path)
        assert loaded_meta is not None and loaded_meta.source == DataSourceType.DIRECT_RS485
        conn = sqlite3.connect(str(db_path))
        try:
            raw_cnt, null_ard = conn.execute(
                "SELECT COUNT(*), SUM(CASE WHEN arduino_ms IS NULL THEN 1 ELSE 0 END) "
                "FROM raw_samples WHERE source = 'DIRECT_RS485'"
            ).fetchone()
            lut_cnt = conn.execute(
                "SELECT COUNT(*) FROM lookup_rows WHERE source = 'DIRECT_RS485'"
            ).fetchone()[0]
        finally:
            conn.close()
        assert raw_cnt >= 450
        assert null_ard == raw_cnt  # Every single row has arduino_ms=NULL!
        assert lut_cnt >= 3

        rec = ctrl.get_reconciliation()
        assert rec.dropped_sample_queue == 0
        assert rec.dropped_storage_queue == 0
        assert rec.raw_committed_storage == rec.raw_enqueued_storage

        # RS485-26: Export STANDARD, EXCEL_IT, and full bundle cleanly
        out_std = export_lookup_csv(db_path, tmp_path / "lut_std.csv", profile=ExportProfile.STANDARD)
        out_it = export_lookup_csv(db_path, tmp_path / "lut_it.csv", profile=ExportProfile.EXCEL_IT)
        bundle = export_full_session_bundle(db_path, meta_end, tmp_path / "bundle")
        assert out_std.exists() and "DIRECT_RS485" in out_std.read_text(encoding="utf-8")
        assert out_it.exists()
        assert bundle.lookup_csv.exists() and bundle.metadata_json.exists() and bundle.statistics_json.exists()
        assert bundle.raw_csv is not None and bundle.raw_csv.exists()
    finally:
        ctrl.shutdown()


# ---------------------------------------------------------------------------
# RS485-01, 21, 22, 23, 24, 27: Full GUI Integration (Plot, Compass, Stats, LUT, Diag)
# ---------------------------------------------------------------------------


def test_rs485_01_21_22_23_24_27_full_gui_integration_and_hardware_default(
    tmp_path: Path,
) -> None:
    """RS485-01, 21, 22, 23, 24, 27: ConnectionPanel selector + Plot + Compass + Stats + LUT + Diagnostics."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from gui_python.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = AppConfig()
    win = MainWindow(
        config=cfg,
        recordings_dir=tmp_path,
        preferences_path=tmp_path / "prefs.json",
    )
    ctrl = win._controller
    try:
        # Default startup remains Hardware (Arduino) DISCONNECTED, never Simulation!
        assert win.connection_panel.selected_source_type == DataSourceType.HARDWARE
        assert ctrl.app_state.connection_state == ConnectionState.DISCONNECTED
        assert win.connection_panel.direct_rs485_container.isVisible() is False

        # RS485-01: Select Direct USB-RS485 mode in ConnectionPanel
        idx_dir = win.connection_panel.mode_combo.findData(DataSourceType.DIRECT_RS485.value)
        assert idx_dir >= 0
        win.connection_panel.mode_combo.setCurrentIndex(idx_dir)
        app.processEvents()
        assert win.connection_panel.selected_source_type == DataSourceType.DIRECT_RS485
        assert win.connection_panel.rs485_baud_combo.currentData() == 19200
        assert win.connection_panel.cu_enable_checkbox.isChecked() is False

        # Verify signal emission with chosen COM, baud, CU, interval
        emitted: list[tuple[str, int, bool, float]] = []
        win.connection_panel.connect_direct_rs485_requested.connect(
            lambda p, b, c, iv: emitted.append((p, b, c, iv))
        )
        win.connection_panel.port_combo.clear()
        win.connection_panel.port_combo.addItem("COM15", "COM15")
        win.connection_panel.cu_enable_checkbox.setChecked(True)
        win.connection_panel.cu_interval_spin.setValue(0.4)
        win.connection_panel._on_connect_clicked()
        assert emitted == [("COM15", 19200, True, pytest.approx(0.4))]

        # Connect a mock DirectRS485DataSource to MainWindow's controller and record
        frames = [
            build_nmea_mwv_frame(45, 12.5, status="A").encode("ascii"),
            build_nmea_mwv_frame(50, 14.0, status="A").encode("ascii"),
            build_nmea_mwv_frame(55, 13.5, status="A").encode("ascii"),
            build_nmea_mwv_frame(60, 15.0, status="A").encode("ascii"),
            build_nmea_mwv_frame(65, 14.5, status="A").encode("ascii"),
        ] * 4
        src = DirectRS485DataSource(
            port="COM15",
            baud_rate=19200,
            event_queue=ctrl.event_queue,
            enable_cu=True,
            acquisition_interval_s=0.2,
            serial_factory=lambda **kw: _MockSerialPort(
                rx_chunks=frames, chunk_delay_s=0.04, **kw
            ),
        )
        win.plot_widget.reset_origin()
        ctrl.connect_source(src)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and not ctrl.is_connected_and_operational():
            app.processEvents()
            time.sleep(0.02)

        ctrl.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )

        # Let stream populate plot, compass, stats, LUT, diagnostics
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and ctrl.get_diagnostics().valid_responses < 15:
            win._refresh_ui(force=True)
            app.processEvents()
            time.sleep(0.03)

        win._refresh_ui(force=True)
        app.processEvents()

        # RS485-21: WindSpeedPlotWidget has valid points and non-negative X-axis
        x_data, y_data = win.plot_widget.speed_curve.getData()
        assert x_data is not None and len(x_data) >= 10
        assert float(min(x_data)) >= 0.0
        assert float(win.plot_widget.speed_plot.viewRange()[0][0]) >= 0.0

        # RS485-22: WindCompassWidget displays valid angle
        assert "°" in win.compass_widget.numeric_dir_label.text()
        assert "---°" not in win.compass_widget.numeric_dir_label.text()

        # RS485-23: StatisticsPanel updated with valid mean wind speed
        stats = ctrl.get_session_statistics(StatisticsSource.RAW_VALID)
        assert stats.n_valid >= 10
        assert 12.0 <= float(stats.speed_mean_mps) <= 15.5

        # RS485-24: LookupTableWidget populated
        assert win.lookup_widget.model.rowCount() >= 1

        # RS485-27: DiagnosticsPanel & status bar report DIRECT RS485 cleanly
        assert "DIRECT RS485" in win.status_source_lbl.text()
        assert "$WIMWV" in ctrl.get_diagnostics().last_raw_message

        ctrl.stop_measurement(reason="USER_STOP")
        ctrl.stop_connection()
    finally:
        win._ui_timer.stop()
        ctrl.shutdown()
        win.close()
        app.processEvents()
