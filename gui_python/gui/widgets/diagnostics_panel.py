"""Dedicated diagnostics panel with scrollable counters, command bar, and live log (V1.1)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from gui_python.core.models import DiagnosticsSnapshot
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS


class DiagnosticsPanel(QWidget):
    """Diagnostics tab displaying communication counters, queue fill, read-only probes, and log."""

    send_command_requested = Signal(str)

    def __init__(self, max_log_lines: int = 500, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._max_log_lines = max(100, int(max_log_lines))
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        splitter.setChildrenCollapsible(False)

        # Top scrollable area: counters + read-only command bar
        top_scroll = QScrollArea(self)
        top_scroll.setWidgetResizable(True)
        top_scroll.setFrameShape(QFrame.Shape.NoFrame)

        top_widget = QWidget()
        top_lay = QVBoxLayout(top_widget)
        top_lay.setContentsMargins(2, 2, 2, 2)
        top_lay.setSpacing(6)

        top_box = QGroupBox("Stato Comunicazione, Protocollo e Storage")
        grid = QGridLayout(top_box)
        grid.setContentsMargins(10, 14, 10, 8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)

        self.lbl_queries = self._add_field(grid, 0, 0, "Interrogazioni:")
        self.lbl_valid = self._add_field(grid, 0, 2, "Risposte valide:")
        self.lbl_timeouts = self._add_field(grid, 0, 4, "Timeout:")
        self.lbl_cs_err = self._add_field(grid, 0, 6, "Checksum errati:")

        self.lbl_frame_err = self._add_field(grid, 1, 0, "Errori frame:")
        self.lbl_sensor_err = self._add_field(grid, 1, 2, "Errori sensore:")
        self.lbl_range_err = self._add_field(grid, 1, 4, "Errori range:")
        self.lbl_resets = self._add_field(grid, 1, 6, "Reset Arduino:")

        self.lbl_rate = self._add_field(grid, 2, 0, "Frequenza reale:")
        self.lbl_arduino = self._add_field(grid, 2, 2, "Stato Arduino:")
        self.lbl_storage = self._add_field(grid, 2, 4, "Stato storage:")
        self.lbl_drops = self._add_field(grid, 2, 6, "Perdite coda:")

        self.lbl_q_sample = self._add_field(grid, 3, 0, "Coda campioni:")
        self.lbl_q_storage = self._add_field(grid, 3, 2, "Coda storage:")
        self.lbl_last_msg = self._add_field(grid, 3, 4, "Ultimo messaggio:", span=3)

        self.lbl_last_err = self._add_field(grid, 4, 0, "Ultimo errore:", span=7)
        top_lay.addWidget(top_box)

        # Read-only diagnostic actions (blocked while recording)
        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(8)
        cmd_row.addWidget(QLabel("Diagnostica sola lettura:"))

        self.ping_btn = QPushButton("#PING Arduino")
        self.ping_btn.setObjectName("SecondaryBtn")
        self.ping_btn.clicked.connect(lambda: self.send_command_requested.emit("#PING"))
        cmd_row.addWidget(self.ping_btn)

        self.info_btn = QPushButton("#INFO Config")
        self.info_btn.setObjectName("SecondaryBtn")
        self.info_btn.clicked.connect(lambda: self.send_command_requested.emit("#INFO"))
        cmd_row.addWidget(self.info_btn)

        self.probe_baud_btn = QPushButton("#PROBE_BAUD (19200 / 9600)")
        self.probe_baud_btn.setObjectName("SecondaryBtn")
        self.probe_baud_btn.setToolTip(
            "Verifica in sola lettura se il sensore FT702LT risponde a 19200 o 9600 baud "
            "senza modificare alcun parametro permanente."
        )
        self.probe_baud_btn.clicked.connect(lambda: self.send_command_requested.emit("#PROBE_BAUD"))
        cmd_row.addWidget(self.probe_baud_btn)

        cmd_row.addStretch(1)

        self.clear_log_btn = QPushButton("Pulisci log")
        self.clear_log_btn.setObjectName("SecondaryBtn")
        self.clear_log_btn.clicked.connect(lambda: self.log_view.clear())
        cmd_row.addWidget(self.clear_log_btn)

        top_lay.addLayout(cmd_row)
        top_scroll.setWidget(top_widget)
        splitter.addWidget(top_scroll)

        # Bottom area: bounded log output + note
        log_box = QWidget()
        log_lay = QVBoxLayout(log_box)
        log_lay.setContentsMargins(0, 0, 0, 0)
        log_lay.setSpacing(4)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(80)
        self.log_view.setMaximumBlockCount(self._max_log_lines)
        self.log_view.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 11px; color: {COLORS['text_primary']};"
        )
        log_lay.addWidget(self.log_view, stretch=1)

        note = QLabel(
            "Comandi query FT702LT previsti per versioni future (sola lettura, mai SET in v1.x): "
            "MM, ER, CF, FL, HT, DF, DL, BR."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        log_lay.addWidget(note)

        splitter.addWidget(log_box)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, stretch=1)

    @staticmethod
    def _add_field(
        grid: QGridLayout,
        row: int,
        col: int,
        title: str,
        span: int = 1,
    ) -> QLabel:
        k = QLabel(title)
        k.setStyleSheet(f"color: {COLORS['text_secondary']};")
        v = QLabel("—")
        v.setStyleSheet("font-weight: 600;")
        grid.addWidget(k, row, col)
        grid.addWidget(v, row, col + 1, 1, span)
        return v

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(4, tokens.panel_padding - 4)
            lay.setContentsMargins(m, m, m, m)
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        for btn in (self.ping_btn, self.info_btn, self.probe_baud_btn, self.clear_log_btn):
            btn.setMinimumHeight(tokens.button_min_height)

    def append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def update_diagnostics(
        self,
        diag: DiagnosticsSnapshot,
        *,
        allow_commands: bool,
    ) -> None:
        self.lbl_queries.setText(str(diag.total_queries))
        self.lbl_valid.setText(str(diag.valid_responses))
        self.lbl_timeouts.setText(str(diag.timeouts))
        self.lbl_cs_err.setText(str(diag.checksum_errors))
        self.lbl_frame_err.setText(str(diag.frame_errors))
        self.lbl_sensor_err.setText(str(diag.sensor_errors))
        self.lbl_range_err.setText(str(diag.range_errors))
        self.lbl_resets.setText(str(diag.arduino_resets))
        self.lbl_rate.setText(f"{diag.effective_rate_hz:.2f} Hz")
        self.lbl_arduino.setText(diag.arduino_state)
        self.lbl_storage.setText(diag.storage_state)

        total_drops = diag.dropped_samples + diag.dropped_storage_items
        self.lbl_drops.setText(str(total_drops))
        self.lbl_drops.setStyleSheet(
            f"font-weight: 700; color: {COLORS['err_red'] if total_drops > 0 else COLORS['ok_green']};"
        )

        self.lbl_q_sample.setText(f"{diag.sample_queue_size} / {diag.sample_queue_maxsize}")
        self.lbl_q_storage.setText(f"{diag.storage_queue_size} / {diag.storage_queue_maxsize}")
        self.lbl_last_msg.setText(diag.last_raw_message or "—")
        self.lbl_last_err.setText(diag.last_error_message or "Nessuno")

        self.ping_btn.setEnabled(allow_commands)
        self.info_btn.setEnabled(allow_commands)
        self.probe_baud_btn.setEnabled(allow_commands)
