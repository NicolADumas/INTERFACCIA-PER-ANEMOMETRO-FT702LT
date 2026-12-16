"""Entry point for FT702LT V1.4 — Real-Time Wind Monitoring (CU-Only Architecture).

Direct startup flow:
    Application Start
        -> GuidedSensorSetupDialog (COM open + automated CU verification/configuration)
            -> MainWindow (Continuous Update Real-Time Wind Monitoring)
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from gui_python.core.config import AppConfig
from gui_python.gui.main_window import MainWindow
from gui_python.gui.sensor_setup_dialog import (
    GuidedSensorSetupDialog,
    SensorSetupOutcome,
)
from gui_python.gui.theme import DARK_DAQ_STYLESHEET


def setup_logging(level_name: str) -> None:
    """Configure console-only technical logging (zero permanent log files on disk)."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s (%(threadName)s): %(message)s")
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FT702LT V1.4 — Real-Time Wind Monitoring (Continuous Update)"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Percorso file configurazione JSON personalizzato",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Livello logging console",
    )
    return parser.parse_args(argv)


def create_main_window(
    config: AppConfig,
    *,
    setup_outcome: Optional[SensorSetupOutcome] = None,
    preferences_path: Optional[Path] = None,
) -> MainWindow:
    """Instantiate the CU Real-Time Wind Monitoring MainWindow."""
    window = MainWindow(config=config, preferences_path=preferences_path)
    if setup_outcome is not None and setup_outcome.connected_verified:
        window.apply_verified_cu_setup(
            port=setup_outcome.port,
            baud_rate=setup_outcome.baud_rate,
            acquisition_interval_s=setup_outcome.cu_interval_s,
            listener_id=setup_outcome.listener_id,
            auto_connect=True,
        )
    return window


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    config = AppConfig.load(args.config)
    setup_logging(args.log_level)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("FT702LT Real-Time Wind Monitoring")
    app.setStyleSheet(DARK_DAQ_STYLESHEET)

    # Direct Sensor Setup (mandatory CU verification before opening MainWindow)
    setup_dlg = GuidedSensorSetupDialog(
        default_baud=config.serial.rs485_baud,
        default_interval_s=max(0.2, config.serial.poll_interval_ms / 1000.0),
    )
    if (
        setup_dlg.exec() != QDialog.DialogCode.Accepted
        or setup_dlg.outcome is None
        or not setup_dlg.outcome.connected_verified
    ):
        return 0

    window = create_main_window(config, setup_outcome=setup_dlg.outcome)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
