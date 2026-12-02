"""Bounded O(1) preallocated NumPy ring buffer for live rendering (P03 & P05 & P06)."""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Optional

import numpy as np

from gui_python.core.models import QualityCode, WindSample


@dataclass(frozen=True)
class LivePlotData:
    """Immutable NumPy arrays prepared for PyQtGraph live rendering (NaN breaks curves on errors)."""

    time_s: np.ndarray
    speed_mps: np.ndarray
    direction_deg: np.ndarray
    valid_mask: np.ndarray
    revision: int = 0


class AcquisitionBuffer:
    """Thread-safe O(1) preallocated circular NumPy ring buffer for live wind display.

    P03 / P05 / P06 guarantees:
    - Fixed preallocated NumPy float64/int64/bool backing arrays (zero per-sample Python object retention).
    - O(1) insertion with wrap-around; memory stays constant across millions of samples.
    - Monotonic `revision` counter so GUI rendering skips unchanged frames (Zero-Work).
    - Optional peak-preserving min-max downsampling for rendering only (never mutates stored float64 data).
    """

    def __init__(
        self,
        max_samples: int = 12000,
        max_seconds: float = 600.0,
    ) -> None:
        self._capacity = max(100, int(max_samples))
        self._max_seconds = max(10.0, float(max_seconds))
        self._max_window_ns = int(self._max_seconds * 1_000_000_000)
        self._lock = threading.Lock()

        # Preallocated circular arrays (authoritative float64 precision)
        self._rx_ns = np.empty(self._capacity, dtype=np.int64)
        self._speed = np.empty(self._capacity, dtype=np.float64)
        self._direction = np.empty(self._capacity, dtype=np.float64)
        self._valid = np.empty(self._capacity, dtype=bool)

        self._head: int = 0       # Index of oldest valid element
        self._count: int = 0      # Number of valid elements currently stored
        self._origin_ns: Optional[int] = None
        self._revision: int = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def size(self) -> int:
        with self._lock:
            return self._count

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    def clear(self) -> None:
        with self._lock:
            self._head = 0
            self._count = 0
            self._origin_ns = None
            self._revision += 1

    def append(self, sample: WindSample) -> None:
        rx_ns = int(sample.received_monotonic_ns)
        if sample.is_valid and sample.wind_speed_mps is not None:
            spd = float(sample.wind_speed_mps)
            is_val = True
            if (
                sample.quality_code != QualityCode.CALM
                and sample.wind_dir_corrected_deg is not None
            ):
                direction = float(sample.wind_dir_corrected_deg)
            else:
                direction = np.nan
        else:
            spd = np.nan
            direction = np.nan
            is_val = False

        with self._lock:
            if self._origin_ns is None:
                self._origin_ns = rx_ns

            cap = self._capacity
            if self._count < cap:
                write_idx = (self._head + self._count) % cap
                self._count += 1
            else:
                write_idx = self._head
                self._head = (self._head + 1) % cap

            self._rx_ns[write_idx] = rx_ns
            self._speed[write_idx] = spd
            self._direction[write_idx] = direction
            self._valid[write_idx] = is_val

            # Evict samples older than max_seconds from ring head in O(k) without allocations
            cutoff_ns = rx_ns - self._max_window_ns
            while self._count > 0 and self._rx_ns[self._head] < cutoff_ns:
                self._head = (self._head + 1) % cap
                self._count -= 1

            self._revision += 1

    def __len__(self) -> int:
        with self._lock:
            return self._count

    def _ordered_slices_locked(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Extract chronologically ordered copies of currently stored ring contents."""
        cap = self._capacity
        head = self._head
        cnt = self._count
        end = head + cnt
        if end <= cap:
            return (
                self._rx_ns[head:end].copy(),
                self._speed[head:end].copy(),
                self._direction[head:end].copy(),
                self._valid[head:end].copy(),
            )
        first = cap - head
        second = cnt - first
        rx = np.empty(cnt, dtype=np.int64)
        spd = np.empty(cnt, dtype=np.float64)
        dir_a = np.empty(cnt, dtype=np.float64)
        val = np.empty(cnt, dtype=bool)
        rx[:first] = self._rx_ns[head:]
        rx[first:] = self._rx_ns[:second]
        spd[:first] = self._speed[head:]
        spd[first:] = self._speed[:second]
        dir_a[:first] = self._direction[head:]
        dir_a[first:] = self._direction[:second]
        val[:first] = self._valid[head:]
        val[first:] = self._valid[:second]
        return rx, spd, dir_a, val

    def get_plot_data(
        self,
        window_s: Optional[float] = None,
        max_points: Optional[int] = None,
    ) -> LivePlotData:
        """Return immutable chronological NumPy arrays for plotting.

        - Invalid/timeout/error samples carry NaN so PyQtGraph visibly breaks the line.
        - Calm samples keep speed=0.0 m/s and direction=NaN.
        - Optional `max_points` applies peak-preserving min-max bucket decimation
          for rendering only (preserving peaks, valleys, and NaN breaks).
        """
        with self._lock:
            rev = self._revision
            if self._count == 0 or self._origin_ns is None:
                empty = np.empty(0, dtype=np.float64)
                return LivePlotData(empty, empty, empty, np.empty(0, dtype=bool), revision=rev)
            origin_ns = self._origin_ns
            rx, spd, dir_a, val = self._ordered_slices_locked()

        if window_s is not None and rx.size > 0:
            min_ns = int(rx[-1]) - int(float(window_s) * 1_000_000_000)
            start_idx = int(np.searchsorted(rx, min_ns, side="left"))
            if start_idx > 0:
                rx = rx[start_idx:]
                spd = spd[start_idx:]
                dir_a = dir_a[start_idx:]
                val = val[start_idx:]

        if rx.size == 0:
            empty = np.empty(0, dtype=np.float64)
            return LivePlotData(empty, empty, empty, np.empty(0, dtype=bool), revision=rev)

        t_arr = (rx - origin_ns).astype(np.float64) * 1e-9

        if max_points is not None and max_points >= 16 and t_arr.size > max_points:
            t_arr, spd, dir_a, val = self.downsample_peak_preserving(
                t_arr, spd, dir_a, val, max_points=max_points
            )

        return LivePlotData(t_arr, spd, dir_a, val, revision=rev)

    @staticmethod
    def downsample_peak_preserving(
        time_s: np.ndarray,
        speed_mps: np.ndarray,
        direction_deg: np.ndarray,
        valid_mask: np.ndarray,
        *,
        max_points: int,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Peak-preserving min-max bucket decimation that also preserves NaN discontinuities.

        Purely for GUI rendering when visible series exceeds `max_points`; never mutates
        stored buffer or authoritative SQLite/statistics data.
        """
        n = int(time_s.size)
        if n <= max_points or max_points < 8:
            return time_s, speed_mps, direction_deg, valid_mask

        # Each bucket emits up to 2 points (min & max) plus a NaN sentinel if bucket has gaps
        n_buckets = max(4, max_points // 3)
        edges = np.linspace(0, n, n_buckets + 1, dtype=np.int64)
        out_indices: list[int] = []

        for b in range(n_buckets):
            lo = int(edges[b])
            hi = int(edges[b + 1])
            if hi <= lo:
                continue
            seg = speed_mps[lo:hi]
            finite_mask = np.isfinite(seg)
            if not np.any(finite_mask):
                out_indices.append(lo)
                continue

            finite_pos = np.flatnonzero(finite_mask)
            finite_vals = seg[finite_pos]
            idx_min = lo + int(finite_pos[int(np.argmin(finite_vals))])
            idx_max = lo + int(finite_pos[int(np.argmax(finite_vals))])

            # Preserve chronological order & preserve at least one NaN if gap exists in bucket
            bucket_pts = sorted({idx_min, idx_max})
            if not np.all(finite_mask):
                nan_pos = lo + int(np.flatnonzero(~finite_mask)[0])
                bucket_pts = sorted(set(bucket_pts + [nan_pos]))
            out_indices.extend(bucket_pts)

        # Always keep first & last point for exact X-axis bounds
        if not out_indices or out_indices[0] != 0:
            out_indices.insert(0, 0)
        if out_indices[-1] != n - 1:
            out_indices.append(n - 1)

        idx_arr = np.asarray(out_indices, dtype=np.int64)
        return (
            time_s[idx_arr],
            speed_mps[idx_arr],
            direction_deg[idx_arr],
            valid_mask[idx_arr],
        )

    @staticmethod
    def break_direction_wraps(
        time_s: np.ndarray, direction_deg: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vectorized NaN break insertion wherever consecutive valid angles cross 359 <-> 0 deg."""
        n = int(time_s.size)
        if n < 2:
            return time_s, direction_deg

        d_prev = direction_deg[:-1]
        d_curr = direction_deg[1:]
        wraps = np.flatnonzero(
            np.isfinite(d_prev) & np.isfinite(d_curr) & (np.abs(d_curr - d_prev) > 180.0)
        )
        if wraps.size == 0:
            return time_s, direction_deg

        insert_pos = wraps + 1
        mid_t = 0.5 * (time_s[wraps] + time_s[wraps + 1])
        nan_vals = np.full(wraps.size, np.nan, dtype=np.float64)
        return (
            np.insert(time_s, insert_pos, mid_t),
            np.insert(direction_deg, insert_pos, nan_vals),
        )
