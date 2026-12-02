"""Comprehensive test suite for V1.1.C Display Settings & Manual Resolution Control.

Covers every mandatory verification ID:
- SETTINGS-01 .. SETTINGS-05
- RES-01 .. RES-12
- WINDOW-01 .. WINDOW-06
- PROFILE-01 .. PROFILE-09
- PREF-01 .. PREF-06
- PERF-01 .. PERF-08
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Iterable

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState, SamplingMode
from gui_python.core.preferences import GuiPreferences
from gui_python.gui.design_system import (
    RESOLUTION_PRESETS,
    DisplaySettingsSnapshot,
    LayoutProfile,
    ProfileSelectionMode,
    WindowMode,
    get_design_tokens,
)
from gui_python.gui.main_window import MainWindow
from gui_python.gui.widgets.display_settings_dialog import (
    DisplayConfirmDialog,
    DisplaySettingsDialog,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class _MockQScreen:
    """Minimal QScreen double for deterministic multi-resolution & DPI verification."""

    def __init__(
        self,
        name: str,
        logical_w: int,
        logical_h: int,
        avail_w: int,
        avail_h: int,
        dpr: float = 1.0,
        dpi: float = 96.0,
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


def _create_window(
    qapp,
    tmp_path: Path,
    *,
    prefs_path: Path | None = None,
) -> MainWindow:
    cfg = AppConfig()
    cfg.storage.recordings_dir = str(tmp_path / "recordings")
    cfg.storage.database_filename = "ft702lt_display_test.db"
    win = MainWindow(
        config=cfg,
        recordings_dir=tmp_path / "recordings",
        preferences_path=prefs_path or (tmp_path / "gui_prefs.json"),
        auto_simulate=False,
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
    return QRect(widget.mapTo(ancestor, QPoint(0, 0)), widget.size())


def _assert_no_overlap(widgets: Iterable[QWidget], ancestor: QWidget) -> None:
    rects: list[tuple[str, QRect]] = []
    for w in widgets:
        if not w.isVisible() or w.width() <= 0 or w.height() <= 0:
            continue
        rects.append((w.objectName() or w.__class__.__name__, _mapped_rect(w, ancestor)))
    for i in range(len(rects)):
        na, ra = rects[i]
        for j in range(i + 1, len(rects)):
            nb, rb = rects[j]
            inter = ra.intersected(rb)
            assert inter.isEmpty() or inter.width() <= 1 or inter.height() <= 1, (
                f"Overlap between {na} ({ra}) and {nb} ({rb}) -> {inter}"
            )


# =====================================================================
# SETTINGS (SETTINGS-01 .. SETTINGS-05)
# =====================================================================


def test_settings_dialog_open_accessibility_apply_cancel_and_reset(qapp, tmp_path: Path):
    """Covers SETTINGS-01, SETTINGS-02, SETTINGS-03, SETTINGS-04, SETTINGS-05."""
    win = _create_window(qapp, tmp_path)
    try:
        # SETTINGS-02: Gear button always visible, enabled, and non-overlapping in all 5 profiles
        for w, h, expected_prof in (
            (1280, 720, LayoutProfile.COMPACT),
            (1600, 900, LayoutProfile.STANDARD),
            (1920, 1080, LayoutProfile.FULL_HD),
            (2560, 1440, LayoutProfile.EXTENDED),
            (3840, 2160, LayoutProfile.ULTRA),
        ):
            win.resize(w, h)
            win.flush_responsive_layout(use_hysteresis=False)
            qapp.processEvents()
            assert win.current_layout_profile == expected_prof
            btn = win.connection_panel.settings_btn
            assert btn.isVisible() and btn.isEnabled()
            assert not btn.icon().isNull()
            assert "Impostazioni" in btn.toolTip()
            _assert_no_overlap(
                [win.connection_panel.connect_btn, win.connection_panel.stop_btn, btn],
                win.connection_panel,
            )

        # SETTINGS-01: Opening Settings dialog shows extensible category list & live ScreenMetrics
        win.resize(1600, 900)
        win.flush_responsive_layout(use_hysteresis=False)
        qapp.processEvents()

        dlg = win.create_display_settings_dialog(confirm_callback=lambda _res: True)
        dlg.show()
        qapp.processEvents()
        assert dlg.isVisible()
        assert dlg.category_list.count() >= 1
        assert dlg.category_list.item(0).text() == "Visualizzazione"
        assert dlg.resolution_combo.count() == len(RESOLUTION_PRESETS)
        assert dlg.window_mode_combo.count() == 3
        assert dlg.profile_combo.count() == 6
        assert "DIP" in dlg.lbl_viewport.text()
        assert "%" in dlg.lbl_dpi.text()

        # SETTINGS-03: Apply change via dialog Apply button
        idx_1440 = dlg.resolution_combo.findData("1440x900")
        assert idx_1440 >= 0
        dlg.resolution_combo.setCurrentIndex(idx_1440)
        idx_std = dlg.profile_combo.findData(LayoutProfile.STANDARD.value)
        dlg.profile_combo.setCurrentIndex(idx_std)
        assert dlg._handle_apply() is True
        qapp.processEvents()
        assert win.preferred_resolution == "1440x900"
        assert win.responsive_controller.selection_mode == ProfileSelectionMode.MANUAL

        # SETTINGS-04: Cancel restores the initial snapshot captured when dialog opened
        dlg._handle_cancel()
        qapp.processEvents()
        assert win.preferred_resolution == "AUTO"
        assert win.responsive_controller.selection_mode == ProfileSelectionMode.AUTO
        dlg.deleteLater()

        # SETTINGS-03 + SETTINGS-05: Apply via OK, then restore defaults
        dlg2 = win.create_display_settings_dialog(confirm_callback=lambda _res: True)
        dlg2.show()
        qapp.processEvents()
        dlg2.resolution_combo.setCurrentIndex(dlg2.resolution_combo.findData("1600x900"))
        dlg2.profile_combo.setCurrentIndex(dlg2.profile_combo.findData(LayoutProfile.COMPACT.value))
        dlg2._handle_ok()
        qapp.processEvents()
        assert win.preferred_resolution == "1600x900"
        assert win.responsive_controller.selection_mode == ProfileSelectionMode.MANUAL
        assert win.current_layout_profile == LayoutProfile.COMPACT
        dlg2.deleteLater()

        dlg3 = win.create_display_settings_dialog(confirm_callback=lambda _res: True)
        dlg3.show()
        qapp.processEvents()
        dlg3._handle_reset_defaults()
        qapp.processEvents()
        assert win.preferred_resolution == "AUTO"
        assert win.current_window_mode == WindowMode.WINDOWED
        assert win.responsive_controller.selection_mode == ProfileSelectionMode.AUTO
        dlg3.close()
        dlg3.deleteLater()
    finally:
        _close_window(qapp, win)


# =====================================================================
# RESOLUTION (RES-01 .. RES-12)
# =====================================================================


@pytest.mark.parametrize(
    "preset,expected_w,expected_h",
    [
        ("AUTO", None, None),      # RES-01
        ("1280x720", 1280, 720),   # RES-02
        ("1366x768", 1366, 768),   # RES-03
        ("1440x900", 1440, 900),   # RES-04
        ("1600x900", 1600, 900),   # RES-05
        ("1920x1080", 1920, 1080), # RES-06
        ("1920x1200", 1920, 1200), # RES-07
        ("2560x1440", 2560, 1440), # RES-08
        ("3840x2160", 3840, 2160), # RES-09
    ],
)
def test_resolution_presets_on_compatible_monitor(
    qapp, tmp_path: Path, preset: str, expected_w: int | None, expected_h: int | None
):
    """Covers RES-01 through RES-09."""
    win = _create_window(qapp, tmp_path)
    try:
        # Large 5K mock monitor so every preset fits cleanly without clamping
        large_screen = _MockQScreen("MOCK-5K", 5120, 2880, 5120, 2840, dpr=1.0, dpi=96.0)
        snap = DisplaySettingsSnapshot(
            preferred_resolution=preset,
            window_mode=WindowMode.WINDOWED,
            profile_selection_mode=ProfileSelectionMode.AUTO,
            manual_profile=LayoutProfile.FULL_HD,
        )
        res = win.apply_display_settings(snap, persist=False, screen_override=large_screen)
        qapp.processEvents()
        assert res.requested_resolution == preset
        assert res.resolution_clamped is False
        if expected_w is not None and expected_h is not None:
            assert res.applied_width_dip == expected_w
            assert res.applied_height_dip == expected_h
            assert win.width() == expected_w
            assert win.height() == expected_h
        else:
            assert res.applied_width_dip >= 1280
            assert res.applied_height_dip >= 720
    finally:
        _close_window(qapp, win)


def test_resolution_exceeding_monitor_clamps_safely_and_timed_revert_works(qapp, tmp_path: Path):
    """Covers RES-10 and RES-12 (including real QTimer countdown expiry revert)."""
    win = _create_window(qapp, tmp_path)
    try:
        # Start on a modest 1366x768 monitor with 1280x720 initial window
        small_screen = _MockQScreen("MOCK-LAPTOP", 1366, 768, 1366, 728, dpr=1.0, dpi=96.0)
        base_snap = DisplaySettingsSnapshot(
            preferred_resolution="1280x720",
            window_mode=WindowMode.WINDOWED,
            profile_selection_mode=ProfileSelectionMode.AUTO,
        )
        win.apply_display_settings(base_snap, persist=False, screen_override=small_screen)
        qapp.processEvents()
        before_w, before_h = win.width(), win.height()

        # RES-10: Request 3840x2160 on 1366x768 monitor -> MUST clamp inside available area & warn
        huge_snap = DisplaySettingsSnapshot(
            preferred_resolution="3840x2160",
            window_mode=WindowMode.WINDOWED,
            profile_selection_mode=ProfileSelectionMode.AUTO,
        )
        res = win.apply_display_settings(huge_snap, persist=False, screen_override=small_screen)
        qapp.processEvents()
        assert res.resolution_clamped is True
        assert res.applied_width_dip <= small_screen.availableGeometry().width()
        assert res.applied_height_dip <= small_screen.availableGeometry().height()
        assert res.needs_confirmation is True
        assert "area disponibile" in res.notice_message
        assert win.geometry().left() >= small_screen.availableGeometry().left()
        assert win.geometry().top() >= small_screen.availableGeometry().top()

        # RES-12: Verify real DisplayConfirmDialog timed expiry reverts automatically
        confirm_dlg = DisplayConfirmDialog(
            "Test ripristino automatico", timeout_s=1, parent=win
        )
        confirm_dlg.show()
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and confirm_dlg.isVisible():
            qapp.processEvents()
            time.sleep(0.02)
        assert confirm_dlg.timed_out is True
        assert confirm_dlg.result() == QDialog.DialogCode.Rejected
        confirm_dlg.deleteLater()

        # Simulate dialog revert callback on rejected confirmation while acquisition is running
        win._connect_simulation("CONSTANT", 5.0, 42)
        dl = time.monotonic() + 2.0
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        dlg = win.create_display_settings_dialog(confirm_callback=lambda _r: False)
        dlg.show()
        qapp.processEvents()
        dlg.window_mode_combo.setCurrentIndex(
            dlg.window_mode_combo.findData(WindowMode.FULLSCREEN.value)
        )
        applied = dlg._handle_apply()
        qapp.processEvents()
        assert applied is False
        assert win.current_window_mode == WindowMode.WINDOWED
        # Acquisition MUST remain LIVE uninterrupted across timed revert!
        assert win.controller.app_state.connection_state == ConnectionState.LIVE
        dlg.close()
        dlg.deleteLater()
        win._stop_connection()
    finally:
        _close_window(qapp, win)


@pytest.mark.parametrize("scale_str,expected_dpr", [("1.0", 1.0), ("1.25", 1.25), ("1.5", 1.5), ("2.0", 2.0)])
def test_resolution_dpi_emulated_compatibility(tmp_path: Path, scale_str: str, expected_dpr: float):
    """Covers RES-11 under Qt emulated scaling (QT_SCALE_FACTOR); NOT physical OS DPI."""
    code = f"""
