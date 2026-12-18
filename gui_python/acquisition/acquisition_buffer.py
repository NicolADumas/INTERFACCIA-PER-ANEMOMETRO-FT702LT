"""Bounded O(1) preallocated NumPy ring buffer for live rendering (P03 & P05 & P06)."""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Optional

import numpy as np

from gui_python.core.models import QualityCode, WindSample


@dataclass(frozen=True)
class RawBufferSnapshot:
    """Lossless chronological D0/D1 snapshot from AcquisitionBuffer (never decimated, never masks CALM raw direction)."""

    sequence_id: np.ndarray
    received_monotonic_ns: np.ndarray
    raw_speed_mps: np.ndarray
    raw_direction_deg: np.ndarray
    corrected_direction_deg: np.ndarray
    valid_mask: np.ndarray
    calm_mask: np.ndarray
    checksum_ok: np.ndarray  # int8: 1=True, 0=False, -1=None
    revision: int = 0


@dataclass(frozen=True)
class LivePlotData:
    """Immutable NumPy arrays (D3) prepared for PyQtGraph live rendering (NaN breaks curves on errors/CALM)."""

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

        # Preallocated circular arrays separating D0 (original indications) from D1/D3 (validated/plot)
        self._seq_id = np.empty(self._capacity, dtype=np.int64)
        self._rx_ns = np.empty(self._capacity, dtype=np.int64)
        self._raw_speed = np.empty(self._capacity, dtype=np.float64)
        self._raw_direction = np.empty(self._capacity, dtype=np.float64)
        self._corrected_direction = np.empty(self._capacity, dtype=np.float64)
        self._checksum_ok = np.empty(self._capacity, dtype=np.int8)
        self._calm = np.empty(self._capacity, dtype=bool)
        # D3 plot-ready speed/direction (NaN on invalid; NaN on direction during CALM for curve breaks)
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
        seq_id = int(sample.sequence_id)
        # D0 — Preserve original received indications intact (including raw direction during CALM!)
        raw_spd = float(sample.wind_speed_mps) if sample.wind_speed_mps is not None else np.nan
        raw_dir = float(sample.wind_dir_raw_deg) if sample.wind_dir_raw_deg is not None else np.nan
        corr_dir = float(sample.wind_dir_corrected_deg) if sample.wind_dir_corrected_deg is not None else np.nan
        cs_flag = 1 if sample.checksum_ok is True else (0 if sample.checksum_ok is False else -1)
        is_calm = sample.quality_code == QualityCode.CALM

        # D3 — Graphical display arrays (NaN breaks curves on invalid samples and CALM direction)
        if sample.is_valid and sample.wind_speed_mps is not None:
            spd = float(sample.wind_speed_mps)
            is_val = True
            if not is_calm and sample.wind_dir_corrected_deg is not None:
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

            self._seq_id[write_idx] = seq_id
            self._rx_ns[write_idx] = rx_ns
            self._raw_speed[write_idx] = raw_spd
            self._raw_direction[write_idx] = raw_dir
            self._corrected_direction[write_idx] = corr_dir
            self._checksum_ok[write_idx] = cs_flag
            self._calm[write_idx] = is_calm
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

    def _extract_ordered_locked(self, arr: np.ndarray) -> np.ndarray:
        """Extract chronologically ordered copy of a single circular array."""
        cap = self._capacity
        head = self._head
        cnt = self._count
        end = head + cnt
        if end <= cap:
            return arr[head:end].copy()
        first = cap - head
        second = cnt - first
        out = np.empty(cnt, dtype=arr.dtype)
        out[:first] = arr[head:]
        out[first:] = arr[:second]
        return out

    def _ordered_slices_locked(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Extract chronologically ordered copies of currently stored D3 ring contents."""
        return (
            self._extract_ordered_locked(self._rx_ns),
            self._extract_ordered_locked(self._speed),
            self._extract_ordered_locked(self._direction),
            self._extract_ordered_locked(self._valid),
        )

    def get_raw_snapshot(self, window_s: Optional[float] = None) -> RawBufferSnapshot:
        """Return lossless D0/D1 chronological NumPy arrays preserving raw direction during CALM (R06)."""
        with self._lock:
            rev = self._revision
            if self._count == 0:
                ef = np.empty(0, dtype=np.float64)
                ei = np.empty(0, dtype=np.int64)
                eb = np.empty(0, dtype=bool)
                return RawBufferSnapshot(ei, ei, ef, ef, ef, eb, eb, np.empty(0, dtype=np.int8), revision=rev)
            seq = self._extract_ordered_locked(self._seq_id)
            rx = self._extract_ordered_locked(self._rx_ns)
            r_spd = self._extract_ordered_locked(self._raw_speed)
            r_dir = self._extract_ordered_locked(self._raw_direction)
            c_dir = self._extract_ordered_locked(self._corrected_direction)
            val = self._extract_ordered_locked(self._valid)
            calm = self._extract_ordered_locked(self._calm)
            cs = self._extract_ordered_locked(self._checksum_ok)

        if window_s is not None and rx.size > 0:
            min_ns = int(rx[-1]) - int(float(window_s) * 1_000_000_000)
            start_idx = int(np.searchsorted(rx, min_ns, side="left"))
            if start_idx > 0:
                seq = seq[start_idx:]
                rx = rx[start_idx:]
                r_spd = r_spd[start_idx:]
                r_dir = r_dir[start_idx:]
                c_dir = c_dir[start_idx:]
                val = val[start_idx:]
                calm = calm[start_idx:]
                cs = cs[start_idx:]

        return RawBufferSnapshot(seq, rx, r_spd, r_dir, c_dir, val, calm, cs, revision=rev)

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

        # Each bucket preserves speed min/max AND direction min/max separately (R11) plus NaN sentinels
        n_buckets = max(4, max_points // 5)
        edges = np.linspace(0, n, n_buckets + 1, dtype=np.int64)
        out_indices: list[int] = []

        for b in range(n_buckets):
            lo = int(edges[b])
            hi = int(edges[b + 1])
            if hi <= lo:
                continue
            seg_spd = speed_mps[lo:hi]
            seg_dir = direction_deg[lo:hi]
            spd_fin = np.isfinite(seg_spd)
            dir_fin = np.isfinite(seg_dir)
            if not np.any(spd_fin) and not np.any(dir_fin):
                out_indices.append(lo)
                continue

            pts: set[int] = set()
            if np.any(spd_fin):
                fp = np.flatnonzero(spd_fin)
                fv = seg_spd[fp]
                pts.add(lo + int(fp[int(np.argmin(fv))]))
                pts.add(lo + int(fp[int(np.argmax(fv))]))
            if np.any(dir_fin):
                dp = np.flatnonzero(dir_fin)
                dv = seg_dir[dp]
                pts.add(lo + int(dp[int(np.argmin(dv))]))
                pts.add(lo + int(dp[int(np.argmax(dv))]))

            # Preserve at least one NaN gap sentinel if either channel has discontinuities
            if not np.all(spd_fin):
                pts.add(lo + int(np.flatnonzero(~spd_fin)[0]))
            if not np.all(dir_fin):
                pts.add(lo + int(np.flatnonzero(~dir_fin)[0]))

            out_indices.extend(sorted(pts))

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
