"""QTableView + QAbstractTableModel Lookup Table viewer with bounded preview & SQLite paging."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from gui_python.core.models import LookupRow, QualityCode
from gui_python.gui.design_system import DesignTokens
from gui_python.storage.session_storage import SessionStorage


COLUMNS: tuple[tuple[str, str], ...] = (
    ("sample_index", "Indice"),
    ("t_s", "Tempo [s]"),
    ("timestamp_utc", "Timestamp UTC"),
    ("wind_speed_mps", "Velocità [m/s]"),
    ("wind_dir_deg", "Direzione [°]"),
    ("status", "Stato sensore"),
    ("quality", "Qualità"),
    ("checksum_ok", "Checksum"),
)


# Preallocated QBrush constants avoid per-cell QBrush/QColor allocations during table repaints (C04)
_BRUSH_INVALID = QBrush(QColor(127, 29, 29, 110))
_BRUSH_PARTIAL = QBrush(QColor(120, 53, 15, 110))
_BRUSH_CALM = QBrush(QColor(12, 74, 110, 90))
_FG_INVALID = QBrush(QColor("#FCA5A5"))
_FG_PARTIAL = QBrush(QColor("#FCD34D"))
_ALIGN_CENTER = int(Qt.AlignmentFlag.AlignCenter)
_ALIGN_LEFT = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)


class LookupTableModel(QAbstractTableModel):
    """Dedicated Qt model backing QTableView without creating per-cell widgets."""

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

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(COLUMNS):
            return COLUMNS[section][1]
        return str(section + 1)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display_value(row, col)

        if role == Qt.ItemDataRole.UserRole:
            # Numeric sort key for proxy sorting
            return self._sort_value(row, col)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return _ALIGN_CENTER if col in (0, 1, 3, 4, 5, 7) else _ALIGN_LEFT

        if role == Qt.ItemDataRole.BackgroundRole:
            if not row.is_valid:
                return _BRUSH_INVALID
            if row.quality_code == QualityCode.PARTIAL_VALID:
                return _BRUSH_PARTIAL
            if row.quality_code == QualityCode.CALM:
                return _BRUSH_CALM
            return None

        if role == Qt.ItemDataRole.ForegroundRole:
            if not row.is_valid:
                return _FG_INVALID
            if row.quality_code == QualityCode.PARTIAL_VALID:
                return _FG_PARTIAL
            return None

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
            if row.wind_dir_corrected_deg is None or row.quality_code == QualityCode.CALM:
                return "—"
            return f"{row.wind_dir_corrected_deg:.1f}"
        if col == 5:
            return "—" if row.sensor_status is None else row.sensor_status
        if col == 6:
            return row.quality_code.value
        if col == 7:
            if row.checksum_ok is None:
                return "—"
            return "OK" if row.checksum_ok else "ERR"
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
        """Incrementally append new live rows without resetting the entire model (P05.4)."""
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

        # Fast-path: pure append to tail (same first sample_index, new tail rows)
        if (
            new_len > old_len
            and self._rows[0].sample_index == rows[0].sample_index
            and self._rows[-1].sample_index == rows[old_len - 1].sample_index
        ):
            self.beginInsertRows(QModelIndex(), old_len, new_len - 1)
            self._rows.extend(rows[old_len:])
            self.endInsertRows()
            return True

        # Sliding-window fast-path: tail advanced by k rows while head dropped k rows
        last_old_idx = self._rows[-1].sample_index
        if rows[-1].sample_index > last_old_idx and rows[0].sample_index > self._rows[0].sample_index:
            # Find overlap point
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
    """Sortable, auto-scrolling Lookup Table view with SQLite paging for large sessions."""

    def __init__(self, page_size: int = 1000, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._page_size = max(100, int(page_size))
        self._current_page = 0
        self._total_rows = 0
        self._db_path: Optional[Path] = None
        self._manual_paging = False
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

        self.prev_btn = QPushButton("◀ Pag. prec.")
        self.prev_btn.setObjectName("SecondaryBtn")
        self.prev_btn.clicked.connect(self._prev_page)
        bar.addWidget(self.prev_btn)

        self.page_label = QLabel("Live")
        bar.addWidget(self.page_label)

        self.next_btn = QPushButton("Pag. succ. ▶")
        self.next_btn.setObjectName("SecondaryBtn")
        self.next_btn.clicked.connect(self._next_page)
        bar.addWidget(self.next_btn)

        self.latest_btn = QPushButton("Ultime righe")
        self.latest_btn.setObjectName("SecondaryBtn")
        self.latest_btn.clicked.connect(self._jump_latest)
        bar.addWidget(self.latest_btn)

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

        self._update_paging_controls()

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(4, tokens.panel_padding - 4)
            lay.setContentsMargins(m, m, m, m)
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self.table.verticalHeader().setDefaultSectionSize(tokens.table_row_height)
        for btn in (self.prev_btn, self.next_btn, self.latest_btn):
            btn.setMinimumHeight(tokens.button_min_height)

    def update_preview(
        self,
        preview_rows: list[LookupRow],
        *,
        total_rows: int,
        db_path: Optional[Path],
    ) -> None:
        self._total_rows = int(total_rows)
        self._db_path = db_path

        if self._manual_paging and db_path is not None and db_path.exists():
            self._update_paging_controls()
            return

        if total_rows == self._last_rendered_count and len(preview_rows) == self.model.rowCount():
            return

        self._last_rendered_count = total_rows
        changed = self.model.sync_live_rows(preview_rows)

        shown = len(preview_rows)
        if total_rows == 0:
            info_txt = "Nessun campione LUT acquisito"
        elif total_rows > shown:
            info_txt = (
                f"Anteprima ultime {shown} righe su {total_rows} totali (dataset completo in SQLite)"
            )
        else:
            info_txt = f"Righe Lookup Table: {total_rows}"
        if self.info_label.text() != info_txt:
            self.info_label.setText(info_txt)

        if changed and self.autoscroll_cb.isChecked() and self.proxy.rowCount() > 0:
            self.table.scrollToBottom()
        self._update_paging_controls()

    def clear(self) -> None:
        self._manual_paging = False
        self._current_page = 0
        self._total_rows = 0
        self._last_rendered_count = -1
        self._db_path = None
        self.model.clear()
        self.info_label.setText("Nessun campione LUT acquisito")
        self._update_paging_controls()

    def _load_db_page(self, page: int) -> None:
        if self._db_path is None or not self._db_path.exists():
            return
        max_page = max(0, (self._total_rows - 1) // self._page_size)
        page = max(0, min(page, max_page))
        self._current_page = page
        self._manual_paging = True
        offset = page * self._page_size
        rows = SessionStorage.fetch_lookup_page(self._db_path, offset=offset, limit=self._page_size)
        self.model.set_rows(rows)
        self.info_label.setText(
            f"Archivio SQLite: righe {offset + 1}–{offset + len(rows)} su {self._total_rows}"
        )
        self._update_paging_controls()

    def _prev_page(self) -> None:
        if not self._manual_paging:
            max_page = max(0, (self._total_rows - 1) // self._page_size)
            self._load_db_page(max(0, max_page - 1))
        else:
            self._load_db_page(self._current_page - 1)

    def _next_page(self) -> None:
        self._load_db_page(self._current_page + 1)

    def _jump_latest(self) -> None:
        self._manual_paging = False
        self._last_rendered_count = -1
        self._update_paging_controls()

    def _update_paging_controls(self) -> None:
        has_pages = self._db_path is not None and self._total_rows > self._page_size
        self.prev_btn.setEnabled(has_pages and (not self._manual_paging or self._current_page > 0))
        max_page = max(0, (self._total_rows - 1) // self._page_size)
        self.next_btn.setEnabled(has_pages and self._manual_paging and self._current_page < max_page)
        self.latest_btn.setEnabled(self._manual_paging)
        if self._manual_paging:
            self.page_label.setText(f"Pag. {self._current_page + 1}/{max_page + 1}")
        else:
            self.page_label.setText("Anteprima Live")
