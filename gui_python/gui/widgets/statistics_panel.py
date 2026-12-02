"""Experimental statistics panel and CSV/JSON export controls."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui_python.analysis.wind_statistics import WindStatistics
from gui_python.core.models import StatisticsSource
from gui_python.gui.theme import COLORS


def _fmt(val: float | None, digits: int = 2, unit: str = "") -> str:
    if val is None:
        return "N/D"
    return f"{val:.{digits}f}{unit}"


class StatisticsPanel(QWidget):
    """Displays speed + circular directional statistics and triggers atomic exports."""

    basis_changed = Signal(str)
    export_standard_csv_requested = Signal()
    export_excel_it_csv_requested = Signal()
    export_full_bundle_requested = Signal()
    open_recordings_folder_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)

        # Top row: Basis selector + Export actions
        top = QHBoxLayout()
        top.setSpacing(8)

        top.addWidget(QLabel("Base di calcolo statistiche:"))
        self.basis_combo = QComboBox()
        self.basis_combo.addItem("Dati grezzi validi del periodo (default)", StatisticsSource.RAW_VALID.value)
        self.basis_combo.addItem("Righe Lookup Table", StatisticsSource.LOOKUP_TABLE.value)
        self.basis_combo.currentIndexChanged.connect(
            lambda: self.basis_changed.emit(str(self.basis_combo.currentData()))
        )
        top.addWidget(self.basis_combo)

        top.addStretch(1)

        self.export_std_btn = QPushButton("Esporta LUT CSV (UTF-8)")
        self.export_std_btn.clicked.connect(self.export_standard_csv_requested.emit)
        top.addWidget(self.export_std_btn)

        self.export_it_btn = QPushButton("Esporta CSV Excel IT (; ,)")
        self.export_it_btn.setObjectName("SecondaryBtn")
        self.export_it_btn.clicked.connect(self.export_excel_it_csv_requested.emit)
        top.addWidget(self.export_it_btn)

        self.export_bundle_btn = QPushButton("Esporta Pacchetto Completo")
        self.export_bundle_btn.setObjectName("SuccessBtn")
        self.export_bundle_btn.clicked.connect(self.export_full_bundle_requested.emit)
        top.addWidget(self.export_bundle_btn)

        self.open_dir_btn = QPushButton("Apri cartella")
        self.open_dir_btn.setObjectName("SecondaryBtn")
        self.open_dir_btn.clicked.connect(self.open_recordings_folder_requested.emit)
        top.addWidget(self.open_dir_btn)

        root.addLayout(top)

        # Stats grid: Speed group + Direction group side-by-side
        cards = QHBoxLayout()
        cards.setSpacing(10)

        spd_box = QGroupBox("Statistiche Velocità [m/s]")
        sg = QGridLayout(spd_box)
        self.lbl_last_spd = self._make_kpi_row(sg, 0, "Ultima velocità valida:")
        self.lbl_mean_spd = self._make_kpi_row(sg, 1, "Velocità media:")
        self.lbl_min_spd = self._make_kpi_row(sg, 2, "Velocità minima:")
        self.lbl_max_spd = self._make_kpi_row(sg, 3, "Velocità massima (non raffica WMO):")
        self.lbl_std_spd = self._make_kpi_row(sg, 4, "Deviazione std. campionaria:")
        self.lbl_valid_cnt = self._make_kpi_row(sg, 5, "Misure valide (n / %):")
        cards.addWidget(spd_box, stretch=1)

        dir_box = QGroupBox("Statistiche Direzione (Circolari e Vettoriali)")
        dg = QGridLayout(dir_box)
        self.lbl_circ_mean = self._make_kpi_row(dg, 0, "Direzione media circolare (unitaria):")
        self.lbl_resultant = self._make_kpi_row(dg, 1, "Lunghezza risultante R (0–1):")
        self.lbl_circ_std = self._make_kpi_row(dg, 2, "Deviazione std. circolare:")
        self.lbl_vec_dir = self._make_kpi_row(dg, 3, "Direzione media vettoriale (ponderata):")
        self.lbl_vec_spd = self._make_kpi_row(dg, 4, "Modulo vento medio vettoriale:")
        self.lbl_dir_n = self._make_kpi_row(dg, 5, "Campioni direzionali (escl. calma/invalidi):")
        cards.addWidget(dir_box, stretch=1)

        root.addLayout(cards)

        self.note_label = QLabel(
            "Nota metrologica: la direzione media circolare esclude campioni invalidi e condizioni di calma (0.0 m/s). "
            "La velocità massima registrata non equivale a una raffica meteorologica standardizzata senza finestra dedicata."
        )
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        root.addWidget(self.note_label)

    @staticmethod
    def _make_kpi_row(grid: QGridLayout, row: int, title: str) -> QLabel:
        k = QLabel(title)
        k.setStyleSheet(f"color: {COLORS['text_secondary']};")
        v = QLabel("N/D")
        v.setStyleSheet("font-weight: 700; font-size: 13px;")
        grid.addWidget(k, row, 0)
        grid.addWidget(v, row, 1)
        return v

    def selected_basis(self) -> StatisticsSource:
        return StatisticsSource(str(self.basis_combo.currentData()))

    def set_export_enabled(self, enabled: bool) -> None:
        self.export_std_btn.setEnabled(enabled)
        self.export_it_btn.setEnabled(enabled)
        self.export_bundle_btn.setEnabled(enabled)

    def update_statistics(self, stats: WindStatistics) -> None:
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
