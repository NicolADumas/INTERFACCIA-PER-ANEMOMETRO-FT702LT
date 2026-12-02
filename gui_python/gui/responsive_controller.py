"""Event-driven ResponsiveLayoutController with debounce, hysteresis, and zero-work guards."""

from __future__ import annotations

import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QWidget

from gui_python.gui.design_system import (
    BREAKPOINT_HYSTERESIS_DIP,
    DesignTokens,
    LayoutProfile,
    ProfileSelectionMode,
    ScreenMetrics,
    get_design_tokens,
    resolve_effective_profile,
)


class ResponsiveLayoutController(QObject):
    """Monitors viewport & screen changes and emits profile transitions only when needed.

    Zero-Work guarantees (RDA-09):
    - Never polls resolution on a timer; reacts exclusively to resize/screenChanged events.
    - Debounces rapid interactive window dragging (`debounce_ms = 60 ms`).
    - Applies hysteresis around breakpoints so resizing near a threshold never flickers.
    - Never triggers a layout/QSS rebuild if the active LayoutProfile has not changed.
    """

    profile_changed = Signal(object, object)   # (DesignTokens, ScreenMetrics)
    metrics_updated = Signal(object)           # (ScreenMetrics)

    def __init__(
        self,
        target_widget: QWidget,
        *,
        debounce_ms: int = 60,
        hysteresis_dip: int = BREAKPOINT_HYSTERESIS_DIP,
        on_apply: Optional[Callable[[DesignTokens, ScreenMetrics], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent or target_widget)
        self._target = target_widget
        self._hysteresis_dip = int(hysteresis_dip)
        self._on_apply = on_apply

        self._current_profile: Optional[LayoutProfile] = None
        self._current_tokens: DesignTokens = get_design_tokens(LayoutProfile.COMPACT)
        self._last_metrics: ScreenMetrics = ScreenMetrics.from_widget(target_widget)
        self._screen_override: Optional[QScreen] = None

        self._selection_mode: ProfileSelectionMode = ProfileSelectionMode.AUTO
        self._manual_profile: Optional[LayoutProfile] = None
        self._fallback_active: bool = False
        self._fallback_message: str = ""

        self._apply_count: int = 0
        self._last_apply_ms: float = 0.0

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(max(10, int(debounce_ms)))
        self._debounce_timer.timeout.connect(self._evaluate)

    @property
    def current_profile(self) -> LayoutProfile:
        return self._current_profile or LayoutProfile.COMPACT

    @property
    def current_tokens(self) -> DesignTokens:
        return self._current_tokens

    @property
    def last_metrics(self) -> ScreenMetrics:
        return self._last_metrics

    @property
    def selection_mode(self) -> ProfileSelectionMode:
        return self._selection_mode

    @property
    def manual_profile(self) -> Optional[LayoutProfile]:
        return self._manual_profile

    @property
    def fallback_active(self) -> bool:
        return self._fallback_active

    @property
    def fallback_message(self) -> str:
        return self._fallback_message

    @property
    def apply_count(self) -> int:
        return self._apply_count

    @property
    def last_apply_ms(self) -> float:
        return self._last_apply_ms

    def set_profile_selection(
        self,
        mode: ProfileSelectionMode,
        manual_profile: Optional[LayoutProfile] = None,
        *,
        apply_immediately: bool = True,
        screen: Optional[QScreen] = None,
    ) -> bool:
        """Switch between AUTO viewport selection and safe MANUAL profile selection (DISPLAY-04)."""
        self._selection_mode = mode
        self._manual_profile = manual_profile if mode == ProfileSelectionMode.MANUAL else None
        if apply_immediately:
            return self.apply_now(force=False, screen=screen, use_hysteresis=False)
        return False

    def schedule_update(self, screen: Optional[QScreen] = None) -> None:
        """Schedule a debounced responsive evaluation after resizeEvent / screenChanged."""
        if screen is not None:
            self._screen_override = screen
        self._debounce_timer.start()

    def apply_now(
        self,
        *,
        force: bool = False,
        screen: Optional[QScreen] = None,
        use_hysteresis: bool = True,
    ) -> bool:
        """Evaluate metrics immediately (used on startup, screen change, and tests).

        Returns True if a profile layout rebuild was applied, False if skipped (zero-work).
        """
        self._debounce_timer.stop()
        if screen is not None:
            self._screen_override = screen
        return self._evaluate(force=force, use_hysteresis=use_hysteresis)

    def flush(self) -> bool:
        """Flush any pending debounced resize evaluation immediately."""
        if self._debounce_timer.isActive():
            self._debounce_timer.stop()
            return self._evaluate(force=False, use_hysteresis=True)
        return False

    def _evaluate(self, *, force: bool = False, use_hysteresis: bool = True) -> bool:
        metrics = ScreenMetrics.from_widget(self._target, screen_override=self._screen_override)
        self._screen_override = None
        self._last_metrics = metrics
        self.metrics_updated.emit(metrics)

        hyst = self._hysteresis_dip if (use_hysteresis and not force) else 0
        next_profile, is_fallback, fb_msg = resolve_effective_profile(
            metrics.viewport_width_dip,
            metrics.viewport_height_dip,
            selection_mode=self._selection_mode,
            manual_profile=self._manual_profile,
            current_profile=None if force else self._current_profile,
            hysteresis_dip=hyst,
        )
        self._fallback_active = is_fallback
        self._fallback_message = fb_msg

        if not force and next_profile == self._current_profile:
            return False

        t0 = time.perf_counter()
        tokens = get_design_tokens(next_profile)
        self._current_profile = next_profile
        self._current_tokens = tokens
        if self._on_apply is not None:
            self._on_apply(tokens, metrics)
        self._last_apply_ms = (time.perf_counter() - t0) * 1000.0
        self._apply_count += 1
        self.profile_changed.emit(tokens, metrics)
        return True
