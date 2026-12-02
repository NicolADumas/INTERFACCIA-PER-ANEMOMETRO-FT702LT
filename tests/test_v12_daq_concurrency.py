"""V1.2 P01 (DAQ Acquisition Hardening) & P02 (Execution & Concurrency) test suite."""

from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.events import SampleEvent
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    QualityCode,
    SamplingMode,
    WindSample,
)
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario


def _make_sample(
    seq: int,
    *,
    conn_id: str = "SIM_1",
    speed: float = 5.2,
    direction: int = 180,
    mono_ns: int | None = None,
    valid: bool = True,
) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id=conn_id,
        arduino_ms=seq * 200,
        arduino_unwrapped_ms=seq * 200,
        received_monotonic_ns=mono_ns if mono_ns is not None else time.monotonic_ns(),
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed if valid else None,
        wind_dir_raw_deg=direction if valid else None,
        wind_dir_corrected_deg=float(direction) if valid else None,
        sensor_status="00" if valid else "04",
        checksum_ok=True if valid else False,
        is_valid=valid,
        quality_code=QualityCode.VALID if valid else QualityCode.CHECKSUM_ERROR,
        source=DataSourceType.SIMULATION,
    )


def test_p01_simulated_source_anti_burst_missed_deadlines() -> None:
    """DAQ-01/05: SimulatedDataSource tracks attempts & skips missed deadlines without burst."""
    evq: queue.Queue = queue.Queue(maxsize=256)
    src = SimulatedDataSource(
        event_queue=evq,
        scenario=SimulationScenario.CONSTANT,
        rate_hz=20.0,
        seed=42,
    )
    src.start()
    time.sleep(0.35)
    src.stop(timeout_s=2.0)

    assert not src.is_running()
    assert src.total_attempts >= 4
    assert src.missed_deadlines >= 0
    # Verify monotonic sequence_ids with no duplicates
    seqs = []
    while not evq.empty():
        ev = evq.get_nowait()
        if isinstance(ev, SampleEvent):
            seqs.append(ev.sample.sequence_id)
    assert len(seqs) >= 3
    assert seqs == sorted(seqs)
    assert len(seqs) == len(set(seqs))


def test_p01_duplicate_detection_preserves_identical_wind_values(tmp_path: Path) -> None:
    """DAQ-07/08: Duplicate (connection_id, sequence_id) is flagged; identical wind values with distinct seq are valid."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        t0 = time.monotonic_ns()
        s1 = _make_sample(1, speed=4.5, direction=90, mono_ns=t0)
        s2_identical_wind = _make_sample(2, speed=4.5, direction=90, mono_ns=t0 + 200_000_000)
        s2_duplicate_seq = _make_sample(2, speed=4.5, direction=90, mono_ns=t0 + 210_000_000)
        s3 = _make_sample(3, speed=4.5, direction=90, mono_ns=t0 + 400_000_000)

        for s in (s1, s2_identical_wind, s2_duplicate_seq, s3):
            ctrl.event_queue.put(SampleEvent(sample=s, raw_line="SIM"))

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and ctrl.get_diagnostics().valid_responses < 3:
            time.sleep(0.02)

        diag = ctrl.get_diagnostics()
        assert diag.duplicate_samples == 1
        # All 3 distinct sequences (even with identical wind 4.5 m/s, 90°) MUST be accepted!
        assert diag.valid_responses == 3
        assert ctrl.live_buffer.size == 3
    finally:
        ctrl.shutdown()


def test_p01_jitter_and_queue_hwm_tracked(tmp_path: Path) -> None:
    """DAQ-09/10 & EXEC-08: Inter-sample jitter and sample_queue_hwm are measured during live flow."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.GUSTS,
            rate_hz=25.0,
            seed=7,
        )
        ctrl.connect_source(src, simulation_scenario="GUSTS", simulation_seed=7)
        time.sleep(0.5)
        diag = ctrl.get_diagnostics()
        assert diag.valid_responses >= 8
        assert diag.jitter_ms_avg >= 0.0
        assert diag.jitter_ms_max >= diag.jitter_ms_avg
        assert diag.sample_queue_hwm >= 0
    finally:
        ctrl.shutdown()


def test_p02_queue_overflow_counted_without_crash(tmp_path: Path) -> None:
    """EXEC-09/10: Sample queue overflow updates dropped_samples and triggers fault without crashing."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        ctrl.notify_sample_queue_overflow()
        ctrl.notify_sample_queue_overflow()
        diag = ctrl.get_diagnostics()
        assert diag.dropped_samples == 2
        faults = ctrl.get_fault_events()
        assert any(f.code == "SAMPLE_QUEUE_OVERFLOW" for f in faults)
    finally:
        ctrl.shutdown()


def test_p02_100_rapid_start_stop_cycles_no_thread_leak(tmp_path: Path) -> None:
    """EXEC-04/12/14: 100 rapid connect/stop cycles leave thread count bounded and state clean."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        base_threads = threading.active_count()
        for i in range(100):
            src = SimulatedDataSource(
                event_queue=ctrl.event_queue,
                scenario=SimulationScenario.CONSTANT,
                rate_hz=20.0,
                seed=i,
            )
            ctrl.connect_source(src, simulation_scenario="CONSTANT", simulation_seed=i)
            if i % 20 == 0:
                time.sleep(0.01)
            ctrl.stop_connection()

        time.sleep(0.05)
        end_threads = threading.active_count()
        assert end_threads <= base_threads + 2
        assert ctrl.app_state.connection_state == ConnectionState.DISCONNECTED
    finally:
        ctrl.shutdown()


def test_p02_graceful_shutdown_while_recording(tmp_path: Path) -> None:
    """EXEC-15/16: Shutting down while recording cleanly flushes and joins worker threads."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    src = SimulatedDataSource(
        event_queue=ctrl.event_queue,
        scenario=SimulationScenario.RANDOM_CONTROLLED,
        rate_hz=10.0,
        seed=99,
    )
    ctrl.connect_source(src, simulation_scenario="RANDOM_CONTROLLED", simulation_seed=99)
    time.sleep(0.25)
    meta = ctrl.start_measurement(
        sampling_period_s=0.5,
        sampling_mode=SamplingMode.SNAPSHOT,
        save_raw=True,
    )
    assert meta is not None
    time.sleep(0.6)

    t0 = time.monotonic()
    ctrl.shutdown()
    elapsed = time.monotonic() - t0
    assert elapsed < 3.5
    assert ctrl.app_state.connection_state == ConnectionState.DISCONNECTED
    assert not ctrl.session_manager.is_recording
    db_path = ctrl.session_manager.current_db_path
    assert db_path is not None and db_path.exists()
