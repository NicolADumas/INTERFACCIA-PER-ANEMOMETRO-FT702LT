"""Main PySide6 desktop window with Responsive Desktop Architecture & Design System (V1.1)."""

from __future__ import annotations

from datetime import datetime
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QGuiApplication,
    QKeySequence,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.communication.direct_rs485_source import DirectRS485DataSource
from gui_python.communication.serial_worker import SerialDataSource
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DataSourceType,
    DirectionReference,
    QualityCode,
    SamplingMode,
    SessionState,
    StatisticsSource,
)
from gui_python.core.preferences import (
    DEFAULT_PREFERENCES_PATH,
    GuiPreferences,
    parse_resolution_preset,
)
from gui_python.gui.design_system import (
    PROFILE_LABELS_IT,
    WINDOW_MODE_LABELS_IT,
    DesignTokens,
    DisplayApplyResult,
    DisplaySettingsSnapshot,
    LayoutProfile,
    ProfileSelectionMode,
    ScreenMetrics,
    WindowMode,
    clamp_window_size_to_available,
)
from gui_python.gui.responsive_controller import ResponsiveLayoutController
from gui_python.gui.theme import COLORS, build_stylesheet
from gui_python.gui.widgets.connection_panel import ConnectionPanel
from gui_python.gui.widgets.diagnostics_panel import DiagnosticsPanel
from gui_python.gui.widgets.display_settings_dialog import DisplaySettingsDialog
from gui_python.gui.widgets.lookup_table import LookupTableWidget
from gui_python.gui.widgets.measurement_panel import MeasurementPanel
from gui_python.gui.widgets.statistics_panel import StatisticsPanel
from gui_python.gui.widgets.wind_compass import WindCompassWidget
from gui_python.gui.widgets.wind_speed_plot import WindSpeedPlotWidget
from gui_python.simulation.simulated_source import SimulatedDataSource
from gui_python.simulation.wind_generator import SimulationScenario
from gui_python.core.health_report import build_health_report, export_health_report_json
from gui_python.storage.exporter import (
    ExportProfile,
    build_default_export_filename,
    export_full_session_bundle,
    export_lookup_csv,
)
from gui_python.storage.recovery import RecoveredSessionInfo, recover_interrupted_sessions


logger = logging.getLogger(__name__)


class _UiSignalBridge(QObject):
    """Marshals background thread callbacks onto the Qt GUI thread safely."""

    log_received = Signal(str)
    alert_received = Signal(str, str)