import json
from pathlib import Path
from PySide6.QtWidgets import QApplication
from gui_python.core.config import AppConfig
from gui_python.gui.design_system import DisplaySettingsSnapshot, LayoutProfile, ProfileSelectionMode, WindowMode
from gui_python.gui.main_window import MainWindow

app = QApplication([])
cfg = AppConfig()
cfg.storage.recordings_dir = r"{str(tmp_path / 'rec')}"
win = MainWindow(config=cfg, recordings_dir=Path(r"{str(tmp_path / 'rec')}"), preferences_path=Path(r"{str(tmp_path / 'p.json')}"))
win.show()
snap = DisplaySettingsSnapshot(preferred_resolution="1600x900", window_mode=WindowMode.WINDOWED, profile_selection_mode=ProfileSelectionMode.AUTO)
res = win.apply_display_settings(snap, persist=False)
app.processEvents()
m = win.responsive_controller.last_metrics
print(json.dumps({{
    "dpr": m.device_pixel_ratio,
    "applied_w": res.applied_width_dip,
    "applied_h": res.applied_height_dip,
    "settings_visible": win.connection_panel.settings_btn.isVisible(),
}}))
win.close()
app.processEvents()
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
    assert data["applied_w"] > 0 and data["applied_h"] > 0
    assert data["settings_visible"] is True


