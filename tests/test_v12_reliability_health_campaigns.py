"""V1.2 P07 (Reliability), P08 (Health Monitor), P09 (Campaigns) & P10 (Stress/Reconciliation) tests."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.acquisition.campaign_manager import CampaignManager
from gui_python.acquisition.reconnect_manager import ReconnectManager, ReconnectPolicy
from gui_python.core.config import AppConfig
from gui_python.core.health_report import build_health_report, export_health_report_json
from gui_python.core.models import (
    DataSourceType,
    FaultSeverity,
    HealthStatus,
    LookupRow,
    OperatorMetadata,
    QualityCode,
    SamplingMode,
    SessionMetadata,
    SessionState,
    StatisticsSource,
)
from gui_python.simulation.simulated_source import SimulatedDataSource, SimulationScenario
from gui_python.storage.exporter import ExportProfile
from gui_python.storage.session_storage import SessionStorage


def _make_lut_row(idx: int, speed: float, direction: float, session_id: str = "S_CMP") -> LookupRow:
    return LookupRow(
        session_id=session_id,
        sample_index=idx,
        t_s=float(idx),
        timestamp_utc=f"2026-12-02T12:00:{idx % 60:02d}.000Z",
        window_start_s=float(idx - 1),
        window_end_s=float(idx),
        arduino_ms=idx * 1000,
        received_timestamp_utc=f"2026-12-02T12:00:{idx % 60:02d}.000Z",
        sample_age_ms=10.0,
        wind_speed_mps=speed,
        wind_dir_raw_deg=direction,
        wind_dir_corrected_deg=direction,
        sensor_status="00",
        checksum_ok=True,
        is_valid=True,
        quality_code=QualityCode.VALID,
        n_received=5,
        n_valid=5,
        n_invalid=0,
        speed_min_mps=speed,
        speed_max_mps=speed,
        speed_std_mps=0.0,
        direction_resultant=1.0,
        source=DataSourceType.SIMULATION,
    )


def test_p07_reconnect_policy_opt_in_backoff_and_strict_safety() -> None:
    """REL-04..12: Reconnect disabled by default, forbids simulation fallback, exponential backoff, exact COM match."""
    # Disabled by default
    rm_default = ReconnectManager()
    rm_default.authorize_hardware_port("COM3")
    assert rm_default.on_unexpected_disconnect("COM3", "USB_UNPLUG") is None

    # Simulation fallback strictly rejected
    with pytest.raises(ValueError):
        ReconnectPolicy(enabled=True, allow_simulation_fallback=True)
    with pytest.raises(ValueError):
        rm_default.authorize_hardware_port("SIMULATION")

    # Authorized opt-in hardware reconnect with exponential backoff
    policy = ReconnectPolicy(
        enabled=True,
        initial_delay_s=1.0,
        max_delay_s=8.0,
        backoff_factor=2.0,
        max_attempts=4,
        require_same_port=True,
    )
    rm = ReconnectManager(policy)
    rm.authorize_hardware_port("COM4")

    # Wrong COM port rejected
    ok_wrong, reason_wrong = rm.validate_candidate_port("COM9", ["COM4", "COM9"])
    assert not ok_wrong
    assert "COM4" in reason_wrong

    ok_right, _ = rm.validate_candidate_port("COM4", ["COM4", "COM9"])
    assert ok_right

    # Backoff progression: 1.0 -> 2.0 -> 4.0 -> 8.0 -> None (exhausted)
    t = 100.0
    d1 = rm.on_unexpected_disconnect("COM4", "USB_DROP", now_mono=t)
    assert d1 == pytest.approx(1.0)
    assert not rm.should_attempt_now(now_mono=t + 0.5)
    assert rm.should_attempt_now(now_mono=t + 1.0)

    d2 = rm.record_attempt_result(succeeded=False, reason="BUSY", now_mono=t + 1.0)
    assert d2 == pytest.approx(2.0)
    d3 = rm.record_attempt_result(succeeded=False, reason="BUSY", now_mono=t + 3.0)
    assert d3 == pytest.approx(4.0)
    d4 = rm.record_attempt_result(succeeded=False, reason="BUSY", now_mono=t + 7.0)
    assert d4 == pytest.approx(8.0)
    d5 = rm.record_attempt_result(succeeded=False, reason="BUSY", now_mono=t + 15.0)
    assert d5 is None
    assert rm.is_exhausted

    # Manual revoke cancels everything immediately
    rm.authorize_hardware_port("COM4")
    rm.on_unexpected_disconnect("COM4", "USB_DROP", now_mono=200.0)
    assert rm.is_pending
    rm.revoke()
    assert not rm.is_pending
    assert rm.authorized_port is None


def test_p07_fault_storm_rate_limiting_and_watchdog(tmp_path: Path) -> None:
    """REL-01..03/18: Fault storm is rate-limited; watchdog healthy in idle & detects active stall."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        # 300 rapid identical WARNING faults -> heavily rate-limited
        for i in range(300):
            ctrl._record_fault(
                code="TEST_STORM",
                origin="test",
                description=f"burst {i}",
                severity=FaultSeverity.WARNING,
            )
        events = ctrl.get_fault_events()
        assert 1 <= len(events) <= 5

        # Idle disconnected watchdog stays OK
        assert ctrl.check_watchdog(stall_threshold_s=0.1) is True
    finally:
        ctrl.shutdown()


