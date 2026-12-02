"""Comprehensive verification suite for V1.1 Responsive Desktop Architecture & Design System.

Covers:
- Group A (SCREEN-01..06): ScreenMetrics (physical vs logical, DPR, available area, screen change)
- Group B (PROFILE-01..10): 5 Responsive profiles, vertical constraints, hysteresis, below-min fallback
- Group C (DESIGN-01..07): Centralized DesignTokens, QSS cache, pt fonts, zero widget duplication
- Group D (WIDGET-01..12): All 7 widgets + QStatusBar, compass 4 areas, plot t>=0, LUT/Stats/Diag
- Group E (PREF-01..07): Window/per-profile splitter persistence, legacy/corrupt JSON, Hardware startup
- Group F (PERF-01..10): Resize stress, 5-profile cycling, zero QWidget leak, zero signal duplication,
  zero sample loss during recording + profile transitions, zero QSS churn inside same profile
- 32-Configuration Resolution x DPI Matrix (8 reference resolutions x 4 DPI levels: 100/125/150/200%)
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QBoxLayout, QWidget

from gui_python.core.config import AppConfig
from gui_python.core.preferences import GuiPreferences
from gui_python.gui.design_system import (
    BREAKPOINT_HYSTERESIS_DIP,
    DESIGN_TOKENS_BY_PROFILE,
    HEIGHT_BREAKPOINTS_DIP,
    MIN_VIEWPORT_HEIGHT_DIP,
    MIN_VIEWPORT_WIDTH_DIP,
    PROFILE_ORDER,
    WIDTH_BREAKPOINTS_DIP,
    LayoutProfile,
    ScreenMetrics,
    get_design_tokens,
    select_layout_profile,
)
from gui_python.gui.main_window import MainWindow
from gui_python.gui.theme import build_stylesheet
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    QualityCode,
    SamplingMode,
    WindSample,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def _create_window(
    qapp,
    tmp_path: Path,
    *,
    prefs_path: Path | None = None,
    auto_simulate: bool = False,
) -> MainWindow:
    cfg = AppConfig()
    cfg.storage.recordings_dir = str(tmp_path / "recordings")
    cfg.storage.database_filename = "ft702lt_rda_test.db"
    win = MainWindow(
        config=cfg,
        recordings_dir=tmp_path / "recordings",
        preferences_path=prefs_path or (tmp_path / "gui_prefs.json"),
        auto_simulate=auto_simulate,
    )
    win.show()
    qapp.processEvents()
    return win


def _close_window(qapp, win: MainWindow) -> None:
    win.close()
    qapp.processEvents()
    win.deleteLater()
    qapp.processEvents()


def _mapped_rect(widget: QWidget, ancestor: QWidget) -> QRect:
    top_left = widget.mapTo(ancestor, QPoint(0, 0))
    return QRect(top_left, widget.size())


def _assert_no_overlap(widgets: Iterable[QWidget], ancestor: QWidget) -> None:
    rects: list[tuple[str, QRect]] = []
    for w in widgets:
        if not w.isVisible() or w.width() <= 0 or w.height() <= 0:
            continue
        rects.append((w.objectName() or w.__class__.__name__, _mapped_rect(w, ancestor)))
    for i in range(len(rects)):
        name_a, ra = rects[i]
        for j in range(i + 1, len(rects)):
            name_b, rb = rects[j]
            inter = ra.intersected(rb)
            assert inter.isEmpty() or inter.width() <= 1 or inter.height() <= 1, (
                f"Overlap detected between {name_a} ({ra}) and {name_b} ({rb}) -> {inter}"
            )


def _make_sample(idx: int, elapsed_s: float, speed: float, direction: float) -> WindSample:
    return WindSample(
        sample_index=idx,
        timestamp_pc_iso="2026-12-02T12:00:00+00:00",
        timestamp_monotonic_s=1000.0 + elapsed_s,
        elapsed_s=elapsed_s,
        arduino_millis=int(elapsed_s * 1000),
        speed_mps=speed,
        direction_raw_deg=int(round(direction)) % 360,
        direction_corrected_deg=direction % 360.0,
        sensor_status_code=0,
        checksum_valid=True,
        quality=QualityCode.VALID,
        source_type=DataSourceType.SIMULATED,
    )


class _MockQScreen:
    """Minimal QScreen test double for verifying ScreenMetrics without physical multi-monitor."""

    def __init__(
        self,
        name: str,
        logical_w: int,
        logical_h: int,
        avail_w: int,
        avail_h: int,
        dpr: float,
        dpi: float,
    ) -> None:
        self._name = name
        self._geom = QRect(0, 0, logical_w, logical_h)
        self._avail = QRect(0, 0, avail_w, avail_h)
        self._dpr = dpr
        self._dpi = dpi

    def name(self) -> str:
        return self._name

    def geometry(self) -> QRect:
        return self._geom

    def availableGeometry(self) -> QRect:  # noqa: N802
        return self._avail

    def devicePixelRatio(self) -> float:  # noqa: N802
        return self._dpr

    def logicalDotsPerInch(self) -> float:  # noqa: N802
        return self._dpi


# =====================================================================
# GROUP A — SCREEN & VIEWPORT METRICS (SCREEN-01 .. SCREEN-06)
# =====================================================================


def test_screen_metrics_physical_logical_available_dpi_and_mock_screen_change(qapp, tmp_path: Path):
    """Covers SCREEN-01, SCREEN-02, SCREEN-03, SCREEN-04, SCREEN-05, SCREEN-06."""
    win = _create_window(qapp, tmp_path)
    try:
        # SCREEN-01: Active screen metrics populated with positive dimensions
        m = ScreenMetrics.from_widget(win)
        assert m.logical_width_dip > 0 and m.logical_height_dip > 0
        assert m.available_width_dip > 0 and m.available_height_dip > 0
        assert m.device_pixel_ratio >= 0.5
        assert m.logical_dpi > 0.0
        assert m.viewport_width_dip > 0 and m.viewport_height_dip > 0
        assert m.aspect_ratio > 0.0

        # SCREEN-02 & SCREEN-06: Physical vs logical DIP strictly distinguished across 100/125/150/200%
        # Never double-divide Qt logical coordinates by DPR!
        for dpr, log_w, log_h, expected_phys_w, expected_phys_h in (
            (1.0, 1920, 1080, 1920, 1080),
            (1.25, 1536, 864, 1920, 1080),
            (1.5, 1280, 720, 1920, 1080),
            (2.0, 1920, 1080, 3840, 2160),
        ):
            mock_scr = _MockQScreen(
                name=f"MOCK-{int(dpr * 100)}",
                logical_w=log_w,
                logical_h=log_h,
                avail_w=log_w,
                avail_h=log_h - 48,
                dpr=dpr,
                dpi=96.0 * dpr,
            )
            sm = ScreenMetrics.from_widget(win, screen_override=mock_scr)  # type: ignore[arg-type]
            assert sm.logical_width_dip == log_w
            assert sm.logical_height_dip == log_h
            assert sm.physical_width_px == expected_phys_w
            assert sm.physical_height_px == expected_phys_h
            # SCREEN-03: Available area strictly reflects taskbar exclusion
            assert sm.available_width_dip == log_w
            assert sm.available_height_dip == log_h - 48
            assert sm.scaling_percent == int(round(dpr * 100))

        # SCREEN-04: Resize detection updates viewport metrics accurately
        win.resize(1600, 900)
        win.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()
        m2 = win.responsive_controller.last_metrics
        assert m2.viewport_width_dip == win.contentsRect().width()
        assert m2.viewport_height_dip == win.contentsRect().height()

        # SCREEN-05: Mock screenChanged callback updates status bar DPI/scaling immediately
        mock_4k_200 = _MockQScreen("MOCK-4K-200", 1920, 1080, 1920, 1032, 2.0, 192.0)
        win._on_screen_changed(mock_4k_200)
        qapp.processEvents()
        assert win.responsive_controller.last_metrics.screen_name == "MOCK-4K-200"
        assert "200%" in win.status_dpi_lbl.text()
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP B — RESPONSIVE PROFILES & BREAKPOINTS (PROFILE-01 .. PROFILE-10)
# =====================================================================


@pytest.mark.parametrize(
    "width,height,expected",
    [
        # 8 reference resolutions @ 100% scaling
        (1280, 720, LayoutProfile.COMPACT),    # RES-01
        (1366, 768, LayoutProfile.COMPACT),    # RES-02
        (1440, 900, LayoutProfile.STANDARD),   # RES-03
        (1600, 900, LayoutProfile.STANDARD),   # RES-04
        (1920, 1080, LayoutProfile.FULL_HD),   # RES-05
        (1920, 1200, LayoutProfile.FULL_HD),   # RES-06
        (2560, 1440, LayoutProfile.EXTENDED),  # RES-07
        (3840, 2160, LayoutProfile.ULTRA),     # RES-08
        # Vertical constraints clamp wide-but-short windows conservatively (PROFILE-07)
        (2560, 700, LayoutProfile.COMPACT),
        (3840, 820, LayoutProfile.STANDARD),
        (3840, 950, LayoutProfile.FULL_HD),
        (3840, 1300, LayoutProfile.EXTENDED),
        # Narrow-but-tall windows also clamp conservatively
        (1200, 1440, LayoutProfile.COMPACT),
        (1500, 2160, LayoutProfile.STANDARD),
        # Below-minimum graceful fallback (PROFILE-10)
        (960, 600, LayoutProfile.COMPACT),
    ],
)
def test_profile_selection_breakpoints_and_vertical_constraints(
    width: int, height: int, expected: LayoutProfile
):
    """Covers PROFILE-01..07 and PROFILE-10."""
    assert select_layout_profile(width, height, current_profile=None) == expected


def test_profile_hysteresis_prevents_flicker_and_below_min_scroll_works(qapp, tmp_path: Path):
    """Covers PROFILE-08, PROFILE-09, PROFILE-10."""
    # PROFILE-09: Hysteresis around every single width breakpoint prevents oscillation
    for idx in range(1, len(PROFILE_ORDER)):
        lower = PROFILE_ORDER[idx - 1]
        upper = PROFILE_ORDER[idx]
        w_bp = WIDTH_BREAKPOINTS_DIP[upper]
        h_safe = HEIGHT_BREAKPOINTS_DIP[upper] + BREAKPOINT_HYSTERESIS_DIP + 100

        # Starting in `lower`: crossing just over w_bp (within hysteresis) MUST stay `lower`
        assert select_layout_profile(w_bp + 5, h_safe, current_profile=lower) == lower
        # Crossing w_bp + hysteresis MUST upgrade to `upper`
        assert (
            select_layout_profile(
                w_bp + BREAKPOINT_HYSTERESIS_DIP, h_safe, current_profile=lower
            )
            == upper
        )
        # Starting in `upper`: dipping slightly below w_bp (within hysteresis) MUST stay `upper`
        assert select_layout_profile(w_bp - 5, h_safe, current_profile=upper) == upper
        # Dipping below w_bp - hysteresis MUST downgrade to `lower`
        assert (
            select_layout_profile(
                w_bp - BREAKPOINT_HYSTERESIS_DIP - 1, h_safe, current_profile=upper
            )
            == lower
        )

    # PROFILE-08 & PROFILE-10: Continuous transitions across all 5 profiles + below-minimum fallback
    win = _create_window(qapp, tmp_path)
    try:
        sequence = [
            (1280, 720, LayoutProfile.COMPACT, "TABS"),
            (1600, 900, LayoutProfile.STANDARD, "TABS"),
            (1920, 1080, LayoutProfile.FULL_HD, "TABS"),
            (2560, 1440, LayoutProfile.EXTENDED, "LUT_AND_TABS"),
            (3840, 2160, LayoutProfile.ULTRA, "THREE_PANE"),
            (1920, 1080, LayoutProfile.FULL_HD, "TABS"),
            (960, 600, LayoutProfile.COMPACT, "TABS"),
        ]
        for w, h, expected_profile, expected_lower_mode in sequence:
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            qapp.processEvents()
            assert win.current_layout_profile == expected_profile
            assert win.responsive_controller.current_tokens.lower_layout_mode == expected_lower_mode
            assert expected_profile.value in win.status_profile_lbl.text()

        # Verify below-minimum marker activates at 960x600 and compass scroll remains usable
        assert win.responsive_controller.last_metrics.is_below_minimum is True
        assert "[RIDOTTO]" in win.status_profile_lbl.text()
        assert win.compass_scroll.isVisible()
        assert win.compass_scroll.widgetResizable() is True
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP C — DESIGN SYSTEM & TOKENS (DESIGN-01 .. DESIGN-07)
# =====================================================================


def test_design_tokens_qss_cache_pt_fonts_and_zero_widget_duplication(qapp, tmp_path: Path):
    """Covers DESIGN-01, DESIGN-02, DESIGN-03, DESIGN-04, DESIGN-05, DESIGN-06, DESIGN-07."""
    # DESIGN-01 & DESIGN-02 & DESIGN-03: Monotonic token scaling & pt-based fonts (no px font-size)
    prev_margin = 0
    prev_control_h = 0
    prev_row_h = 0
    for prof in PROFILE_ORDER:
        tok = get_design_tokens(prof)
        assert tok.outer_margin >= prev_margin
        assert tok.control_min_height >= prev_control_h
        assert tok.table_row_height >= prev_row_h
        prev_margin = tok.outer_margin
        prev_control_h = tok.control_min_height
        prev_row_h = tok.table_row_height

        qss1 = build_stylesheet(tok)
        qss2 = build_stylesheet(tok)
        # Cached identical string object per profile (DESIGN-04)
        assert qss1 is qss2
        assert f"font-size: {tok.base_font_pt}pt;" in qss1
        assert "font-size: " in qss1
        # Verify no hardcoded pixel font sizes in centralized QSS (pt only for DPI scaling)
        for line in qss1.splitlines():
            if "font-size:" in line:
                assert "pt;" in line and "px;" not in line, f"Non-pt font size in QSS: {line}"

    # DESIGN-05, DESIGN-06, DESIGN-07: Single-instance widgets preserved across all 5 profile transitions
    win = _create_window(qapp, tmp_path)
    try:
        initial_ids = {
            "connection": id(win.connection_panel),
            "measurement": id(win.measurement_panel),
            "plot": id(win.plot_widget),
            "compass": id(win.compass_widget),
            "lut": id(win.lookup_widget),
            "stats": id(win.statistics_panel),
            "diag": id(win.diagnostics_panel),
            "controller": id(win.controller),
        }
        initial_widget_count = len(win.findChildren(QWidget))

        for w, h, prof in (
            (1280, 720, LayoutProfile.COMPACT),
            (1600, 900, LayoutProfile.STANDARD),
            (1920, 1080, LayoutProfile.FULL_HD),
            (2560, 1440, LayoutProfile.EXTENDED),
            (3840, 2160, LayoutProfile.ULTRA),
            (1280, 720, LayoutProfile.COMPACT),
        ):
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            qapp.processEvents()
            tok = get_design_tokens(prof)

            # Margins & control heights reflect current DesignTokens (DESIGN-02 & DESIGN-06)
            m_left, m_top, _, _ = win._main_layout.getContentsMargins()
            assert m_left == tok.outer_margin and m_top == tok.outer_margin
            assert win.connection_panel.connect_btn.minimumHeight() >= tok.button_min_height
            assert win.measurement_panel.start_btn.minimumHeight() >= tok.button_min_height
            assert win.lookup_widget.table.verticalHeader().defaultSectionSize() == tok.table_row_height

            # Zero button clipping (DESIGN-05)
            for btn in (
                win.connection_panel.refresh_btn,
                win.connection_panel.connect_btn,
                win.connection_panel.stop_btn,
                win.measurement_panel.start_btn,
                win.measurement_panel.stop_btn,
                win.measurement_panel.reset_btn,
                win.plot_widget.live_btn,
            ):
                tw = btn.fontMetrics().horizontalAdvance(btn.text())
                assert btn.width() >= tw, f"{prof.value}: button '{btn.text()}' clipped ({btn.width()} < {tw})"

            # Exact same Python widget/controller instances (DESIGN-07)
            assert id(win.connection_panel) == initial_ids["connection"]
            assert id(win.measurement_panel) == initial_ids["measurement"]
            assert id(win.plot_widget) == initial_ids["plot"]
            assert id(win.compass_widget) == initial_ids["compass"]
            assert id(win.lookup_widget) == initial_ids["lut"]
            assert id(win.statistics_panel) == initial_ids["stats"]
            assert id(win.diagnostics_panel) == initial_ids["diag"]
            assert id(win.controller) == initial_ids["controller"]

        assert len(win.findChildren(QWidget)) == initial_widget_count
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP D — RESPONSIVE WIDGETS (WIDGET-01 .. WIDGET-12)
# =====================================================================


@pytest.mark.parametrize(
    "width,height,expected_profile",
    [
        (1280, 720, LayoutProfile.COMPACT),
        (1600, 900, LayoutProfile.STANDARD),
        (1920, 1080, LayoutProfile.FULL_HD),
        (2560, 1440, LayoutProfile.EXTENDED),
        (3840, 2160, LayoutProfile.ULTRA),
    ],
)
def test_all_widgets_responsive_adaptation_across_five_profiles(
    qapp, tmp_path: Path, width: int, height: int, expected_profile: LayoutProfile
):
    """Covers WIDGET-01 through WIDGET-12 across all 5 responsive profiles."""
    win = _create_window(qapp, tmp_path)
    try:
        win.resize(width, height)
        win.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()
        assert win.current_layout_profile == expected_profile
        tok = get_design_tokens(expected_profile)

        # WIDGET-01, WIDGET-02, WIDGET-12: ConnectionPanel, MeasurementPanel, StatusBar visible & non-overlapping
        assert win.connection_panel.isVisible()
        assert win.measurement_panel.isVisible()
        assert win.status_bar.isVisible()
        assert expected_profile.value in win.status_profile_lbl.text()
        assert "HARDWARE" in win.status_source_lbl.text()

        # WIDGET-03, WIDGET-10: WindSpeedPlotWidget readable, X>=0, Y>=0
        x_min, x_max = win.plot_widget.get_x_range()
        y_min, y_max = win.plot_widget.get_y_range()
        assert x_min >= 0.0 and x_max > x_min
        assert y_min >= 0.0 and y_max > y_min

        # WIDGET-04, WIDGET-08, WIDGET-09: WindCompassWidget 4 areas in strict vertical order,
        # Offset & Reference strictly below dial, dial circularity preserved
        r_hdr = _mapped_rect(win.compass_widget.header_area, win.compass_widget)
        r_dial = _mapped_rect(win.compass_widget.dial, win.compass_widget)
        r_readout = _mapped_rect(win.compass_widget.readout_area, win.compass_widget)
        r_ctrl = _mapped_rect(win.compass_widget.config_area, win.compass_widget)
        assert r_hdr.bottom() <= r_dial.top() + 1
        assert r_dial.bottom() <= r_readout.top() + 1
        assert r_readout.bottom() <= r_ctrl.top() + 1
        _assert_no_overlap(
            [
                win.compass_widget.header_area,
                win.compass_widget.dial,
                win.compass_widget.readout_area,
                win.compass_widget.config_area,
            ],
            win.compass_widget,
        )
        assert r_dial.width() >= tok.compass_min_diameter
        assert r_dial.height() >= tok.compass_min_diameter

        # WIDGET-05, WIDGET-06, WIDGET-07: LookupTable, StatisticsPanel, DiagnosticsPanel layout
        assert win.lookup_widget.table.verticalHeader().defaultSectionSize() == tok.table_row_height
        expected_stats_dir = (
            QBoxLayout.Direction.LeftToRight
            if tok.statistics_side_by_side
            else QBoxLayout.Direction.TopToBottom
        )
        assert win.statistics_panel._cards_layout.direction() == expected_stats_dir

        if expected_profile == LayoutProfile.ULTRA:
            assert not win.tabs.isVisible()
            assert win.lower_splitter.isVisible()
            assert win.lookup_widget.isVisible()
            assert win.statistics_panel.isVisible()
            assert win.diagnostics_panel.isVisible()
            _assert_no_overlap(
                [win.lookup_widget, win.statistics_panel, win.diagnostics_panel],
                win,
            )
        elif expected_profile == LayoutProfile.EXTENDED:
            assert win.lower_splitter.isVisible()
            assert win.lookup_widget.isVisible()
            assert win.tabs.isVisible()
            # Only the active tab inside win.tabs may be visible (no tab page overlap!)
            assert win.tabs.currentWidget().isVisible()
            for i in range(win.tabs.count()):
                if i != win.tabs.currentIndex():
                    assert not win.tabs.widget(i).isVisible()
            _assert_no_overlap([win.lookup_widget, win.tabs], win)
        else:
            assert not win.lower_splitter.isVisible()
            assert win.tabs.isVisible()
            assert win._lower_layout.indexOf(win.tabs) >= 0
            # Only the active tab inside win.tabs may be visible (no tab page overlap!)
            assert win.tabs.currentWidget().isVisible()
            for i in range(win.tabs.count()):
                if i != win.tabs.currentIndex():
                    assert not win.tabs.widget(i).isVisible()
            _assert_no_overlap([win.measurement_panel, win.tabs], win)

        # WIDGET-11: Scroll areas configured for accessible fallback
        assert win.compass_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    finally:
        _close_window(qapp, win)


# =====================================================================
# GROUP E — PREFERENCES & STATE PERSISTENCE (PREF-01 .. PREF-07)
# =====================================================================


def test_preferences_per_profile_splitters_legacy_corrupt_and_hardware_startup(qapp, tmp_path: Path):
    """Covers PREF-01, PREF-02, PREF-03, PREF-04, PREF-05, PREF-06, PREF-07."""
    # PREF-03: Backward compatibility with legacy V1.1 pre-RDA preferences JSON
    legacy_path = tmp_path / "legacy_prefs.json"
    legacy_path.write_text(
        json.dumps(
            {
                "window_width": 1440,
                "window_height": 900,
                "window_maximized": False,
                "v_splitter_sizes": [500, 320],
                "h_splitter_sizes": [960, 420],
                "plot_window_s": 120,
                "manual_max_speed_mps": 35.0,
                "autoscale_y": True,
                "show_direction_plot": True,
            }
        ),
        encoding="utf-8",
    )
    loaded_legacy = GuiPreferences.load(legacy_path)
    assert loaded_legacy.window_width == 1440
    assert loaded_legacy.manual_max_speed_mps == 35.0
    assert loaded_legacy.autoscale_y is True
    assert loaded_legacy.profile_splitter_ratios == {}

    # PREF-04: Corrupt JSON recovers safely to defaults without crashing
    corrupt_path = tmp_path / "corrupt_prefs.json"
    corrupt_path.write_text("{not valid json!!!", encoding="utf-8")
    loaded_corrupt = GuiPreferences.load(corrupt_path)
    assert loaded_corrupt.window_width == 1320
    assert loaded_corrupt.manual_max_speed_mps == 20.0

    # PREF-05: Extreme/incompatible ratios clamped safely (monitor change safety)
    prefs = GuiPreferences()
    prefs.set_splitter_ratios("FULL_HD", "h", [99999, 1])  # Extreme skew
    clamped = prefs.get_splitter_ratios("FULL_HD", "h", (0.73, 0.27))
    assert sum(clamped) == pytest.approx(1.0, abs=1e-4)
    assert all(0.15 <= r <= 0.85 for r in clamped)

    # PREF-01, PREF-02, PREF-06, PREF-07: Save & restore geometry, per-profile splitters,
    # speed scale, NEVER persisting fixed profile or simulation startup
    prefs_file = tmp_path / "roundtrip_prefs.json"
    win1 = _create_window(qapp, tmp_path, prefs_path=prefs_file)
    try:
        win1.resize(1920, 1080)
        win1.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()
        win1.plot_widget.set_max_speed(42.5)
        win1.plot_widget.set_autoscale_y(False)
        win1.h_splitter.setSizes([1350, 500])
        qapp.processEvents()
        assert win1.save_gui_preferences() is True
    finally:
        _close_window(qapp, win1)

    raw_saved = json.loads(prefs_file.read_text(encoding="utf-8"))
    # Ensure we NEVER persist a fixed profile or startup simulation mode
    assert "startup_mode" not in raw_saved
    assert "layout_profile" not in raw_saved
    assert "FULL_HD" in raw_saved.get("profile_splitter_ratios", {})

    win2 = _create_window(qapp, tmp_path, prefs_path=prefs_file)
    try:
        # PREF-06: Speed scale restored
        assert win2.plot_widget.manual_max_speed_mps == pytest.approx(42.5, abs=1e-6)
        assert win2.plot_widget.autoscale_y is False
        # PREF-07: Always starts in Hardware disconnected mode
        assert win2.connection_panel.mode_combo.currentData() == "HARDWARE"
        assert win2.controller.app_state.connection_state == ConnectionState.DISCONNECTED
    finally:
        _close_window(qapp, win2)


# =====================================================================
# GROUP F — PERFORMANCE & STABILITY (PERF-01 .. PERF-10)
# =====================================================================


def test_responsive_performance_zero_churn_zero_signal_dup_and_live_recording(qapp, tmp_path: Path):
    """Covers PERF-01 through PERF-10."""
    win = _create_window(qapp, tmp_path)
    try:
        # PERF-05: Zero QWidget count leak across heavy multi-profile cycling
        win.resize(1280, 720)
        win.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()
        baseline_widgets = len(win.findChildren(QWidget))

        # PERF-06: Signal duplication check — connect counter to measurement_panel signal
        offset_events: list[float] = []
        win.compass_widget.offset_changed.connect(offset_events.append)

        # PERF-01 & PERF-02 & PERF-09: Rapid 5-profile cycling + measure apply duration
        cycle = [
            (1280, 720),
            (1600, 900),
            (1920, 1080),
            (2560, 1440),
            (3840, 2160),
            (1920, 1080),
            (1280, 720),
        ]
        apply_durations_ms: list[float] = []
        for _ in range(2):
            for w, h in cycle:
                win.resize(w, h)
                changed = win.flush_responsive_layout(use_hysteresis=False)
                qapp.processEvents()
                if changed:
                    apply_durations_ms.append(win.responsive_controller.last_apply_ms)

        assert len(apply_durations_ms) >= 10
        assert max(apply_durations_ms) < 500.0  # Generous CI guard; typical is < 35 ms
        assert len(win.findChildren(QWidget)) == baseline_widgets

        # Emit offset once after 14 profile switches — MUST fire exactly once (PERF-06)
        win.compass_widget.offset_spin.setValue(15.0)
        qapp.processEvents()
        assert len(offset_events) == 1

        # PERF-10: Zero QSS/layout churn when resizing inside the SAME profile
        win.resize(1920, 1080)
        win.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()
        qss_before = win.qss_apply_count
        applies_before = win.responsive_controller.apply_count

        for w, h in ((1940, 1080), (1980, 1100), (2050, 1120), (1900, 1050)):
            win.resize(w, h)
            changed = win.flush_responsive_layout(use_hysteresis=True)
            qapp.processEvents()
            assert changed is False

        assert win.qss_apply_count == qss_before
        assert win.responsive_controller.apply_count == applies_before

        # PERF-07 & PERF-08: Active simulated acquisition + recording with live profile changes
        # MUST NOT lose samples or break LUT / SQLite session
        win._connect_simulation("CONSTANT", 10.0, 42)
        t_wait = time.monotonic() + 2.5
        while (
            time.monotonic() < t_wait
            and win.controller.app_state.connection_state != ConnectionState.LIVE
        ):
            qapp.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value, True)
        # Transition across all 5 profiles WHILE actively recording!
        for w, h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160), (1600, 900)):
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            for _ in range(7):
                qapp.processEvents()
                win._refresh_ui()
                time.sleep(0.035)

        win._stop_measurement()
        qapp.processEvents()
        win._stop_connection()
        qapp.processEvents()

        db_path = win.controller.session_manager.current_db_path
        assert db_path is not None and db_path.exists()
        with sqlite3.connect(db_path) as conn:
            lut_indices = [
                r[0]
                for r in conn.execute(
                    "SELECT sample_index FROM lookup_rows ORDER BY sample_index"
                ).fetchall()
            ]
            raw_count = int(conn.execute("SELECT COUNT(*) FROM raw_samples").fetchone()[0])
        assert len(lut_indices) >= 3
        assert raw_count >= 5
        # Sample indices strictly sequential without gaps
        assert lut_indices == list(range(lut_indices[0], lut_indices[0] + len(lut_indices)))
    finally:
        _close_window(qapp, win)


# =====================================================================
# 32-CONFIGURATION RESOLUTION x DPI MATRIX (8 RESOLUTIONS x 4 DPI)
# =====================================================================

REFERENCE_RESOLUTIONS: list[tuple[str, int, int]] = [
    ("RES-01", 1280, 720),
    ("RES-02", 1366, 768),
    ("RES-03", 1440, 900),
    ("RES-04", 1600, 900),
    ("RES-05", 1920, 1080),
    ("RES-06", 1920, 1200),
    ("RES-07", 2560, 1440),
    ("RES-08", 3840, 2160),
]

DPI_SCALES: list[float] = [1.0, 1.25, 1.5, 2.0]

MATRIX_32_CASES: list[tuple[str, int, int, float]] = [
    (res_id, pw, ph, dpr)
    for (res_id, pw, ph) in REFERENCE_RESOLUTIONS
    for dpr in DPI_SCALES
]


@pytest.mark.parametrize("res_id,phys_w,phys_h,dpr", MATRIX_32_CASES)
def test_matrix_32_resolution_dpi_headless_geometry(
    qapp, tmp_path: Path, res_id: str, phys_w: int, phys_h: int, dpr: float
):
    """Headless geometric validation of all 32 (Resolution x DPI) logical viewports.

    NOTE: This verifies Qt logical DIP viewport layout & ScreenMetrics computation
    under headless offscreen rendering (NOT physical Windows OS DPI rendering).
    """
    logical_w = max(640, int(round(phys_w / dpr)))
    logical_h = max(360, int(round(phys_h / dpr)))
    expected_profile = select_layout_profile(logical_w, logical_h, current_profile=None)

    win = _create_window(qapp, tmp_path)
    try:
        # Inject mock QScreen matching (phys_w, phys_h, dpr) and resize window to logical DIP
        mock_scr = _MockQScreen(
            name=f"{res_id}@{int(dpr * 100)}%",
            logical_w=logical_w,
            logical_h=logical_h,
            avail_w=logical_w,
            avail_h=max(320, logical_h - 40),
            dpr=dpr,
            dpi=96.0 * dpr,
        )
        win.resize(logical_w, logical_h)
        win._on_screen_changed(mock_scr)
        qapp.processEvents()

        # Verify ScreenMetrics never double-divides logical dimensions
        sm = win.responsive_controller.last_metrics
        assert sm.logical_width_dip == logical_w
        assert sm.logical_height_dip == logical_h
        assert sm.scaling_percent == int(round(dpr * 100))

        # Verify selected profile matches actual contentsRect viewport
        actual_expected = select_layout_profile(
            sm.viewport_width_dip, sm.viewport_height_dip, current_profile=None
        )
        assert win.current_layout_profile == actual_expected
        # When viewport equals requested size (above window min size), profile matches matrix expectation
        if win.width() == logical_w and win.height() == logical_h:
            assert win.current_layout_profile == expected_profile

        # Hardware disconnected startup invariant
        assert win.connection_panel.mode_combo.currentData() == "HARDWARE"
        assert win.controller.app_state.connection_state == ConnectionState.DISCONNECTED

        # Plot time origin >= 0
        x_min, x_max = win.plot_widget.get_x_range()
        assert x_min >= 0.0 and x_max > x_min

        # Compass 4 areas never overlap and stay strictly ordered vertically
        r_hdr = _mapped_rect(win.compass_widget.header_area, win.compass_widget)
        r_dial = _mapped_rect(win.compass_widget.dial, win.compass_widget)
        r_readout = _mapped_rect(win.compass_widget.readout_area, win.compass_widget)
        r_ctrl = _mapped_rect(win.compass_widget.config_area, win.compass_widget)
        assert r_hdr.bottom() <= r_dial.top() + 1
        assert r_dial.bottom() <= r_readout.top() + 1
        assert r_readout.bottom() <= r_ctrl.top() + 1

        # Top-level sections never overlap
        lower_container = win.lower_splitter if win.lower_splitter.isVisible() else win.tabs
        _assert_no_overlap(
            [win.connection_panel, win.plot_widget, win.compass_scroll, win.measurement_panel, lower_container],
            win,
        )

        # Below-minimum configurations activate degraded indicator & scrollability
        if sm.viewport_width_dip < MIN_VIEWPORT_WIDTH_DIP or sm.viewport_height_dip < MIN_VIEWPORT_HEIGHT_DIP:
            assert sm.is_below_minimum is True
            assert "[RIDOTTO]" in win.status_profile_lbl.text()
    finally:
        _close_window(qapp, win)


@pytest.mark.parametrize("scale_str,expected_dpr", [("1.0", 1.0), ("1.25", 1.25), ("1.5", 1.5), ("2.0", 2.0)])
def test_emulated_qt_scale_factor_subprocess(tmp_path: Path, scale_str: str, expected_dpr: float):
    """Emulated Qt DPI scaling check via QT_SCALE_FACTOR in an isolated offscreen subprocess.

    NOTE: Strictly classified as Qt emulated scaling (NOT physical Windows OS DPI test).
    """
    code = f"""
