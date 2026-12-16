"""Performance tests: sustained high-rate mock Direct RS485 stress & bounded RAM teardown."""

from __future__ import annotations

import threading
import time

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState
from tests.helpers.mock_rs485 import make_mock_direct_rs485_source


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

        time.sleep(1.2)
        diag = controller.get_diagnostics()
        assert diag.valid_responses >= 30
        assert len(controller.live_buffer) >= 30
        assert diag.dropped_samples == 0
    finally:
        controller.shutdown()

    time.sleep(0.1)
    assert threading.active_count() <= threads_before + 1
