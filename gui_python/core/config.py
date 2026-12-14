"""Configuration loader and strongly typed settings for FT702LT Wind DAQ V1.3.1."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
import json
from pathlib import Path
from typing import Any, Optional


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "default_config.json"


@dataclass
class SerialConfig:
    usb_baud: int = 115200  # Used only by temporary Arduino legacy fallback pending FA05
    rs485_baud: int = 19200
    rs485_alt_baud: int = 9600
    listener_id: str = "01"
    talker_id: str = "WI"
    ready_timeout_s: float = 5.0
    read_timeout_s: float = 0.1
    poll_interval_ms: int = 200


@dataclass
class AcquisitionConfig:
    default_sampling_period_s: float = 1.0
    min_sampling_period_s: float = 0.2
    max_sampling_period_s: float = 3600.0
    default_sampling_mode: str = "SNAPSHOT"
    direction_offset_deg: float = 0.0
    direction_reference: str = "SENSOR_RELATIVE"
    calm_speed_threshold_mps: float = 0.0
    stale_timeout_s: float = 2.0
    degraded_error_threshold: int = 3
    sample_queue_maxsize: int = 2048
    live_buffer_max_seconds: float = 600.0
    live_buffer_max_samples: int = 12000


@dataclass
class GuiConfig:
    refresh_rate_hz: int = 15
    default_plot_window_s: int = 60
    default_max_speed_mps: float = 20.0
    default_autoscale_y: bool = False
    lookup_max_rows: int = 2000
    diagnostics_log_max_lines: int = 150


def _filter_dataclass_fields(dc_cls: type, data: dict[str, Any]) -> dict[str, Any]:
    valid_keys = set(dc_cls.__dataclass_fields__.keys())  # type: ignore[attr-defined]
    return {k: v for k, v in data.items() if k in valid_keys}


@dataclass
class AppConfig:
    app_version: str = "1.3.1"
    sensor_model: str = "FT702LT"
    serial: SerialConfig = field(default_factory=SerialConfig)
    acquisition: AcquisitionConfig = field(default_factory=AcquisitionConfig)
    gui: GuiConfig = field(default_factory=GuiConfig)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        cfg_path = path or DEFAULT_CONFIG_PATH
        if not cfg_path.exists():
            return cls()
        with cfg_path.open("r", encoding="utf-8") as fh:
            raw: dict[str, Any] = json.load(fh)

        gui_raw = dict(raw.get("gui", {}))
        if "lookup_preview_limit" in gui_raw and "lookup_max_rows" not in gui_raw:
            gui_raw["lookup_max_rows"] = gui_raw["lookup_preview_limit"]

        return cls(
            app_version=str(raw.get("app_version", "1.3.1")),
            sensor_model=str(raw.get("sensor_model", "FT702LT")),
            serial=SerialConfig(**_filter_dataclass_fields(SerialConfig, raw.get("serial", {}))),
            acquisition=AcquisitionConfig(
                **_filter_dataclass_fields(AcquisitionConfig, raw.get("acquisition", {}))
            ),
            gui=GuiConfig(**_filter_dataclass_fields(GuiConfig, gui_raw)),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=2, ensure_ascii=False)
