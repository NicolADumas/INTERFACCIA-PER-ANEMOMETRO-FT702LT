"""Safe persistence for visual GUI preferences (never auto-starts simulation or connections)."""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
import logging
import math
import os
from pathlib import Path
from typing import Any, Optional


logger = logging.getLogger(__name__)

VALID_PLOT_WINDOWS_S: tuple[int, ...] = (10, 30, 60, 120, 300, 600)
MIN_MANUAL_MAX_SPEED_MPS = 0.1
MAX_MANUAL_MAX_SPEED_MPS = 50.0
DEFAULT_MANUAL_MAX_SPEED_MPS = 20.0

DEFAULT_PREFERENCES_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "gui_preferences.json"
)


@dataclass
class GuiPreferences:
    """Visual-only GUI state restored safely across sessions.

    Intentionally excludes data source mode (never persists SIMULATION startup),
    COM port auto-connect, and measurement auto-start.
    """

    window_width: int = 1320
    window_height: int = 860
    window_maximized: bool = False
    v_splitter_sizes: tuple[int, int] = (440, 360)
    h_splitter_sizes: tuple[int, int] = (860, 360)
    plot_window_s: int = 60
    manual_max_speed_mps: float = DEFAULT_MANUAL_MAX_SPEED_MPS
    autoscale_y: bool = False
    show_direction_plot: bool = False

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
            logger.warning("Preferenze GUI corrotte (%s), ripristino valori predefiniti: %s", pref_path, exc)
            return defaults

        width = _safe_int(raw.get("window_width"), defaults.window_width, 960, 7680)
        height = _safe_int(raw.get("window_height"), defaults.window_height, 640, 4320)
        maximized = bool(raw.get("window_maximized", defaults.window_maximized))

        v_sizes = _safe_pair(raw.get("v_splitter_sizes"), defaults.v_splitter_sizes, 120)
        h_sizes = _safe_pair(raw.get("h_splitter_sizes"), defaults.h_splitter_sizes, 180)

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
            v_splitter_sizes=v_sizes,
            h_splitter_sizes=h_sizes,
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
