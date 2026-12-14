"""Entry point for FT702LT Wind Acquisition & Analysis System (V1.3.1 Single Hardware Source)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui_python.core.config import AppConfig
from gui_python.gui.main_window import MainWindow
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
        description="FT702LT Wind Acquisition & Analysis System (V1.3.1)"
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


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    config = AppConfig.load(args.config)
    setup_logging(args.log_level)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("FT702LT Wind DAQ")
    app.setStyleSheet(DARK_DAQ_STYLESHEET)

    window = MainWindow(config=config)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
