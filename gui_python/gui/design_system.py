"""Centralized Responsive Desktop Architecture: ScreenMetrics, Breakpoints, and DesignTokens."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget


class LayoutProfile(str, Enum):
    """Five desktop responsive profiles selected from logical viewport dimensions (DIP)."""

    COMPACT = "COMPACT"      # Ref: 1280x720, 1366x768 @100% (or 1920x1080 @150%)
    STANDARD = "STANDARD"    # Ref: 1440x900, 1600x900 @100%
    FULL_HD = "FULL_HD"      # Ref: 1920x1080, 1920x1200 @100% (or 3840x2160 @200%)
    EXTENDED = "EXTENDED"    # Ref: 2560x1440 @100%
    ULTRA = "ULTRA"          # Ref: 3840x2160 @100%


class WindowMode(str, Enum):
    """Supported application window display modes (DISPLAY-03)."""

    WINDOWED = "WINDOWED"
    MAXIMIZED = "MAXIMIZED"
    FULLSCREEN = "FULLSCREEN"


class ProfileSelectionMode(str, Enum):
    """Automatic viewport-driven vs manual layout profile selection (DISPLAY-04)."""

    AUTO = "AUTO"
    MANUAL = "MANUAL"


WINDOW_MODE_LABELS_IT: dict[WindowMode, str] = {
    WindowMode.WINDOWED: "Finestra",
    WindowMode.MAXIMIZED: "Massimizzata",
    WindowMode.FULLSCREEN: "Schermo intero",
}

PROFILE_LABELS_IT: dict[LayoutProfile, str] = {
    LayoutProfile.COMPACT: "Compact",
    LayoutProfile.STANDARD: "Standard",
    LayoutProfile.FULL_HD: "Full HD",
    LayoutProfile.EXTENDED: "Extended",
    LayoutProfile.ULTRA: "Ultra",
}

RESOLUTION_PRESETS: tuple[tuple[str, str], ...] = (
    ("AUTO", "Automatica — Adatta allo schermo"),
    ("1280x720", "1280 × 720"),
    ("1366x768", "1366 × 768"),
    ("1440x900", "1440 × 900"),
    ("1600x900", "1600 × 900"),
    ("1920x1080", "1920 × 1080"),
    ("1920x1200", "1920 × 1200"),
    ("2560x1440", "2560 × 1440"),
    ("3840x2160", "3840 × 2160"),
)

# Minimum safe logical viewport (DIP) required to apply a profile MANUALLY without overlap
PROFILE_MIN_SAFE_VIEWPORT_DIP: dict[LayoutProfile, tuple[int, int]] = {
    LayoutProfile.COMPACT: (640, 480),
    LayoutProfile.STANDARD: (1180, 660),
    LayoutProfile.FULL_HD: (1440, 760),
    LayoutProfile.EXTENDED: (1920, 900),
    LayoutProfile.ULTRA: (2560, 1100),
}


@dataclass(frozen=True)
class DisplaySettingsSnapshot:
    """Atomic snapshot of display configuration for apply, cancel, and timed revert (DISPLAY-06)."""

    preferred_resolution: str = "AUTO"
    window_mode: WindowMode = WindowMode.WINDOWED
    profile_selection_mode: ProfileSelectionMode = ProfileSelectionMode.AUTO
    manual_profile: LayoutProfile = LayoutProfile.FULL_HD
    window_width: int = 1320
    window_height: int = 860


@dataclass(frozen=True)
class DisplayApplyResult:
    """Detailed outcome returned after applying a DisplaySettingsSnapshot."""

    requested_resolution: str
    applied_width_dip: int
    applied_height_dip: int
    resolution_clamped: bool
    window_mode: WindowMode
    profile_selection_mode: ProfileSelectionMode
    requested_profile: Optional[LayoutProfile]
    applied_profile: LayoutProfile
    profile_fallback: bool
    notice_message: str
    needs_confirmation: bool
    apply_latency_ms: float


PROFILE_ORDER: tuple[LayoutProfile, ...] = (
    LayoutProfile.COMPACT,
    LayoutProfile.STANDARD,
    LayoutProfile.FULL_HD,
    LayoutProfile.EXTENDED,
    LayoutProfile.ULTRA,
)

# Minimum recommended logical viewport (1280x720 minus window chrome/taskbar)
MIN_VIEWPORT_WIDTH_DIP = 1100
MIN_VIEWPORT_HEIGHT_DIP = 620

# Breakpoint thresholds in logical Qt DIP (calibrated for window borders + taskbar)
# Note: On Windows a maximized 1920x1080 window has ~1920x1032 available DIP;
# a maximized 1440x900 window has ~1440x852 available DIP;
# a maximized 1280x720 window has ~1280x672 available DIP.
WIDTH_BREAKPOINTS_DIP: dict[LayoutProfile, int] = {
    LayoutProfile.COMPACT: 0,
    LayoutProfile.STANDARD: 1400,
    LayoutProfile.FULL_HD: 1800,
    LayoutProfile.EXTENDED: 2400,
    LayoutProfile.ULTRA: 3200,
}

# Independent vertical constraints so wide-but-short windows do not inflate to Extended/Ultra
HEIGHT_BREAKPOINTS_DIP: dict[LayoutProfile, int] = {
    LayoutProfile.COMPACT: 0,
    LayoutProfile.STANDARD: 780,
    LayoutProfile.FULL_HD: 920,
    LayoutProfile.EXTENDED: 1200,
    LayoutProfile.ULTRA: 1650,
}

# Hysteresis band (DIP) preventing profile flicker when resizing right on a breakpoint
BREAKPOINT_HYSTERESIS_DIP = 32


@dataclass(frozen=True)
class ScreenMetrics:
    """Distinguishes physical pixels, logical screen DIP, available area, and app viewport.

    Qt geometries (`QScreen.geometry()`, `availableGeometry()`, `QWidget.contentsRect()`)
    are ALREADY expressed in logical device-independent pixels (DIP); this class NEVER
    re-divides them by `device_pixel_ratio`.
    """

    screen_name: str
    physical_width_px: int
    physical_height_px: int
    logical_width_dip: int
    logical_height_dip: int
    available_width_dip: int
    available_height_dip: int
    device_pixel_ratio: float
    logical_dpi: float
    viewport_width_dip: int
    viewport_height_dip: int

    @property
    def aspect_ratio(self) -> float:
        return round(self.viewport_width_dip / max(1, self.viewport_height_dip), 3)

    @property
    def is_below_minimum(self) -> bool:
        return (
            self.viewport_width_dip < MIN_VIEWPORT_WIDTH_DIP
            or self.viewport_height_dip < MIN_VIEWPORT_HEIGHT_DIP
        )

    @property
    def scaling_percent(self) -> int:
        return int(round(self.device_pixel_ratio * 100.0))

    @classmethod
    def from_widget(
        cls,
        widget: QWidget,
        screen_override: Optional[QScreen] = None,
    ) -> "ScreenMetrics":
        screen: Optional[QScreen] = screen_override
        if screen is None:
            wh = widget.windowHandle()
            if wh is not None and wh.screen() is not None:
                screen = wh.screen()
            elif widget.screen() is not None:
                screen = widget.screen()
            else:
                screen = QGuiApplication.primaryScreen()

        crect = widget.contentsRect()
        vp_w = max(1, crect.width() if crect.width() > 0 else widget.width())
        vp_h = max(1, crect.height() if crect.height() > 0 else widget.height())

        if screen is None:
            return cls(
                screen_name="unknown",
                physical_width_px=vp_w,
                physical_height_px=vp_h,
                logical_width_dip=vp_w,
                logical_height_dip=vp_h,
                available_width_dip=vp_w,
                available_height_dip=vp_h,
                device_pixel_ratio=1.0,
                logical_dpi=96.0,
                viewport_width_dip=vp_w,
                viewport_height_dip=vp_h,
            )

        geom = screen.geometry()
        avail = screen.availableGeometry()
        dpr = max(0.5, float(screen.devicePixelRatio()))
        dpi = float(screen.logicalDotsPerInch())
        log_w = max(1, geom.width())
        log_h = max(1, geom.height())
        phys_w = int(round(log_w * dpr))
        phys_h = int(round(log_h * dpr))

        return cls(
            screen_name=screen.name() or "primary",
            physical_width_px=phys_w,
            physical_height_px=phys_h,
            logical_width_dip=log_w,
            logical_height_dip=log_h,
            available_width_dip=max(1, avail.width()),
            available_height_dip=max(1, avail.height()),
            device_pixel_ratio=dpr,
            logical_dpi=round(dpi, 1),
            viewport_width_dip=vp_w,
            viewport_height_dip=vp_h,
        )


def select_layout_profile(
    viewport_width_dip: int,
    viewport_height_dip: int,
    current_profile: Optional[LayoutProfile] = None,
    hysteresis_dip: int = BREAKPOINT_HYSTERESIS_DIP,
) -> LayoutProfile:
    """Select responsive LayoutProfile from effective internal viewport dimensions (DIP).

    Combines independent width and height breakpoints (taking the more conservative
    of the two so wide-but-short windows do not expand into Ultra/Extended layouts),
    with optional hysteresis around the active profile's boundaries to avoid flicker.
    """
    w = max(1, int(viewport_width_dip))
    h = max(1, int(viewport_height_dip))

    raw_w_idx = _classify_axis(w, WIDTH_BREAKPOINTS_DIP)
    raw_h_idx = _classify_axis(h, HEIGHT_BREAKPOINTS_DIP)
    raw_idx = min(raw_w_idx, raw_h_idx)

    if current_profile is None or hysteresis_dip <= 0:
        return PROFILE_ORDER[raw_idx]

    cur_idx = PROFILE_ORDER.index(current_profile)
    if raw_idx == cur_idx:
        return current_profile

    if raw_idx > cur_idx:
        # Upgrading: require exceeding target breakpoint + hysteresis on BOTH axes
        target_idx = cur_idx
        for candidate in range(cur_idx + 1, raw_idx + 1):
            p = PROFILE_ORDER[candidate]
            if (
                w >= WIDTH_BREAKPOINTS_DIP[p] + hysteresis_dip
                and h >= HEIGHT_BREAKPOINTS_DIP[p] + hysteresis_dip
            ):
                target_idx = candidate
        return PROFILE_ORDER[target_idx]

    # Downgrading: require falling below current profile threshold - hysteresis on EITHER axis
    target_idx = cur_idx
    for candidate in range(cur_idx, raw_idx, -1):
        p = PROFILE_ORDER[candidate]
        if (
            w < WIDTH_BREAKPOINTS_DIP[p] - hysteresis_dip
            or h < HEIGHT_BREAKPOINTS_DIP[p] - hysteresis_dip
        ):
            target_idx = candidate - 1
        else:
            break
    return PROFILE_ORDER[target_idx]


def _classify_axis(value: int, thresholds: dict[LayoutProfile, int]) -> int:
    best = 0
    for idx, profile in enumerate(PROFILE_ORDER):
        if value >= thresholds[profile]:
            best = idx
    return best


@dataclass(frozen=True)
class DesignTokens:
    """Centralized design tokens for spacing, typography, sizing, and proportions.

    All geometric lengths are in Qt logical DIP; font sizes are in points (pt).
    """

    profile: LayoutProfile
    outer_margin: int
    widget_spacing: int
    panel_padding: int
    group_top_padding: int
    border_radius: int
    control_min_height: int
    button_min_height: int
    table_row_height: int
    base_font_pt: int
    small_font_pt: int
    heading_font_pt: int
    kpi_value_font_pt: int
    toolbar_spacing: int
    plot_min_height: int
    dir_plot_min_height: int
    compass_min_diameter: int
    compass_preferred_diameter: int
    compass_panel_min_width: int
    h_splitter_ratios: tuple[float, float]
    v_splitter_ratios: tuple[float, float]
    lower_layout_mode: str  # "TABS" | "LUT_AND_TABS" | "THREE_PANE"
    statistics_side_by_side: bool


DESIGN_TOKENS_BY_PROFILE: dict[LayoutProfile, DesignTokens] = {
    LayoutProfile.COMPACT: DesignTokens(
        profile=LayoutProfile.COMPACT,
        outer_margin=8,
        widget_spacing=6,
        panel_padding=8,
        group_top_padding=12,
        border_radius=5,
        control_min_height=24,
        button_min_height=24,
        table_row_height=24,
        base_font_pt=9,
        small_font_pt=8,
        heading_font_pt=10,
        kpi_value_font_pt=12,
        toolbar_spacing=4,
        plot_min_height=115,
        dir_plot_min_height=85,
        compass_min_diameter=110,
        compass_preferred_diameter=160,
        compass_panel_min_width=255,
        h_splitter_ratios=(0.73, 0.27),
        v_splitter_ratios=(0.60, 0.40),
        lower_layout_mode="TABS",
        statistics_side_by_side=True,
    ),
    LayoutProfile.STANDARD: DesignTokens(
        profile=LayoutProfile.STANDARD,
        outer_margin=12,
        widget_spacing=8,
        panel_padding=10,
        group_top_padding=14,
        border_radius=6,
        control_min_height=28,
        button_min_height=28,
        table_row_height=26,
        base_font_pt=10,
        small_font_pt=9,
        heading_font_pt=11,
        kpi_value_font_pt=13,
        toolbar_spacing=6,
        plot_min_height=155,
        dir_plot_min_height=110,
        compass_min_diameter=145,
        compass_preferred_diameter=200,
        compass_panel_min_width=285,
        h_splitter_ratios=(0.72, 0.28),
        v_splitter_ratios=(0.58, 0.42),
        lower_layout_mode="TABS",
        statistics_side_by_side=True,
    ),
    LayoutProfile.FULL_HD: DesignTokens(
        profile=LayoutProfile.FULL_HD,
        outer_margin=16,
        widget_spacing=10,
        panel_padding=12,
        group_top_padding=16,
        border_radius=6,
        control_min_height=30,
        button_min_height=30,
        table_row_height=28,
        base_font_pt=10,
        small_font_pt=9,
        heading_font_pt=12,
        kpi_value_font_pt=14,
        toolbar_spacing=8,
        plot_min_height=200,
        dir_plot_min_height=135,
        compass_min_diameter=180,
        compass_preferred_diameter=240,
        compass_panel_min_width=325,
        h_splitter_ratios=(0.73, 0.27),
        v_splitter_ratios=(0.56, 0.44),
        lower_layout_mode="TABS",
        statistics_side_by_side=True,
    ),
    LayoutProfile.EXTENDED: DesignTokens(
        profile=LayoutProfile.EXTENDED,
        outer_margin=20,
        widget_spacing=12,
        panel_padding=16,
        group_top_padding=18,
        border_radius=7,
        control_min_height=32,
        button_min_height=32,
        table_row_height=30,
        base_font_pt=11,
        small_font_pt=10,
        heading_font_pt=13,
        kpi_value_font_pt=16,
        toolbar_spacing=10,
        plot_min_height=260,
        dir_plot_min_height=170,
        compass_min_diameter=220,
        compass_preferred_diameter=300,
        compass_panel_min_width=385,
        h_splitter_ratios=(0.74, 0.26),
        v_splitter_ratios=(0.55, 0.45),
        lower_layout_mode="LUT_AND_TABS",
        statistics_side_by_side=False,
    ),
    LayoutProfile.ULTRA: DesignTokens(
        profile=LayoutProfile.ULTRA,
        outer_margin=24,
        widget_spacing=16,
        panel_padding=20,
        group_top_padding=20,
        border_radius=8,
        control_min_height=36,
        button_min_height=36,
        table_row_height=32,
        base_font_pt=12,
        small_font_pt=10,
        heading_font_pt=14,
        kpi_value_font_pt=18,
        toolbar_spacing=12,
        plot_min_height=340,
        dir_plot_min_height=220,
        compass_min_diameter=260,
        compass_preferred_diameter=360,
        compass_panel_min_width=450,
        h_splitter_ratios=(0.76, 0.24),
        v_splitter_ratios=(0.54, 0.46),
        lower_layout_mode="THREE_PANE",
        statistics_side_by_side=False,
    ),
}


def get_design_tokens(profile: LayoutProfile) -> DesignTokens:
    return DESIGN_TOKENS_BY_PROFILE[profile]


def resolve_effective_profile(
    viewport_width_dip: int,
    viewport_height_dip: int,
    *,
    selection_mode: ProfileSelectionMode = ProfileSelectionMode.AUTO,
    manual_profile: Optional[LayoutProfile] = None,
    current_profile: Optional[LayoutProfile] = None,
    hysteresis_dip: int = BREAKPOINT_HYSTERESIS_DIP,
) -> tuple[LayoutProfile, bool, str]:
    """Resolve effective LayoutProfile respecting AUTO breakpoints or MANUAL safe constraints.

    Returns `(effective_profile, is_fallback, notice_it)`.
    Never forces a manual profile that would cause overlapping widgets on a smaller viewport.
    """
    w = max(1, int(viewport_width_dip))
    h = max(1, int(viewport_height_dip))

    if selection_mode == ProfileSelectionMode.AUTO or manual_profile is None:
        prof = select_layout_profile(
            w, h, current_profile=current_profile, hysteresis_dip=hysteresis_dip
        )
        return (prof, False, "")

    min_w, min_h = PROFILE_MIN_SAFE_VIEWPORT_DIP[manual_profile]
    if w >= min_w and h >= min_h:
        return (manual_profile, False, "")

    # Manual profile exceeds current logical viewport: fall back to highest safe profile <= manual
    req_idx = PROFILE_ORDER.index(manual_profile)
    safe_profile = LayoutProfile.COMPACT
    for idx in range(req_idx - 1, -1, -1):
        cand = PROFILE_ORDER[idx]
        cw, ch = PROFILE_MIN_SAFE_VIEWPORT_DIP[cand]
        if w >= cw and h >= ch:
            safe_profile = cand
            break

    msg = (
        f"Profilo manuale '{PROFILE_LABELS_IT[manual_profile]}' richiede almeno "
        f"{min_w}×{min_h} DIP (viewport attuale {w}×{h} DIP): applicato fallback sicuro "
        f"'{PROFILE_LABELS_IT[safe_profile]}'."
    )
    return (safe_profile, True, msg)


def clamp_window_size_to_available(
    requested_w: int,
    requested_h: int,
    available_w_dip: int,
    available_h_dip: int,
    *,
    frame_margin_w: int = 16,
    frame_margin_h: int = 40,
) -> tuple[int, int, bool]:
    """Clamp requested logical window size safely inside monitor available area (DIP).

    Guarantees window titlebar and close button stay reachable without double-dividing by DPR.
    """
    req_w = max(640, int(requested_w))
    req_h = max(480, int(requested_h))
    avail_w = max(640, int(available_w_dip))
    avail_h = max(480, int(available_h_dip))

    max_safe_w = max(640, avail_w - frame_margin_w) if avail_w > 720 else avail_w
    max_safe_h = max(480, avail_h - frame_margin_h) if avail_h > 560 else avail_h

    applied_w = min(req_w, max_safe_w)
    applied_h = min(req_h, max_safe_h)
    was_clamped = (applied_w < req_w) or (applied_h < req_h)
    return (applied_w, applied_h, was_clamped)
