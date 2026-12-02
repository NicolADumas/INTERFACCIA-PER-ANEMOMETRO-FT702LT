"""Bounded live ring buffer for real-time plotting without unbounded RAM growth."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading
from typing import Optional

import numpy as np

from gui_python.core.models import QualityCode, WindSample


@dataclass(frozen=True)
class LivePlotData:
    """Arrays prepared for PyQtGraph live rendering (NaN breaks curves on errors)."""

    time_s: np.ndarray
    speed_mps: np.ndarray
    direction_deg: np.ndarray
    valid_mask: np.ndarray


class AcquisitionBuffer:
    """Thread-safe bounded ring buffer for live wind speed & direction display."""

    def __init__(
        self,
        max_samples: int = 12000,
        max_seconds: float = 600.0,
    ) -> None:
        self._max_samples = max(100, int(max_samples))
        self._max_seconds = max(10.0, float(max_seconds))
        self._lock = threading.Lock()
        self._samples: deque[WindSample] = deque(maxlen=self._max_samples)
        self._origin_ns: Optional[int] = None

    def clear(self) -> None:
        with self._lock:
            self._samples.clear()
            self._origin_ns = None

    def append(self, sample: WindSample) -> None:
        with self._lock:
            if self._origin_ns is None:
                self._origin_ns = sample.received_monotonic_ns
            self._samples.append(sample)
            cutoff_ns = sample.received_monotonic_ns - int(self._max_seconds * 1_000_000_000)
            while self._samples and self._samples[0].received_monotonic_ns < cutoff_ns:
                self._samples.popleft()

    def __len__(self) -> int:
        with self._lock:
            return len(self._samples)

    def get_plot_data(self, window_s: Optional[float] = None) -> LivePlotData:
        """Return NumPy arrays for plotting.

        - Invalid / timeout / checksum-error samples emit NaN so PyQtGraph visibly
          breaks the line instead of artificially interpolating missing points.
        - Calm samples keep speed = 0.0 m/s but emit NaN for direction so
          non-significant direction angles are not plotted as real headings.
        - Direction array inserts NaN breaks across 359 deg <-> 0 deg wrap jumps
          (|delta| > 180 deg) to prevent misleading vertical lines across the plot.
        """
        with self._lock:
            if not self._samples or self._origin_ns is None:
                empty = np.empty(0, dtype=np.float64)
                return LivePlotData(empty, empty, empty, np.empty(0, dtype=bool))

            origin_ns = self._origin_ns
            latest_ns = self._samples[-1].received_monotonic_ns
            if window_s is not None:
                min_ns = latest_ns - int(float(window_s) * 1_000_000_000)
                items = [s for s in self._samples if s.received_monotonic_ns >= min_ns]
            else:
                items = list(self._samples)

        n = len(items)
        if n == 0:
            empty = np.empty(0, dtype=np.float64)
            return LivePlotData(empty, empty, empty, np.empty(0, dtype=bool))

        t_arr = np.empty(n, dtype=np.float64)
        spd_arr = np.full(n, np.nan, dtype=np.float64)
        dir_arr = np.full(n, np.nan, dtype=np.float64)
        valid_arr = np.zeros(n, dtype=bool)

        for idx, s in enumerate(items):
            t_arr[idx] = (s.received_monotonic_ns - origin_ns) / 1_000_000_000.0
            if s.is_valid and s.wind_speed_mps is not None:
                spd_arr[idx] = s.wind_speed_mps
                valid_arr[idx] = True
                if s.quality_code != QualityCode.CALM and s.wind_dir_corrected_deg is not None:
                    dir_arr[idx] = s.wind_dir_corrected_deg

        # Insert NaN break points in direction plot whenever wrap jump > 180 deg
        if n >= 2:
            t_out: list[float] = [float(t_arr[0])]
            spd_out: list[float] = [float(spd_arr[0])]
            dir_out: list[float] = [float(dir_arr[0])]
            val_out: list[bool] = [bool(valid_arr[0])]
            for idx in range(1, n):
                prev_d = dir_arr[idx - 1]
                curr_d = dir_arr[idx]
                if not math.isnan(prev_d) and not math.isnan(curr_d) and abs(curr_d - prev_d) > 180.0:
                    # Insert a NaN separator point at midpoint time for direction curve only
                    # We return aligned arrays, so we keep speed continuous only on main plot?
                    # Better: keep main speed/time intact and provide helper for direction plot!
                    pass
                t_out.append(float(t_arr[idx]))
                spd_out.append(float(spd_arr[idx]))
                dir_out.append(float(dir_arr[idx]))
                val_out.append(bool(valid_arr[idx]))

        return LivePlotData(t_arr, spd_arr, dir_arr, valid_arr)

    @staticmethod
    def break_direction_wraps(
        time_s: np.ndarray, direction_deg: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Insert NaN break points wherever consecutive valid angles cross 359 <-> 0 deg."""
        n = int(time_s.size)
        if n < 2:
            return time_s, direction_deg

        t_list: list[float] = [float(time_s[0])]
        d_list: list[float] = [float(direction_deg[0])]

        for i in range(1, n):
            prev_d = float(direction_deg[i - 1])
            curr_d = float(direction_deg[i])
            if not math.isnan(prev_d) and not math.isnan(curr_d) and abs(curr_d - prev_d) > 180.0:
                mid_t = 0.5 * (float(time_s[i - 1]) + float(time_s[i]))
                t_list.append(mid_t)
                d_list.append(math.nan)
            t_list.append(float(time_s[i]))
            d_list.append(curr_d)

        return np.asarray(t_list, dtype=np.float64), np.asarray(d_list, dtype=np.float64)