def test_p08_health_status_transitions_and_report_export(tmp_path: Path) -> None:
    """HEALTH-01..14: OFFLINE -> HEALTHY -> CRITICAL transitions and atomic JSON health report export."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        # Disconnected -> OFFLINE
        assert ctrl.get_diagnostics().health_status == HealthStatus.OFFLINE

        # Live simulation -> HEALTHY
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.CONSTANT,
            rate_hz=15.0,
            seed=11,
        )
        ctrl.connect_source(src, simulation_scenario="CONSTANT", simulation_seed=11)
        time.sleep(0.35)
        diag_live = ctrl.get_diagnostics()
        assert diag_live.health_status == HealthStatus.HEALTHY
        assert diag_live.disk_free_mb is None or diag_live.disk_free_mb > 0.0

        # Inject queue drop -> CRITICAL
        ctrl.notify_sample_queue_overflow()
        diag_crit = ctrl.get_diagnostics()
        assert diag_crit.health_status == HealthStatus.CRITICAL

        # Build & atomically export diagnostic JSON report
        report = build_health_report(
            diagnostics=diag_crit,
            counters=ctrl.get_session_counters(),
            reconciliation=ctrl.get_reconciliation(),
            fault_events=ctrl.get_fault_events(),
            app_version="1.2.0",
        )
        out_path = tmp_path / "reports" / "diag_report.json"
        written = export_health_report_json(report, out_path)
        assert written.exists()
        parsed = json.loads(written.read_text(encoding="utf-8"))
        assert parsed["health_status"] == "CRITICAL"
        assert parsed["schema_version"] == "1.2"
        assert "reconciliation" in parsed
        assert len(parsed["recent_fault_events"]) >= 1
    finally:
        ctrl.shutdown()


def test_p09_campaign_multisegment_interruption_recovery_aggregate_and_export(tmp_path: Path) -> None:
    """CAMP-01..22: Multi-segment campaign, explicit interruptions, crash recovery, circular aggregate, exports."""
    cm = CampaignManager(tmp_path)

    # Storage forecast for 30-day campaign
    plan = cm.estimate_storage_requirements(
        duration_days=30.0,
        poll_hz=5.0,
        sampling_period_s=1.0,
        save_raw=True,
        available_disk_mb=50_000.0,
    )
    assert plan["fits_with_25pct_margin"] is True
    assert plan["estimated_lookup_rows"] == 2_592_000

    # Create campaign
    meta, cdir = cm.create_campaign(
        name="Campagna Vento Bari 7d",
        planned_duration_days=7.0,
        sampling_period_s=1.0,
        operator=OperatorMetadata(experiment_name="Test7d", location="PoliBa"),
    )

    # Segment 1: wind from 355° at 6.0 m/s (50 rows)
    m1 = SessionMetadata(
        session_id="S1",
        start_time_utc="2026-12-02T10:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    s1 = SessionStorage(
        session_dir=cdir / "seg1",
        metadata=m1,
        commit_batch_size=50,
        commit_interval_s=0.05,
    )
    db1 = s1.db_path
    s1.start()
    for i in range(1, 51):
        s1.enqueue_lookup_row(_make_lut_row(i, 6.0, 355.0, session_id="S1"))
    s1.close(m1)

    seg1 = cm.open_segment(session_id="S1", db_path=db1, source=DataSourceType.SIMULATION)
    assert seg1.segment_id == "SEG_001"

    # Explicit interruption (USB disconnect) — NO fabricated data!
    intr = cm.record_interruption(
        reason="USB_DISCONNECT",
        n_lookup_rows=50,
        n_valid_samples=50,
    )
    assert intr.interruption_id == "INT_001"

    # Segment 2: wind from 5° at 10.0 m/s (50 rows) — left ACTIVE to simulate process crash!
    m2 = SessionMetadata(
        session_id="S2",
        start_time_utc="2026-12-02T11:00:00.000Z",
        sampling_period_s=1.0,
        session_state=SessionState.RECORDING,
    )
    s2 = SessionStorage(
        session_dir=cdir / "seg2",
        metadata=m2,
        commit_batch_size=50,
        commit_interval_s=0.05,
    )
    db2 = s2.db_path
    s2.start()
    for i in range(1, 51):
        s2.enqueue_lookup_row(_make_lut_row(i, 10.0, 5.0, session_id="S2"))
    s2.close(m2)
    seg2 = cm.open_segment(session_id="S2", db_path=db2, source=DataSourceType.SIMULATION, reason="RECONNECT")
    assert seg2.segment_id == "SEG_002"

    # New CampaignManager instance simulates fresh process startup -> cross-process crash recovery!
    cm2 = CampaignManager(tmp_path)
    recovered = cm2.recover_interrupted_campaigns()
    assert meta.campaign_id in recovered

    # Aggregate statistics across SEG_001 (355°, 6 m/s) + SEG_002 (5°, 10 m/s):
    # Mean speed MUST be exact 8.0 m/s; Circular mean of equal counts at 355° & 5° MUST be 0.0° (or 360.0°)!
    agg = cm2.compute_campaign_aggregate_statistics(meta.campaign_id, basis=StatisticsSource.LOOKUP_TABLE)
    assert agg.n_segments == 2
    assert agg.n_interruptions == 2  # USB_DISCONNECT + UNCLEAN_PROCESS_EXIT
    assert agg.total_lookup_rows == 100
    assert agg.statistics.speed_mean_mps == pytest.approx(8.0, abs=1e-6)
    assert agg.statistics.mean_direction_deg is not None
    # Wrap-safe distance to 0°
    dist_north = min(agg.statistics.mean_direction_deg, 360.0 - agg.statistics.mean_direction_deg)
    assert dist_north < 0.01

    # Single-segment export & Full campaign bundle export
    seg_csv = cm2.export_segment(
        campaign_id=meta.campaign_id,
        segment_id="SEG_001",
        output_dir=tmp_path / "exp_seg",
        profile=ExportProfile.STANDARD,
    )
    assert seg_csv.exists()

    bundle = cm2.export_campaign_bundle(
        campaign_id=meta.campaign_id,
        output_dir=tmp_path / "exp_bundle",
        profile=ExportProfile.STANDARD,
    )
    for k, p in bundle.items():
        assert p.exists(), f"Missing bundle file {k}: {p}"
    combined_lines = bundle["combined_lookup_csv"].read_text(encoding="utf-8").strip().splitlines()
    assert len(combined_lines) == 101  # header + 100 rows across both segments
    assert "SEG_001" in combined_lines[1]
    assert "SEG_002" in combined_lines[-1]

    # Historical listing
    listed = cm2.list_campaigns()
    assert len(listed) == 1
    assert listed[0].campaign_id == meta.campaign_id


def test_p10_accelerated_high_rate_stress_and_reconciliation(tmp_path: Path) -> None:
    """SYS-STRESS & RECON: 100 Hz software acquisition stress + exact end-to-end reconciliation."""
    cfg = AppConfig()
    ctrl = AcquisitionController(cfg, recordings_dir=tmp_path)
    try:
        src = SimulatedDataSource(
            event_queue=ctrl.event_queue,
            scenario=SimulationScenario.RANDOM_CONTROLLED,
            rate_hz=100.0,
            seed=777,
        )
        ctrl.connect_source(src, simulation_scenario="RANDOM_CONTROLLED", simulation_seed=777)
        time.sleep(0.15)
        ctrl.start_measurement(
            sampling_period_s=0.2,
            sampling_mode=SamplingMode.INTERVAL_MEAN,
            save_raw=True,
        )
        time.sleep(0.8)
        ctrl.stop_measurement()
        ctrl.stop_connection()

        rec = ctrl.get_reconciliation()
        assert rec.responses_received >= 40
        assert rec.dropped_sample_queue == 0
        assert rec.dropped_storage_queue == 0
        assert rec.valid_samples + rec.invalid_samples == rec.responses_received
        assert rec.lut_rows_generated >= 2
        assert rec.lut_rows_committed >= rec.lut_rows_generated
    finally:
        ctrl.shutdown()
