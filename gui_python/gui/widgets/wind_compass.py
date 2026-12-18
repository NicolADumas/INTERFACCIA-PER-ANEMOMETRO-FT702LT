"""Custom Qt meteorological wind compass panel organized into 4 independent vertical areas."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui_python.core.models import (
    ConnectionState,
    QualityCode,
    WindSample,
)
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS, build_badge_style


_CARDINAL_SECTORS_IT: tuple[str, ...] = (
    "N", "NNE", "NE", "ENE",
    "E", "ESE", "SE", "SSE",
    "S", "SSO", "SO", "OSO",
    "O", "ONO", "NO", "NNO",
)


def direction_to_cardinal_it(deg: Optional[float]) -> str:
    """Convert azimuth angle in degrees [0, 360) to Italian 16-point compass sector."""
    if deg is None or math.isnan(deg) or math.isinf(deg):
        return "—"
    idx = int(((float(deg) % 360.0) + 11.25) // 22.5) % 16
    return _CARDINAL_SECTORS_IT[idx]


def shortest_angular_delta(current_deg: float, target_deg: float) -> float:
    """Compute signed shortest angular delta in [-180, 180) from current_deg to target_deg."""
    return ((float(target_deg) - float(current_deg) + 180.0) % 360.0) - 180.0


class CircularDirectionFilter:
    """O(1) time / O(1) memory exponential vector circular filter for compass display stabilization.

    Operates strictly in Cartesian unit-vector space (cos θ, sin θ) WITHOUT per-step renormalization:
        beta = 1 - exp(-dt / tau_signal)
        filtered_x = (1 - beta) * filtered_x + beta * cos(theta)
        filtered_y = (1 - beta) * filtered_y + beta * sin(theta)
        R = sqrt(filtered_x^2 + filtered_y^2) in [0, 1]
        filtered_direction = degrees(atan2(filtered_y, filtered_x)) % 360

    Guarantees:
    - Updated ONLY upon arrival of new valid (non-CALM) samples using monotonic timestamps.
    - Never re-fed at 60 FPS with the same sample.
    - Handles near-zero resultant vectors (opposing/dispersed wind) via coherence hysteresis R.
    - Never alters raw scientific data, numeric readouts, plots, validation, or sensor state.
    """

    def __init__(
        self,
        *,
        tau_signal_s: float = 0.800,
        coherence_low: float = 0.25,
        coherence_high: float = 0.35,
        prolonged_gap_reset_s: float = 5.0,
        prolonged_calm_reset_s: float = 3.0,
    ) -> None:
        self._tau_signal_s: float = max(0.05, min(5.0, float(tau_signal_s)))
        self._coherence_low: float = max(0.05, min(0.9, float(coherence_low)))
        self._coherence_high: float = max(self._coherence_low, min(0.95, float(coherence_high)))
        self._prolonged_gap_reset_s: float = max(1.0, float(prolonged_gap_reset_s))
        self._prolonged_calm_reset_s: float = max(0.5, float(prolonged_calm_reset_s))

        self._fx: float = 0.0
        self._fy: float = 0.0
        self._coherence_r: float = 0.0
        self._filtered_dir_deg: Optional[float] = None
        self._is_coherent: bool = False
        self._initialized: bool = False

        self._last_sample_key: Optional[tuple[str, int, int]] = None
        self._last_valid_ns: Optional[int] = None
        self._calm_since_ns: Optional[int] = None
        self.update_count: int = 0

    @property
    def tau_signal_s(self) -> float:
        return self._tau_signal_s

    def set_tau_signal_s(self, tau_signal_s: float) -> None:
        self._tau_signal_s = max(0.05, min(5.0, float(tau_signal_s)))

    @property
    def filtered_x(self) -> float:
        return self._fx

    @property
    def filtered_y(self) -> float:
        return self._fy

    @property
    def coherence_r(self) -> float:
        return self._coherence_r

    @property
    def filtered_direction_deg(self) -> Optional[float]:
        return self._filtered_dir_deg

    @property
    def is_coherent(self) -> bool:
        return self._is_coherent

    @property
    def initialized(self) -> bool:
        return self._initialized

    def reset(self) -> None:
        """Reset vector filter state cleanly (used on disconnect, error, or prolonged calm)."""
        self._fx = 0.0
        self._fy = 0.0
        self._coherence_r = 0.0
        self._filtered_dir_deg = None
        self._is_coherent = False
        self._initialized = False
        self._last_sample_key = None
        self._last_valid_ns = None
        self._calm_since_ns = None

    def notify_calm(self, sample_monotonic_ns: int) -> None:
        """Track calm duration without feeding meaningless calm directions into the vector filter."""
        if self._calm_since_ns is None:
            self._calm_since_ns = int(sample_monotonic_ns)
        elif (int(sample_monotonic_ns) - self._calm_since_ns) / 1_000_000_000.0 >= self._prolonged_calm_reset_s:
            # Prolonged calm: discard stale pre-calm directional memory
            calm_start = self._calm_since_ns
            self.reset()
            self._calm_since_ns = calm_start

    def update(
        self,
        direction_deg: float,
        sample_monotonic_ns: int,
        *,
        connection_id: str = "",
        sequence_id: int = -1,
    ) -> tuple[Optional[float], float, bool]:
        """Feed one NEW valid corrected direction into the exponential circular vector filter.

        Returns (filtered_direction_deg, coherence_r, is_coherent).
        Ignores duplicate calls for the same sample key or non-advancing monotonic timestamps.
        """
        sample_key = (connection_id, int(sequence_id), int(sample_monotonic_ns))
        if self._last_sample_key == sample_key and self._initialized:
            return self._filtered_dir_deg, self._coherence_r, self._is_coherent

        # Check prolonged calm before clearing calm marker
        if self._calm_since_ns is not None:
            calm_dur_s = (int(sample_monotonic_ns) - self._calm_since_ns) / 1_000_000_000.0
            self._calm_since_ns = None
            if calm_dur_s >= self._prolonged_calm_reset_s:
                self.reset()

        norm_deg = float(direction_deg) % 360.0
        rad = math.radians(norm_deg)
        x = math.cos(rad)
        y = math.sin(rad)

        if not self._initialized or self._last_valid_ns is None:
            self._fx = x
            self._fy = y
            self._coherence_r = 1.0
            self._filtered_dir_deg = norm_deg
            self._is_coherent = True
            self._initialized = True
            self._last_valid_ns = int(sample_monotonic_ns)
            self._last_sample_key = sample_key
            self.update_count += 1
            return self._filtered_dir_deg, self._coherence_r, self._is_coherent

        dt_s = (int(sample_monotonic_ns) - self._last_valid_ns) / 1_000_000_000.0
        if dt_s <= 0.0:
            # Non-monotonic or duplicate timestamp: do not re-feed filter
            self._last_sample_key = sample_key
            return self._filtered_dir_deg, self._coherence_r, self._is_coherent

        if dt_s >= self._prolonged_gap_reset_s:
            # Prolonged interruption / gap: re-anchor cleanly on new direction
            self._fx = x
            self._fy = y
            self._coherence_r = 1.0
            self._filtered_dir_deg = norm_deg
            self._is_coherent = True
            self._last_valid_ns = int(sample_monotonic_ns)
            self._last_sample_key = sample_key
            self.update_count += 1
            return self._filtered_dir_deg, self._coherence_r, self._is_coherent

        beta = 1.0 - math.exp(-dt_s / self._tau_signal_s)
        self._fx = (1.0 - beta) * self._fx + beta * x
        self._fy = (1.0 - beta) * self._fy + beta * y
        r = math.hypot(self._fx, self._fy)
        self._coherence_r = r

        if r < 1e-6:
            # Near-null resultant vector: direction is indeterminate, hold last angle
            self._is_coherent = False
        else:
            if self._is_coherent:
                if r < self._coherence_low:
                    self._is_coherent = False
            else:
                if r >= self._coherence_high:
                    self._is_coherent = True

            if self._is_coherent:
                self._filtered_dir_deg = math.degrees(math.atan2(self._fy, self._fx)) % 360.0

        self._last_valid_ns = int(sample_monotonic_ns)
        self._last_sample_key = sample_key
        self.update_count += 1
        return self._filtered_dir_deg, self._coherence_r, self._is_coherent


class CompassDialCanvas(QWidget):
    """Dedicated QPainter widget (AREA B) drawing ONLY the circular meteorological compass.

    Guarantees:
    - Paints strictly within its own rect.
    - Always keeps a true circle centered inside rectangular containers.
    - Uses QFontMetrics to reserve outer margins so cardinal/intercardinal labels
      and ticks never clip or overflow at any DPI scaling.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._min_diameter = 105
        self._pref_diameter = 155
        self.setMinimumSize(self._min_diameter, self._min_diameter)

        # Explicitly separated graphical state (P4):
        # 1) Scientific validity & target direction
        self._direction_deg: Optional[float] = None
        self._is_active_valid: bool = False
        self._is_calm: bool = False
        # 2) Graphical needle visibility & preserved last rendered angle
        self._needle_visible: bool = False
        self._direction_unstable: bool = False
        self._display_direction_deg: Optional[float] = None
        self._last_display_direction_deg: Optional[float] = None
        # 3) Brief purely-graphical reappear hysteresis after CALM (active only with damping ON)
        self._calm_reappear_min_valid_samples: int = 2
        self._calm_reappear_armed: bool = False
        self._valid_streak_after_calm: int = 0

        # Purely graphical optional circular needle damping (never alters numeric/DAQ data)
        # P3: Monotonic-time exponential damping alpha = 1 - exp(-dt / tau)
        self._damping_enabled: bool = True
        self._damping_tau_s: float = 0.250
        self._damping_epsilon_deg: float = 0.25
        self._max_angular_speed_deg_s: Optional[float] = 240.0
        self._last_anim_ns: Optional[int] = None
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim_timer.setInterval(16)  # ~60 FPS (16 ms QTimer resolution) ONLY while interpolating
        self._anim_timer.timeout.connect(self._on_anim_tick)

        # V1.2 P05 static dial QPixmap cache (rebuilt only on resize/DPR/bounds change)
        self._static_pixmap: Optional[QPixmap] = None
        self._static_cache_key: Optional[tuple] = None
        self.static_cache_builds: int = 0
        self.static_cache_hits: int = 0
        self.paint_count: int = 0

    def invalidate_static_cache(self) -> None:
        self._static_pixmap = None
        self._static_cache_key = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        rect = self.rect()
        if (
            self._static_cache_key is None
            or self._static_cache_key[0] != rect.width()
            or self._static_cache_key[1] != rect.height()
        ):
            self.invalidate_static_cache()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._pref_diameter, self._pref_diameter)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._min_diameter, self._min_diameter)

    def set_diameter_bounds(self, min_diam: int, pref_diam: int) -> None:
        new_min = max(90, int(min_diam))
        new_pref = max(new_min, int(pref_diam))
        if new_min == self._min_diameter and new_pref == self._pref_diameter:
            return
        self._min_diameter = new_min
        self._pref_diameter = new_pref
        self.setMinimumSize(self._min_diameter, self._min_diameter)
        self.invalidate_static_cache()
        self.updateGeometry()
        self.update()

    @property
    def direction_deg(self) -> Optional[float]:
        """Exact target direction in degrees (never altered by graphical damping)."""
        return self._direction_deg

    @property
    def display_direction_deg(self) -> Optional[float]:
        """Purely graphical interpolated angle currently drawn, or None when needle is hidden."""
        if not self._needle_visible:
            return None
        return self._display_direction_deg

    @property
    def last_display_direction_deg(self) -> Optional[float]:
        """Last rendered graphical angle preserved across brief CALM for smooth re-entry."""
        return self._last_display_direction_deg

    @property
    def needle_visible(self) -> bool:
        """Whether the graphical needle is currently visible on the dial."""
        return self._needle_visible

    @property
    def direction_unstable(self) -> bool:
        """Whether directional coherence R indicates an unstable/indeterminate visual direction."""
        return self._direction_unstable

    @property
    def max_angular_speed_deg_s(self) -> Optional[float]:
        """Optional purely graphical angular velocity limit in deg/s (None = uncapped)."""
        return self._max_angular_speed_deg_s

    def set_max_angular_speed_deg_s(self, limit_deg_s: Optional[float]) -> None:
        self._max_angular_speed_deg_s = None if limit_deg_s is None else max(30.0, float(limit_deg_s))

    @property
    def damping_enabled(self) -> bool:
        return self._damping_enabled

    @property
    def damping_tau_s(self) -> float:
        """Exponential graphical damping time constant tau in seconds."""
        return self._damping_tau_s

    def set_damping_tau_s(self, tau_s: float) -> None:
        """Set graphical damping time constant tau (seconds), clamped to [0.02, 2.0]."""
        self._damping_tau_s = max(0.02, min(2.0, float(tau_s)))

    def _start_anim_timer(self) -> None:
        if not self._anim_timer.isActive():
            self._last_anim_ns = time.monotonic_ns()
            self._anim_timer.start()

    def _stop_anim_timer(self) -> None:
        if self._anim_timer.isActive():
            self._anim_timer.stop()
        self._last_anim_ns = None

    @property
    def is_animating(self) -> bool:
        return self._anim_timer.isActive()

    @property
    def is_active_valid(self) -> bool:
        return self._is_active_valid

    @property
    def is_calm(self) -> bool:
        return self._is_calm

    def set_damping_enabled(self, enabled: bool) -> None:
        flag = bool(enabled)
        if flag == self._damping_enabled:
            return
        self._damping_enabled = flag
        if not flag:
            self._stop_anim_timer()
            self._calm_reappear_armed = False
            self._valid_streak_after_calm = 0
            if self._direction_deg is not None and not self._is_calm and self._is_active_valid:
                self._needle_visible = True
                self._display_direction_deg = float(self._direction_deg) % 360.0
                self._last_display_direction_deg = self._display_direction_deg
                self.update()

    def step_damping(
        self,
        alpha: Optional[float] = None,
        dt_s: Optional[float] = None,
    ) -> bool:
        """Advance monotonic-time circular graphical damping by one step; stops on convergence."""
        if (
            not self._damping_enabled
            or not self._is_active_valid
            or self._is_calm
            or not self._needle_visible
            or self._direction_deg is None
            or self._display_direction_deg is None
        ):
            self._stop_anim_timer()
            return False

        now_ns = time.monotonic_ns()
        if dt_s is None:
            if self._last_anim_ns is not None:
                measured_dt = (now_ns - self._last_anim_ns) / 1_000_000_000.0
            else:
                measured_dt = self._anim_timer.interval() / 1000.0
            eff_dt_s = max(0.005, min(0.250, measured_dt))
        else:
            eff_dt_s = max(0.005, min(0.250, float(dt_s)))
        self._last_anim_ns = now_ns

        target = float(self._direction_deg) % 360.0
        current = float(self._display_direction_deg) % 360.0
        delta = shortest_angular_delta(current, target)
        if abs(delta) <= self._damping_epsilon_deg:
            self._display_direction_deg = target
            self._last_display_direction_deg = target
            self._stop_anim_timer()
            self.update()
            return False

        if alpha is not None:
            k = max(0.05, min(1.0, float(alpha)))
        else:
            k = 1.0 - math.exp(-eff_dt_s / self._damping_tau_s)

        step = delta * k
        if self._max_angular_speed_deg_s is not None and alpha is None:
            max_step = self._max_angular_speed_deg_s * eff_dt_s
            if abs(step) > max_step:
                step = math.copysign(max_step, step)
        # Snap cleanly only when residual delta itself is small enough, avoiding premature lock-on
        if abs(delta - step) <= self._damping_epsilon_deg:
            self._display_direction_deg = target
            self._last_display_direction_deg = target
            self._stop_anim_timer()
        else:
            self._display_direction_deg = (current + step) % 360.0
            self._last_display_direction_deg = self._display_direction_deg
        self.update()
        return self._anim_timer.isActive()

    def _on_anim_tick(self) -> None:
        self.step_damping()

    def set_reading(
        self,
        *,
        direction_deg: Optional[float],
        is_active_valid: bool,
        is_calm: bool,
        direction_unstable: bool = False,
    ) -> bool:
        norm_dir = (float(direction_deg) % 360.0) if direction_deg is not None else None
        unstable_flag = bool(direction_unstable) and bool(is_active_valid) and not bool(is_calm)

        # P2 Zero-Work in continuous CALM: when dial is already in CALM with needle hidden,
        # raw direction noise does not alter any painted pixel; keep target updated without paintEvent.
        if (
            is_calm
            and self._is_calm
            and is_active_valid == self._is_active_valid
            and not self._needle_visible
        ):
            self._direction_deg = norm_dir
            self._direction_unstable = False
            self._valid_streak_after_calm = 0
            return False

        same_dir = (norm_dir is None and self._direction_deg is None) or (
            norm_dir is not None
            and self._direction_deg is not None
            and abs(shortest_angular_delta(self._direction_deg, norm_dir)) < 0.05
        )
        # Allow consecutive valid samples while armed in post-CALM reappear hysteresis
        if (
            same_dir
            and is_active_valid == self._is_active_valid
            and is_calm == self._is_calm
            and unstable_flag == self._direction_unstable
            and not (self._calm_reappear_armed and is_active_valid and not is_calm and not self._needle_visible)
        ):
            return False

        prev_visible = self._needle_visible
        prev_active = self._is_active_valid
        prev_unstable = self._direction_unstable
        self._direction_deg = norm_dir
        self._is_active_valid = is_active_valid
        self._is_calm = is_calm
        self._direction_unstable = unstable_flag

        # 1. CALM state: hide needle immediately & stop timer, but preserve _last_display_direction_deg
        #    for smooth graphical continuity (P4) when valid wind returns.
        if is_calm:
            self._stop_anim_timer()
            self._needle_visible = False
            self._direction_unstable = False
            self._display_direction_deg = None
            self._calm_reappear_armed = True
            self._valid_streak_after_calm = 0
            if prev_visible or prev_active != is_active_valid:
                self.update()
                return True
            return False

        # 2. DISCONNECTED / ERROR / INVALID (no direction) or STALE (dimmed pointer)
        if norm_dir is None or not is_active_valid:
            self._stop_anim_timer()
            self._calm_reappear_armed = False
            self._valid_streak_after_calm = 0
            self._direction_unstable = False
            if norm_dir is None:
                # Hard reset on disconnect / invalid measurement
                self._needle_visible = False
                self._display_direction_deg = None
                self._last_display_direction_deg = None
            else:
                # STALE state: show dimmed pointer at last valid direction
                self._needle_visible = True
                self._display_direction_deg = norm_dir
                self._last_display_direction_deg = norm_dir
            self.update()
            return True

        # 3. Active VALID wind reading
        if not self._damping_enabled:
            self._stop_anim_timer()
            self._calm_reappear_armed = False
            self._valid_streak_after_calm = 0
            self._direction_unstable = False
            self._needle_visible = True
            self._display_direction_deg = norm_dir
            self._last_display_direction_deg = norm_dir
            self.update()
            return True

        # P4: Purely graphical reappear hysteresis after CALM to prevent ON/OFF flashing on
        # isolated 0.1 m/s spikes (numeric readout and LIVE badge update immediately).
        if self._calm_reappear_armed and not self._needle_visible:
            self._valid_streak_after_calm += 1
            if self._valid_streak_after_calm < self._calm_reappear_min_valid_samples:
                # Keep needle hidden during single-sample spike; zero unnecessary paint if hub unchanged
                if prev_active != is_active_valid:
                    self.update()
                    return True
                return False
            # Sustained valid wind confirmed: re-show needle smoothly from preserved angle
            self._calm_reappear_armed = False
            self._valid_streak_after_calm = 0

        self._needle_visible = True

        # First-ever valid reading (after startup or disconnect): snap directly with no sweep from None
        start_deg = (
            self._display_direction_deg
            if self._display_direction_deg is not None
            else self._last_display_direction_deg
        )
        if start_deg is None:
            self._stop_anim_timer()
            self._display_direction_deg = norm_dir
            self._last_display_direction_deg = norm_dir
            self.update()
            return True

        self._display_direction_deg = start_deg
        delta = shortest_angular_delta(start_deg, norm_dir)
        if abs(delta) <= self._damping_epsilon_deg:
            self._stop_anim_timer()
            self._display_direction_deg = norm_dir
            self._last_display_direction_deg = norm_dir
            self.update()
            return True

        # Paint immediately when needle becomes visible again or stability tint changes
        if not prev_visible or prev_unstable != unstable_flag:
            self.update()
        self._start_anim_timer()
        return True

    def compute_dial_geometry(self) -> tuple[float, float, float, float]:
        """Compute (cx, cy, circle_radius, label_margin) from real widget size & QFontMetrics."""
        rect = self.rect()
        card_font = QFont(self.font())
        card_font.setPointSize(max(9, min(11, int(min(rect.width(), rect.height()) / 22))))
        card_font.setBold(True)
        fm = QFontMetrics(card_font)
        label_pad = max(fm.horizontalAdvance("NO"), fm.height()) + 6.0

        cx = rect.width() / 2.0
        cy = rect.height() / 2.0
        usable_side = min(rect.width(), rect.height()) - 2.0 * (label_pad + 4.0)
        radius = max(24.0, usable_side / 2.0)
        return cx, cy, radius, label_pad

    def _ensure_static_pixmap(self, width: int, height: int, dpr: float) -> QPixmap:
        key = (width, height, round(dpr, 3), self.font().pointSize())
        if self._static_pixmap is not None and self._static_cache_key == key:
            self.static_cache_hits += 1
            return self._static_pixmap

        phys_w = max(1, int(round(width * dpr)))
        phys_h = max(1, int(round(height * dpr)))
        pm = QPixmap(phys_w, phys_h)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)

        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy, radius, label_pad = self.compute_dial_geometry()

        # 1. Outer circular dial background (strictly circular: rx == ry == radius)
        p.setPen(QPen(QColor(COLORS["border"]), 2.0))
        p.setBrush(QBrush(QColor(COLORS["bg_input"])))
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        # 2. Inner concentric reference rings
        p.setPen(QPen(QColor("#1E293B"), 1.0, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), radius * 0.65, radius * 0.65)
        p.drawEllipse(QPointF(cx, cy), radius * 0.32, radius * 0.32)

        # Crosshair axes
        p.setPen(QPen(QColor("#1E293B"), 1.0))
        p.drawLine(QPointF(cx - radius * 0.80, cy), QPointF(cx + radius * 0.80, cy))
        p.drawLine(QPointF(cx, cy - radius * 0.80), QPointF(cx, cy + radius * 0.80))

        # 3. Graduated angular ticks (every 10°, medium every 30°, major every 90°)
        for deg in range(0, 360, 10):
            rad = math.radians(deg - 90.0)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)
            if deg % 90 == 0:
                inner = radius * 0.82
                pen = QPen(QColor(COLORS["accent_cyan"]), 2.2)
            elif deg % 30 == 0:
                inner = radius * 0.87
                pen = QPen(QColor(COLORS["text_secondary"]), 1.5)
            else:
                inner = radius * 0.92
                pen = QPen(QColor(COLORS["border"]), 1.0)
            p.setPen(pen)
            p.drawLine(
                QPointF(cx + inner * cos_a, cy + inner * sin_a),
                QPointF(cx + radius * 0.99 * cos_a, cy + radius * 0.99 * sin_a),
            )

        # 4. Cardinal (N, E, S, O) & intercardinal (NE, SE, SO, NO) labels outside rim
        base_pt = max(8, min(11, int(radius / 8.0)))
        card_font = QFont(self.font())
        card_font.setPointSize(base_pt)
        card_font.setBold(True)
        inter_font = QFont(self.font())
        inter_font.setPointSize(max(7, base_pt - 2))
        inter_font.setBold(False)

        fm_card = QFontMetrics(card_font)
        fm_inter = QFontMetrics(inter_font)

        labels = (
            (0, "N", True),
            (45, "NE", False),
            (90, "E", True),
            (135, "SE", False),
            (180, "S", True),
            (225, "SO", False),
            (270, "O", True),
            (315, "NO", False),
        )
        show_intercardinal = radius >= 48.0
        for deg, text, is_cardinal in labels:
            if not is_cardinal and not show_intercardinal:
                continue
            rad = math.radians(deg - 90.0)
            fm = fm_card if is_cardinal else fm_inter
            w_txt = fm.horizontalAdvance(text) + 4.0
            h_txt = fm.height() + 2.0
            dist = radius + (label_pad * 0.52)
            lx = cx + dist * math.cos(rad)
            ly = cy + dist * math.sin(rad)

            left = max(1.0, min(width - w_txt - 1.0, lx - w_txt / 2.0))
            top = max(1.0, min(height - h_txt - 1.0, ly - h_txt / 2.0))

            p.setFont(card_font if is_cardinal else inter_font)
            color = (
                COLORS["err_red"]
                if text == "N"
                else (COLORS["text_primary"] if is_cardinal else COLORS["text_secondary"])
            )
            p.setPen(QColor(color))
            p.drawText(QRectF(left, top, w_txt, h_txt), Qt.AlignmentFlag.AlignCenter, text)

        p.end()
        self._static_pixmap = pm
        self._static_cache_key = key
        self.static_cache_builds += 1
        return pm

    def paintEvent(self, event) -> None:  # noqa: N802
        self.paint_count += 1
        rect = self.rect()
        if rect.width() < 80 or rect.height() < 80:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        dpr = max(1.0, float(self.devicePixelRatioF()))
        static_pm = self._ensure_static_pixmap(rect.width(), rect.height(), dpr)
        painter.drawPixmap(0, 0, static_pm)

        cx, cy, radius, _ = self.compute_dial_geometry()

        # 5. Meteorological wind-origin vector (drawn ONLY when needle_visible & not CALM)
        draw_deg = self._display_direction_deg if self._needle_visible else None
        if draw_deg is not None and not self._is_calm:
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(draw_deg)

            if self._is_active_valid and not self._direction_unstable:
                shaft_color = QColor(COLORS["accent_cyan"])
                head_color = QColor(COLORS["warn_amber"])
            elif self._is_active_valid and self._direction_unstable:
                # Visually indicate low directional coherence R while holding steady needle
                shaft_color = QColor(245, 158, 11, 150)
                head_color = QColor(245, 158, 11, 180)
            else:
                # Dimmed pointer for stale/disconnected states (never shown as active live)
                shaft_color = QColor(100, 116, 139, 100)
                head_color = QColor(100, 116, 139, 80)

            outer_y = -radius * 0.80
            head_len = max(10.0, min(18.0, radius * 0.22))
            head_half_w = head_len * 0.45

            # Outer triangle sits at wind-origin azimuth; shaft points inward toward center
            origin_marker = QPolygonF(
                [
                    QPointF(0.0, outer_y),
                    QPointF(-head_half_w, outer_y + head_len),
                    QPointF(head_half_w, outer_y + head_len),
                ]
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(head_color))
            painter.drawPolygon(origin_marker)

            painter.setPen(QPen(shaft_color, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(0.0, outer_y + head_len - 2.0), QPointF(0.0, 0.0))
            painter.restore()

        # 6. Center hub indicator (always visible as clean reference center)
        hub_color = (
            QColor(COLORS["accent_cyan"])
            if self._is_active_valid
            else QColor(COLORS["muted"])
        )
        painter.setPen(QPen(QColor(COLORS["bg_input"]), 1.5))
        painter.setBrush(QBrush(hub_color))
        painter.drawEllipse(QPointF(cx, cy), 5.0, 5.0)


class WindCompassWidget(QFrame):
    """Wind direction panel organized strictly into 4 independent vertical areas:

    AREA A — Header (title + measurement status badge)
    AREA B — Compass graphic canvas (QPainter ONLY, circular)
    AREA C — Numeric readout (degrees + cardinal sector + CALM/STALE/error details)
    AREA D — Geographic alignment configuration (Offset [°], fixed Nord geografico verificato,
             and optional purely-graphical needle damping)
    """

    offset_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CompassPanelFrame")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(250, 235)
        self._last_state_key: Optional[tuple] = None
        self._last_controls_locked: Optional[bool] = None
        self._last_raw_corr_deg: Optional[float] = None
        self.signal_filter = CircularDirectionFilter(tau_signal_s=0.800)
        self.rendered_updates: int = 0
        self.skipped_updates: int = 0
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(4)

        # ---- AREA A: Header (Title + measurement status badge) ----
        self.header_area = QWidget(self)
        header_lay = QHBoxLayout(self.header_area)
        header_lay.setContentsMargins(2, 0, 2, 0)
        header_lay.setSpacing(6)

        self.title_label = QLabel("Direzione del vento")
        self.title_label.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; font-weight: 700; font-size: 12px;"
        )
        header_lay.addWidget(self.title_label)
        header_lay.addStretch(1)

        self.status_badge = QLabel("DISCONNESSO")
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.status_badge.setMinimumWidth(104)
        self.status_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        header_lay.addWidget(self.status_badge)
        root.addWidget(self.header_area, stretch=0)

        # ---- AREA B: Compass graphic canvas (exclusively QPainter dial) ----
        self.dial = CompassDialCanvas(self)
        root.addWidget(self.dial, stretch=1)

        # ---- AREA C: Numeric readout (below dial, fixed height to prevent layout thrashing) ----
        self.readout_area = QFrame(self)
        self.readout_area.setObjectName("CompassSubSection")
        self.readout_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        readout_lay = QVBoxLayout(self.readout_area)
        readout_lay.setContentsMargins(6, 3, 6, 3)
        readout_lay.setSpacing(2)

        self._numeric_font_px: int = 15
        self._detail_font_px: int = 10

        self.numeric_dir_label = QLabel("---° — —")
        self.numeric_dir_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.numeric_dir_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.numeric_dir_label.setStyleSheet(
            f"color: {COLORS['muted']}; font-size: {self._numeric_font_px}px; font-weight: 700;"
        )
        readout_lay.addWidget(self.numeric_dir_label)

        self.detail_label = QLabel("Provenienza vento • Sorgente disconnessa")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        self.detail_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.detail_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: {self._detail_font_px}px;"
        )
        readout_lay.addWidget(self.detail_label)
        self._lock_readout_metrics()
        root.addWidget(self.readout_area, stretch=0)

        # ---- AREA D: Directional configuration (strictly below dial & readout) ----
        self.config_area = QFrame(self)
        self.config_area.setObjectName("CompassSubSection")
        form = QFormLayout(self.config_area)
        form.setContentsMargins(6, 4, 6, 4)
        form.setHorizontalSpacing(6)
        form.setVerticalSpacing(4)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.offset_label = QLabel("Offset [°]:")
        self.offset_spin = QDoubleSpinBox()
        self.offset_spin.setRange(0.0, 359.9)
        self.offset_spin.setSingleStep(1.0)
        self.offset_spin.setDecimals(1)
        self.offset_spin.setSuffix(" °")
        self.offset_spin.setToolTip(
            "Offset angolare software: (direzione_sensore + offset) mod 360°. "
            "Coerente tra bussola, valore numerico e grafico; non modifica il registro CF del sensore. "
            "Il riferimento geografico è verificato solo dopo allineamento fisico esplicito (R05)."
        )
        self.offset_spin.valueChanged.connect(self._on_offset_spin_changed)
        form.addRow(self.offset_label, self.offset_spin)

        self.ref_label = QLabel("Riferimento:")
        self.ref_value_label = QLabel("Relativo al sensore (non verificato)")
        self.ref_value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-weight: 600;"
        )
        self.ref_value_label.setToolTip(
            "Riferimento predefinito relativo al datum del sensore FT702LT (non verificato geograficamente). "
            "0° = datum sensore + offset software, senso orario, provenienza del vento."
        )
        form.addRow(self.ref_label, self.ref_value_label)

        self.damping_checkbox = QCheckBox("Smorzamento grafico lancetta")
        self.damping_checkbox.setChecked(True)
        self.damping_checkbox.setToolTip(
            "Attiva il filtro circolare direzionale e lo smorzamento grafico 60 FPS della lancetta "
            "(percorso minimo 359°↔0°). Disattivandolo entrambi i filtri visivi vengono bypassati; "
            "non altera mai valori numerici, grafici né parametri del sensore."
        )
        self.damping_checkbox.toggled.connect(self._on_damping_toggled)
        form.addRow(self.damping_checkbox)

        root.addWidget(self.config_area, stretch=0)

    def _lock_readout_metrics(self) -> None:
        """Reserve fixed vertical geometry for header badge and readout labels (P1 anti-thrashing).

        Ensures state transitions (CALMA <-> LIVE <-> STALE <-> ERRORE) and 1-vs-2-line wrapping
        of detail_label never change Area A / Area C height and therefore never resize Area B.
        """
        badge_font = QFont(self.font())
        badge_font.setPixelSize(11)
        badge_font.setBold(True)
        badge_h = QFontMetrics(badge_font).height() + 8
        self.status_badge.setFixedHeight(badge_h)

        num_font = QFont(self.font())
        num_font.setPixelSize(self._numeric_font_px)
        num_font.setBold(True)
        num_h = QFontMetrics(num_font).height() + 4
        self.numeric_dir_label.setFixedHeight(num_h)

        det_font = QFont(self.font())
        det_font.setPixelSize(self._detail_font_px)
        det_fm = QFontMetrics(det_font)
        # Always reserve exactly 2 wrapped lines so 1-line <-> 2-line changes never bounce layout
        det_h = det_fm.lineSpacing() * 2 + 4
        self.detail_label.setFixedHeight(det_h)

        # Lock readout_area total height (top/bottom margins 3+3 + spacing 2 + border 2)
        self.readout_area.setFixedHeight(num_h + det_h + 10)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        """Apply responsive DesignTokens while strictly preserving the 4 vertical areas."""
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, max(5, m - 2), m, max(5, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self.dial.set_diameter_bounds(
            tokens.compass_min_diameter, tokens.compass_preferred_diameter
        )
        self.title_label.setStyleSheet(
            f"color: {COLORS['accent_cyan']}; font-weight: 700; font-size: {tokens.heading_font_pt}pt;"
        )
        self._lock_readout_metrics()
        self.setMinimumWidth(tokens.compass_panel_min_width)

    def _on_offset_spin_changed(self, value: float) -> None:
        if abs(float(value) % 360.0) > 1e-6:
            self._set_lbl(self.ref_value_label, "Relativo + offset (non verificato)")
        else:
            self._set_lbl(self.ref_value_label, "Relativo al sensore (non verificato)")
        self.offset_changed.emit(value)

    def _on_damping_toggled(self, enabled: bool) -> None:
        """Toggle both visual filters (CircularDirectionFilter + graphical needle damping) cleanly."""
        self.dial.set_damping_enabled(enabled)
        if not enabled:
            # Bypass both visual filters immediately on current live direction if valid
            if self._last_raw_corr_deg is not None and self.dial.is_active_valid and not self.dial.is_calm:
                self.dial.set_reading(
                    direction_deg=self._last_raw_corr_deg,
                    is_active_valid=True,
                    is_calm=False,
                    direction_unstable=False,
                )
        else:
            # Re-anchor signal filter cleanly on next incoming sample to avoid stale jumps
            self.signal_filter.reset()
        self._last_state_key = None

    def set_controls_locked(self, locked: bool) -> None:
        """Lock/unlock geographic offset control cleanly."""
        flag = bool(locked)
        if flag == self._last_controls_locked:
            return
        self._last_controls_locked = flag
        self.offset_spin.setEnabled(not flag)

    @staticmethod
    def _set_lbl(lbl: QLabel, text: str, style: Optional[str] = None) -> None:
        if lbl.text() != text:
            lbl.setText(text)
        if style is not None and lbl.styleSheet() != style:
            lbl.setStyleSheet(style)

    def update_state(
        self,
        *,
        conn_state: ConnectionState,
        last_sample: Optional[WindSample],
        last_valid_sample: Optional[WindSample],
        is_stale: bool,
        last_valid_age_s: Optional[float],
    ) -> bool:
        # Advance O(1) circular signal filter strictly on NEW valid (non-CALM) samples using
        # monotonic timestamps — NEVER re-fed at 60 FPS or on repeated identical samples.
        damping_on = self.dial.damping_enabled
        if conn_state in (
            ConnectionState.DISCONNECTED,
            ConnectionState.ERROR,
            ConnectionState.CONNECTING,
        ):
            self.signal_filter.reset()
            self._last_raw_corr_deg = None
        elif last_sample is not None and last_sample.is_valid and not is_stale:
            if last_sample.quality_code == QualityCode.CALM:
                self.signal_filter.notify_calm(last_sample.received_monotonic_ns)
            elif last_sample.wind_dir_corrected_deg is not None:
                self._last_raw_corr_deg = float(last_sample.wind_dir_corrected_deg)
                if damping_on:
                    self.signal_filter.update(
                        self._last_raw_corr_deg,
                        last_sample.received_monotonic_ns,
                        connection_id=last_sample.connection_id,
                        sequence_id=last_sample.sequence_id,
                    )

        filt_dir = self.signal_filter.filtered_direction_deg if damping_on else None
        filt_coh = self.signal_filter.is_coherent if damping_on else True
        filt_r_bucket = round(self.signal_filter.coherence_r, 2) if (damping_on and not filt_coh) else None

        age_bucket = (
            round(last_valid_age_s, 1)
            if (last_valid_age_s is not None and (is_stale or (last_sample is not None and not last_sample.is_valid)))
            else None
        )
        state_key = (
            conn_state,
            None if last_sample is None else (
                last_sample.quality_code,
                last_sample.is_valid,
                last_sample.wind_dir_corrected_deg,
                last_sample.wind_dir_raw_deg,
                last_sample.wind_speed_mps,
            ),
            None if last_valid_sample is None else last_valid_sample.wind_dir_corrected_deg,
            is_stale,
            age_bucket,
            damping_on,
            None if filt_dir is None else round(filt_dir, 2),
            filt_coh,
            filt_r_bucket,
        )
        if state_key == self._last_state_key:
            self.skipped_updates += 1
            return False
        self._last_state_key = state_key
        self.rendered_updates += 1

        if conn_state in (
            ConnectionState.DISCONNECTED,
            ConnectionState.ERROR,
            ConnectionState.CONNECTING,
        ):
            badge_txt = "ERRORE" if conn_state == ConnectionState.ERROR else "DISCONNESSO"
            badge_col = COLORS["err_red"] if conn_state == ConnectionState.ERROR else COLORS["muted"]
            self._set_lbl(self.status_badge, badge_txt, build_badge_style(badge_col, "#FFFFFF"))
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self._set_lbl(
                self.numeric_dir_label,
                "---°",
                f"color: {COLORS['muted']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
            )
            self._set_lbl(self.detail_label, "Provenienza vento • Sorgente non connessa")
            return True

        if last_sample is None:
            self._set_lbl(
                self.status_badge,
                "ATTESA DATI",
                build_badge_style(COLORS["warn_amber"], "#0B1220"),
            )
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self._set_lbl(
                self.numeric_dir_label,
                "---°",
                f"color: {COLORS['muted']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
            )
            self._set_lbl(self.detail_label, "In attesa della prima risposta valida FT702LT...")
            return True

        if is_stale:
            age_txt = f"{last_valid_age_s:.1f} s" if last_valid_age_s is not None else "?"
            self._set_lbl(
                self.status_badge,
                "STALE",
                build_badge_style(COLORS["warn_amber"], "#0B1220"),
            )
            self.dial.set_reading(
                direction_deg=(
                    last_valid_sample.wind_dir_corrected_deg if last_valid_sample else None
                ),
                is_active_valid=False,
                is_calm=False,
            )
            self._set_lbl(
                self.numeric_dir_label,
                "---° — STALE",
                f"color: {COLORS['warn_amber']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
            )
            if last_valid_sample and last_valid_sample.wind_dir_corrected_deg is not None:
                self._set_lbl(
                    self.detail_label,
                    f"Dato obsoleto — ultima valida: {last_valid_sample.wind_dir_corrected_deg:05.1f}° ({age_txt} fa)",
                )
            else:
                self._set_lbl(self.detail_label, f"Dato obsoleto ({age_txt} fa)")
            return True

        if not last_sample.is_valid:
            # Never present last valid direction as an active live reading
            age_txt = f" ({last_valid_age_s:.1f} s fa)" if last_valid_age_s is not None else ""
            self._set_lbl(
                self.status_badge,
                last_sample.quality_code.value,
                build_badge_style(COLORS["err_red"], "#FFFFFF"),
            )
            self.dial.set_reading(direction_deg=None, is_active_valid=False, is_calm=False)
            self._set_lbl(
                self.numeric_dir_label,
                "---° — ERRORE",
                f"color: {COLORS['err_red']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
            )
            if last_valid_sample and last_valid_sample.wind_dir_corrected_deg is not None:
                self._set_lbl(
                    self.detail_label,
                    f"Misura non valida [{last_sample.quality_code.value}] • "
                    f"ultima valida: {last_valid_sample.wind_dir_corrected_deg:05.1f}°{age_txt}",
                )
            else:
                self._set_lbl(
                    self.detail_label,
                    f"Misura non valida: {last_sample.quality_code.value}",
                )
            return True

        if last_sample.quality_code == QualityCode.CALM:
            self._set_lbl(
                self.status_badge,
                "CALMA",
                build_badge_style(COLORS["accent_cyan"], "#0B1220"),
            )
            self.dial.set_reading(
                direction_deg=last_sample.wind_dir_corrected_deg,
                is_active_valid=True,
                is_calm=True,
            )
            self._set_lbl(
                self.numeric_dir_label,
                "CALMA — dir. N/S",
                f"color: {COLORS['accent_cyan']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
            )
            self._set_lbl(
                self.detail_label,
                f"0.0 m/s • direzione grezza {last_sample.wind_dir_raw_deg}° non significativa",
            )
            return True

        # Valid active wind reading (raw numeric readout ALWAYS reflects instantaneous sample)
        corr = float(last_sample.wind_dir_corrected_deg or 0.0)
        sector = direction_to_cardinal_it(corr)
        self._set_lbl(
            self.status_badge,
            "LIVE",
            build_badge_style(COLORS["ok_green"], "#0B1220"),
        )
        if damping_on and filt_dir is not None:
            dial_target = filt_dir
            dir_unstable = not filt_coh
        else:
            dial_target = corr
            dir_unstable = False

        self.dial.set_reading(
            direction_deg=dial_target,
            is_active_valid=True,
            is_calm=False,
            direction_unstable=dir_unstable,
        )
        self._set_lbl(
            self.numeric_dir_label,
            f"{corr:05.1f}° — {sector}",
            f"color: {COLORS['text_primary']}; font-size: {self._numeric_font_px}px; font-weight: 700;",
        )
        spd_txt = (
            f"{last_sample.wind_speed_mps:.1f} m/s"
            if last_sample.wind_speed_mps is not None
            else "--.- m/s"
        )
        if dir_unstable:
            detail_txt = (
                f"Provenienza • {spd_txt} • Grezza: {last_sample.wind_dir_raw_deg}° • "
                f"Dir. instabile (R={self.signal_filter.coherence_r:.2f})"
            )
        else:
            detail_txt = f"Provenienza • {spd_txt} • Grezza: {last_sample.wind_dir_raw_deg}°"
        self._set_lbl(self.detail_label, detail_txt)
        return True