class MainWindow(QMainWindow):
    """Scientific DAQ main window with 5 responsive desktop layout profiles.

    Guarantees:
    - Single widget instance across ALL layout profiles (zero duplication of widgets,
      controllers, buffers, storage, or Qt signal connections during profile transitions).
    - Ordinary startup ALWAYS begins in Source=HARDWARE, Connection=DISCONNECTED,
      Measurement=IDLE.
    - Event-driven responsive updates (resizeEvent + QWindow.screenChanged) with
      debounce, hysteresis, and cached QSS per profile (zero per-frame overhead).
    """

    def __init__(
        self,
        config: AppConfig,
        *,
        recordings_dir: Optional[Path] = None,
        preferences_path: Optional[Path] = None,
        auto_simulate: bool = False,
        sim_scenario: Optional[str] = None,
        sim_seed: Optional[int] = None,
        sim_rate_hz: Optional[float] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._recordings_dir = Path(recordings_dir or config.storage.recordings_dir)
        self._recordings_dir.mkdir(parents=True, exist_ok=True)
        self._preferences_path = (
            Path(preferences_path) if preferences_path is not None else DEFAULT_PREFERENCES_PATH
        )
        self._prefs = GuiPreferences.load(self._preferences_path)

        self.setWindowTitle(
            f"FT702LT — Wind Acquisition & Analysis System v{config.app_version}"
        )
        self.setMinimumSize(960, 640)

        self._screen_signal_connected = False
        self._active_lower_mode: Optional[str] = None
        self._qss_apply_count: int = 0
        self._last_applied_profile: Optional[LayoutProfile] = None
        self._window_mode: WindowMode = WindowMode.WINDOWED
        self._pre_fullscreen_mode: WindowMode = WindowMode.WINDOWED
        self._preferred_resolution: str = self._prefs.preferred_resolution
        self._saved_windowed_size: tuple[int, int] = (
            self._prefs.window_width,
            self._prefs.window_height,
        )
        self._last_display_notice: str = ""

        # V1.2 P06 Global Zero-Work rendering state & telemetry counters
        self._last_ui_revisions = None
        self._last_ui_time_bucket: int = -1
        self._last_ui_basis = None
        self._last_lut_rev: int = -1
        self._last_stats_rev: int = -1
        self._last_diag_rev: int = -1
        self._last_stats_update_mono: float = 0.0
        self._last_diag_update_mono: float = 0.0
        self._render_suspended_minimized: bool = False
        self.gui_rendered_ticks: int = 0
        self.gui_skipped_ticks: int = 0
        self.gui_minimized_skipped_ticks: int = 0

        self._bridge = _UiSignalBridge(self)
        self._bridge.log_received.connect(self._on_log_message)
        self._bridge.alert_received.connect(self._on_session_alert)

        self._controller = AcquisitionController(
            config=config,
            recordings_dir=self._recordings_dir,
            on_log_message=self._emit_log_from_thread,
            on_session_alert=self._emit_alert_from_thread,
        )

        self._build_ui()
        self._connect_signals()

        self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape_shortcut.activated.connect(self._on_escape_pressed)

        self._responsive = ResponsiveLayoutController(
            self,
            debounce_ms=60,
            on_apply=self._apply_responsive_profile,
            parent=self,
        )
        self._responsive.set_profile_selection(
            ProfileSelectionMode(self._prefs.profile_selection_mode),
            LayoutProfile(self._prefs.manual_profile),
            apply_immediately=False,
        )
        self._responsive.metrics_updated.connect(self._update_status_bar_metrics)

        # Apply saved window geometry clamped safely to current screen, then compute initial profile
        self._apply_initial_geometry()
        self._responsive.apply_now(force=True, use_hysteresis=False)

        # Recover any sessions interrupted by an unclean shutdown
        recovered = recover_interrupted_sessions(self._recordings_dir)
        if recovered:
            self._notify_recovered_sessions(recovered)

        # Render initial Hardware Disconnected state immediately
        self._refresh_ui()

        # Periodic GUI refresh timer (default 15 Hz, independent of sensor polling rate)
        refresh_hz = max(5, min(30, int(config.gui.refresh_rate_hz)))
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(int(round(1000.0 / refresh_hz)))
        self._ui_timer.timeout.connect(self._refresh_ui)
        self._ui_timer.start()

        # Explicit CLI simulation only; never auto-triggered from saved preferences or fallback
        if auto_simulate:
            scenario = sim_scenario or config.simulation.default_scenario
            seed = sim_seed if sim_seed is not None else config.simulation.default_seed
            rate = sim_rate_hz if sim_rate_hz is not None else config.simulation.default_rate_hz
            self.connection_panel.set_simulation_mode(True, scenario=scenario, seed=seed)
            self.connection_panel.sim_rate_spin.setValue(float(rate))
            QTimer.singleShot(
                150, lambda: self._connect_simulation(scenario, float(rate), int(seed))
            )

    @property
    def controller(self) -> AcquisitionController:
        return self._controller

    @property
    def preferences(self) -> GuiPreferences:
        return self._prefs

    @property
    def responsive_controller(self) -> ResponsiveLayoutController:
        return self._responsive

    @property
    def current_layout_profile(self) -> LayoutProfile:
        return self._responsive.current_profile

    @property
    def current_window_mode(self) -> WindowMode:
        return self._window_mode

    @property
    def preferred_resolution(self) -> str:
        return self._preferred_resolution

    @property
    def qss_apply_count(self) -> int:
        return self._qss_apply_count

    def flush_responsive_layout(self, *, use_hysteresis: bool = True) -> bool:
        """Immediately apply pending responsive profile update (for deterministic tests)."""
        return self._responsive.apply_now(force=False, use_hysteresis=use_hysteresis)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        self._main_layout = QVBoxLayout(central)
        self._main_layout.setContentsMargins(8, 8, 8, 6)
        self._main_layout.setSpacing(6)

        # 1. Top Connection Bar (always Hardware disconnected by default)
        self.connection_panel = ConnectionPanel(self)
        self._main_layout.addWidget(self.connection_panel, stretch=0)

        # Vertical splitter between upper visual section and lower control/data section
        self.v_splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.v_splitter.setChildrenCollapsible(False)

        # 2. Upper section: Plot + Compass (horizontal splitter) + KPI strip
        self._upper_widget = QWidget()
        self._upper_layout = QVBoxLayout(self._upper_widget)
        self._upper_layout.setContentsMargins(0, 0, 0, 0)
        self._upper_layout.setSpacing(6)

        self.h_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.h_splitter.setChildrenCollapsible(False)

        self.plot_widget = WindSpeedPlotWidget(
            default_window_s=self._prefs.plot_window_s,
            default_max_speed_mps=self._prefs.manual_max_speed_mps,
            default_autoscale_y=self._prefs.autoscale_y,
            default_show_direction=self._prefs.show_direction_plot,
        )

        # Frameless scroll area protects the 4-area compass on below-minimum or high-DPI screens
        self.compass_scroll = QScrollArea()
        self.compass_scroll.setWidgetResizable(True)
        self.compass_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.compass_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.compass_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.compass_scroll.setMinimumWidth(260)
        self.compass_widget = WindCompassWidget()
        self.compass_scroll.setWidget(self.compass_widget)

        self.h_splitter.addWidget(self.plot_widget)
        self.h_splitter.addWidget(self.compass_scroll)
        self.h_splitter.setStretchFactor(0, 7)
        self.h_splitter.setStretchFactor(1, 3)
        self._upper_layout.addWidget(self.h_splitter, stretch=1)

        # Live KPI Strip: Velocità | Direzione | Stato | Checksum
        self._kpi_row = QHBoxLayout()
        self._kpi_row.setSpacing(8)
        self.kpi_speed = self._build_kpi_card("Velocità istantanea", "--.- m/s")
        self.kpi_dir = self._build_kpi_card("Direzione (corretta / grezza)", "---°")
        self.kpi_status = self._build_kpi_card("Stato sensore / Qualità", "DISCONNESSO")
        self.kpi_checksum = self._build_kpi_card("Integrità Checksum", "—")
        for card, _ in (self.kpi_speed, self.kpi_dir, self.kpi_status, self.kpi_checksum):
            self._kpi_row.addWidget(card, stretch=1)
        self._upper_layout.addLayout(self._kpi_row, stretch=0)

        self.v_splitter.addWidget(self._upper_widget)

        # 3. Lower section: Measurement Controls + Responsive Container (Tabs / Side-by-Side)
        self._lower_widget = QWidget()
        self._lower_layout = QVBoxLayout(self._lower_widget)
        self._lower_layout.setContentsMargins(0, 0, 0, 0)
        self._lower_layout.setSpacing(6)

        self.measurement_panel = MeasurementPanel()
        self._lower_layout.addWidget(self.measurement_panel, stretch=0)

        # Single-instance lower panels (NEVER duplicated; reparented cleanly across profiles)
        self.lower_splitter = QSplitter(Qt.Orientation.Horizontal, self._lower_widget)
        self.lower_splitter.setChildrenCollapsible(False)
        self.lower_splitter.setMinimumHeight(110)

        self.tabs = QTabWidget(self._lower_widget)
        self.tabs.setMinimumHeight(110)

        self.lookup_widget = LookupTableWidget(
            page_size=min(1000, self._config.gui.lookup_preview_limit)
        )
        self.statistics_panel = StatisticsPanel()
        self.diagnostics_panel = DiagnosticsPanel(
            max_log_lines=self._config.gui.diagnostics_log_max_lines
        )

        self._lower_layout.addWidget(self.lower_splitter, stretch=1)
        self._lower_layout.addWidget(self.tabs, stretch=1)

        self.v_splitter.addWidget(self._lower_widget)
        self.v_splitter.setStretchFactor(0, 60)
        self.v_splitter.setStretchFactor(1, 40)

        self._main_layout.addWidget(self.v_splitter, stretch=1)

        # 4. Scientific Status Bar (Profile, Viewport DIP, Scaling, Source, Session)
        self.status_bar = QStatusBar(self)
        self.status_bar.setSizeGripEnabled(True)
        self.setStatusBar(self.status_bar)

        self.status_profile_lbl = QLabel("Profilo: COMPACT")
        self.status_viewport_lbl = QLabel("Viewport: —")
        self.status_dpi_lbl = QLabel("Scaling: 100%")
        self.status_source_lbl = QLabel("Sorgente: HARDWARE")
        self.status_session_lbl = QLabel("Sessione: INATTIVA")

        self.status_bar.addWidget(self.status_profile_lbl)
        self.status_bar.addWidget(QLabel("│"))
        self.status_bar.addWidget(self.status_viewport_lbl)
        self.status_bar.addWidget(QLabel("│"))
        self.status_bar.addWidget(self.status_dpi_lbl)
        self.status_bar.addPermanentWidget(self.status_source_lbl)
        self.status_bar.addPermanentWidget(QLabel("│"))
        self.status_bar.addPermanentWidget(self.status_session_lbl)

    @staticmethod
    def _build_kpi_card(title: str, initial_value: str) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setObjectName("KpiCard")
        frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(1)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 9pt;")
        lbl_v = QLabel(initial_value)
        lbl_v.setStyleSheet("font-size: 12pt; font-weight: 700;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_v)
        return frame, lbl_v

    # ------------------------------------------------------------------
    # Responsive layout engine (RDA-01 .. RDA-09)
    # ------------------------------------------------------------------

    def _apply_initial_geometry(self) -> None:
        """Restore saved display settings clamped safely to available screen area."""
        screen = QGuiApplication.primaryScreen()
        preset_size = parse_resolution_preset(self._prefs.preferred_resolution)
        req_w, req_h = preset_size if preset_size is not None else (
            self._prefs.window_width,
            self._prefs.window_height,
        )
        if screen is not None:
            avail = screen.availableGeometry()
            if avail.width() >= 960 and avail.height() >= 640:
                req_w, req_h, _ = clamp_window_size_to_available(
                    req_w, req_h, avail.width(), avail.height()
                )
        self._saved_windowed_size = (req_w, req_h)
        self.resize(req_w, req_h)
        self._ensure_on_screen(screen)

        saved_mode = WindowMode(self._prefs.window_mode)
        self._window_mode = saved_mode
        if saved_mode == WindowMode.MAXIMIZED:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
            self._pre_fullscreen_mode = WindowMode.MAXIMIZED
            self.connection_panel.set_fullscreen_active(False)
        elif saved_mode == WindowMode.FULLSCREEN:
            self._pre_fullscreen_mode = WindowMode.WINDOWED
            self.setWindowState(self.windowState() | Qt.WindowState.WindowFullScreen)
            self.connection_panel.set_fullscreen_active(True)
        else:
            self._pre_fullscreen_mode = WindowMode.WINDOWED
            self.connection_panel.set_fullscreen_active(False)

    def _ensure_on_screen(self, screen=None) -> None:
        """Keep titlebar and close button safely inside available monitor geometry."""
        scr = screen or self.screen() or QGuiApplication.primaryScreen()
        if scr is None:
            return
        avail = scr.availableGeometry()
        if avail.width() <= 0 or avail.height() <= 0:
            return
        cur = self.geometry()
        new_x = max(avail.left(), min(cur.left(), avail.right() - min(cur.width(), avail.width()) + 1))
        new_y = max(avail.top(), min(cur.top(), avail.bottom() - min(cur.height(), avail.height()) + 1))
        if new_x != cur.left() or new_y != cur.top():
            self.move(new_x, new_y)

    # ------------------------------------------------------------------
    # Display Settings & Manual Resolution Control (V1.1.C DISPLAY-01..08)
    # ------------------------------------------------------------------

    def get_display_settings_snapshot(self) -> DisplaySettingsSnapshot:
        """Return atomic snapshot of the current display configuration."""
        is_max_or_fs = self._window_mode != WindowMode.WINDOWED
        w, h = self._saved_windowed_size if is_max_or_fs else (self.width(), self.height())
        return DisplaySettingsSnapshot(
            preferred_resolution=self._preferred_resolution,
            window_mode=self._window_mode,
            profile_selection_mode=self._responsive.selection_mode,
            manual_profile=self._responsive.manual_profile or LayoutProfile(self._prefs.manual_profile),
            window_width=max(960, w),
            window_height=max(640, h),
        )

    def apply_display_settings(
        self,
        snapshot: DisplaySettingsSnapshot,
        *,
        persist: bool = True,
        screen_override=None,
    ) -> DisplayApplyResult:
        """Apply resolution, window mode, and layout profile WITHOUT recreating any widget/controller."""
        t0 = time.perf_counter()
        prev_mode = self._window_mode
        prev_w, prev_h = self.width(), self.height()

        if prev_mode == WindowMode.WINDOWED:
            self._saved_windowed_size = (max(960, prev_w), max(640, prev_h))

        scr = screen_override
        if scr is None:
            wh = self.windowHandle()
            scr = (wh.screen() if wh is not None else None) or self.screen() or QGuiApplication.primaryScreen()

        avail_w = scr.availableGeometry().width() if scr is not None else 1920
        avail_h = scr.availableGeometry().height() if scr is not None else 1080

        notices: list[str] = []
        resolution_clamped = False
        self._preferred_resolution = snapshot.preferred_resolution

        target_mode = snapshot.window_mode
        if target_mode == WindowMode.WINDOWED:
            if prev_mode != WindowMode.WINDOWED or self.isFullScreen() or self.isMaximized():
                self.showNormal()
            self.connection_panel.set_fullscreen_active(False)
            self._pre_fullscreen_mode = WindowMode.WINDOWED

            preset_wh = parse_resolution_preset(snapshot.preferred_resolution)
            if preset_wh is not None:
                req_w, req_h = preset_wh
            elif snapshot.preferred_resolution == "AUTO":
                # Auto adapts cleanly to monitor available area (capped to sensible default)
                req_w = min(max(1280, int(avail_w * 0.85)), max(960, avail_w - 24))
                req_h = min(max(720, int(avail_h * 0.85)), max(640, avail_h - 48))
            else:
                req_w, req_h = snapshot.window_width, snapshot.window_height

            # Respect explicit screen_override or real available area; when offscreen default screen
            # is smaller than an explicit preset in tests without screen_override, clamp only against
            # real screen_override or realistic screen geometry (>= 960x640)
            if screen_override is not None or (avail_w >= 960 and avail_h >= 640):
                applied_w, applied_h, resolution_clamped = clamp_window_size_to_available(
                    req_w, req_h, avail_w, avail_h
                )
            else:
                applied_w, applied_h = req_w, req_h

            self.resize(applied_w, applied_h)
            self._ensure_on_screen(scr)
            self._saved_windowed_size = (applied_w, applied_h)
            if resolution_clamped and preset_wh is not None:
                notices.append(
                    f"Risoluzione richiesta {req_w}×{req_h} superiore all'area disponibile "
                    f"({avail_w}×{avail_h} DIP): applicata dimensione sicura {applied_w}×{applied_h} DIP."
                )

        elif target_mode == WindowMode.MAXIMIZED:
            if self.isFullScreen():
                self.showNormal()
            self.connection_panel.set_fullscreen_active(False)
            self._pre_fullscreen_mode = WindowMode.MAXIMIZED
            self.showMaximized()

        elif target_mode == WindowMode.FULLSCREEN:
            if prev_mode != WindowMode.FULLSCREEN:
                self._pre_fullscreen_mode = prev_mode
            self.showFullScreen()
            self.connection_panel.set_fullscreen_active(True)

        self._window_mode = target_mode

        # Apply layout profile selection via existing ResponsiveLayoutController (ZERO parallel engine)
        self._responsive.set_profile_selection(
            snapshot.profile_selection_mode,
            snapshot.manual_profile,
            apply_immediately=True,
            screen=screen_override,
        )
        if self._responsive.fallback_active and self._responsive.fallback_message:
            notices.append(self._responsive.fallback_message)

        self._update_status_bar_metrics(self._responsive.last_metrics)

        applied_w_now = self.width()
        applied_h_now = self.height()
        notice_msg = " ".join(notices)
        self._last_display_notice = notice_msg

        # Trigger 15s confirmation for changes that may impact window accessibility
        needs_confirm = (
            (target_mode == WindowMode.FULLSCREEN and prev_mode != WindowMode.FULLSCREEN)
            or resolution_clamped
            or self._responsive.fallback_active
            or (
                target_mode == WindowMode.WINDOWED
                and snapshot.preferred_resolution != "AUTO"
                and (applied_w_now > prev_w * 1.25 or applied_h_now > prev_h * 1.25)
            )
        )

        if persist:
            self.save_gui_preferences()

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return DisplayApplyResult(
            requested_resolution=snapshot.preferred_resolution,
            applied_width_dip=applied_w_now,
            applied_height_dip=applied_h_now,
            resolution_clamped=resolution_clamped,
            window_mode=self._window_mode,
            profile_selection_mode=snapshot.profile_selection_mode,
            requested_profile=(
                snapshot.manual_profile
                if snapshot.profile_selection_mode == ProfileSelectionMode.MANUAL
                else None
            ),
            applied_profile=self._responsive.current_profile,
            profile_fallback=self._responsive.fallback_active,
            notice_message=notice_msg,
            needs_confirmation=needs_confirm,
            apply_latency_ms=round(latency_ms, 2),
        )

    def set_window_mode(self, mode: WindowMode, *, persist: bool = True) -> DisplayApplyResult:
        """Switch window mode cleanly (WINDOWED / MAXIMIZED / FULLSCREEN) without stopping DAQ."""
        cur = self.get_display_settings_snapshot()
        target = DisplaySettingsSnapshot(
            preferred_resolution=cur.preferred_resolution,
            window_mode=mode,
            profile_selection_mode=cur.profile_selection_mode,
            manual_profile=cur.manual_profile,
            window_width=cur.window_width,
            window_height=cur.window_height,
        )
        return self.apply_display_settings(target, persist=persist)

    def exit_fullscreen(self) -> Optional[DisplayApplyResult]:
        """Exit FULLSCREEN back to the previous non-fullscreen window mode (ESC or exit button)."""
        if self._window_mode != WindowMode.FULLSCREEN and not self.isFullScreen():
            return None
        restore_mode = (
            self._pre_fullscreen_mode
            if self._pre_fullscreen_mode != WindowMode.FULLSCREEN
            else WindowMode.WINDOWED
        )
        return self.set_window_mode(restore_mode, persist=True)

    def _on_escape_pressed(self) -> None:
        if self._window_mode == WindowMode.FULLSCREEN or self.isFullScreen():
            self.exit_fullscreen()

    def restore_default_display_settings(self, *, persist: bool = True) -> DisplayApplyResult:
        """Restore default display settings: Automatic resolution, Windowed mode, Automatic profile."""
        default_snap = DisplaySettingsSnapshot(
            preferred_resolution="AUTO",
            window_mode=WindowMode.WINDOWED,
            profile_selection_mode=ProfileSelectionMode.AUTO,
            manual_profile=LayoutProfile.FULL_HD,
            window_width=1320,
            window_height=860,
        )
        return self.apply_display_settings(default_snap, persist=persist)

    def create_display_settings_dialog(
        self,
        *,
        confirm_timeout_s: int = 15,
        confirm_callback=None,
    ) -> DisplaySettingsDialog:
        """Instantiate the extensible Settings dialog wired to this MainWindow."""
        return DisplaySettingsDialog(
            initial_snapshot=self.get_display_settings_snapshot(),
            responsive_controller=self._responsive,
            get_current_window_mode=lambda: self._window_mode,
            on_apply=lambda snap, persist: self.apply_display_settings(snap, persist=persist),
            on_restore_snapshot=lambda snap: self.apply_display_settings(snap, persist=True),
            on_reset_defaults=lambda: self.restore_default_display_settings(persist=True),
            confirm_timeout_s=confirm_timeout_s,
            confirm_callback=confirm_callback,
            parent=self,
        )

    def open_display_settings_dialog(self) -> None:
        """Open the modal Settings dialog (triggered by top-right gear button)."""
        dlg = self.create_display_settings_dialog()
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()

    def _apply_responsive_profile(self, tokens: DesignTokens, metrics: ScreenMetrics) -> None:
        """Apply centralized DesignTokens & single-instance layout arrangement.

        Runs ONLY when LayoutProfile changes (zero-work inside same profile).
        """
        # Persist current profile's user splitter ratios before switching away
        if self._last_applied_profile is not None and self._last_applied_profile != tokens.profile:
            self._capture_current_profile_splitters(self._last_applied_profile.value)

        # 1. Apply cached QSS once per profile transition
        self.setStyleSheet(build_stylesheet(tokens))
        self._qss_apply_count += 1
        self._last_applied_profile = tokens.profile

        # 2. Apply outer margins & inter-panel spacing
        m = tokens.outer_margin
        sp = tokens.widget_spacing
        self._main_layout.setContentsMargins(m, m, m, max(4, m - 2))
        self._main_layout.setSpacing(sp)
        self._upper_layout.setSpacing(sp)
        self._lower_layout.setSpacing(sp)
        self._kpi_row.setSpacing(sp)

        # 3. Propagate tokens to all 7 existing widget instances (zero widget creation)
        self.connection_panel.apply_tokens(tokens)
        self.measurement_panel.apply_tokens(tokens)
        self.plot_widget.apply_tokens(tokens)
        self.compass_widget.apply_tokens(tokens)
        self.compass_scroll.setMinimumWidth(tokens.compass_panel_min_width)
        self.lookup_widget.apply_tokens(tokens)
        self.statistics_panel.apply_tokens(tokens)
        self.diagnostics_panel.apply_tokens(tokens)

        # Update KPI font size smoothly
        for _, lbl_v in (self.kpi_speed, self.kpi_dir):
            lbl_v.setStyleSheet(f"font-size: {tokens.kpi_value_font_pt}pt; font-weight: 700;")

        # 4. Rearrange single-instance lower panels (TABS / LUT_AND_TABS / THREE_PANE)
        if self._active_lower_mode != tokens.lower_layout_mode:
            self._arrange_lower_panels(tokens.lower_layout_mode)

        # 5. Apply per-profile splitter proportions safely scaled to current viewport
        self._apply_splitter_ratios(tokens, metrics)
        self._update_status_bar_metrics(metrics)

    def _arrange_lower_panels(self, mode: str) -> None:
        """Reparent the EXACT SAME Lookup/Statistics/Diagnostics instances without cloning."""
        # Remember currently active tab widget when in tabbed mode
        prev_tab_widget = self.tabs.currentWidget() if self.tabs.count() > 0 else None

        # Detach from tabs cleanly without deleting any widget
        while self.tabs.count() > 0:
            self.tabs.removeTab(0)

        # Hide panels temporarily before reparenting so QTabWidget controls page visibility cleanly
        for w in (self.lookup_widget, self.statistics_panel, self.diagnostics_panel):
            w.setVisible(False)
            if w.parent() is self.lower_splitter:
                w.setParent(self._lower_widget)

        if self.tabs.parent() is self.lower_splitter:
            self.tabs.setParent(self._lower_widget)

        if mode == "TABS":
            self.lower_splitter.setVisible(False)
            if self._lower_layout.indexOf(self.tabs) < 0:
                self._lower_layout.addWidget(self.tabs, stretch=1)
            self.tabs.addTab(self.lookup_widget, "Lookup Table")
            self.tabs.addTab(self.statistics_panel, "Statistiche ed Esportazione")
            self.tabs.addTab(self.diagnostics_panel, "Diagnostica")
            target_idx = 0
            if prev_tab_widget is not None:
                idx = self.tabs.indexOf(prev_tab_widget)
                if idx >= 0:
                    target_idx = idx
            self.tabs.setCurrentIndex(target_idx)
            # Let QTabWidget manage which page is visible (NEVER force inactive pages visible)
            self.tabs.setVisible(True)

        elif mode == "LUT_AND_TABS":
            # EXTENDED (2560x1440): Lookup Table visible alongside Statistics/Diagnostics tabs
            if self._lower_layout.indexOf(self.tabs) >= 0:
                self._lower_layout.removeWidget(self.tabs)
            self.tabs.addTab(self.statistics_panel, "Statistiche ed Esportazione")
            self.tabs.addTab(self.diagnostics_panel, "Diagnostica")
            target_idx = 0
            if prev_tab_widget in (self.statistics_panel, self.diagnostics_panel):
                idx = self.tabs.indexOf(prev_tab_widget)
                if idx >= 0:
                    target_idx = idx
            self.tabs.setCurrentIndex(target_idx)
            self.lower_splitter.addWidget(self.lookup_widget)
            self.lower_splitter.addWidget(self.tabs)
            self.lower_splitter.setStretchFactor(0, 55)
            self.lower_splitter.setStretchFactor(1, 45)
            self.lookup_widget.setVisible(True)
            self.tabs.setVisible(True)
            self.lower_splitter.setVisible(True)

        elif mode == "THREE_PANE":
            # ULTRA (3840x2160): Lookup Table | Statistics | Diagnostics all visible simultaneously
            self.tabs.setVisible(False)
            self.lower_splitter.addWidget(self.lookup_widget)
            self.lower_splitter.addWidget(self.statistics_panel)
            self.lower_splitter.addWidget(self.diagnostics_panel)
            self.lower_splitter.setStretchFactor(0, 44)
            self.lower_splitter.setStretchFactor(1, 30)
            self.lower_splitter.setStretchFactor(2, 26)
            self.lookup_widget.setVisible(True)
            self.statistics_panel.setVisible(True)
            self.diagnostics_panel.setVisible(True)
            self.lower_splitter.setVisible(True)

        self._active_lower_mode = mode

    def _apply_splitter_ratios(self, tokens: DesignTokens, metrics: ScreenMetrics) -> None:
        pname = tokens.profile.value
        vp_w = max(960, metrics.viewport_width_dip)
        vp_h = max(640, metrics.viewport_height_dip)

        h_ratios = self._prefs.get_splitter_ratios(pname, "h", tokens.h_splitter_ratios)
        v_ratios = self._prefs.get_splitter_ratios(pname, "v", tokens.v_splitter_ratios)

        self.h_splitter.setSizes([int(vp_w * h_ratios[0]), int(vp_w * h_ratios[1])])
        self.v_splitter.setSizes([int(vp_h * v_ratios[0]), int(vp_h * v_ratios[1])])

        if tokens.lower_layout_mode == "LUT_AND_TABS" and self.lower_splitter.count() == 2:
            l_ratios = self._prefs.get_splitter_ratios(pname, "lower", (0.55, 0.45))
            self.lower_splitter.setSizes([int(vp_w * l_ratios[0]), int(vp_w * l_ratios[1])])
        elif tokens.lower_layout_mode == "THREE_PANE" and self.lower_splitter.count() == 3:
            l_ratios = self._prefs.get_splitter_ratios(pname, "lower", (0.44, 0.30, 0.26))
            self.lower_splitter.setSizes(
                [int(vp_w * l_ratios[0]), int(vp_w * l_ratios[1]), int(vp_w * l_ratios[2])]
            )

    def _capture_current_profile_splitters(self, profile_name: str) -> None:
        self._prefs.set_splitter_ratios(profile_name, "v", self.v_splitter.sizes())
        self._prefs.set_splitter_ratios(profile_name, "h", self.h_splitter.sizes())
        if self.lower_splitter.isVisible() and self.lower_splitter.count() >= 2:
            self._prefs.set_splitter_ratios(profile_name, "lower", self.lower_splitter.sizes())

    def _update_status_bar_metrics(self, metrics: ScreenMetrics) -> None:
        prof = self._responsive.current_profile.value
        tags: list[str] = []
        if self._responsive.fallback_active:
            tags.append("FALLBACK")
        elif self._responsive.selection_mode == ProfileSelectionMode.MANUAL:
            tags.append("MAN")
        if metrics.is_below_minimum:
            tags.append("RIDOTTO")
        suffix = f" [{'/'.join(tags)}]" if tags else ""
        self._set_label_if_changed(self.status_profile_lbl, f"Profilo: {prof}{suffix}")
        self._set_label_if_changed(
            self.status_viewport_lbl,
            f"Viewport: {metrics.viewport_width_dip}×{metrics.viewport_height_dip} DIP",
        )
        self._set_label_if_changed(
            self.status_dpi_lbl,
            f"Scaling: {metrics.scaling_percent}% ({metrics.logical_dpi:.0f} DPI)",
        )

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._screen_signal_connected and self.windowHandle() is not None:
            self.windowHandle().screenChanged.connect(self._on_screen_changed)
            self._screen_signal_connected = True

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._responsive.schedule_update()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            state = self.windowState()
            is_min = bool(state & Qt.WindowState.WindowMinimized)
            was_min = self._render_suspended_minimized
            self._render_suspended_minimized = is_min
            if is_min:
                return
            if state & Qt.WindowState.WindowFullScreen:
                self._window_mode = WindowMode.FULLSCREEN
                self.connection_panel.set_fullscreen_active(True)
            elif state & Qt.WindowState.WindowMaximized:
                self._window_mode = WindowMode.MAXIMIZED
                self._pre_fullscreen_mode = WindowMode.MAXIMIZED
                self.connection_panel.set_fullscreen_active(False)
            else:
                self._window_mode = WindowMode.WINDOWED
                self._pre_fullscreen_mode = WindowMode.WINDOWED
                self.connection_panel.set_fullscreen_active(False)
            self._responsive.schedule_update()
            if was_min:
                # Immediately resync all visual panels after restore from minimized
                self._refresh_ui(force=True)

    def _on_screen_changed(self, screen) -> None:
        self._responsive.apply_now(force=False, screen=screen, use_hysteresis=False)

    def save_gui_preferences(self) -> bool:
        """Persist visual-only GUI preferences (NEVER saves simulation startup or COM auto-connect)."""
        is_max = (
            self._window_mode == WindowMode.MAXIMIZED
            or bool(self.windowState() & Qt.WindowState.WindowMaximized)
        )
        is_fs = (
            self._window_mode == WindowMode.FULLSCREEN
            or bool(self.windowState() & Qt.WindowState.WindowFullScreen)
        )
        if is_fs:
            wm = WindowMode.FULLSCREEN
            win_w, win_h = self._saved_windowed_size
        elif is_max:
            wm = WindowMode.MAXIMIZED
            geom = self.normalGeometry()
            win_w = max(960, geom.width() if geom.width() >= 960 else self._saved_windowed_size[0])
            win_h = max(640, geom.height() if geom.height() >= 640 else self._saved_windowed_size[1])
        else:
            wm = WindowMode.WINDOWED
            geom = self.geometry()
            win_w = max(960, geom.width())
            win_h = max(640, geom.height())

        v_sizes = self.v_splitter.sizes()
        h_sizes = self.h_splitter.sizes()
        self._capture_current_profile_splitters(self._responsive.current_profile.value)

        prefs = GuiPreferences(
            window_width=win_w,
            window_height=win_h,
            window_maximized=(wm == WindowMode.MAXIMIZED),
            preferred_resolution=self._preferred_resolution,
            window_mode=wm.value,
            profile_selection_mode=self._responsive.selection_mode.value,
            manual_profile=(
                self._responsive.manual_profile.value
                if self._responsive.manual_profile is not None
                else self._prefs.manual_profile
            ),
            v_splitter_sizes=(
                (v_sizes[0], v_sizes[1])
                if len(v_sizes) == 2 and min(v_sizes) >= 120
                else self._prefs.v_splitter_sizes
            ),
            h_splitter_sizes=(
                (h_sizes[0], h_sizes[1])
                if len(h_sizes) == 2 and min(h_sizes) >= 180
                else self._prefs.h_splitter_sizes
            ),
            profile_splitter_ratios=dict(self._prefs.profile_splitter_ratios),
            plot_window_s=self.plot_widget.window_s,
            manual_max_speed_mps=self.plot_widget.manual_max_speed_mps,
            autoscale_y=self.plot_widget.autoscale_y,
            show_direction_plot=self.plot_widget.show_direction_plot,
        )
        self._prefs = prefs
        return prefs.save(self._preferences_path)

    def _connect_signals(self) -> None:
        self.connection_panel.connect_hardware_requested.connect(self._connect_hardware)
        self.connection_panel.connect_direct_rs485_requested.connect(self._connect_direct_rs485)
        self.connection_panel.connect_simulation_requested.connect(self._connect_simulation)
        self.connection_panel.stop_requested.connect(self._stop_connection)
        self.connection_panel.settings_requested.connect(self.open_display_settings_dialog)
        self.connection_panel.exit_fullscreen_requested.connect(self.exit_fullscreen)

        self.compass_widget.offset_changed.connect(self._on_offset_changed)
        self.compass_widget.reference_changed.connect(self._on_reference_changed)

        self.measurement_panel.start_measurement_requested.connect(self._start_measurement)
        self.measurement_panel.stop_measurement_requested.connect(self._stop_measurement)
        self.measurement_panel.reset_period_requested.connect(self._reset_period)

        self.statistics_panel.export_standard_csv_requested.connect(
            lambda: self._export_single_lut(ExportProfile.STANDARD)
        )
        self.statistics_panel.export_excel_it_csv_requested.connect(
            lambda: self._export_single_lut(ExportProfile.EXCEL_IT)
        )
        self.statistics_panel.export_full_bundle_requested.connect(self._export_full_bundle)
        self.statistics_panel.open_recordings_folder_requested.connect(self._open_recordings_dir)

        self.diagnostics_panel.send_command_requested.connect(self._send_diagnostic_cmd)
        self.diagnostics_panel.export_report_requested.connect(self._export_diagnostic_report)
        self.tabs.currentChanged.connect(self._on_lower_tab_changed)
        self.statistics_panel.basis_combo.currentIndexChanged.connect(
            lambda: self._refresh_ui(force=True)
        )

    def _on_lower_tab_changed(self, _index: int) -> None:
        """Immediately synchronize newly activated lower tab (Zero-Work P06)."""
        self._refresh_ui(force=True)

    def _is_lower_panel_active(self, widget: QWidget) -> bool:
        """Return False when widget sits on an inactive QTabWidget tab."""
        idx = self.tabs.indexOf(widget)
        if idx != -1:
            return self.tabs.currentWidget() is widget
        return True

    # ------------------------------------------------------------------
    # Actions & slots
    # ------------------------------------------------------------------

    def _connect_hardware(self, port: str) -> None:
        if not port:
            QMessageBox.warning(
                self,
                "Porta COM mancante",
                "Nessuna porta COM selezionata. Collegare Arduino Uno R3 e premere 'Aggiorna porte', "
                "oppure selezionare manualmente la modalità Simulazione.",
            )
            self.connection_panel.refresh_ports()
            return

        self.plot_widget.reset_origin()
        source = SerialDataSource(
            port=port,
            baud_rate=self._config.serial.usb_baud,
            event_queue=self._controller.event_queue,
            ready_timeout_s=self._config.serial.ready_timeout_s,
            read_timeout_s=self._config.serial.read_timeout_s,
            direction_offset_deg=self._controller.app_state.direction_offset_deg,
            calm_threshold_mps=self._config.acquisition.calm_speed_threshold_mps,
            on_queue_overflow=self._controller.notify_sample_queue_overflow,
        )
        self._controller.connect_source(source)

    def _connect_direct_rs485(
        self, port: str, baud_rate: int, enable_cu: bool, interval_s: float
    ) -> None:
        if not port:
            QMessageBox.warning(
                self,
                "Porta COM mancante",
                "Nessuna porta COM selezionata. Collegare il convertitore DSD TECH USB-RS485 "
                "e premere 'Aggiorna porte', oppure selezionare manualmente la modalità Simulazione.",
            )
            self.connection_panel.refresh_ports()
            return

        self.plot_widget.reset_origin()
        source = DirectRS485DataSource(
            port=port,
            baud_rate=baud_rate,
            event_queue=self._controller.event_queue,
            enable_cu=enable_cu,
            acquisition_interval_s=interval_s,
            listener_id=self._config.serial.listener_id,
            talker_id=self._config.serial.talker_id,
            direction_offset_deg=self._controller.app_state.direction_offset_deg,
            calm_threshold_mps=self._config.acquisition.calm_speed_threshold_mps,
            on_queue_overflow=self._controller.notify_sample_queue_overflow,
        )
        self._controller.connect_source(source)

    def _connect_simulation(self, scenario_name: str, rate_hz: float, seed: int) -> None:
        self.plot_widget.reset_origin()
        scenario = SimulationScenario(scenario_name)
        source = SimulatedDataSource(
            event_queue=self._controller.event_queue,
            scenario=scenario,
            rate_hz=rate_hz,
            seed=seed,
            direction_offset_deg=self._controller.app_state.direction_offset_deg,
            calm_threshold_mps=self._config.acquisition.calm_speed_threshold_mps,
            on_queue_overflow=self._controller.notify_sample_queue_overflow,
        )
        self._controller.connect_source(
            source,
            simulation_scenario=scenario.value,
            simulation_seed=seed,
        )

    def _stop_connection(self) -> None:
        self._controller.stop_connection()

    def _on_offset_changed(self, value: float) -> None:
        if not self._controller.set_direction_offset(value):
            self.compass_widget.offset_spin.blockSignals(True)
            self.compass_widget.offset_spin.setValue(
                self._controller.app_state.direction_offset_deg
            )
            self.compass_widget.offset_spin.blockSignals(False)

    def _on_reference_changed(self, ref_val: str) -> None:
        self._controller.set_direction_reference(DirectionReference(ref_val))

    def _start_measurement(self, ts_s: float, mode_str: str, save_raw: bool) -> None:
        try:
            self._controller.start_measurement(
                sampling_period_s=ts_s,
                sampling_mode=SamplingMode(mode_str),
                save_raw=save_raw,
                operator_metadata=self.measurement_panel.operator_metadata,
            )
            self.lookup_widget.clear()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Impossibile avviare la misurazione",
                str(exc),
            )

    def _stop_measurement(self) -> None:
        meta = self._controller.stop_measurement(reason="USER_STOP")
        if meta is not None:
            self._on_log_message(
                f"Sessione {meta.session_id} salvata in {self._controller.session_manager.current_session_dir}"
            )

    def _reset_period(self) -> None:
        counters = self._controller.get_session_counters()
        if counters.state == SessionState.RECORDING or counters.n_lookup_rows > 0:
            reply = QMessageBox.question(
                self,
                "Conferma Reset Periodo",
                "Vuoi azzerare l'anteprima e gli indicatori del periodo corrente?\n"
                "(Se una misurazione è attiva verrà prima finalizzata. I file già salvati su disco NON verranno cancellati.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self._controller.reset_measurement_period()
        self.lookup_widget.clear()

    def _export_single_lut(self, profile: ExportProfile) -> None:
        sm = self._controller.session_manager
        db_path = sm.current_db_path
        meta = sm.current_metadata
        if db_path is None or meta is None or not db_path.exists():
            QMessageBox.information(
                self,
                "Nessuna sessione da esportare",
                "Avviare e acquisire una sessione di misurazione prima di esportare.",
            )
            return

        default_name = build_default_export_filename(meta, ext="csv")
        default_dir = sm.current_session_dir or self._recordings_dir
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Esporta Lookup Table CSV",
            str(default_dir / default_name),
            "File CSV (*.csv)",
        )
        if not file_path:
            return

        try:
            out = export_lookup_csv(db_path, Path(file_path), profile=profile)
            QMessageBox.information(
                self,
                "Esportazione completata",
                f"Lookup Table esportata correttamente ({profile.value}):\n{out}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Errore esportazione",
                f"Esportazione fallita (i dati originali in SQLite sono preservati):\n{exc}",
            )

    def _export_full_bundle(self) -> None:
        sm = self._controller.session_manager
        db_path = sm.current_db_path
        meta = sm.current_metadata
        if db_path is None or meta is None or not db_path.exists():
            QMessageBox.information(
                self,
                "Nessuna sessione da esportare",
                "Nessuna sessione disponibile per l'esportazione.",
            )
            return

        default_dir = sm.current_session_dir or self._recordings_dir
        chosen_dir = QFileDialog.getExistingDirectory(
            self,
            "Seleziona cartella destinazione pacchetto completo",
            str(default_dir),
        )
        if not chosen_dir:
            return

        try:
            res = export_full_session_bundle(
                db_path=db_path,
                metadata=meta,
                output_dir=Path(chosen_dir),
                profile=ExportProfile.STANDARD,
            )
            files_msg = (
                f"• LUT: {res.lookup_csv.name}\n"
                f"• Metadati: {res.metadata_json.name}\n"
                f"• Statistiche: {res.statistics_json.name}"
            )
            if res.raw_csv is not None:
                files_msg += f"\n• Grezzi: {res.raw_csv.name}"
            QMessageBox.information(
                self,
                "Esportazione pacchetto completata",
                f"File creati in {chosen_dir}:\n{files_msg}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Errore esportazione",
                f"Errore durante l'esportazione (lo storage originale è preservato):\n{exc}",
            )

    def _open_recordings_dir(self) -> None:
        target = self._controller.session_manager.current_session_dir or self._recordings_dir
        target.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except Exception as exc:
            QMessageBox.warning(self, "Apertura cartella", f"Impossibile aprire {target}: {exc}")

    def _send_diagnostic_cmd(self, cmd: str) -> None:
        if not self._controller.send_diagnostic_command(cmd):
            QMessageBox.information(
                self,
                "Comando diagnostico non inviato",
                "Verificare che la sorgente sia connessa e che non sia in corso una registrazione.",
            )

    def _export_diagnostic_report(self) -> None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_path = self._recordings_dir / f"ft702lt_diagnostic_report_{ts}.json"
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Esporta report diagnostico JSON",
            str(default_path),
            "JSON (*.json)",
        )
        if not chosen:
            return
        try:
            report = build_health_report(
                diagnostics=self._controller.get_diagnostics(),
                counters=self._controller.get_session_counters(),
                reconciliation=self._controller.get_reconciliation(),
                fault_events=self._controller.get_fault_events(),
                app_version=self._config.app_version,
            )
            out = export_health_report_json(report, Path(chosen))
            QMessageBox.information(
                self,
                "Report diagnostico esportato",
                f"Report diagnostico salvato in:\n{out}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Errore esportazione report",
                f"Impossibile esportare il report diagnostico:\n{exc}",
            )

    # ------------------------------------------------------------------
    # Periodic GUI refresh (runs strictly on Qt main thread; zero layout/QSS churn)
    # ------------------------------------------------------------------

    def _refresh_ui(self, force: bool = False) -> None:
        # 0. Minimized window suspension (DAQ & storage continue uninterrupted in worker threads)
        if not force and (self._render_suspended_minimized or self.isMinimized()):
            self.gui_minimized_skipped_ticks += 1
            self.gui_skipped_ticks += 1
            now_bucket = int(time.monotonic())
            if now_bucket != self._last_ui_time_bucket:
                self._last_ui_time_bucket = now_bucket
                self._controller.check_watchdog()
            return

        state = self._controller.app_state
        conn_state = state.connection_state
        sm = self._controller.session_manager
        revs = self._controller.get_revisions()
        basis = self.statistics_panel.selected_basis()

        # When completely disconnected and not recording, no wall-clock tick is needed!
        is_idle_disconnected = (
            conn_state == ConnectionState.DISCONNECTED and not sm.is_recording
        )
        time_bucket = 0 if is_idle_disconnected else int(time.monotonic())

        if (
            not force
            and revs == self._last_ui_revisions
            and time_bucket == self._last_ui_time_bucket
            and basis == self._last_ui_basis
        ):
            self.gui_skipped_ticks += 1
            return

        # Watchdog check at most once per second while active
        if time_bucket != self._last_ui_time_bucket and not is_idle_disconnected:
            self._controller.check_watchdog()

        prev_revs = self._last_ui_revisions
        self._last_ui_revisions = revs
        self._last_ui_time_bucket = time_bucket
        self._last_ui_basis = basis
        self.gui_rendered_ticks += 1

        diag = self._controller.get_diagnostics()
        counters = self._controller.get_session_counters()
        last_sample = state.last_sample
        last_valid = state.last_valid_sample

        # 1. Connection bar (internally state-key guarded)
        self.connection_panel.update_status(
            conn_state=conn_state,
            detail=state.connection_detail,
            source_type=state.source_type,
            diag=diag,
        )

        # 2. Live Plot (revision-gated + peak-preserving downsampling)
        self.plot_widget.update_from_buffer(self._controller.live_buffer, force=force)

        # 3. Compass (lock offset controls while recording; internally state-key guarded)
        self.compass_widget.set_controls_locked(counters.state == SessionState.RECORDING)
        self.compass_widget.update_state(
            conn_state=conn_state,
            last_sample=last_sample,
            last_valid_sample=last_valid,
            is_stale=diag.is_stale,
            last_valid_age_s=diag.last_valid_age_s,
        )

        # 4. KPI Strip (per-label guarded)
        self._update_kpi_strip(
            conn_state, last_sample, last_valid, diag.is_stale, diag.last_valid_age_s
        )

        # 5. Measurement panel (internally state-key guarded)
        self.measurement_panel.update_state(
            counters=counters,
            source_operational=self._controller.is_connected_and_operational(),
            effective_rate_hz=diag.effective_rate_hz,
        )

        # 6. Lookup Table preview (ONLY when visible/active tab AND lut_rev/session changed)
        lut_changed = force or prev_revs is None or (
            revs.lut_rev != self._last_lut_rev
            or revs.session_rev != prev_revs.session_rev
        )
        if lut_changed and self._is_lower_panel_active(self.lookup_widget):
            self._last_lut_rev = revs.lut_rev
            self.lookup_widget.update_preview(
                sm.get_preview_rows(),
                total_rows=counters.n_lookup_rows,
                db_path=sm.current_db_path,
            )

        # 7. Statistics & Export availability (decoupled cadence: max 2 Hz in steady flow, instant on session/tab change)
        now_mono = time.monotonic()
        session_changed = force or prev_revs is None or (revs.session_rev != prev_revs.session_rev)
        if session_changed:
            can_export = sm.current_db_path is not None and sm.current_db_path.exists()
            self.statistics_panel.set_export_enabled(can_export)

        stats_changed = session_changed or (revs.stats_rev != self._last_stats_rev)
        if stats_changed and self._is_lower_panel_active(self.statistics_panel):
            if force or session_changed or (now_mono - self._last_stats_update_mono) >= 0.5:
                self._last_stats_rev = revs.stats_rev
                self._last_stats_update_mono = now_mono
                stats = self._controller.get_session_statistics(basis=basis)
                self.statistics_panel.update_statistics(stats)

        # 8. Diagnostics (decoupled cadence: max 1 Hz in nominal flow, instant on conn/session/CRITICAL/tab change)
        conn_or_session_changed = force or prev_revs is None or (
            revs.connection_rev != prev_revs.connection_rev
            or revs.session_rev != prev_revs.session_rev
        )
        diag_changed = conn_or_session_changed or (revs.diagnostics_rev != self._last_diag_rev)
        if diag_changed and self._is_lower_panel_active(self.diagnostics_panel):
            is_critical = diag.health_status.value == "CRITICAL"
            if (
                conn_or_session_changed
                or is_critical
                or (now_mono - self._last_diag_update_mono) >= 1.0
            ):
                self._last_diag_rev = revs.diagnostics_rev
                self._last_diag_update_mono = now_mono
                allow_diag_cmds = (
                    self._controller.is_connected_and_operational()
                    and counters.state != SessionState.RECORDING
                    and state.source_type != DataSourceType.DIRECT_RS485
                )
                self.diagnostics_panel.update_diagnostics(diag, allow_commands=allow_diag_cmds)

        # 9. Status Bar permanent labels (zero-work guard avoids redundant repaints)
        if state.source_type == DataSourceType.SIMULATION:
            src_txt = "SIMULAZIONE"
        elif state.source_type == DataSourceType.DIRECT_RS485:
            src_txt = "DIRECT RS485"
        else:
            src_txt = "HARDWARE"
        src_full = f"Sorgente: {src_txt} ({conn_state.value})"
        if self.status_source_lbl.text() != src_full:
            self.status_source_lbl.setText(src_full)
        sess_full = f"Sessione: {counters.state.value}"
        if self.status_session_lbl.text() != sess_full:
            self.status_session_lbl.setText(sess_full)

    @staticmethod
    def _set_label_if_changed(lbl: QLabel, text: str, style: Optional[str] = None) -> None:
        if lbl.text() != text:
            lbl.setText(text)
        if style is not None and lbl.styleSheet() != style:
            lbl.setStyleSheet(style)

    def _update_kpi_strip(
        self,
        conn_state: ConnectionState,
        last_sample,
        last_valid,
        is_stale: bool,
        last_valid_age_s: Optional[float],
    ) -> None:
        kpi_pt = self._responsive.current_tokens.kpi_value_font_pt
        if conn_state in (ConnectionState.DISCONNECTED, ConnectionState.ERROR) or last_sample is None:
            self._set_label_if_changed(self.kpi_speed[1], "--.- m/s")
            self._set_label_if_changed(self.kpi_dir[1], "---°")
            status_lbl = "ERRORE" if conn_state == ConnectionState.ERROR else "DISCONNESSO"
            status_col = COLORS["err_red"] if conn_state == ConnectionState.ERROR else COLORS["text_secondary"]
            self._set_label_if_changed(
                self.kpi_status[1],
                status_lbl,
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {status_col};",
            )
            self._set_label_if_changed(
                self.kpi_checksum[1],
                "—",
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['text_secondary']};",
            )
            return

        if is_stale or not last_sample.is_valid:
            age_txt = (
                f" (ult. val. {last_valid_age_s:.1f}s fa)"
                if last_valid_age_s is not None
                else ""
            )
            self._set_label_if_changed(self.kpi_speed[1], f"—{age_txt}")
            self._set_label_if_changed(self.kpi_dir[1], "—")
            status_txt = (
                "STALE"
                if is_stale
                else f"{last_sample.sensor_status} ({last_sample.quality_code.value})"
            )
            self._set_label_if_changed(
                self.kpi_status[1],
                status_txt,
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['err_red']};",
            )
        else:
            self._set_label_if_changed(self.kpi_speed[1], f"{last_sample.wind_speed_mps:.1f} m/s")
            if last_sample.quality_code == QualityCode.CALM:
                dir_txt = f"CALMA (grezza {last_sample.wind_dir_raw_deg}°)"
            else:
                dir_txt = f"{last_sample.wind_dir_corrected_deg:.1f}° (grezza {last_sample.wind_dir_raw_deg}°)"
            self._set_label_if_changed(self.kpi_dir[1], dir_txt)
            self._set_label_if_changed(
                self.kpi_status[1],
                f"{last_sample.sensor_status} ({last_sample.quality_code.value})",
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['ok_green']};",
            )

        if last_sample.checksum_ok is True:
            self._set_label_if_changed(
                self.kpi_checksum[1],
                "OK (1)",
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['ok_green']};",
            )
        elif last_sample.checksum_ok is False:
            self._set_label_if_changed(
                self.kpi_checksum[1],
                "ERRORE (0)",
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['err_red']};",
            )
        else:
            self._set_label_if_changed(
                self.kpi_checksum[1],
                "N/V (—)",
                f"font-size: {kpi_pt}pt; font-weight: 700; color: {COLORS['warn_amber']};",
            )

    # ------------------------------------------------------------------
    # Thread-safe callbacks & lifecycle
    # ------------------------------------------------------------------

    def _emit_log_from_thread(self, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._bridge.log_received.emit(f"[{ts}] {text}")

    def _emit_alert_from_thread(self, title: str, message: str) -> None:
        self._bridge.alert_received.emit(title, message)

    def _on_log_message(self, line: str) -> None:
        self.diagnostics_panel.append_log(line)

    def _on_session_alert(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def _notify_recovered_sessions(self, recovered: list[RecoveredSessionInfo]) -> None:
        lines = [
            f"• {r.session_id}: {r.lookup_rows_preserved} righe LUT, {r.raw_rows_preserved} grezzi"
            for r in recovered
        ]
        msg = (
            "Sono state recuperate sessioni interrotte da una chiusura anomala precedente "
            "(contrassegnate come INTERRUPTED, conservando i dati già confermati su disco):\n\n"
            + "\n".join(lines)
        )
        self._on_log_message(f"Recuperate {len(recovered)} sessioni interrotte all'avvio.")
        QTimer.singleShot(300, lambda: QMessageBox.information(self, "Recupero Sessioni", msg))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._controller.session_manager.is_recording:
            reply = QMessageBox.question(
                self,
                "Chiusura con misurazione attiva",
                "È in corso una misurazione. Chiudendo l'applicazione la sessione verrà "
                "finalizzata e salvata su disco. Continuare?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        self.save_gui_preferences()
        self._ui_timer.stop()
        self._controller.shutdown()
        event.accept()
