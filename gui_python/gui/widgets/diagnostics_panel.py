"""Essential serial & transducer diagnostics panel (V1.3.1 Single Hardware Source)."""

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

from gui_python.core.models import ConnectionState, DiagnosticsSnapshot
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS


class DiagnosticsPanel(QWidget):
    """Streamlined diagnostics showing strictly essential transducer communication metrics."""

    send_command_requested = Signal(str)  # Temporary for legacy Arduino fallback pending FA05

    def __init__(self, max_log_lines: int = 150, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._max_log_lines = max(50, int(max_log_lines))
        self._last_diag_key: tuple | None = None
        self.rendered_updates: int = 0
        self.skipped_updates: int = 0
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        splitter.setChildrenCollapsible(False)

        top_scroll = QScrollArea(self)
        top_scroll.setWidgetResizable(True)
        top_scroll.setFrameShape(QFrame.Shape.NoFrame)

        top_widget = QWidget()
        top_lay = QVBoxLayout(top_widget)
        top_lay.setContentsMargins(2, 2, 2, 2)
        top_lay.setSpacing(6)

        top_box = QGroupBox("Diagnostica Essenziale Comunicazione FT702LT")
        grid = QGridLayout(top_box)
        grid.setContentsMargins(10, 14, 10, 8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(5)

        # Exact 12 essential fields (V1.3.1 Phase 5)
        self.lbl_conn = self._add_field(grid, 0, 0, "Stato connessione:")
        self.lbl_port = self._add_field(grid, 0, 2, "Porta COM:")
        self.lbl_baud = self._add_field(grid, 0, 4, "Baud rate:")
        self.lbl_rate = self._add_field(grid, 0, 6, "Freq. reale / nom.:")

        self.lbl_received = self._add_field(grid, 1, 0, "Campioni ricevuti:")
        self.lbl_valid = self._add_field(grid, 1, 2, "Campioni validi:")
        self.lbl_invalid = self._add_field(grid, 1, 4, "Campioni invalidi:")
        self.lbl_cs_err = self._add_field(grid, 1, 6, "Errori checksum:")

        self.lbl_timeouts = self._add_field(grid, 2, 0, "Timeout:")
        self.lbl_drops = self._add_field(grid, 2, 2, "Campioni persi:")

        self.lbl_last_msg = self._add_field(grid, 3, 0, "Ultimo frame ricevuto:", span=7)
        self.lbl_last_err = self._add_field(grid, 4, 0, "Ultimo errore:", span=7)
        top_lay.addWidget(top_box)

        # Action row: temporary Arduino read-only probes (hidden unless legacy Arduino active) + Clear log
        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(8)

        self.arduino_cmd_container = QWidget()
        ac_lay = QHBoxLayout(self.arduino_cmd_container)
        ac_lay.setContentsMargins(0, 0, 0, 0)
        ac_lay.setSpacing(6)
        ac_lay.addWidget(QLabel("Diagnostica Arduino (legacy):"))
        self.ping_btn = QPushButton("#PING")
        self.ping_btn.setObjectName("SecondaryBtn")
        self.ping_btn.clicked.connect(lambda: self.send_command_requested.emit("#PING"))
        ac_lay.addWidget(self.ping_btn)
        self.info_btn = QPushButton("#INFO")
        self.info_btn.setObjectName("SecondaryBtn")
        self.info_btn.clicked.connect(lambda: self.send_command_requested.emit("#INFO"))
        ac_lay.addWidget(self.info_btn)
        self.probe_baud_btn = QPushButton("#PROBE_BAUD")
        self.probe_baud_btn.setObjectName("SecondaryBtn")
        self.probe_baud_btn.clicked.connect(lambda: self.send_command_requested.emit("#PROBE_BAUD"))
        ac_lay.addWidget(self.probe_baud_btn)
        self.arduino_cmd_container.setVisible(False)
        cmd_row.addWidget(self.arduino_cmd_container)

        cmd_row.addStretch(1)

        self.clear_log_btn = QPushButton("Pulisci eventi")
        self.clear_log_btn.setObjectName("SecondaryBtn")
        self.clear_log_btn.clicked.connect(lambda: self.log_view.clear())
        cmd_row.addWidget(self.clear_log_btn)

        top_lay.addLayout(cmd_row)
        top_scroll.setWidget(top_widget)
        splitter.addWidget(top_scroll)

        # Compact bounded in-RAM serial event trace (max 150 lines, zero disk storage)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(70)
        self.log_view.setMaximumBlockCount(self._max_log_lines)
        self.log_view.setPlaceholderText("Eventi seriali recenti (solo in RAM, max 150 righe)")
        self.log_view.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 11px; color: {COLORS['text_primary']};"
        )
        splitter.addWidget(self.log_view)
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
        allow_arduino_commands: bool = False,
    ) -> bool:
        is_connected = diag.connection_state not in (
            ConnectionState.DISCONNECTED,
            ConnectionState.ERROR,
        )
        diag_key = (
            diag.connection_state,
            diag.com_port,
            diag.baud_rate,
            diag.total_queries,
            diag.valid_responses,
            diag.invalid_responses,
            diag.checksum_errors,
            diag.timeouts,
            diag.dropped_samples,
            round(diag.effective_rate_hz, 2) if is_connected else None,
            round(diag.nominal_rate_hz, 2) if is_connected else None,
            diag.last_raw_message,
            diag.last_error_message,
            bool(allow_arduino_commands),
        )
        if diag_key == self._last_diag_key:
            self.skipped_updates += 1
            return False
        self._last_diag_key = diag_key
        self.rendered_updates += 1

        self.lbl_conn.setText(diag.connection_state.value)
        self.lbl_port.setText(diag.com_port or "—")
        self.lbl_baud.setText(f"{diag.baud_rate} baud" if diag.com_port else "—")
        self.lbl_rate.setText(
            f"{diag.effective_rate_hz:.2f} / {diag.nominal_rate_hz:.1f} Hz"
            if is_connected
            else "N/D"
        )

        self.lbl_received.setText(str(diag.total_queries))
        self.lbl_valid.setText(str(diag.valid_responses))
        self.lbl_invalid.setText(str(diag.invalid_responses))
        self.lbl_cs_err.setText(str(diag.checksum_errors))
        self.lbl_timeouts.setText(str(diag.timeouts))

        self.lbl_drops.setText(str(diag.dropped_samples))
        drop_style = (
            f"font-weight: 700; color: {COLORS['err_red'] if diag.dropped_samples > 0 else COLORS['ok_green']};"
        )
        if self.lbl_drops.styleSheet() != drop_style:
            self.lbl_drops.setStyleSheet(drop_style)

        self.lbl_last_msg.setText(diag.last_raw_message or "—")
        self.lbl_last_err.setText(diag.last_error_message or "Nessuno")

        if self.arduino_cmd_container.isVisible() != allow_arduino_commands:
            self.arduino_cmd_container.setVisible(allow_arduino_commands)
        return True
