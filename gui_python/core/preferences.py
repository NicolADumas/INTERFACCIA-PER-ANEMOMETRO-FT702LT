"""Safe persistence for visual GUI preferences with per-profile splitter ratios (RDA-08)."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import json
import logging
import math
import os
from pathlib import Path
from typing import Any, Optional


logger = logging.getLogger(__name__)

VALID_PLOT_WINDOWS_S: tuple[int, ...] = (10, 30, 60, 120, 300, 600)
VALID_PROFILE_KEYS: tuple[str, ...] = ("COMPACT", "STANDARD", "FULL_HD", "EXTENDED", "ULTRA")
VALID_WINDOW_MODES: tuple[str, ...] = ("WINDOWED", "MAXIMIZED", "FULLSCREEN")
VALID_PROFILE_MODES: tuple[str, ...] = ("AUTO", "MANUAL")
VALID_RESOLUTION_PRESETS: tuple[str, ...] = (
    "AUTO",
    "1280x720",
    "1366x768",
    "1440x900",
    "1600x900",
    "1920x1080",
    "1920x1200",
    "2560x1440",
    "3840x2160",
)
MIN_MANUAL_MAX_SPEED_MPS = 0.1
MAX_MANUAL_MAX_SPEED_MPS = 50.0
DEFAULT_MANUAL_MAX_SPEED_MPS = 20.0

DEFAULT_PREFERENCES_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "gui_preferences.json"
)


def parse_resolution_preset(preset: str) -> Optional[tuple[int, int]]:
    """Parse a validated resolution preset like '1920x1080' into (width, height), or None for AUTO."""
    if not isinstance(preset, str) or preset == "AUTO" or preset not in VALID_RESOLUTION_PRESETS:
        return None
    parts = preset.split("x")
    if len(parts) != 2:
        return None
    try:
        return (int(parts[0]), int(parts[1]))
    except ValueError:
        return None


@dataclass
class GuiPreferences:
    """Visual-only GUI state restored safely across sessions.

    Intentionally excludes:
    - Data source mode (never persists SIMULATION startup)
    - COM port auto-connect and measurement auto-start
    """

    window_width: int = 1320
    window_height: int = 860
    window_maximized: bool = False
    preferred_resolution: str = "AUTO"
    window_mode: str = "WINDOWED"
    profile_selection_mode: str = "AUTO"
    manual_profile: str = "FULL_HD"
    v_splitter_sizes: tuple[int, int] = (410, 240)
    h_splitter_sizes: tuple[int, int] = (880, 320)
    profile_splitter_ratios: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    plot_window_s: int = 60
    manual_max_speed_mps: float = DEFAULT_MANUAL_MAX_SPEED_MPS
    autoscale_y: bool = False
    show_direction_plot: bool = False

    def get_splitter_ratios(
        self, profile_name: str, axis_key: str, default_ratios: tuple[float, ...]
    ) -> tuple[float, ...]:
        """Return validated normalized splitter ratios for a given profile and axis ('v'/'h'/'lower')."""
        entry = self.profile_splitter_ratios.get(profile_name)
        if not isinstance(entry, dict):
            return default_ratios
        raw = entry.get(axis_key)
        if not isinstance(raw, list) or len(raw) != len(default_ratios):
            return default_ratios
        try:
            vals = [float(x) for x in raw]
        except (TypeError, ValueError):
            return default_ratios
        if any(math.isnan(v) or math.isinf(v) or v < 0.12 or v > 0.88 for v in vals):
            return default_ratios
        total = sum(vals)
        if total <= 0.0:
            return default_ratios
        return tuple(round(v / total, 4) for v in vals)

    def set_splitter_ratios(
        self, profile_name: str, axis_key: str, sizes: list[int] | tuple[int, ...]
    ) -> None:
        if profile_name not in VALID_PROFILE_KEYS:
            return
        if len(sizes) < 2:
            return
        total = sum(sizes)
        if total <= 0 or any(s <= 0 for s in sizes):
            return
        ratios = [round(s / total, 4) for s in sizes]
        if any(r < 0.12 or r > 0.88 for r in ratios):
            return
        self.profile_splitter_ratios.setdefault(profile_name, {})[axis_key] = ratios

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "GuiPreferences":
        pref_path = Path(path) if path is not None else DEFAULT_PREFERENCES_PATH
        defaults = cls()
        if not pref_path.exists():
            return defaults

        try:
            raw: Any = json.loads(pref_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return defaults
        except Exception as exc:
            logger.warning(
                "Preferenze GUI corrotte (%s), ripristino valori predefiniti: %s",
                pref_path,
                exc,
            )
            return defaults

        width = _safe_int(raw.get("window_width"), defaults.window_width, 960, 7680)
        height = _safe_int(raw.get("window_height"), defaults.window_height, 640, 4320)
        maximized = bool(raw.get("window_maximized", defaults.window_maximized))

        pref_res_raw = raw.get("preferred_resolution", defaults.preferred_resolution)
        preferred_resolution = (
            pref_res_raw
            if isinstance(pref_res_raw, str) and pref_res_raw in VALID_RESOLUTION_PRESETS
            else defaults.preferred_resolution
        )

        # Backward compatibility: legacy JSON has only window_maximized without window_mode
        if "window_mode" in raw:
            wm_raw = raw.get("window_mode")
            window_mode = (
                wm_raw
                if isinstance(wm_raw, str) and wm_raw in VALID_WINDOW_MODES
                else defaults.window_mode
            )
        else:
            window_mode = "MAXIMIZED" if maximized else "WINDOWED"
        maximized = window_mode == "MAXIMIZED"

        pm_raw = raw.get("profile_selection_mode", defaults.profile_selection_mode)
        profile_selection_mode = (
            pm_raw
            if isinstance(pm_raw, str) and pm_raw in VALID_PROFILE_MODES
            else defaults.profile_selection_mode
        )

        mp_raw = raw.get("manual_profile", defaults.manual_profile)
        manual_profile = (
            mp_raw
            if isinstance(mp_raw, str) and mp_raw in VALID_PROFILE_KEYS
            else defaults.manual_profile
        )

        v_sizes = _safe_pair(raw.get("v_splitter_sizes"), defaults.v_splitter_sizes, 120)
        h_sizes = _safe_pair(raw.get("h_splitter_sizes"), defaults.h_splitter_sizes, 180)
        profile_ratios = _safe_profile_ratios(raw.get("profile_splitter_ratios"))

        plot_window = _safe_int(raw.get("plot_window_s"), defaults.plot_window_s, 10, 600)
        if plot_window not in VALID_PLOT_WINDOWS_S:
            plot_window = defaults.plot_window_s

        max_speed = _safe_float(
            raw.get("manual_max_speed_mps"),
            defaults.manual_max_speed_mps,
            MIN_MANUAL_MAX_SPEED_MPS,
            MAX_MANUAL_MAX_SPEED_MPS,
        )
        autoscale_y = bool(raw.get("autoscale_y", defaults.autoscale_y))
        show_dir = bool(raw.get("show_direction_plot", defaults.show_direction_plot))

        return cls(
            window_width=width,
            window_height=height,
            window_maximized=maximized,
            preferred_resolution=preferred_resolution,
            window_mode=window_mode,
            profile_selection_mode=profile_selection_mode,
            manual_profile=manual_profile,
            v_splitter_sizes=v_sizes,
            h_splitter_sizes=h_sizes,
            profile_splitter_ratios=profile_ratios,
            plot_window_s=plot_window,
            manual_max_speed_mps=max_speed,
            autoscale_y=autoscale_y,
            show_direction_plot=show_dir,
        )

    def save(self, path: Optional[Path] = None) -> bool:
        pref_path = Path(path) if path is not None else DEFAULT_PREFERENCES_PATH
        try:
            pref_path.parent.mkdir(parents=True, exist_ok=True)
            data = asdict(self)
            data["v_splitter_sizes"] = list(self.v_splitter_sizes)
            data["h_splitter_sizes"] = list(self.h_splitter_sizes)
            tmp_path = pref_path.with_suffix(pref_path.suffix + ".tmp")
            with tmp_path.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, pref_path)
            return True
        except Exception as exc:
            logger.warning("Impossibile salvare le preferenze GUI in %s: %s", pref_path, exc)
            return False


def _safe_int(val: Any, default: int, lo: int, hi: int) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        iv = int(val)
    except (TypeError, ValueError):
        return default
    return iv if lo <= iv <= hi else default


def _safe_float(val: Any, default: float, lo: float, hi: float) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return default
    if math.isnan(fv) or math.isinf(fv) or fv < lo or fv > hi:
        return default
    return round(fv, 2)


def _safe_pair(val: Any, default: tuple[int, int], min_val: int) -> tuple[int, int]:
    if not isinstance(val, (list, tuple)) or len(val) != 2:
        return default
    try:
        a = int(val[0])
        b = int(val[1])
    except (TypeError, ValueError):
        return default
    if a < min_val or b < min_val or a > 10000 or b > 10000:
        return default
    return (a, b)


def _safe_profile_ratios(raw: Any) -> dict[str, dict[str, list[float]]]:
    cleaned: dict[str, dict[str, list[float]]] = {}
    if not isinstance(raw, dict):
        return cleaned
    for pname, axes in raw.items():
        if pname not in VALID_PROFILE_KEYS or not isinstance(axes, dict):
            continue
        axis_clean: dict[str, list[float]] = {}
        for axis_key, arr in axes.items():
            if axis_key not in ("v", "h", "lower") or not isinstance(arr, list):
                continue
            if len(arr) not in (2, 3):
                continue
            try:
                vals = [float(x) for x in arr]
            except (TypeError, ValueError):
                continue
            if any(math.isnan(v) or math.isinf(v) or v < 0.12 or v > 0.88 for v in vals):
                continue
            total = sum(vals)
            if total > 0.0:
                axis_clean[axis_key] = [round(v / total, 4) for v in vals]
        if axis_clean:
            cleaned[pname] = axis_clean
    return cleaned
