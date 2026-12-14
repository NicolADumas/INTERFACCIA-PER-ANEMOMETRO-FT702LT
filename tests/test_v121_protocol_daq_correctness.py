"""V1.2.1 C07 (PROTO-03..20): Protocol edge cases, timestamp/dedup & independent-reference LUT verification."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from gui_python.acquisition.period_lookup_recorder import PeriodLookupRecorder
from gui_python.acquisition.sampling_scheduler import SamplingScheduler
from gui_python.analysis.data_validation import build_validated_sample
from gui_python.communication.serial_protocol import (
    compute_xor_checksum,
    parse_arduino_line,
    parse_ft702lt_wvp_frame,
)
from gui_python.core.clock import UINT32_MOD, ArduinoMillisUnwrapper
from gui_python.core.models import (
    DataSourceType,
    QualityCode,
    SamplingMode,
    WindSample,
)


def _independent_circular_mean_deg(angles_deg: list[float]) -> float | None:
    """Completely independent reference implementation of unit circular mean."""
    if not angles_deg:
        return None
    sx = sum(math.cos(math.radians(a)) for a in angles_deg)
    sy = sum(math.sin(math.radians(a)) for a in angles_deg)
    r = math.hypot(sx, sy) / len(angles_deg)
    if r < 1e-6:
        return None
    return math.degrees(math.atan2(sy, sx)) % 360.0


def _wvp_frame(speed_str: str, dir_str: str, status: str = "0", talker: str = "WI") -> str:
    payload = f"{talker},WVP={speed_str},{dir_str},{status}"
    cs = compute_xor_checksum(payload)
    return f"${payload}*{cs:02X}\r\n"


def _mk_sample(
    seq: int,
    t_s: float,
    speed: float | None,
    direction: float | None,
    *,
    valid: bool = True,
    qcode: QualityCode = QualityCode.VALID,
    t0_ns: int = 10_000_000_000,
) -> WindSample:
    return WindSample(
        sequence_id=seq,
        connection_id="PROTO_C07",
        arduino_ms=int(round(t_s * 1000.0)),
        arduino_unwrapped_ms=int(round(t_s * 1000.0)),
        received_monotonic_ns=t0_ns + int(round(t_s * 1_000_000_000)),
        received_timestamp_utc="2026-12-04T12:00:00.000Z",
        wind_speed_mps=speed if valid else None,
        wind_dir_raw_deg=int(round(direction)) if (valid and direction is not None) else None,
        wind_dir_corrected_deg=direction if valid else None,
        sensor_status="0" if valid else "4",
        checksum_ok=True if valid else False,
        is_valid=valid,
        quality_code=qcode if valid else QualityCode.SENSOR_ERROR,
        source=DataSourceType.HARDWARE,
    )


def test_c07_protocol_valid_malformed_checksum_bounds_and_status() -> None:
    """PROTO-03..08: Exhaustive FT702LT WVP & Arduino CSV protocol parsing edge cases."""
    ok = parse_ft702lt_wvp_frame("$WI,WVP=020.0,045,0*73\r\n")
    assert ok.ok and ok.wind_speed_mps == pytest.approx(20.0) and ok.wind_dir_deg == 45 and ok.checksum_ok

    # Boundary speeds 0.0 and 50.0 valid; 50.1 and dir 360 out-of-range
    s0 = parse_ft702lt_wvp_frame(_wvp_frame("000.0", "000", "0"))
    assert s0.ok and s0.wind_speed_mps == pytest.approx(0.0) and s0.wind_dir_deg == 0
    s50 = parse_ft702lt_wvp_frame(_wvp_frame("050.0", "359", "0"))
    assert s50.ok and s50.wind_speed_mps == pytest.approx(50.0) and s50.wind_dir_deg == 359
    s_over = parse_ft702lt_wvp_frame(_wvp_frame("050.1", "090", "0"))
    assert not s_over.ok and s_over.diagnostic_error == "RANGE_ERROR"
    d_over = parse_ft702lt_wvp_frame(_wvp_frame("010.0", "360", "0"))
    assert not d_over.ok and d_over.diagnostic_error == "RANGE_ERROR"

    # Truncated, wrong checksum, non-hex, talker mismatch
    for bad_frame, expected_err in (
        ("$WI,WVP=020.0,045,0*74", "CHECKSUM_ERROR"),
        ("$WI,WVP=020.0,045,0*ZZ", "CHECKSUM_ERROR"),
        ("$WI,WVP=020.0", "FRAME_ERROR"),
        (_wvp_frame("010.0", "090", "0", talker="XX"), "TALKER_ID_ERROR"),
    ):
        res = parse_ft702lt_wvp_frame(bad_frame)
        assert not res.ok and res.diagnostic_error == expected_err

    # Arduino CSV diagnostic codes (TIMEOUT, FRAME_ERROR, BUFFER_OVERFLOW)
    for diag_code, expected_q in (
        ("TIMEOUT", QualityCode.TIMEOUT),
        ("FRAME_ERROR", QualityCode.FRAME_ERROR),
        ("BUFFER_OVERFLOW", QualityCode.FRAME_ERROR),
    ):
        parsed = parse_arduino_line(f"1200,,,{diag_code},".encode("ascii"))
        sample = build_validated_sample(
            sequence_id=1,
            connection_id="C",
            arduino_ms=parsed.arduino_ms,
            arduino_unwrapped_ms=1200,
            received_monotonic_ns=1_000_000,
            received_timestamp_utc="2026-12-04T12:00:00.000Z",
            wind_speed_mps=parsed.wind_speed_mps,
            wind_dir_raw_deg=parsed.wind_dir_raw_deg,
            sensor_status=parsed.sensor_status,
            checksum_ok=parsed.checksum_ok,
            source=DataSourceType.HARDWARE,
        )
        assert not sample.is_valid
        assert sample.quality_code == expected_q


def test_c07_arduino_millis_rollover_and_reset_detection() -> None:
    """PROTO-09/10: 32-bit millis() wrap-around preserves continuity while genuine reboot triggers reset."""
    t_ns = 10_000_000_000
    u = ArduinoMillisUnwrapper()
    v1, r1 = u.update(UINT32_MOD - 256, t_ns)
    assert not r1
    # Advance by +512 ms across 2^32 boundary -> wraps to 256
    v2, r2 = u.update(256, t_ns + 512_000_000)
    assert not r2
    assert v2 - v1 == 512

    # Genuine Arduino reboot from 100_000 ms back to 50 ms -> reset detected!
    u2 = ArduinoMillisUnwrapper()
    u2.update(100_000, t_ns)
    _, r_boot = u2.update(50, t_ns + 200_000_000)
    assert r_boot is True


@pytest.mark.parametrize("ts_s", [0.2, 1.0, 10.0, 60.0, 3600.0])
def test_c07_scheduler_zero_cumulative_drift_across_ts_range(ts_s: float) -> None:
    """PROTO-14/15: SamplingScheduler exhibits exact zero cumulative drift over 10,000 intervals."""
    t0_ns = 1_000_000_000_000
    t0_utc = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
    sched = SamplingScheduler(ts_s, t0_ns, t0_utc)
    expected_ns = t0_ns + int(round(10_000 * ts_s * 1_000_000_000))
    assert sched.boundary_ns(10_000) == expected_ns

    # Exact boundary sample at t_1 belongs to interval 1 (t_0, t_1]
    assert sched.add_sample(_mk_sample(1, ts_s, 5.0, 90.0, t0_ns=t0_ns)) is True
    # Pre-start sample at t_0 is rejected as pre-start
    assert sched.add_sample(_mk_sample(2, 0.0, 5.0, 90.0, t0_ns=t0_ns)) is False
    assert sched.pre_start_samples_count == 1


def test_c07_lut_snapshot_and_interval_mean_match_independent_reference() -> None:
    """PROTO-15..19: SNAPSHOT, INTERVAL_MEAN, circular wrap, calm, invalid, missing & late samples match reference."""
    t0_ns = 10_000_000_000
    t0_utc = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)

    # 1. INTERVAL_MEAN mode over Ts = 10.0 s with wrap-around directions [355, 358, 2, 5] -> exact 0.0°
    speeds = [4.0, 6.0, 8.0, 10.0]
    dirs = [355.0, 358.0, 2.0, 5.0]
    sched = SamplingScheduler(10.0, t0_ns, t0_utc)
    rec = PeriodLookupRecorder("S_REF_MEAN", SamplingMode.INTERVAL_MEAN, DataSourceType.HARDWARE)

    for k, (sp, dr) in enumerate(zip(speeds, dirs), start=1):
        assert sched.add_sample(_mk_sample(k, k * 2.0, sp, dr, t0_ns=t0_ns)) is True
    assert sched.add_sample(_mk_sample(5, 9.5, None, None, valid=False, t0_ns=t0_ns)) is True
    # Interval 2: (10, 20] empty -> MISSING
    # Interval 3: (20, 30] exact boundary calm 0.0 m/s
    assert sched.add_sample(
        _mk_sample(6, 30.0, 0.0, 123.0, valid=True, qcode=QualityCode.CALM, t0_ns=t0_ns)
    ) is True

    intervals = sched.advance_to(t0_ns + int(30.5 * 1e9))
    rows = [rec.build_row(iv) for iv in intervals]
    assert len(rows) == 3

    r1 = rows[0]
    assert r1.sample_index == 1
    assert r1.quality_code == QualityCode.PARTIAL_VALID
    assert r1.n_received == 5 and r1.n_valid == 4 and r1.n_invalid == 1
    assert r1.wind_speed_mps == pytest.approx(sum(speeds) / len(speeds), abs=1e-6)
    ref_dir = _independent_circular_mean_deg(dirs)
    assert ref_dir is not None and r1.wind_dir_corrected_deg is not None
    ang_err = min(abs(r1.wind_dir_corrected_deg - ref_dir), 360.0 - abs(r1.wind_dir_corrected_deg - ref_dir))
    assert ang_err < 1e-4

    # Interval 2 -> MISSING (never turned into 0.0!)
    r2 = rows[1]
    assert r2.quality_code == QualityCode.MISSING and not r2.is_valid and r2.wind_speed_mps is None

    # Interval 3 -> CALM at exact boundary t=30.0
    r3 = rows[2]
    assert r3.sample_index == 3 and r3.quality_code == QualityCode.CALM and r3.wind_speed_mps == pytest.approx(0.0)

    # Late sample for already-closed interval 1 rejected
    assert sched.add_sample(_mk_sample(99, 5.0, 49.0, 180.0, t0_ns=t0_ns)) is False
    assert sched.late_samples_count == 1

    # 2. SNAPSHOT mode picks latest valid sample in interval
    sched_s = SamplingScheduler(1.0, t0_ns, t0_utc)
    rec_s = PeriodLookupRecorder("S_REF_SNAP", SamplingMode.SNAPSHOT, DataSourceType.HARDWARE)
    sched_s.add_sample(_mk_sample(1, 0.2, 3.0, 90.0, t0_ns=t0_ns))
    sched_s.add_sample(_mk_sample(2, 0.8, 7.5, 270.0, t0_ns=t0_ns))
    s_rows = [rec_s.build_row(iv) for iv in sched_s.advance_to(t0_ns + int(1.1 * 1e9))]
    assert len(s_rows) == 1
    assert s_rows[0].wind_speed_mps == pytest.approx(7.5)
    assert s_rows[0].wind_dir_corrected_deg == pytest.approx(270.0)
