"""Lookup Table recorder implementing SNAPSHOT and INTERVAL_MEAN sampling modes."""

from __future__ import annotations

from typing import Optional

import numpy as np

from gui_python.acquisition.sampling_scheduler import CompletedInterval
from gui_python.analysis.circular_statistics import compute_circular_statistics
from gui_python.core.models import (
    DataSourceType,
    LookupRow,
    QualityCode,
    SamplingMode,
    WindSample,
)


class PeriodLookupRecorder:
    """Converts completed sampling intervals into extended 24-column LookupRow records."""

    def __init__(
        self,
        session_id: str,
        sampling_mode: SamplingMode,
        source: DataSourceType,
    ) -> None:
        self._session_id = session_id
        self._mode = sampling_mode
        self._source = source

    @property
    def sampling_mode(self) -> SamplingMode:
        return self._mode

    def build_row(self, interval: CompletedInterval) -> LookupRow:
        if self._mode == SamplingMode.SNAPSHOT:
            return self._build_snapshot_row(interval)
        return self._build_interval_mean_row(interval)

    def _build_snapshot_row(self, interval: CompletedInterval) -> LookupRow:
        """Mode A — SNAPSHOT:
        - Uses ONLY the last sample received inside (t_(n-1), t_n].
        - If the last sample is invalid, records that error and NEVER substitutes
          an earlier valid reading.
        - If no samples were received inside the interval, creates a MISSING row
          with None numeric fields (never 0).
        """
        samples = interval.samples
        n_received = len(samples)

        if n_received == 0:
            return LookupRow(
                session_id=self._session_id,
                sample_index=interval.sample_index,
                t_s=interval.window_end_s,
                timestamp_utc=interval.scheduled_timestamp_utc,
                window_start_s=interval.window_start_s,
                window_end_s=interval.window_end_s,
                arduino_ms=None,
                received_timestamp_utc=None,
                sample_age_ms=None,
                wind_speed_mps=None,
                wind_dir_raw_deg=None,
                wind_dir_corrected_deg=None,
                sensor_status=None,
                checksum_ok=None,
                is_valid=False,
                quality_code=QualityCode.MISSING,
                n_received=0,
                n_valid=0,
                n_invalid=0,
                speed_min_mps=None,
                speed_max_mps=None,
                speed_std_mps=None,
                direction_resultant=None,
                source=self._source,
            )

        last: WindSample = samples[-1]
        n_valid = sum(1 for s in samples if s.is_valid)
        n_invalid = n_received - n_valid
        age_ms = round(
            max(0.0, (interval.window_end_ns - last.received_monotonic_ns) / 1_000_000.0),
            3,
        )

        return LookupRow(
            session_id=self._session_id,
            sample_index=interval.sample_index,
            t_s=interval.window_end_s,
            timestamp_utc=interval.scheduled_timestamp_utc,
            window_start_s=interval.window_start_s,
            window_end_s=interval.window_end_s,
            arduino_ms=last.arduino_ms,
            received_timestamp_utc=last.received_timestamp_utc,
            sample_age_ms=age_ms,
            wind_speed_mps=last.wind_speed_mps,
            wind_dir_raw_deg=float(last.wind_dir_raw_deg) if last.wind_dir_raw_deg is not None else None,
            wind_dir_corrected_deg=last.wind_dir_corrected_deg,
            sensor_status=last.sensor_status,
            checksum_ok=last.checksum_ok,
            is_valid=last.is_valid,
            quality_code=last.quality_code,
            n_received=n_received,
            n_valid=n_valid,
            n_invalid=n_invalid,
            speed_min_mps=None,
            speed_max_mps=None,
            speed_std_mps=None,
            direction_resultant=None,
            source=self._source,
        )

    def _build_interval_mean_row(self, interval: CompletedInterval) -> LookupRow:
        """Mode B — INTERVAL_MEAN:
        - Aggregates all valid samples inside (t_(n-1), t_n].
        - Computes mean/min/max/std speed and circular mean direction + resultant R.
        - Never assigns a single arbitrary arduino_ms, received_timestamp_utc,
          sensor_status, or checksum_ok to aggregated readings (kept None/empty).
        - If n_received == 0 -> MISSING.
        - If n_valid == 0 (all invalid) -> invalid row with dominant error code.
        - If 0 < n_valid < n_received -> PARTIAL_VALID, preserving error count.
        """
        samples = interval.samples
        n_received = len(samples)

        if n_received == 0:
            return LookupRow(
                session_id=self._session_id,
                sample_index=interval.sample_index,
                t_s=interval.window_end_s,
                timestamp_utc=interval.scheduled_timestamp_utc,
                window_start_s=interval.window_start_s,
                window_end_s=interval.window_end_s,
                arduino_ms=None,
                received_timestamp_utc=None,
                sample_age_ms=None,
                wind_speed_mps=None,
                wind_dir_raw_deg=None,
                wind_dir_corrected_deg=None,
                sensor_status=None,
                checksum_ok=None,
                is_valid=False,
                quality_code=QualityCode.MISSING,
                n_received=0,
                n_valid=0,
                n_invalid=0,
                speed_min_mps=None,
                speed_max_mps=None,
                speed_std_mps=None,
                direction_resultant=None,
                source=self._source,
            )

        valid_samples = [s for s in samples if s.is_valid and s.wind_speed_mps is not None]
        n_valid = len(valid_samples)
        n_invalid = n_received - n_valid

        if n_valid == 0:
            # Determine representative quality code from last invalid reading
            err_code = samples[-1].quality_code
            return LookupRow(
                session_id=self._session_id,
                sample_index=interval.sample_index,
                t_s=interval.window_end_s,
                timestamp_utc=interval.scheduled_timestamp_utc,
                window_start_s=interval.window_start_s,
                window_end_s=interval.window_end_s,
                arduino_ms=None,
                received_timestamp_utc=None,
                sample_age_ms=None,
                wind_speed_mps=None,
                wind_dir_raw_deg=None,
                wind_dir_corrected_deg=None,
                sensor_status=None,
                checksum_ok=None,
                is_valid=False,
                quality_code=err_code,
                n_received=n_received,
                n_valid=0,
                n_invalid=n_invalid,
                speed_min_mps=None,
                speed_max_mps=None,
                speed_std_mps=None,
                direction_resultant=None,
                source=self._source,
            )

        speeds = np.asarray([float(s.wind_speed_mps) for s in valid_samples], dtype=np.float64)
        speed_mean = float(np.mean(speeds))
        speed_min = float(np.min(speeds))
        speed_max = float(np.max(speeds))
        speed_std: Optional[float] = float(np.std(speeds, ddof=1)) if n_valid >= 2 else None

        # Circular mean on non-calm valid samples
        non_calm_corr = [
            float(s.wind_dir_corrected_deg)
            for s in valid_samples
            if s.quality_code != QualityCode.CALM and s.wind_dir_corrected_deg is not None
        ]
        non_calm_raw = [
            float(s.wind_dir_raw_deg)
            for s in valid_samples
            if s.quality_code != QualityCode.CALM and s.wind_dir_raw_deg is not None
        ]

        circ_corr = compute_circular_statistics(non_calm_corr)
        circ_raw = compute_circular_statistics(non_calm_raw)

        all_calm = all(s.quality_code == QualityCode.CALM for s in valid_samples)
        if n_invalid > 0:
            quality = QualityCode.PARTIAL_VALID
        elif all_calm:
            quality = QualityCode.CALM
        else:
            quality = QualityCode.VALID

        return LookupRow(
            session_id=self._session_id,
            sample_index=interval.sample_index,
            t_s=interval.window_end_s,
            timestamp_utc=interval.scheduled_timestamp_utc,
            window_start_s=interval.window_start_s,
            window_end_s=interval.window_end_s,
            arduino_ms=None,
            received_timestamp_utc=None,
            sample_age_ms=None,
            wind_speed_mps=round(speed_mean, 4),
            wind_dir_raw_deg=round(circ_raw.mean_direction_deg, 3) if circ_raw.mean_direction_deg is not None else None,
            wind_dir_corrected_deg=round(circ_corr.mean_direction_deg, 3) if circ_corr.mean_direction_deg is not None else None,
            sensor_status=None,
            checksum_ok=None,
            is_valid=True,
            quality_code=quality,
            n_received=n_received,
            n_valid=n_valid,
            n_invalid=n_invalid,
            speed_min_mps=round(speed_min, 4),
            speed_max_mps=round(speed_max, 4),
            speed_std_mps=round(speed_std, 4) if speed_std is not None else None,
            direction_resultant=round(circ_corr.resultant_length, 6) if circ_corr.resultant_length is not None else None,
            source=self._source,
        )
