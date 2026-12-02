"""Entry point for FT702LT Wind Acquisition & Analysis System desktop GUI."""

from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui_python.core.config import AppConfig
from gui_python.gui.main_window import MainWindow
from gui_python.gui.theme import DARK_DAQ_STYLESHEET
from gui_python.simulation.wind_generator import SimulationScenario


def setup_logging(logs_dir: Path, level_name: str, max_bytes: int, backup_count: int) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "ft702lt_daq.log"
    level = getattr(logging, level_name.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s (%(threadName)s): %(message)s"
    )

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)

    root_logger.handlers.clear()
    root_logger.addHandler(file_handler)
    root_logger.addHandler(stream_handler)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FT702LT Wind Acquisition & Analysis System"
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Avvia automaticamente in modalità simulazione senza hardware",
    )
    parser.add_argument(
        "--scenario",
        type=str,
        default=None,
        choices=[s.value for s in SimulationScenario],
        help="Scenario iniziale per la modalità simulazione",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Seed riproducibile per la simulazione",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=None,
        help="Frequenza simulazione in Hz (default 5.0)",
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
        help="Livello logging applicativo",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    config = AppConfig.load(args.config)

    repo_root = Path(__file__).resolve().parents[1]
    logs_dir = Path(config.storage.logs_dir)
    if not logs_dir.is_absolute():
        logs_dir = repo_root / logs_dir
    recordings_dir = Path(config.storage.recordings_dir)
    if not recordings_dir.is_absolute():
        recordings_dir = repo_root / recordings_dir

    setup_logging(
        logs_dir=logs_dir,
        level_name=args.log_level,
        max_bytes=config.storage.log_max_bytes,
        backup_count=config.storage.log_backup_count,
    )

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("FT702LT Wind DAQ")
    app.setStyleSheet(DARK_DAQ_STYLESHEET)

    window = MainWindow(
        config=config,
        recordings_dir=recordings_dir,
        auto_simulate=args.simulate,
        sim_scenario=args.scenario,
        sim_seed=args.seed,
        sim_rate_hz=args.rate,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
