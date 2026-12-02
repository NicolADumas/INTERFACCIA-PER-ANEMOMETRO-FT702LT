"""Consistent dark scientific DAQ theme for FT702LT Wind Acquisition System (V1.1)."""

from __future__ import annotations

from gui_python.core.models import ConnectionState, SessionState


COLORS = {
    "bg_window": "#0F172A",
    "bg_panel": "#1E293B",
    "bg_card": "#162032",
    "bg_input": "#0B1220",
    "border": "#334155",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "accent_cyan": "#38BDF8",
    "accent_blue": "#3B82F6",
    "ok_green": "#22C55E",
    "warn_amber": "#F59E0B",
    "err_red": "#EF4444",
    "sim_violet": "#A855F7",
    "muted": "#64748B",
}


CONNECTION_STATE_LABELS_IT: dict[ConnectionState, tuple[str, str]] = {
    ConnectionState.DISCONNECTED: ("DISCONNESSO", COLORS["muted"]),
    ConnectionState.CONNECTING: ("IN CONNESSIONE", COLORS["accent_blue"]),
    ConnectionState.ARDUINO_CONNECTED: ("ARDUINO CONNESSO", COLORS["accent_cyan"]),
    ConnectionState.WAITING_SENSOR: ("ATTESA SENSORE", COLORS["warn_amber"]),
    ConnectionState.LIVE: ("LIVE", COLORS["ok_green"]),
    ConnectionState.DEGRADED: ("DEGRADATO", COLORS["warn_amber"]),
    ConnectionState.STOPPING: ("ARRESTO...", COLORS["muted"]),
    ConnectionState.ERROR: ("ERRORE", COLORS["err_red"]),
}

SESSION_STATE_LABELS_IT: dict[SessionState, tuple[str, str]] = {
    SessionState.IDLE: ("INATTIVA", COLORS["muted"]),
    SessionState.RECORDING: ("REGISTRAZIONE", COLORS["err_red"]),
    SessionState.FINALIZING: ("FINALIZZAZIONE", COLORS["warn_amber"]),
    SessionState.COMPLETED: ("COMPLETATA", COLORS["ok_green"]),
    SessionState.INTERRUPTED: ("INTERROTTA", COLORS["warn_amber"]),
    SessionState.STORAGE_ERROR: ("ERRORE STORAGE", COLORS["err_red"]),
}


def build_badge_style(bg_hex: str, fg_hex: str = "#0B1220") -> str:
    return (
        f"background-color: {bg_hex}; color: {fg_hex}; "
        "font-weight: 700; padding: 3px 10px; border-radius: 4px; font-size: 11px;"
    )


DARK_DAQ_STYLESHEET = f"""
QMainWindow, QWidget {{
    background-color: {COLORS['bg_window']};
    color: {COLORS['text_primary']};
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}}

QGroupBox {{
    background-color: {COLORS['bg_panel']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    margin-top: 12px;
    padding: 16px 8px 8px 8px;
    font-weight: 600;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    top: 2px;
    padding: 0 6px;
    color: {COLORS['accent_cyan']};
    background-color: {COLORS['bg_panel']};
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QFrame#KpiCard {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    padding: 5px 10px;
}}

QFrame#CompassPanelFrame {{
    background-color: {COLORS['bg_panel']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
}}

QFrame#CompassSubSection {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['border']};
    border-radius: 5px;
}}

QLabel {{
    background-color: transparent;
}}

QLabel#SimBanner {{
    background-color: #4C1D95;
    color: #F5F3FF;
    border: 1px solid {COLORS['sim_violet']};
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 700;
}}

QLabel#WarnBanner {{
    background-color: #78350F;
    color: #FEF3C7;
    border: 1px solid {COLORS['warn_amber']};
    border-radius: 4px;
    padding: 4px 8px;
    font-weight: 600;
}}

QPushButton {{
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 4px;
    padding: 5px 12px;
    min-height: 26px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: #3B82F6;
}}

QPushButton:disabled {{
    background-color: #334155;
    color: #64748B;
}}

QPushButton#DangerBtn {{
    background-color: #DC2626;
}}
QPushButton#DangerBtn:hover {{
    background-color: #EF4444;
}}
QPushButton#DangerBtn:disabled {{
    background-color: #334155;
    color: #64748B;
}}

QPushButton#SuccessBtn {{
    background-color: #16A34A;
}}
QPushButton#SuccessBtn:hover {{
    background-color: #22C55E;
}}
QPushButton#SuccessBtn:disabled {{
    background-color: #334155;
    color: #64748B;
}}

QPushButton#SecondaryBtn {{
    background-color: #334155;
    color: {COLORS['text_primary']};
}}
QPushButton#SecondaryBtn:hover {{
    background-color: #475569;
}}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit {{
    background-color: {COLORS['bg_input']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['border']};
    border-radius: 4px;
    padding: 4px 6px;
    min-height: 24px;
}}

QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {{
    background-color: #1E293B;
    color: #64748B;
}}

QSplitter::handle {{
    background-color: {COLORS['border']};
}}
QSplitter::handle:horizontal {{
    width: 4px;
}}
QSplitter::handle:vertical {{
    height: 4px;
}}

QTabWidget::pane {{
    border: 1px solid {COLORS['border']};
    background-color: {COLORS['bg_panel']};
    border-radius: 4px;
}}

QTabBar::tab {{
    background-color: {COLORS['bg_card']};
    color: {COLORS['text_secondary']};
    padding: 6px 14px;
    border: 1px solid {COLORS['border']};
    border-bottom: none;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {COLORS['bg_panel']};
    color: {COLORS['accent_cyan']};
}}

QTableView {{
    background-color: {COLORS['bg_input']};
    alternate-background-color: #111A2E;
    gridline-color: {COLORS['border']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['border']};
    selection-background-color: #1D4ED8;
}}

QHeaderView::section {{
    background-color: {COLORS['bg_panel']};
    color: {COLORS['text_secondary']};
    padding: 5px;
    border: 1px solid {COLORS['border']};
    font-weight: 600;
}}

QCheckBox {{
    spacing: 6px;
    background-color: transparent;
}}
"""
