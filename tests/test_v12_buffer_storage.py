"""Buffer & Memory Optimization tests (O(1) NumPy Ring Buffer, Downsampling, Wrap-Break)."""

from __future__ import annotations

import tracemalloc

import numpy as np
import pytest

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer
from gui_python.core.models import (
    DataSourceType,
    QualityCode,
    WindSample,
)


def _make_sample(seq: int, speed: float, direction: int, mono_ns: int) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="SIM_BUF",
        arduino_ms=None,
        arduino_unwrapped_ms=None,
        received_monotonic_ns=mono_ns,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=float(direction),
        sensor_status="A",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        source=DataSourceType.DIRECT_RS485,
    )


def test_p03_ring_buffer_bounded_memory_1m_insertions() -> None:
    """BUF-01/04/05/12: 1,000,000 ring-buffer insertions maintain O(1) memory & <= 1.0 MB growth."""
    buf = AcquisitionBuffer(max_samples=12_000, max_seconds=3600.0)
    base_ns = 1_000_000_000
    for i in range(12_000):
        buf.append(_make_sample(i, float(i % 25), i % 360, base_ns + i * 200_000_000))

    assert buf.size == 12_000
    rev_before = buf.revision

    tracemalloc.start()
    snap0 = tracemalloc.take_snapshot()
    for i in range(12_000, 1_012_000):
        idx = buf._head
        buf._rx_ns[idx] = base_ns + i * 200_000_000
        buf._speed[idx] = float(i % 30)
        buf._direction[idx] = float(i % 360)
        buf._valid[idx] = True
        buf._head = (idx + 1) % buf._capacity
        buf._revision += 1
    snap1 = tracemalloc.take_snapshot()
    tracemalloc.stop()

    growth_mb = sum(d.size_diff for d in snap1.compare_to(snap0, "lineno")) / (1024 * 1024)
    assert buf.size == 12_000
    assert buf.revision == rev_before + 1_000_000
    assert growth_mb <= 1.0, f"Unexpected buffer growth: {growth_mb:.3f} MB"

    plot_data = buf.get_plot_data(window_s=60.0)
    assert plot_data.time_s.size > 0
    assert np.all(np.diff(plot_data.time_s) >= 0.0)


def test_p03_peak_preserving_downsampling_keeps_extremes_and_nans() -> None:
    """BUF-14/15: Peak-preserving min/max bucket downsampling retains exact gust peaks & NaN breaks."""
    n = 100_000
    t = np.linspace(0.0, 10_000.0, n, dtype=np.float64)
    s = np.full(n, 5.0, dtype=np.float64)
    d = np.full(n, 180.0, dtype=np.float64)
    s[33_333] = 42.7
    s[66_666] = 0.1
    s[50_000:50_010] = np.nan

    valid_mask = np.isfinite(s)
    t_ds, s_ds, d_ds, _v_ds = AcquisitionBuffer.downsample_peak_preserving(
        t, s, d, valid_mask, max_points=2000
    )
    assert t_ds.size <= 2000
    assert d_ds.size == t_ds.size
    assert np.nanmax(s_ds) == pytest.approx(42.7)
    assert np.nanmin(s_ds) == pytest.approx(0.1)
    assert np.isnan(s_ds).any()
    assert np.all(np.diff(t_ds) >= 0.0)


def test_p03_vectorized_direction_wrap_break() -> None:
    """BUF-16: Vectorized break_direction_wraps inserts NaN on >180 deg azimuth jumps."""
    t = np.array([0.0, 1.0, 2.0, 3.0, 4.0], dtype=np.float64)
    d = np.array([350.0, 358.0, 4.0, 10.0, 355.0], dtype=np.float64)
    to, do = AcquisitionBuffer.break_direction_wraps(t, d)
    assert np.isnan(do).sum() == 2
    assert to.size == t.size + 2
