"""Performance tests: sustained high-rate mock Direct RS485 stress and accelerated 24-hour equivalence.

NOTE: Accelerated 24-hour test uses an injectable ManualClock and is clearly
distinguished from a real-time 24-hour endurance run in all test reports.
"""

from __future__ import annotations

import threading
import time
import tracemalloc
import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.measurement_period import MeasurementPeriodManager
from gui_python.analysis.data_validation import build_validated_sample
from gui_python.core.clock import ManualClock, format_utc_iso
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    SamplingMode,
    StatisticsSource,
)
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


def test_accelerated_24_hour_equivalence_stability_and_zero_drift() -> None:
    """Accelerated 24h equivalence (86,400 s at Ts=10 s -> 8,640 LUT rows, RAM-only FIFO 2,000)."""
    clock = ManualClock()
    cfg = AppConfig()
    cfg.gui.lookup_max_rows = 2000

    pm = MeasurementPeriodManager(cfg, clock=clock)
    pm.start_period(
        sampling_period_s=10.0,
        sampling_mode=SamplingMode.INTERVAL_MEAN,
        source=DataSourceType.DIRECT_RS485,
    )

    tracemalloc.start()
    _, peak_before = tracemalloc.get_traced_memory()

    total_intervals = 8640  # 8640 * 10 s = 86,400 s = 24 hours
    seq = 0
    t_wall_start = time.perf_counter()
    for n in range(1, total_intervals + 1):
        clock.advance_seconds(5.0)
        seq += 1
        s1 = build_validated_sample(
            sequence_id=seq,
            connection_id="perf24h",
            arduino_ms=None,
            arduino_unwrapped_ms=None,
            received_monotonic_ns=clock.monotonic_ns(),
            received_timestamp_utc=format_utc_iso(clock.utc_now()),
            wind_speed_mps=5.0 + (n % 10) * 0.5,
            wind_dir_raw_deg=(n * 7) % 360,
            sensor_status="A",
            checksum_ok=True,
            source=DataSourceType.DIRECT_RS485,
            valid_sensor_statuses=("A",),
        )
        pm.ingest_sample(s1)

        clock.advance_seconds(5.0)
        seq += 1
        s2 = build_validated_sample(
            sequence_id=seq,
            connection_id="perf24h",
            arduino_ms=None,
            arduino_unwrapped_ms=None,
            received_monotonic_ns=clock.monotonic_ns(),
            received_timestamp_utc=format_utc_iso(clock.utc_now()),
            wind_speed_mps=6.0 + (n % 10) * 0.5,
            wind_dir_raw_deg=(n * 7 + 5) % 360,
            sensor_status="A",
            checksum_ok=True,
            source=DataSourceType.DIRECT_RS485,
            valid_sensor_statuses=("A",),
        )
        pm.ingest_sample(s2)

    counters = pm.stop_period(reason="PERF_24H_ACCEL_DONE")
    wall_elapsed = time.perf_counter() - t_wall_start
    _, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert counters.duration_s == pytest.approx(86400.0, abs=0.01)
    assert counters.n_lookup_rows == 8640
    assert counters.n_lookup_in_ram == 2000
    assert counters.lut_evicted_rows == 6640
    rows = pm.get_lut_rows()
    assert len(rows) == 2000
    last_row = rows[-1]
    assert last_row.sample_index == 8640
    assert last_row.t_s == pytest.approx(86400.0, abs=1e-6)

    lut_stats = pm.get_statistics(StatisticsSource.LOOKUP_TABLE)
    raw_stats = pm.get_statistics(StatisticsSource.RAW_VALID)
    assert lut_stats.n_valid == 8640
    assert raw_stats.n_valid == 17280
    assert (peak_mem - peak_before) < 40 * 1024 * 1024
    assert wall_elapsed < 30.0


def test_high_rate_stress_50hz_and_clean_thread_teardown() -> None:
    """Stress mock Direct RS485 at 50 Hz (10x operational 5 Hz rate) and verify zero drops & thread cleanup."""
    threads_before = threading.active_count()
    cfg = AppConfig()
    controller = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            controller.event_queue,
            port="COM_50HZ",
            rate_hz=50.0,
            profile="RANDOM",
            on_queue_overflow=controller.notify_sample_queue_overflow,
        )
        controller.connect_source(src)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and controller.app_state.connection_state != ConnectionState.LIVE:
            time.sleep(0.02)
        assert controller.app_state.connection_state == ConnectionState.LIVE

        controller.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
        )
        time.sleep(1.2)
        counters = controller.stop_measurement(reason="STRESS_DONE")
        diag = controller.get_diagnostics()
        assert counters.n_raw_samples >= 30
        assert counters.n_lookup_rows >= 4
        assert diag.dropped_samples == 0
    finally:
        controller.shutdown()

    time.sleep(0.1)
    assert threading.active_count() <= threads_before + 1