# =====================================================================
# WINDOW MODE (WINDOW-01 .. WINDOW-06)
# =====================================================================


def test_window_modes_fullscreen_esc_exit_and_geometry_preservation(qapp, tmp_path: Path):
    """Covers WINDOW-01, WINDOW-02, WINDOW-03, WINDOW-04, WINDOW-05, WINDOW-06."""
    win = _create_window(qapp, tmp_path)
    try:
        large_screen = _MockQScreen("MOCK-FHD", 1920, 1080, 1920, 1040, dpr=1.0, dpi=96.0)
        # WINDOW-01: Windowed mode with explicit size
        win.apply_display_settings(
            DisplaySettingsSnapshot(preferred_resolution="1440x900", window_mode=WindowMode.WINDOWED),
            persist=False,
            screen_override=large_screen,
        )
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.WINDOWED
        assert win.width() == 1440 and win.height() == 900
        assert not win.connection_panel.fullscreen_exit_btn.isVisible()

        # WINDOW-02: Maximized mode
        win.set_window_mode(WindowMode.MAXIMIZED, persist=False)
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.MAXIMIZED
        assert win.isMaximized()
        assert not win.connection_panel.fullscreen_exit_btn.isVisible()

        # WINDOW-03: Fullscreen mode exposes exit control AND keeps settings button visible
        win.set_window_mode(WindowMode.FULLSCREEN, persist=False)
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.FULLSCREEN
        assert win.isFullScreen()
        assert win.connection_panel.fullscreen_exit_btn.isVisible()
        assert win.connection_panel.settings_btn.isVisible()

        # WINDOW-04: ESC exits fullscreen back to pre-fullscreen mode (MAXIMIZED)
        win._on_escape_pressed()
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.MAXIMIZED
        assert not win.isFullScreen()
        assert not win.connection_panel.fullscreen_exit_btn.isVisible()

        # WINDOW-05 & WINDOW-06: Windowed -> Fullscreen -> Exit via button -> restores Windowed geometry
        win.apply_display_settings(
            DisplaySettingsSnapshot(preferred_resolution="1280x720", window_mode=WindowMode.WINDOWED),
            persist=False,
            screen_override=large_screen,
        )
        qapp.processEvents()
        assert win.width() == 1280 and win.height() == 720

        win.set_window_mode(WindowMode.FULLSCREEN, persist=False)
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.FULLSCREEN
        win.connection_panel.fullscreen_exit_btn.click()
        qapp.processEvents()
        assert win.current_window_mode == WindowMode.WINDOWED
        assert win.width() == 1280 and win.height() == 720
    finally:
        _close_window(qapp, win)