import os, sys, json
from pathlib import Path
from PySide6.QtWidgets import QApplication
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState
from gui_python.gui.main_window import MainWindow

app = QApplication([])
cfg = AppConfig()
cfg.storage.recordings_dir = r"{str(tmp_path / 'rec')}"
win = MainWindow(config=cfg, recordings_dir=Path(r"{str(tmp_path / 'rec')}"), preferences_path=Path(r"{str(tmp_path / 'p.json')}"))
win.resize(1920, 1080)
win.show()
win.flush_responsive_layout(use_hysteresis=False)
app.processEvents()
m = win.responsive_controller.last_metrics
out = {{
    "dpr": m.device_pixel_ratio,
    "viewport_w": m.viewport_width_dip,
    "viewport_h": m.viewport_height_dip,
    "profile": win.current_layout_profile.value,
    "x_min": win.plot_widget.get_x_range()[0],
    "hardware_disconnected": (win.controller.app_state.connection_state == ConnectionState.DISCONNECTED),
}}
win.close()
app.processEvents()
print(json.dumps(out))
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_SCALE_FACTOR"] = scale_str
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["dpr"] == pytest.approx(expected_dpr, abs=0.05)
    assert data["viewport_w"] == 1920
    assert data["viewport_h"] == 1080
    assert data["profile"] == "FULL_HD"
    assert data["x_min"] >= 0.0
    assert data["hardware_disconnected"] is True
