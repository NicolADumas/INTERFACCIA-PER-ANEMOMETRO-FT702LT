"""Experimental statistics panel with scroll support (V1.3 RAM-only, no exports)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.core.models import StatisticsSource
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import COLORS


def _fmt(val: float | None, digits: int = 2, unit: str = "") -> str:
    if val is None:
        return "N/D"
    return f"{val:.{digits}f}{unit}"


class StatisticsPanel(QWidget):
    """Displays cumulative linear, circular, and vector wind statistics for the active period."""

    basis_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # Row 1: Statistics basis selector
        basis_row = QHBoxLayout()
        basis_row.setSpacing(8)
        basis_row.addWidget(QLabel("Base di calcolo statistiche:"))
        self.basis_combo = QComboBox()
        self.basis_combo.setMinimumWidth(240)
        self.basis_combo.addItem(
            "Campioni grezzi validi del periodo (default)", StatisticsSource.RAW_VALID.value
        )
        self.basis_combo.addItem("Righe Lookup Table del periodo", StatisticsSource.LOOKUP_TABLE.value)
        self.basis_combo.currentIndexChanged.connect(
            lambda: self.basis_changed.emit(str(self.basis_combo.currentData()))
        )
        basis_row.addWidget(self.basis_combo)
        basis_row.addStretch(1)
        root.addLayout(basis_row)

        # Stats grid: Speed group + Direction group (adapts LeftToRight vs TopToBottom per profile)
        self._cards_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        cards = self._cards_layout
        cards.setSpacing(10)

        spd_box = QGroupBox("Statistiche Velocità [m/s]")
        sg = QGridLayout(spd_box)
        sg.setContentsMargins(10, 14, 10, 8)
        sg.setHorizontalSpacing(12)
        sg.setVerticalSpacing(5)
        self.lbl_last_spd = self._make_kpi_row(sg, 0, "Ultima velocità valida:")
        self.lbl_mean_spd = self._make_kpi_row(sg, 1, "Velocità media:")
        self.lbl_min_spd = self._make_kpi_row(sg, 2, "Velocità minima:")
        self.lbl_max_spd = self._make_kpi_row(sg, 3, "Velocità massima (non raffica WMO):")
        self.lbl_std_spd = self._make_kpi_row(sg, 4, "Deviazione std. campionaria:")
        self.lbl_valid_cnt = self._make_kpi_row(sg, 5, "Misure valide (n / %):")
        sg.setColumnStretch(0, 1)
        cards.addWidget(spd_box, stretch=1)

        dir_box = QGroupBox("Statistiche Direzione (Circolari e Vettoriali)")
        dg = QGridLayout(dir_box)
        dg.setContentsMargins(10, 14, 10, 8)
        dg.setHorizontalSpacing(12)
        dg.setVerticalSpacing(5)
        self.lbl_circ_mean = self._make_kpi_row(dg, 0, "Direzione media circolare (unitaria):")
        self.lbl_resultant = self._make_kpi_row(dg, 1, "Lunghezza risultante R (0–1):")
        self.lbl_circ_std = self._make_kpi_row(dg, 2, "Deviazione std. circolare:")
        self.lbl_vec_dir = self._make_kpi_row(dg, 3, "Direzione media vettoriale (ponderata):")
        self.lbl_vec_spd = self._make_kpi_row(dg, 4, "Modulo vento medio vettoriale:")
        self.lbl_dir_n = self._make_kpi_row(dg, 5, "Campioni direzionali (escl. calma/invalidi):")
        dg.setColumnStretch(0, 1)
        cards.addWidget(dir_box, stretch=1)

        root.addLayout(cards)

        self.note_label = QLabel(
            "Nota metrologica: le statistiche sono cumulative sull'intero periodo di misura corrente "
            "(memoria costante O(1), anche oltre le 2000 righe FIFO della Lookup Table). "
            "La direzione media circolare esclude campioni invalidi e condizioni di calma (0.0 m/s)."
        )
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        root.addWidget(self.note_label)
        root.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    @staticmethod
    def _make_kpi_row(grid: QGridLayout, row: int, title: str) -> QLabel:
        k = QLabel(title)
        k.setStyleSheet(f"color: {COLORS['text_secondary']};")
        v = QLabel("N/D")
        v.setStyleSheet("font-weight: 700; font-size: 13px;")
        grid.addWidget(k, row, 0)
        grid.addWidget(v, row, 1)
        return v

    def apply_tokens(self, tokens: DesignTokens) -> None:
        self._cards_layout.setDirection(
            QBoxLayout.Direction.LeftToRight
            if tokens.statistics_side_by_side
            else QBoxLayout.Direction.TopToBottom
        )
        self._cards_layout.setSpacing(tokens.widget_spacing)

    def selected_basis(self) -> StatisticsSource:
        return StatisticsSource(str(self.basis_combo.currentData()))

    def update_statistics(self, stats: WindStatistics) -> bool:
        key = (
            stats.source_basis,
            stats.n_total,
            stats.n_valid,
            stats.n_calm,
            stats.n_direction_samples,
            stats.last_valid_speed_mps,
            stats.speed_mean_mps,
            stats.speed_min_mps,
            stats.speed_max_mps,
            stats.speed_std_mps,
            stats.mean_direction_deg,
            stats.direction_resultant,
            stats.circular_std_deg,
            stats.direction_indeterminate,
            stats.vector_mean_direction_deg,
            stats.vector_mean_speed_mps,
            stats.vector_direction_indeterminate,
        )
        if getattr(self, "_last_stats_key", None) == key:
            return False
        self._last_stats_key = key

        self.lbl_last_spd.setText(_fmt(stats.last_valid_speed_mps, 2, " m/s"))
        self.lbl_mean_spd.setText(_fmt(stats.speed_mean_mps, 2, " m/s"))
        self.lbl_min_spd.setText(_fmt(stats.speed_min_mps, 2, " m/s"))
        self.lbl_max_spd.setText(_fmt(stats.speed_max_mps, 2, " m/s"))
        self.lbl_std_spd.setText(_fmt(stats.speed_std_mps, 3, " m/s"))

        if stats.n_total > 0 and stats.valid_percent is not None:
            self.lbl_valid_cnt.setText(
                f"{stats.n_valid} / {stats.n_total} ({stats.valid_percent:.1f}%)"
            )
        else:
            self.lbl_valid_cnt.setText("N/D")

        if stats.n_direction_samples == 0:
            self.lbl_circ_mean.setText("N/D")
            self.lbl_resultant.setText("N/D")
            self.lbl_circ_std.setText("N/D")
        elif stats.direction_indeterminate:
            self.lbl_circ_mean.setText("Indeterminata (R ≈ 0)")
            self.lbl_resultant.setText(_fmt(stats.direction_resultant, 4))
            self.lbl_circ_std.setText("Indeterminata")
        else:
            self.lbl_circ_mean.setText(_fmt(stats.mean_direction_deg, 1, "°"))
            self.lbl_resultant.setText(_fmt(stats.direction_resultant, 4))
            self.lbl_circ_std.setText(_fmt(stats.circular_std_deg, 1, "°"))

        if stats.n_direction_samples == 0:
            self.lbl_vec_dir.setText("N/D")
            self.lbl_vec_spd.setText("N/D")
        elif stats.vector_direction_indeterminate:
            self.lbl_vec_dir.setText("Indeterminata")
            self.lbl_vec_spd.setText(_fmt(stats.vector_mean_speed_mps, 2, " m/s"))
        else:
            self.lbl_vec_dir.setText(_fmt(stats.vector_mean_direction_deg, 1, "°"))
            self.lbl_vec_spd.setText(_fmt(stats.vector_mean_speed_mps, 2, " m/s"))

        self.lbl_dir_n.setText(f"{stats.n_direction_samples} (calma: {stats.n_calm})")
        return True