# =====================================================================
# LAYOUT PROFILE (PROFILE-01 .. PROFILE-09)
# =====================================================================


def test_manual_and_auto_layout_profiles_fallback_and_single_instance(qapp, tmp_path: Path):
    """Covers PROFILE-01 through PROFILE-09."""
    win = _create_window(qapp, tmp_path)
    try:
        initial_ids = {
            "conn": id(win.connection_panel),
            "meas": id(win.measurement_panel),
            "plot": id(win.plot_widget),
            "comp": id(win.compass_widget),
            "lut": id(win.lookup_widget),
            "stats": id(win.statistics_panel),
            "diag": id(win.diagnostics_panel),
            "ctrl": id(win.controller),
        }
        large_screen = _MockQScreen("MOCK-4K", 3840, 2160, 3840, 2120, dpr=1.0, dpi=96.0)

        # PROFILE-01: Default is AUTO
        assert win.responsive_controller.selection_mode == ProfileSelectionMode.AUTO

        # PROFILE-02 .. PROFILE-06: Manual selection of each profile on compatible 3840x2160 viewport
        win.apply_display_settings(
            DisplaySettingsSnapshot(preferred_resolution="3840x2160", window_mode=WindowMode.WINDOWED),
            persist=False,
            screen_override=large_screen,
        )
        qapp.processEvents()

        for prof in (
            LayoutProfile.COMPACT,
            LayoutProfile.STANDARD,
            LayoutProfile.FULL_HD,
            LayoutProfile.EXTENDED,
            LayoutProfile.ULTRA,
        ):
            res = win.apply_display_settings(
                DisplaySettingsSnapshot(
                    preferred_resolution="3840x2160",
                    window_mode=WindowMode.WINDOWED,
                    profile_selection_mode=ProfileSelectionMode.MANUAL,
                    manual_profile=prof,
                ),
                persist=False,
                screen_override=large_screen,
            )
            qapp.processEvents()
            assert res.profile_fallback is False
            assert res.applied_profile == prof
            assert win.current_layout_profile == prof
            tok = get_design_tokens(prof)
            assert win.lookup_widget.table.verticalHeader().defaultSectionSize() == tok.table_row_height

        # PROFILE-07: Incompatible manual ULTRA on small 1280x720 viewport triggers SAFE FALLBACK (no overlap!)
        small_screen = _MockQScreen("MOCK-HD", 1280, 720, 1280, 720, dpr=1.0, dpi=96.0)
        res_fb = win.apply_display_settings(
            DisplaySettingsSnapshot(
                preferred_resolution="1280x720",
                window_mode=WindowMode.WINDOWED,
                profile_selection_mode=ProfileSelectionMode.MANUAL,
                manual_profile=LayoutProfile.ULTRA,
            ),
            persist=False,
            screen_override=small_screen,
        )
        qapp.processEvents()
        assert res_fb.profile_fallback is True
        assert res_fb.applied_profile != LayoutProfile.ULTRA
        assert "fallback sicuro" in res_fb.notice_message.lower()
        lower_c = win.lower_splitter if win.lower_splitter.isVisible() else win.tabs
        _assert_no_overlap(
            [win.connection_panel, win.plot_widget, win.compass_scroll, win.measurement_panel, lower_c],
            win,
        )

        # PROFILE-08: Return to AUTO restores viewport-driven selection cleanly
        res_auto = win.apply_display_settings(
            DisplaySettingsSnapshot(
                preferred_resolution="1920x1080",
                window_mode=WindowMode.WINDOWED,
                profile_selection_mode=ProfileSelectionMode.AUTO,
            ),
            persist=False,
            screen_override=large_screen,
        )
        qapp.processEvents()
        assert res_auto.profile_selection_mode == ProfileSelectionMode.AUTO
        assert res_auto.profile_fallback is False
        assert win.current_layout_profile == LayoutProfile.FULL_HD

        # PROFILE-09: Exact single-instance preservation of all 7 widgets & controller
        assert id(win.connection_panel) == initial_ids["conn"]
        assert id(win.measurement_panel) == initial_ids["meas"]
        assert id(win.plot_widget) == initial_ids["plot"]
        assert id(win.compass_widget) == initial_ids["comp"]
        assert id(win.lookup_widget) == initial_ids["lut"]
        assert id(win.statistics_panel) == initial_ids["stats"]
        assert id(win.diagnostics_panel) == initial_ids["diag"]
        assert id(win.controller) == initial_ids["ctrl"]
    finally:
        _close_window(qapp, win)


