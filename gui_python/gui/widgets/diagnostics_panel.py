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

from gui_python.core.models import DiagnosticsSnapshot, HealthStatus
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS, build_badge_style


HEALTH_BADGE_MAP: dict[HealthStatus, tuple[str, str, str]] = {
    HealthStatus.OFFLINE: ("OFFLINE", COLORS["muted"], "#FFFFFF"),
    HealthStatus.HEALTHY: ("HEALTHY", COLORS["ok_green"], "#0B1220"),
    HealthStatus.DEGRADED: ("DEGRADED", COLORS["warn_amber"], "#0B1220"),
    HealthStatus.CRITICAL: ("CRITICAL", COLORS["err_red"], "#FFFFFF"),
}


class DiagnosticsPanel(QWidget):
    """Diagnostics tab displaying communication counters, queue fill, read-only probes, and log."""

    send_command_requested = Signal(str)
    export_report_requested = Signal()

    def __init__(self, max_log_lines: int = 500, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._max_log_lines = max(100, int(max_log_lines))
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

        self.lbl_health = self._add_field(grid, 4, 0, "Stato salute:")
        self.lbl_health.setText("OFFLINE")
        self.lbl_health.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        self.lbl_jitter = self._add_field(grid, 4, 2, "Jitter (avg/max):")
        self.lbl_deadlines_dup = self._add_field(grid, 4, 4, "Scadenze / Dup.:")
        self.lbl_disk_free = self._add_field(grid, 4, 6, "Disco libero:")

        self.lbl_q_hwm = self._add_field(grid, 5, 0, "Picco coda (HWM):")
        self.lbl_wal = self._add_field(grid, 5, 2, "Commit / WAL:", span=3)
        self.lbl_faults = self._add_field(grid, 5, 6, "Interruzioni:")

        self.lbl_last_err = self._add_field(grid, 6, 0, "Ultimo errore:", span=7)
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

        self.export_report_btn = QPushButton("Esporta report diagnostico")
        self.export_report_btn.setObjectName("SecondaryBtn")
        self.export_report_btn.setToolTip(
            "Esporta uno snapshot JSON completo dello stato salute, metriche DAQ, "
            "storage, riconciliazione ed eventi di guasto recenti."
        )
        self.export_report_btn.clicked.connect(self.export_report_requested.emit)
        cmd_row.addWidget(self.export_report_btn)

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
        for btn in (
            self.ping_btn,
            self.info_btn,
            self.probe_baud_btn,
            self.export_report_btn,
            self.clear_log_btn,
        ):
            btn.setMinimumHeight(tokens.button_min_height)

    def append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def update_diagnostics(
        self,
        diag: DiagnosticsSnapshot,
        *,
        allow_commands: bool,
    ) -> bool:
        total_drops = diag.dropped_samples + diag.dropped_storage_items
        diag_key = (
            diag.total_queries,
            diag.valid_responses,
            diag.timeouts,
            diag.checksum_errors,
            diag.frame_errors,
            diag.sensor_errors,
            diag.range_errors,
            diag.arduino_resets,
            round(diag.effective_rate_hz, 2),
            diag.arduino_state,
            diag.storage_state,
            total_drops,
            diag.sample_queue_size,
            diag.sample_queue_maxsize,
            diag.storage_queue_size,
            diag.storage_queue_maxsize,
            diag.last_raw_message,
            diag.last_error_message,
            diag.health_status,
            round(diag.jitter_ms_avg, 1),
            round(diag.jitter_ms_max, 1),
            diag.missed_deadlines,
            diag.duplicate_samples,
            diag.sample_queue_hwm,
            diag.storage_rows_committed,
            diag.storage_wal_bytes // 1024,
            round(diag.storage_last_commit_ms, 1),
            None if diag.disk_free_mb is None else round(diag.disk_free_mb, 0),
            diag.interruptions_count,
            bool(allow_commands),
        )
        if diag_key == self._last_diag_key:
            self.skipped_updates += 1
            return False
        self._last_diag_key = diag_key
        self.rendered_updates += 1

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

        self.lbl_drops.setText(str(total_drops))
        drop_style = (
            f"font-weight: 700; color: {COLORS['err_red'] if total_drops > 0 else COLORS['ok_green']};"
        )
        if self.lbl_drops.styleSheet() != drop_style:
            self.lbl_drops.setStyleSheet(drop_style)

        self.lbl_q_sample.setText(f"{diag.sample_queue_size} / {diag.sample_queue_maxsize}")
        self.lbl_q_storage.setText(f"{diag.storage_queue_size} / {diag.storage_queue_maxsize}")
        self.lbl_last_msg.setText(diag.last_raw_message or "—")

        h_txt, h_bg, h_fg = HEALTH_BADGE_MAP.get(
            diag.health_status, (diag.health_status.value, COLORS["muted"], "#FFFFFF")
        )
        h_style = build_badge_style(h_bg, h_fg)
        if self.lbl_health.text() != h_txt:
            self.lbl_health.setText(h_txt)
        if self.lbl_health.styleSheet() != h_style:
            self.lbl_health.setStyleSheet(h_style)

        self.lbl_jitter.setText(f"{diag.jitter_ms_avg:.1f} / {diag.jitter_ms_max:.1f} ms")
        self.lbl_deadlines_dup.setText(f"{diag.missed_deadlines} / {diag.duplicate_samples}")
        self.lbl_disk_free.setText(
            f"{diag.disk_free_mb:.0f} MB" if diag.disk_free_mb is not None else "—"
        )
        self.lbl_q_hwm.setText(f"{diag.sample_queue_hwm} / {diag.sample_queue_maxsize}")
        wal_mb = diag.storage_wal_bytes / (1024.0 * 1024.0)
        self.lbl_wal.setText(
            f"{diag.storage_rows_committed} righe • WAL {wal_mb:.2f} MB "
            f"({diag.storage_last_commit_ms:.1f} ms)"
        )
        self.lbl_faults.setText(str(diag.interruptions_count))
        self.lbl_last_err.setText(diag.last_error_message or "Nessuno")

        if self.ping_btn.isEnabled() != allow_commands:
            self.ping_btn.setEnabled(allow_commands)
            self.info_btn.setEnabled(allow_commands)
            self.probe_baud_btn.setEnabled(allow_commands)
        return True
