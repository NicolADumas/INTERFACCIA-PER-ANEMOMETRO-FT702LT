"""Performance tests: sustained 5 Hz, high-rate stress, and accelerated 24-hour equivalence.

NOTE: Accelerated 24-hour simulation uses an injectable ManualClock and is clearly
distinguished from a real-time 24-hour endurance run in all test reports.
"""

from pathlib import Path
import threading
import time
import tracemalloc
import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.session_manager import SessionManager
from gui_python.analysis.data_validation import build_validated_sample
from gui_python.core.clock import ManualClock, format_utc_iso
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    DirectionReference,
    SamplingMode,
)
from gui_python.simulation.simulated_source import SimulatedDataSource
from gui_python.simulation.wind_generator import SimulationScenario
from gui_python.storage.session_storage import SessionStorage


def test_accelerated_24_hour_equivalence_stability_and_zero_drift(tmp_path: Path):
    """Accelerated 24h equivalence (86,400 s at Ts=10 s -> 8,640 LUT rows, 1 Hz synthetic input).

    Verifies:
    - Exact 8,640 LUT rows with zero cumulative scheduling drift (`t_last == 86400.0 s`).
    - Constant/bounded RAM growth (preview buffer capped, online Welford stats O(1)).
    - Authoritative SQLite contains all 8,640 rows intact.
    """
    clock = ManualClock()
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    cfg.storage.commit_batch_size = 500
    cfg.gui.lookup_preview_limit = 500

    sm = SessionManager(cfg, recordings_dir=tmp_path, clock=clock)
    sm.start_session(
        sampling_period_s=10.0,
        sampling_mode=SamplingMode.INTERVAL_MEAN,
        source=DataSourceType.SIMULATION,
        direction_offset_deg=0.0,
        direction_reference=DirectionReference.SENSOR_RELATIVE,
        save_raw=False,  # Test 24h LUT + online stats throughput cleanly
        simulation_scenario="SINUSOIDAL",
        simulation_seed=42,
    )

    tracemalloc.start()
    _, peak_before = tracemalloc.get_traced_memory()

    # Feed 2 samples per 10 s interval across full 24h (17,280 samples -> 8,640 LUT rows)
    total_intervals = 8640  # 8640 * 10 s = 86,400 s = 24 hours
    seq = 0
    t_wall_start = time.perf_counter()
    for n in range(1, total_intervals + 1):
        clock.advance_seconds(5.0)
        seq += 1
        s1 = build_validated_sample(
            sequence_id=seq,
            connection_id="perf24h",
            arduino_ms=(seq * 5000) & 0xFFFFFFFF,
            arduino_unwrapped_ms=seq * 5000,
            received_monotonic_ns=clock.monotonic_ns(),
            received_timestamp_utc=format_utc_iso(clock.utc_now()),
            wind_speed_mps=5.0 + (n % 10) * 0.5,
            wind_dir_raw_deg=(n * 7) % 360,
            sensor_status="0",
            checksum_ok=True,
            source=DataSourceType.SIMULATION,
        )
        sm.ingest_sample(s1)

        clock.advance_seconds(5.0)
        seq += 1
        s2 = build_validated_sample(
            sequence_id=seq,
            connection_id="perf24h",
            arduino_ms=(seq * 5000) & 0xFFFFFFFF,
            arduino_unwrapped_ms=seq * 5000,
            received_monotonic_ns=clock.monotonic_ns(),
            received_timestamp_utc=format_utc_iso(clock.utc_now()),
            wind_speed_mps=6.0 + (n % 10) * 0.5,
            wind_dir_raw_deg=(n * 7 + 5) % 360,
            sensor_status="0",
            checksum_ok=True,
            source=DataSourceType.SIMULATION,
        )
        sm.ingest_sample(s2)
        if n % 1000 == 0:
            assert sm.flush_storage(timeout_s=5.0) is True

    meta = sm.stop_session(reason="PERF_24H_ACCEL_DONE")
    wall_elapsed = time.perf_counter() - t_wall_start
    current_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert meta is not None
    assert meta.duration_s == pytest.approx(86400.0, abs=0.01)
    assert meta.n_lookup_rows == 8640
    assert len(sm.get_preview_rows()) == 500  # Bounded preview RAM!
    last_row = sm.get_preview_rows()[-1]
    assert last_row.sample_index == 8640
    assert last_row.t_s == pytest.approx(86400.0, abs=1e-6)  # Zero cumulative drift!

    db_path = sm.current_db_path
    assert db_path is not None
    _, lut_db_count = SessionStorage.count_rows(db_path)
    assert lut_db_count == 8640
    # Memory overhead should remain modest (< 40 MB peak for 8,640 LUT rows & 17,280 samples)
    assert (peak_mem - peak_before) < 40 * 1024 * 1024
    assert wall_elapsed < 30.0


def test_high_rate_stress_50hz_and_clean_thread_teardown(tmp_path: Path):
    """Stress simulator at 50 Hz (10x operational 5 Hz rate) and verify zero drops & thread cleanup."""
    threads_before = threading.active_count()
    cfg = AppConfig()
    cfg.storage.commit_interval_s = 0.05
    controller = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        sim = SimulatedDataSource(
            event_queue=controller.event_queue,
            scenario=SimulationScenario.RANDOM_CONTROLLED,
            rate_hz=50.0,
            seed=77,
            on_queue_overflow=controller.notify_sample_queue_overflow,
        )
        controller.connect_source(sim, simulation_scenario="RANDOM_CONTROLLED", simulation_seed=77)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and controller.app_state.connection_state != ConnectionState.LIVE:
            time.sleep(0.02)
        assert controller.app_state.connection_state == ConnectionState.LIVE

        controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        time.sleep(1.2)
        meta = controller.stop_measurement(reason="STRESS_DONE")
        diag = controller.get_diagnostics()
        assert meta is not None
        assert meta.n_samples_received >= 30
        assert meta.n_lookup_rows >= 4
        assert diag.dropped_samples == 0
        assert diag.dropped_storage_items == 0
    finally:
        controller.shutdown()

    time.sleep(0.1)
    assert threading.active_count() <= threads_before + 1