# =====================================================================
# PERSISTENCE (PREF-01 .. PREF-06)
# =====================================================================


def test_display_preferences_persistence_legacy_corrupt_removed_monitor_and_hardware(
    qapp, tmp_path: Path
):
    """Covers PREF-01, PREF-02, PREF-03, PREF-04, PREF-05, PREF-06."""
    # PREF-03: Backward compatibility with pre-V1.1.C JSON (window_maximized=True without window_mode)
    legacy_file = tmp_path / "legacy_v11b.json"
    legacy_file.write_text(
        json.dumps(
            {
                "window_width": 1600,
                "window_height": 900,
                "window_maximized": True,
                "profile_splitter_ratios": {"FULL_HD": {"h": [0.72, 0.28]}},
                "manual_max_speed_mps": 25.0,
            }
        ),
        encoding="utf-8",
    )
    p_leg = GuiPreferences.load(legacy_file)
    assert p_leg.window_mode == "MAXIMIZED"
    assert p_leg.preferred_resolution == "AUTO"
    assert p_leg.profile_selection_mode == "AUTO"
    assert p_leg.manual_max_speed_mps == 25.0

    # PREF-04: Corrupt values inside valid JSON recover safely to defaults
    bad_vals_file = tmp_path / "invalid_display.json"
    bad_vals_file.write_text(
        json.dumps(
            {
                "preferred_resolution": "99999x1",
                "window_mode": "HYPER_SCREEN",
                "profile_selection_mode": "CHAOS",
                "manual_profile": "GIGA",
            }
        ),
        encoding="utf-8",
    )
    p_bad = GuiPreferences.load(bad_vals_file)
    assert p_bad.preferred_resolution == "AUTO"
    assert p_bad.window_mode == "WINDOWED"
    assert p_bad.profile_selection_mode == "AUTO"
    assert p_bad.manual_profile == "FULL_HD"

    # PREF-01, PREF-02, PREF-05, PREF-06: Save & restore across restart, safe clamp on smaller screen,
    # and strict Hardware Disconnected startup invariant
    prefs_file = tmp_path / "display_roundtrip.json"
    win1 = _create_window(qapp, tmp_path, prefs_path=prefs_file)
    try:
        large_screen = _MockQScreen("MOCK-4K", 3840, 2160, 3840, 2120, dpr=1.0, dpi=96.0)
        win1.apply_display_settings(
            DisplaySettingsSnapshot(
                preferred_resolution="3840x2160",
                window_mode=WindowMode.WINDOWED,
                profile_selection_mode=ProfileSelectionMode.MANUAL,
                manual_profile=LayoutProfile.STANDARD,
            ),
            persist=True,
            screen_override=large_screen,
        )
        qapp.processEvents()
    finally:
        _close_window(qapp, win1)

    saved_raw = json.loads(prefs_file.read_text(encoding="utf-8"))
    assert saved_raw["preferred_resolution"] == "3840x2160"
    assert saved_raw["window_mode"] == "WINDOWED"
    assert saved_raw["profile_selection_mode"] == "MANUAL"
    assert saved_raw["manual_profile"] == "STANDARD"
    assert "startup_mode" not in saved_raw

    # Restart window on default smaller screen (PREF-02, PREF-05, PREF-06)
    win2 = _create_window(qapp, tmp_path, prefs_path=prefs_file)
    try:
        assert win2.preferred_resolution == "3840x2160"
        assert win2.responsive_controller.selection_mode == ProfileSelectionMode.MANUAL
        assert win2.responsive_controller.manual_profile == LayoutProfile.STANDARD
        # Clamped safely to primary screen if smaller than 3840x2160 (PREF-05)
        scr = win2.screen()
        if scr is not None and scr.availableGeometry().width() >= 960:
            assert win2.width() <= scr.availableGeometry().width()
        # Hardware disconnected startup strictly preserved (PREF-06)
        assert win2.connection_panel.mode_combo.currentData() == "HARDWARE"
        assert win2.controller.app_state.connection_state == ConnectionState.DISCONNECTED
    finally:
        _close_window(qapp, win2)


