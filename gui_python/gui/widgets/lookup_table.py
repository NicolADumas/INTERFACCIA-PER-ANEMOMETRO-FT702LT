"""RAM-only Lookup Table widget backed by QAbstractTableModel and 2,000-row FIFO (V1.3)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from gui_python.core.models import LookupRow, QualityCode
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS


COLUMNS: tuple[str, ...] = (
    "Indice",
    "Tempo [s]",
    "Timestamp UTC",
    "Velocità [m/s]",
    "Direzione [°]",
    "Stato sensore",
    "Qualità",
    "Checksum",
)

# Preallocated brushes & alignments (zero per-cell allocation during painting)
_BRUSH_INVALID = QBrush(QColor("#3B151B"))
_BRUSH_PARTIAL = QBrush(QColor("#2A2212"))
_BRUSH_CALM = QBrush(QColor("#13263A"))
_FG_INVALID = QBrush(QColor(COLORS["err_red"]))
_FG_PARTIAL = QBrush(QColor(COLORS["warn_amber"]))
_ALIGN_RIGHT_VCENTER = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
_ALIGN_CENTER = int(Qt.AlignmentFlag.AlignCenter)


class LookupTableModel(QAbstractTableModel):
    """High-performance Qt model displaying temporary LookupRow items held in RAM."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[LookupRow] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(COLUMNS):
                return COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        r = index.row()
        c = index.column()
        if r < 0 or r >= len(self._rows):
            return None
        row = self._rows[r]

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display_value(row, c)
        if role == Qt.ItemDataRole.UserRole:
            return self._sort_value(row, c)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if c in (0, 1, 3, 4):
                return _ALIGN_RIGHT_VCENTER
            return _ALIGN_CENTER
        if role == Qt.ItemDataRole.BackgroundRole:
            if not row.is_valid:
                return _BRUSH_INVALID
            if row.quality_code == QualityCode.PARTIAL_VALID:
                return _BRUSH_PARTIAL
            if row.quality_code == QualityCode.CALM:
                return _BRUSH_CALM
        if role == Qt.ItemDataRole.ForegroundRole:
            if not row.is_valid:
                return _FG_INVALID
            if row.quality_code == QualityCode.PARTIAL_VALID:
                return _FG_PARTIAL
        return None

    @staticmethod
    def _display_value(row: LookupRow, col: int) -> str:
        if col == 0:
            return str(row.sample_index)
        if col == 1:
            return f"{row.t_s:.2f}"
        if col == 2:
            return row.timestamp_utc
        if col == 3:
            return "—" if row.wind_speed_mps is None else f"{row.wind_speed_mps:.2f}"
        if col == 4:
            if row.wind_dir_corrected_deg is None:
                return "—"
            if row.quality_code == QualityCode.CALM:
                return f"CALMA ({row.wind_dir_corrected_deg:.0f}°)"
            return f"{row.wind_dir_corrected_deg:.1f}"
        if col == 5:
            return "—" if row.sensor_status is None else row.sensor_status
        if col == 6:
            return row.quality_code.value
        if col == 7:
            if row.checksum_ok is None:
                return "—"
            return "OK (1)" if row.checksum_ok else "ERR (0)"
        return ""

    @staticmethod
    def _sort_value(row: LookupRow, col: int) -> Any:
        if col == 0:
            return row.sample_index
        if col == 1:
            return row.t_s
        if col == 2:
            return row.timestamp_utc
        if col == 3:
            return -1.0 if row.wind_speed_mps is None else row.wind_speed_mps
        if col == 4:
            return -1.0 if row.wind_dir_corrected_deg is None else row.wind_dir_corrected_deg
        if col == 5:
            return row.sensor_status or ""
        if col == 6:
            return row.quality_code.value
        if col == 7:
            return -1 if row.checksum_ok is None else (1 if row.checksum_ok else 0)
        return ""

    def set_rows(self, rows: list[LookupRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def sync_live_rows(self, rows: list[LookupRow]) -> bool:
        """Incrementally append/slide temporary FIFO rows without resetting the full model."""
        new_len = len(rows)
        old_len = len(self._rows)
        if new_len == 0:
            if old_len > 0:
                self.clear()
                return True
            return False
        if old_len == 0:
            self.beginInsertRows(QModelIndex(), 0, new_len - 1)
            self._rows = list(rows)
            self.endInsertRows()
            return True

        # Zero-Work no-op when slice boundaries are identical
        if (
            new_len == old_len
            and self._rows[0].sample_index == rows[0].sample_index
            and self._rows[-1].sample_index == rows[-1].sample_index
            and self._rows[0].session_id == rows[0].session_id
        ):
            return False

        # Pure tail append
        if (
            new_len > old_len
            and self._rows[0].sample_index == rows[0].sample_index
            and self._rows[-1].sample_index == rows[old_len - 1].sample_index
        ):
            self.beginInsertRows(QModelIndex(), old_len, new_len - 1)
            self._rows.extend(rows[old_len:])
            self.endInsertRows()
            return True

        # Sliding-window FIFO fast path (head evicted while tail appended)
        last_old_idx = self._rows[-1].sample_index
        if rows[-1].sample_index > last_old_idx and rows[0].sample_index > self._rows[0].sample_index:
            drop_n = 0
            while drop_n < old_len and self._rows[drop_n].sample_index < rows[0].sample_index:
                drop_n += 1
            if 0 < drop_n < old_len and self._rows[drop_n].sample_index == rows[0].sample_index:
                self.beginRemoveRows(QModelIndex(), 0, drop_n - 1)
                del self._rows[:drop_n]
                self.endRemoveRows()
                cur_len = len(self._rows)
                if new_len > cur_len:
                    self.beginInsertRows(QModelIndex(), cur_len, new_len - 1)
                    self._rows.extend(rows[cur_len:])
                    self.endInsertRows()
                return True

        self.set_rows(rows)
        return True

    def clear(self) -> None:
        self.beginResetModel()
        self._rows.clear()
        self.endResetModel()


class LookupTableWidget(QWidget):
    """Sortable, auto-scrolling temporary Lookup Table view (fixed 2,000-row RAM FIFO)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last_rendered_count = -1
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        self.info_label = QLabel("Nessun campione LUT acquisito")
        bar.addWidget(self.info_label)
        bar.addStretch(1)

        self.autoscroll_cb = QCheckBox("Scorrimento automatico")
        self.autoscroll_cb.setChecked(True)
        bar.addWidget(self.autoscroll_cb)
        layout.addLayout(bar)

        self.model = LookupTableModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setMinimumHeight(110)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        hdr.setDefaultSectionSize(115)
        hdr.resizeSection(0, 68)   # Indice
        hdr.resizeSection(1, 88)   # Tempo [s]
        hdr.resizeSection(2, 185)  # Timestamp UTC
        hdr.resizeSection(3, 115)  # Velocità [m/s]
        hdr.resizeSection(4, 105)  # Direzione [°]
        hdr.resizeSection(5, 110)  # Stato sensore
        hdr.resizeSection(6, 125)  # Qualità
        layout.addWidget(self.table, stretch=1)

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(4, tokens.panel_padding - 4)
            lay.setContentsMargins(m, m, m, m)
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self.table.verticalHeader().setDefaultSectionSize(tokens.table_row_height)

    def update_rows(
        self,
        rows: list[LookupRow],
        *,
        total_rows: int,
        capacity: int = 2000,
    ) -> None:
        if total_rows == self._last_rendered_count and len(rows) == self.model.rowCount():
            return

        self._last_rendered_count = total_rows
        changed = self.model.sync_live_rows(rows)

        shown = len(rows)
        evicted = max(0, total_rows - shown)
        if total_rows == 0:
            info_txt = f"Nessun campione LUT acquisito (buffer RAM FIFO max {capacity} righe)"
        elif evicted > 0:
            info_txt = (
                f"Buffer RAM FIFO: ultime {shown} righe su {total_rows} generate "
                f"({evicted} più vecchie sostituite — statistiche cumulative sull'intero periodo)"
            )
        else:
            info_txt = f"Righe Lookup Table in RAM: {shown} / {capacity} (generate: {total_rows})"
        if self.info_label.text() != info_txt:
            self.info_label.setText(info_txt)

        if changed and self.autoscroll_cb.isChecked() and self.proxy.rowCount() > 0:
            self.table.scrollToBottom()

    def clear(self) -> None:
        self._last_rendered_count = -1
        self.model.clear()
        self.info_label.setText("Nessun campione LUT acquisito")
