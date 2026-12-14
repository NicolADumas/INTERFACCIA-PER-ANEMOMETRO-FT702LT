"""Reliability (throttled diagnostics, high-rate Direct RS485 mock stress, RAM reconciliation)."""

from __future__ import annotations

import time

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import SamplingMode
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


def test_p07_log_storm_rate_limiting() -> None:
    """REL-01..03: Rapid identical error logs are throttled to prevent log/GUI storms."""
    emitted: list[str] = []
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, on_log=emitted.append)
    try:
        for i in range(300):
            ctrl._log_throttled("TEST_STORM", f"burst {i}", min_interval_s=10.0)
        assert len(emitted) == 1
    finally:
        ctrl.shutdown()


def test_p10_accelerated_high_rate_stress_and_ram_reconciliation() -> None:
    """SYS-STRESS & RECON: 100 Hz mock Direct RS485 stress + exact in-RAM counter reconciliation."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg)
    try:
        src = make_mock_direct_rs485_source(
            ctrl.event_queue,
            port="COM_STRESS",
            rate_hz=100.0,
            profile="RANDOM",
        )
        ctrl.connect_source(src)
        time.sleep(0.15)
        ctrl.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
        )
        time.sleep(0.8)
        counters = ctrl.stop_measurement()
        ctrl.stop_connection()

        diag = ctrl.get_diagnostics()
        assert diag.total_queries >= 40
        assert diag.dropped_samples == 0
        assert diag.valid_responses + diag.invalid_responses == diag.total_queries
        assert counters.n_lookup_rows >= 2
        assert len(ctrl.period_manager.get_lut_rows()) == counters.n_lookup_rows
    finally:
        ctrl.shutdown()