# =====================================================================
# PERFORMANCE & LIVE STABILITY (PERF-01 .. PERF-08)
# =====================================================================


def test_display_changes_during_live_acquisition_and_100_change_memory_stress(
    qapp, tmp_path: Path
):
    """Covers PERF-01 through PERF-08."""
    win = _create_window(qapp, tmp_path)
    try:
        large_screen = _MockQScreen("MOCK-4K", 3840, 2160, 3840, 2120, dpr=1.0, dpi=96.0)
        win.compass_widget.offset_spin.setValue(30.0)
        win.plot_widget.set_max_speed(25.0)

        offset_calls: list[float] = []
        win.compass_widget.offset_changed.connect(offset_calls.append)

        # Start 5 Hz simulation and active 0.2 s recording
        win._connect_simulation("CONSTANT", 5.0, 42)
        dl = time.monotonic() + 2.5
        while time.monotonic() < dl and win.controller.app_state.connection_state != ConnectionState.LIVE:
            qapp.processEvents()
            time.sleep(0.02)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        win._start_measurement(0.2, SamplingMode.SNAPSHOT.value, True)

        # PERF-01, PERF-02, PERF-03: Change resolution, profile, and window mode WHILE recording!
        live_sequence = [
            DisplaySettingsSnapshot("1280x720", WindowMode.WINDOWED, ProfileSelectionMode.AUTO),
            DisplaySettingsSnapshot("1920x1080", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.FULL_HD),
            DisplaySettingsSnapshot("2560x1440", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.EXTENDED),
            DisplaySettingsSnapshot("1920x1080", WindowMode.MAXIMIZED, ProfileSelectionMode.AUTO),
            DisplaySettingsSnapshot("1920x1080", WindowMode.FULLSCREEN, ProfileSelectionMode.AUTO),
            DisplaySettingsSnapshot("1600x900", WindowMode.WINDOWED, ProfileSelectionMode.AUTO),
        ]
        latencies_ms: list[float] = []
        for snap in live_sequence:
            res = win.apply_display_settings(snap, persist=False, screen_override=large_screen)
            latencies_ms.append(res.apply_latency_ms)
            for _ in range(5):
                qapp.processEvents()
                win._refresh_ui()
                time.sleep(0.03)

        # State preserved (offset, speed scale, live connection)
        assert win.compass_widget.offset_spin.value() == pytest.approx(30.0)
        assert win.plot_widget.manual_max_speed_mps == pytest.approx(25.0)
        assert win.controller.app_state.connection_state == ConnectionState.LIVE

        win._stop_measurement()
        qapp.processEvents()
        win._stop_connection()
        qapp.processEvents()

        # PERF-04: Zero sample/LUT gaps in SQLite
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
        assert lut_indices == list(range(lut_indices[0], lut_indices[0] + len(lut_indices)))

        # PERF-05 & PERF-06 & PERF-07 & PERF-08: 100 consecutive config changes stress
        # Warm up all lower modes once so lazy Qt QSplitterHandle creation stabilizes
        for p in (LayoutProfile.COMPACT, LayoutProfile.EXTENDED, LayoutProfile.ULTRA, LayoutProfile.FULL_HD):
            win.apply_display_settings(
                DisplaySettingsSnapshot("3840x2160", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, p),
                persist=False,
                screen_override=large_screen,
            )
            qapp.processEvents()

        widgets_before_100 = len(win.findChildren(QWidget))
        tracemalloc.start()
        mem_start, _ = tracemalloc.get_traced_memory()

        cycle_snaps = [
            DisplaySettingsSnapshot("1280x720", WindowMode.WINDOWED, ProfileSelectionMode.AUTO),
            DisplaySettingsSnapshot("1600x900", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.STANDARD),
            DisplaySettingsSnapshot("1920x1080", WindowMode.WINDOWED, ProfileSelectionMode.AUTO),
            DisplaySettingsSnapshot("2560x1440", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.EXTENDED),
            DisplaySettingsSnapshot("3840x2160", WindowMode.WINDOWED, ProfileSelectionMode.MANUAL, LayoutProfile.ULTRA),
        ]
        for i in range(100):
            res = win.apply_display_settings(
                cycle_snaps[i % len(cycle_snaps)],
                persist=False,
                screen_override=large_screen,
            )
            latencies_ms.append(res.apply_latency_ms)
            if i % 10 == 0:
                qapp.processEvents()

        # Return to FULL_HD (same lower_layout_mode as baseline) so Qt QSplitterHandle count matches apples-to-apples
        win.apply_display_settings(
            DisplaySettingsSnapshot("1920x1080", WindowMode.WINDOWED, ProfileSelectionMode.AUTO),
            persist=False,
            screen_override=large_screen,
        )
        qapp.processEvents()
        mem_end, mem_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        widgets_after_100 = len(win.findChildren(QWidget))
        assert widgets_after_100 == widgets_before_100  # PERF-05: 0 widget leak across 100 changes
        mem_growth_mb = (mem_end - mem_start) / (1024 * 1024)
        assert mem_growth_mb < 5.0  # PERF-07: bounded memory growth
        assert max(latencies_ms) < 500.0  # PERF-08: bounded apply latency

        # PERF-06: Signal emits strictly once after 100+ display configuration changes
        win.compass_widget.offset_spin.setValue(45.0)
        qapp.processEvents()
        assert len(offset_calls) == 1
    finally:
        _close_window(qapp, win)
