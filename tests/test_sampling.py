"""Unit tests for drift-free SamplingScheduler and PeriodLookupRecorder (SNAPSHOT & INTERVAL_MEAN)."""

from datetime import datetime, timezone
import pytest

from gui_python.acquisition.period_lookup_recorder import PeriodLookupRecorder
from gui_python.acquisition.sampling_scheduler import SamplingScheduler
from gui_python.core.models import (
    DataSourceType,
    QualityCode,
    SamplingMode,
    WindSample,
)


def _sample(seq: int, t_rel_s: float, t0_ns: int, speed: float | None, direction: int | None,
            valid: bool = True, qcode: QualityCode = QualityCode.VALID, status: str = "0") -> WindSample:
    rx_ns = t0_ns + int(round(t_rel_s * 1_000_000_000))
    return WindSample(
        sequence_id=seq,
        connection_id="test",
        arduino_ms=int(max(0, t_rel_s * 1000)),
        arduino_unwrapped_ms=int(max(0, t_rel_s * 1000)),
        received_monotonic_ns=rx_ns,
        received_timestamp_utc="2026-12-02T12:00:00.000Z",
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=float(direction) if direction is not None else None,
        sensor_status=status,
        checksum_ok=True if valid else False,
        is_valid=valid,
        quality_code=qcode,
        source=DataSourceType.DIRECT_RS485,
    )


@pytest.mark.parametrize("ts_s", [0.2, 0.5, 1.0, 5.0, 2.5])
def test_scheduler_supported_periods_and_zero_cumulative_drift(ts_s: float):
    t0_ns = 5_000_000_000
    t0_utc = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
    sched = SamplingScheduler(ts_s, t0_ns, t0_utc)

    # Check 10,000th boundary has zero cumulative drift vs exact n * Ts
    expected_ns = t0_ns + int(round(10_000 * ts_s * 1_000_000_000))
    assert sched.boundary_ns(10_000) == expected_ns


def test_scheduler_rejects_ts_below_0_2s():
    with pytest.raises(ValueError):
        SamplingScheduler(0.1, 0, datetime(2026, 12, 2, tzinfo=timezone.utc))


def test_boundary_prestart_missing_and_late_samples():
    t0_ns = 10_000_000_000
    t0_utc = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
    sched = SamplingScheduler(1.0, t0_ns, t0_utc)
    rec = PeriodLookupRecorder("sess1", SamplingMode.SNAPSHOT, DataSourceType.DIRECT_RS485)

    # Sample at t=0.0 (pre-existing before/at start) must NOT be duplicated into interval 1
    assert sched.add_sample(_sample(1, 0.0, t0_ns, 9.9, 100)) is False
    assert sched.pre_start_samples_count == 1

    # Sample exactly on boundary t=1.0 belongs to interval 1 (0, 1]
    assert sched.add_sample(_sample(2, 1.0, t0_ns, 5.0, 90)) is True

    # Interval 2 (1, 2] has NO samples -> MISSING
    # Interval 3 (2, 3] has a valid then an invalid sample -> SNAPSHOT must record invalid, NOT earlier valid
    assert sched.add_sample(_sample(3, 2.2, t0_ns, 6.0, 100)) is True
    assert sched.add_sample(_sample(4, 2.8, t0_ns, None, None, valid=False, qcode=QualityCode.TIMEOUT, status="TIMEOUT")) is True

    # Sample in incomplete interval 4 (3, 4] at t=3.4
    assert sched.add_sample(_sample(5, 3.4, t0_ns, 7.0, 110)) is True

    # Advance to t=3.5 -> closes ONLY intervals 1, 2, 3 (incomplete interval 4 stays open!)
    intervals = sched.advance_to(t0_ns + 3_500_000_000)
    assert [iv.sample_index for iv in intervals] == [1, 2, 3]

    rows = [rec.build_row(iv) for iv in intervals]
    # Interval 1
    assert rows[0].is_valid is True
    assert rows[0].wind_speed_mps == pytest.approx(5.0)
    assert rows[0].t_s == pytest.approx(1.0)
    # Interval 2 -> MISSING, never zero!
    assert rows[1].is_valid is False
    assert rows[1].quality_code == QualityCode.MISSING
    assert rows[1].wind_speed_mps is None
    assert rows[1].wind_dir_corrected_deg is None
    # Interval 3 -> last sample was TIMEOUT, never replaced with 6.0 m/s!
    assert rows[2].is_valid is False
    assert rows[2].quality_code == QualityCode.TIMEOUT
    assert rows[2].wind_speed_mps is None

    # Late sample arriving for already-closed interval 2 is rejected
    assert sched.add_sample(_sample(6, 1.5, t0_ns, 4.0, 80)) is False
    assert sched.late_samples_count == 1

    # Tail incomplete interval preserved
    tail = sched.get_incomplete_tail_samples()
    assert len(tail) == 1 and tail[0].sequence_id == 5


def test_interval_mean_mode_circular_and_partial_quality():
    t0_ns = 1_000_000_000
    t0_utc = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
    sched = SamplingScheduler(1.0, t0_ns, t0_utc)
    rec = PeriodLookupRecorder("sess2", SamplingMode.INTERVAL_MEAN, DataSourceType.DIRECT_RS485)

    # Interval 1: two valid samples across North (350°, 10°) + one invalid sample
    sched.add_sample(_sample(1, 0.2, t0_ns, 4.0, 350))
    sched.add_sample(_sample(2, 0.5, t0_ns, 6.0, 10))
    sched.add_sample(_sample(3, 0.8, t0_ns, None, None, valid=False, qcode=QualityCode.CHECKSUM_ERROR, status="CHECKSUM_ERROR"))

    # Interval 2: all invalid
    sched.add_sample(_sample(4, 1.4, t0_ns, None, None, valid=False, qcode=QualityCode.TIMEOUT, status="TIMEOUT"))

    intervals = sched.advance_to(t0_ns + 2_000_000_000)
    r1 = rec.build_row(intervals[0])
    r2 = rec.build_row(intervals[1])

    assert r1.is_valid is True
    assert r1.quality_code == QualityCode.PARTIAL_VALID
    assert r1.n_received == 3 and r1.n_valid == 2 and r1.n_invalid == 1
    assert r1.wind_speed_mps == pytest.approx(5.0)
    assert r1.speed_min_mps == pytest.approx(4.0)
    assert r1.speed_max_mps == pytest.approx(6.0)
    assert r1.wind_dir_corrected_deg == pytest.approx(0.0, abs=1e-3)
    assert r1.direction_resultant is not None and r1.direction_resultant > 0.98
    # Aggregate row must NOT fabricate single-sample arduino_ms or sensor_status
    assert r1.arduino_ms is None
    assert r1.sensor_status is None
    assert r1.checksum_ok is None

    assert r2.is_valid is False
    assert r2.wind_speed_mps is None
    assert r2.n_received == 1 and r2.n_valid == 0 and r2.n_invalid == 1
