"""Real-time PyQtGraph wind speed plot with t>=0 time axis and configurable Y speed scale."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui_python.acquisition.acquisition_buffer import AcquisitionBuffer, LivePlotData
from gui_python.core.preferences import (
    DEFAULT_MANUAL_MAX_SPEED_MPS,
    MAX_MANUAL_MAX_SPEED_MPS,
    MIN_MANUAL_MAX_SPEED_MPS,
    VALID_PLOT_WINDOWS_S,
)
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS


TIME_WINDOWS_S: tuple[int, ...] = VALID_PLOT_WINDOWS_S
SPEED_SCALE_PRESETS_MPS: tuple[tuple[str, float], ...] = (
    ("5 m/s", 5.0),
    ("10 m/s", 10.0),
    ("15 m/s", 15.0),
    ("20 m/s", 20.0),
    ("25 m/s", 25.0),
    ("30 m/s", 30.0),
    ("40 m/s", 40.0),
    ("50 m/s", 50.0),
    ("Personalizzato", -1.0),
)

AUTO_SCALE_MIN_YMAX_MPS = 5.0
AUTO_SCALE_HEADROOM_FACTOR = 1.10  # +10% headroom
AUTO_SCALE_SHRINK_RATIO = 0.78     # hysteresis shrink threshold
AUTO_SCALE_SHRINK_HOLD_TICKS = 15  # ~1 s at 15 Hz before shrinking down


class WindSpeedPlotWidget(QGroupBox):
    """Live wind speed plot (m/s vs s) + optional direction plot (0-360 deg).

    Guarantees (GUI-R02 & GUI-R03):
    - X-axis always starts at t >= 0.0 s (never displays negative time).
      In LIVE mode: x_min = max(0.0, t_now - W), x_max = max(W, t_now), padding=0.
    - ViewBox limits enforce xMin=0.0 and yMin=0.0 across zoom, pan, and auto-range.
    - Configurable Y-axis maximum speed scale (presets 5..50 m/s + custom 0.1..50 m/s,
      default 20.0 m/s) with immediate visual update and zero impact on recorded data.
    - Optional automatic Y-scale with +10% headroom, positive floor, and hysteresis;
      disabling auto-scale restores the last manual max speed.
    - Non-invasive out-of-scale indicator when valid speed exceeds manual scale.
    - Breaks curves cleanly on invalid/timeout samples (NaN points, connect='finite').
    """

    preferences_changed = Signal()

    def __init__(
        self,
        default_window_s: int = 60,
        default_max_speed_mps: float = DEFAULT_MANUAL_MAX_SPEED_MPS,
        default_autoscale_y: bool = False,
        default_show_direction: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Andamento Temporale del Vento", parent)
        self._window_s: int = (
            int(default_window_s) if int(default_window_s) in TIME_WINDOWS_S else 60
        )
        self._manual_max_speed_mps: float = self._clamp_scale(default_max_speed_mps)
        self._autoscale_y: bool = bool(default_autoscale_y)
        self._auto_current_ymax: float = max(AUTO_SCALE_MIN_YMAX_MPS, self._manual_max_speed_mps)
        self._auto_shrink_counter: int = 0
        self._live_follow: bool = True
        self._syncing_scale_controls: bool = False
        self._programmatic_range_update: bool = False
        self._last_t_now: float = 0.0
        self._last_visible_max_speed: Optional[float] = None
        self._out_of_scale_active: bool = False
        self._max_points: int = 2000
        self._last_render_key: Optional[tuple] = None
        self._applied_x_range: Optional[tuple[float, float]] = None
        self._applied_y_max: Optional[float] = None
        self.rendered_updates: int = 0
        self.skipped_updates: int = 0

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(460, 210)
        self._build_ui()

        # Apply initial configuration cleanly
        self.set_show_direction_plot(default_show_direction)
        self.set_autoscale_y(self._autoscale_y)
        self._apply_initial_ranges()

    @staticmethod
    def _clamp_scale(value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            return DEFAULT_MANUAL_MAX_SPEED_MPS
        return round(
            min(MAX_MANUAL_MAX_SPEED_MPS, max(MIN_MANUAL_MAX_SPEED_MPS, float(value))),
            2,
        )

    @property
    def window_s(self) -> int:
        return self._window_s

    @property
    def manual_max_speed_mps(self) -> float:
        return self._manual_max_speed_mps

    @property
    def autoscale_y(self) -> bool:
        return self._autoscale_y

    @property
    def is_live_follow(self) -> bool:
        return self._live_follow

    @property
    def is_out_of_scale(self) -> bool:
        return self._out_of_scale_active

    @property
    def max_points(self) -> int:
        return self._max_points

    def set_max_points(self, max_points: int) -> None:
        self._max_points = max(200, int(max_points))
        self._last_render_key = None

    def invalidate_render_cache(self) -> None:
        self._last_render_key = None

    @property
    def show_direction_plot(self) -> bool:
        return bool(self.show_dir_cb.isChecked())

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.setSpacing(4)

        # Compact single-row toolbar so plotting area keeps maximum vertical height at 720p/150% DPI
        self._toolbar_layout = QHBoxLayout()
        bar = self._toolbar_layout
        bar.setSpacing(4)

        bar.addWidget(QLabel("Finestra:"))
        self.window_combo = QComboBox()
        self.window_combo.setMinimumWidth(60)
        for w in TIME_WINDOWS_S:
            self.window_combo.addItem(f"{w} s", w)
        idx = self.window_combo.findData(self._window_s)
        if idx >= 0:
            self.window_combo.setCurrentIndex(idx)
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)
        bar.addWidget(self.window_combo)

        bar.addWidget(QLabel("Scala massima [m/s]:"))
        self.scale_preset_combo = QComboBox()
        self.scale_preset_combo.setMinimumWidth(76)
        for text, val in SPEED_SCALE_PRESETS_MPS:
            self.scale_preset_combo.addItem(text, val)
        self.scale_preset_combo.currentIndexChanged.connect(self._on_scale_preset_changed)
        bar.addWidget(self.scale_preset_combo)

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(MIN_MANUAL_MAX_SPEED_MPS, MAX_MANUAL_MAX_SPEED_MPS)
        self.scale_spin.setSingleStep(1.0)
        self.scale_spin.setDecimals(1)
        self.scale_spin.setSuffix(" m/s")
        self.scale_spin.setMinimumWidth(74)
        self.scale_spin.setValue(self._manual_max_speed_mps)
        self.scale_spin.valueChanged.connect(self._on_scale_spin_changed)
        bar.addWidget(self.scale_spin)

        self.autoscale_cb = QCheckBox("Scala automatica")
        self.autoscale_cb.setChecked(self._autoscale_y)
        self.autoscale_cb.toggled.connect(self._on_autoscale_toggled)
        bar.addWidget(self.autoscale_cb)

        self.show_dir_cb = QCheckBox("Dir.")
        self.show_dir_cb.setToolTip("Mostra/nascondi grafico temporale della direzione")
        self.show_dir_cb.toggled.connect(self._on_toggle_direction_plot)
        bar.addWidget(self.show_dir_cb)

        bar.addStretch(1)

        self.live_btn = QPushButton("Torna a Live")
        self.live_btn.setObjectName("SecondaryBtn")
        self.live_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.live_btn.clicked.connect(self.return_to_live)
        bar.addWidget(self.live_btn)
        layout.addLayout(bar)

        # Non-invasive out-of-scale banner (only occupies space when active, never overlaps plot)
        self.out_of_scale_label = QLabel("▲ Velocità superiore alla scala impostata")
        self.out_of_scale_label.setObjectName("WarnBanner")
        self.out_of_scale_label.setVisible(False)
        layout.addWidget(self.out_of_scale_label)

        self._syncing_scale_controls = True
        self._sync_scale_preset_to_value(self._manual_max_speed_mps)
        self._syncing_scale_controls = False

        pg.setConfigOptions(antialias=True)

        # Primary Wind Speed Plot
        self.speed_plot = pg.PlotWidget()
        self.speed_plot.setMinimumHeight(110)
        self.speed_plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.speed_plot.setBackground(COLORS["bg_input"])
        self.speed_plot.setTitle(
            "Velocità del vento [m/s] (tempo acquisizione live)",
            color=COLORS["text_primary"],
            size="10pt",
        )
        self.speed_plot.setLabel("left", "Velocità", units="m/s", color=COLORS["text_secondary"])
        self.speed_plot.setLabel("bottom", "Tempo acquisizione live", units="s", color=COLORS["text_secondary"])
        self.speed_plot.showGrid(x=True, y=True, alpha=0.25)
        self.speed_plot.setMenuEnabled(False)

        vb = self.speed_plot.getViewBox()
        vb.enableAutoRange(x=False, y=False)
        vb.setLimits(xMin=0.0, yMin=0.0, yMax=60.0)
        vb.sigRangeChangedManually.connect(self._on_manual_pan_zoom)

        self.speed_curve = self.speed_plot.plot(
            [],
            [],
            pen=pg.mkPen(color=COLORS["accent_cyan"], width=2),
            connect="finite",
            antialias=False,
        )
        self.speed_curve.setClipToView(True)
        layout.addWidget(self.speed_plot, stretch=3)

        # Optional Wind Direction Plot (linked X >= 0, wrap-safe across 359 <-> 0)
        self.dir_plot = pg.PlotWidget()
        self.dir_plot.setMinimumHeight(110)
        self.dir_plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.dir_plot.setBackground(COLORS["bg_input"])
        self.dir_plot.setTitle(
            "Direzione del vento — provenienza [°]",
            color=COLORS["text_primary"],
            size="10pt",
        )
        self.dir_plot.setLabel("left", "Direzione", units="°", color=COLORS["text_secondary"])
        self.dir_plot.setLabel("bottom", "Tempo acquisizione live", units="s", color=COLORS["text_secondary"])
        self.dir_plot.showGrid(x=True, y=True, alpha=0.25)
        self.dir_plot.setMenuEnabled(False)

        dvb = self.dir_plot.getViewBox()
        dvb.enableAutoRange(x=False, y=False)
        dvb.setLimits(xMin=0.0, yMin=0.0, yMax=360.0)
        self.dir_plot.setYRange(0.0, 360.0, padding=0.0)
        self.dir_plot.setXLink(self.speed_plot)
        self.dir_plot.setVisible(False)

        self.dir_curve = self.dir_plot.plot(
            [],
            [],
            pen=pg.mkPen(color=COLORS["warn_amber"], width=1.8),
            connect="finite",
            antialias=False,
        )
        self.dir_curve.setClipToView(True)
        layout.addWidget(self.dir_plot, stretch=2)

    # ------------------------------------------------------------------
    # Public configuration API (purely visual; never mutates DAQ data)
    # ------------------------------------------------------------------

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, m, m, max(4, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self._toolbar_layout.setSpacing(tokens.toolbar_spacing)
        self.live_btn.setMinimumHeight(tokens.button_min_height)
        self.speed_plot.setMinimumHeight(tokens.plot_min_height)
        self.dir_plot.setMinimumHeight(tokens.dir_plot_min_height)
        # Re-apply axis ranges so profile change never introduces negative X/Y
        if self._live_follow:
            self._apply_live_x_range(self._last_t_now)

    def set_window_seconds(self, window_s: int) -> bool:
        w = int(window_s)
        if w not in TIME_WINDOWS_S:
            return False
        self._window_s = w
        self._last_render_key = None
        idx = self.window_combo.findData(w)
        if idx >= 0 and self.window_combo.currentIndex() != idx:
            self.window_combo.blockSignals(True)
            self.window_combo.setCurrentIndex(idx)
            self.window_combo.blockSignals(False)
        self._apply_live_x_range(self._last_t_now)
        self.preferences_changed.emit()
        return True

    def set_max_speed(self, max_speed_mps: float) -> bool:
        """Set manual Y-axis upper bound in [0.1, 50.0] m/s. Rejects invalid values."""
        if isinstance(max_speed_mps, bool):
            return False
        try:
            val = float(max_speed_mps)
        except (TypeError, ValueError):
            return False
        if math.isnan(val) or math.isinf(val):
            return False
        if val < MIN_MANUAL_MAX_SPEED_MPS or val > MAX_MANUAL_MAX_SPEED_MPS:
            return False

        self._manual_max_speed_mps = round(val, 2)
        self._last_render_key = None
        self._syncing_scale_controls = True
        self.scale_spin.setValue(self._manual_max_speed_mps)
        self._sync_scale_preset_to_value(self._manual_max_speed_mps)
        self._syncing_scale_controls = False

        if not self._autoscale_y:
            self._apply_y_range(self._manual_max_speed_mps)
            self._update_out_of_scale_indicator(self._last_visible_max_speed)
        self.preferences_changed.emit()
        return True

    def set_autoscale_y(self, enabled: bool) -> None:
        self._autoscale_y = bool(enabled)
        self._last_render_key = None
        if self.autoscale_cb.isChecked() != self._autoscale_y:
            self.autoscale_cb.blockSignals(True)
            self.autoscale_cb.setChecked(self._autoscale_y)
            self.autoscale_cb.blockSignals(False)

        # Manual controls remain readable; disabled while auto-scale is active
        self.scale_preset_combo.setEnabled(not self._autoscale_y)
        self.scale_spin.setEnabled(not self._autoscale_y)

        if self._autoscale_y:
            self._auto_shrink_counter = 0
            self._out_of_scale_active = False
            self.out_of_scale_label.setVisible(False)
            target = self._compute_auto_target_ymax(self._last_visible_max_speed)
            self._auto_current_ymax = target
            self._apply_y_range(self._auto_current_ymax)
        else:
            # Restore last manual max speed immediately
            self._apply_y_range(self._manual_max_speed_mps)
            self._update_out_of_scale_indicator(self._last_visible_max_speed)
        self.preferences_changed.emit()

    def set_show_direction_plot(self, show: bool) -> None:
        flag = bool(show)
        self._last_render_key = None
        if self.show_dir_cb.isChecked() != flag:
            self.show_dir_cb.blockSignals(True)
            self.show_dir_cb.setChecked(flag)
            self.show_dir_cb.blockSignals(False)
        self.dir_plot.setVisible(flag)
        if flag:
            self.dir_plot.setYRange(0.0, 360.0, padding=0.0)
        self.preferences_changed.emit()

    def get_x_range(self) -> tuple[float, float]:
        xr, _ = self.speed_plot.getViewBox().viewRange()
        return float(xr[0]), float(xr[1])

    def get_y_range(self) -> tuple[float, float]:
        _, yr = self.speed_plot.getViewBox().viewRange()
        return float(yr[0]), float(yr[1])

    def return_to_live(self) -> None:
        """Restore live X-axis tracking and active Y-axis scale cleanly."""
        self._live_follow = True
        self._last_render_key = None
        self._applied_x_range = None
        self._applied_y_max = None
        self.live_btn.setStyleSheet("")
        self._apply_live_x_range(self._last_t_now)
        if self._autoscale_y:
            self._apply_y_range(self._auto_current_ymax)
        else:
            self._apply_y_range(self._manual_max_speed_mps)

    def reset_origin(self) -> None:
        """Reset plot curves and X-axis back to [0, W] on disconnect/reconnect."""
        self._last_t_now = 0.0
        self._last_visible_max_speed = None
        self._auto_shrink_counter = 0
        self._live_follow = True
        self._last_render_key = None
        self._applied_x_range = None
        self._applied_y_max = None
        self.live_btn.setStyleSheet("")
        self.speed_curve.setData([], [])
        self.dir_curve.setData([], [])
        self._out_of_scale_active = False
        self.out_of_scale_label.setVisible(False)
        self._apply_initial_ranges()

    def clear_plot(self) -> None:
        self.reset_origin()

    # ------------------------------------------------------------------
    # Live update from AcquisitionBuffer
    # ------------------------------------------------------------------

    def update_from_buffer(self, buffer: AcquisitionBuffer, *, force: bool = False) -> bool:
        dir_visible = self.dir_plot.isVisible()
        render_key = (
            id(buffer),
            buffer.revision,
            self._window_s,
            self._live_follow,
            self._manual_max_speed_mps,
            self._autoscale_y,
            dir_visible,
            self._max_points,
        )
        if not force and render_key == self._last_render_key:
            if self._autoscale_y and self._live_follow and self._auto_shrink_counter > 0:
                self._update_autoscale_with_hysteresis(self._last_visible_max_speed)
                return True
            self.skipped_updates += 1
            return False

        # Fetch full buffer during manual pan/zoom so user can inspect history inside ring buffer
        window = float(self._window_s) if self._live_follow else None
        data: LivePlotData = buffer.get_plot_data(window_s=window, max_points=self._max_points)

        self._last_render_key = render_key
        self.rendered_updates += 1

        if data.time_s.size == 0:
            self.speed_curve.setData([], [])
            self.dir_curve.setData([], [])
            self._last_t_now = 0.0
            self._last_visible_max_speed = None
            if self._live_follow:
                self._apply_live_x_range(0.0)
                if self._autoscale_y:
                    self._update_autoscale_with_hysteresis(None)
                else:
                    self._apply_y_range(self._manual_max_speed_mps)
                    self._update_out_of_scale_indicator(None)
            return True

        self.speed_curve.setData(data.time_s, data.speed_mps, connect="finite")

        if dir_visible:
            t_dir, d_dir = AcquisitionBuffer.break_direction_wraps(
                data.time_s, data.direction_deg
            )
            self.dir_curve.setData(t_dir, d_dir, connect="finite")

        t_now = max(0.0, float(data.time_s[-1]))
        self._last_t_now = t_now

        # Determine finite valid speeds inside the currently visible X interval
        if self._live_follow:
            x_min = max(0.0, t_now - float(self._window_s))
            x_max = max(float(self._window_s), t_now)
            self._apply_live_x_range(t_now)
        else:
            x_min, x_max = self.get_x_range()

        vis_mask = (data.time_s >= x_min) & (data.time_s <= x_max) & np.isfinite(data.speed_mps)
        vis_speeds = data.speed_mps[vis_mask]
        vis_max: Optional[float] = float(np.max(vis_speeds)) if vis_speeds.size > 0 else None
        self._last_visible_max_speed = vis_max

        if self._autoscale_y:
            if self._live_follow:
                self._update_autoscale_with_hysteresis(vis_max)
            if self._out_of_scale_active:
                self._out_of_scale_active = False
                self.out_of_scale_label.setVisible(False)
        else:
            if self._live_follow:
                self._apply_y_range(self._manual_max_speed_mps)
            self._update_out_of_scale_indicator(vis_max)
        return True

    # ------------------------------------------------------------------
    # Internal axis & hysteresis helpers
    # ------------------------------------------------------------------

    def _apply_initial_ranges(self) -> None:
        self._apply_live_x_range(0.0)
        if self._autoscale_y:
            self._auto_current_ymax = AUTO_SCALE_MIN_YMAX_MPS
            self._apply_y_range(self._auto_current_ymax)
        else:
            self._apply_y_range(self._manual_max_speed_mps)
        self.dir_plot.setYRange(0.0, 360.0, padding=0.0)

    def _apply_live_x_range(self, t_now: float) -> None:
        t_pos = max(0.0, float(t_now))
        w = float(self._window_s)
        if t_pos <= w:
            x_min, x_max = 0.0, w
        else:
            # Quantize right edge to 1.0 s step (exact on integer seconds, 5x fewer AxisItem redraws at 5 Hz)
            step = 1.0 if w >= 30.0 else 0.5
            x_max = math.ceil((t_pos - 1e-6) / step) * step
            x_min = max(0.0, x_max - w)
        target = (x_min, x_max)
        if self._applied_x_range is not None and (
            abs(self._applied_x_range[0] - x_min) < 1e-6
            and abs(self._applied_x_range[1] - x_max) < 1e-6
        ):
            return
        self._applied_x_range = target
        self._programmatic_range_update = True
        try:
            self.speed_plot.setXRange(x_min, x_max, padding=0.0)
        finally:
            self._programmatic_range_update = False

    def _apply_y_range(self, y_max: float) -> None:
        top = max(MIN_MANUAL_MAX_SPEED_MPS, float(y_max))
        if self._applied_y_max is not None and abs(self._applied_y_max - top) < 1e-6:
            return
        self._applied_y_max = top
        self._programmatic_range_update = True
        try:
            vb = self.speed_plot.getViewBox()
            vb.setLimits(xMin=0.0, yMin=0.0, yMax=max(60.0, top * 1.15))
            self.speed_plot.setYRange(0.0, top, padding=0.0)
        finally:
            self._programmatic_range_update = False

    @staticmethod
    def _compute_auto_target_ymax(vis_max_speed: Optional[float]) -> float:
        if vis_max_speed is None or vis_max_speed <= 0.0:
            return AUTO_SCALE_MIN_YMAX_MPS
        return max(AUTO_SCALE_MIN_YMAX_MPS, round(vis_max_speed * AUTO_SCALE_HEADROOM_FACTOR, 2))

    def _update_autoscale_with_hysteresis(self, vis_max_speed: Optional[float]) -> None:
        target = self._compute_auto_target_ymax(vis_max_speed)
        current = self._auto_current_ymax

        if vis_max_speed is not None and vis_max_speed > current * 0.96:
            # Expand immediately so peaks stay comfortably visible
            self._auto_current_ymax = target
            self._auto_shrink_counter = 0
        elif target > current:
            self._auto_current_ymax = target
            self._auto_shrink_counter = 0
        elif target < current * AUTO_SCALE_SHRINK_RATIO:
            # Shrink only after sustained drop to avoid rapid visual jitter
            self._auto_shrink_counter += 1
            if self._auto_shrink_counter >= AUTO_SCALE_SHRINK_HOLD_TICKS:
                self._auto_current_ymax = target
                self._auto_shrink_counter = 0
        else:
            self._auto_shrink_counter = 0

        self._apply_y_range(self._auto_current_ymax)

    def _update_out_of_scale_indicator(self, vis_max_speed: Optional[float]) -> None:
        exceeded = (
            not self._autoscale_y
            and vis_max_speed is not None
            and vis_max_speed > self._manual_max_speed_mps
        )
        if exceeded != self._out_of_scale_active:
            self._out_of_scale_active = exceeded
            self.out_of_scale_label.setVisible(exceeded)

    # ------------------------------------------------------------------
    # Qt Slots
    # ------------------------------------------------------------------

    def _on_window_changed(self) -> None:
        w = int(self.window_combo.currentData())
        self._window_s = w
        self._last_render_key = None
        if self._live_follow:
            self._apply_live_x_range(self._last_t_now)
        else:
            self.return_to_live()
        self.preferences_changed.emit()

    def _on_scale_preset_changed(self) -> None:
        if self._syncing_scale_controls:
            return
        val = float(self.scale_preset_combo.currentData())
        if val > 0.0:
            self.set_max_speed(val)

    def _on_scale_spin_changed(self, value: float) -> None:
        if self._syncing_scale_controls:
            return
        self.set_max_speed(value)

    def _sync_scale_preset_to_value(self, value: float) -> None:
        matched = False
        for i in range(self.scale_preset_combo.count()):
            data = float(self.scale_preset_combo.itemData(i))
            if data > 0.0 and abs(data - value) < 1e-6:
                self.scale_preset_combo.setCurrentIndex(i)
                matched = True
                break
        if not matched:
            custom_idx = self.scale_preset_combo.findData(-1.0)
            if custom_idx >= 0:
                self.scale_preset_combo.setCurrentIndex(custom_idx)

    def _on_autoscale_toggled(self, checked: bool) -> None:
        self.set_autoscale_y(checked)

    def _on_toggle_direction_plot(self, checked: bool) -> None:
        self.set_show_direction_plot(checked)

    def _on_manual_pan_zoom(self) -> None:
        if self._programmatic_range_update:
            return
        self._live_follow = False
        self._last_render_key = None
        self._applied_x_range = None
        self._applied_y_max = None
        self.live_btn.setStyleSheet(
            f"background-color: {COLORS['warn_amber']}; color: #0B1220; font-weight: 700;"
        )
        # Enforce xMin >= 0.0 & yMin >= 0.0 defensively even after mouse drag/wheel
        xr, yr = self.speed_plot.getViewBox().viewRange()
        if xr[0] < 0.0 or yr[0] < 0.0:
            self._programmatic_range_update = True
            try:
                if xr[0] < 0.0:
                    span = max(1.0, float(xr[1] - xr[0]))
                    self.speed_plot.setXRange(0.0, span, padding=0.0)
                if yr[0] < 0.0:
                    yspan = max(1.0, float(yr[1] - yr[0]))
                    self.speed_plot.setYRange(0.0, yspan, padding=0.0)
            finally:
                self._programmatic_range_update = False
