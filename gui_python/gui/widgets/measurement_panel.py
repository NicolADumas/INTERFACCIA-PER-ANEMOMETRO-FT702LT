"""Measurement period control panel with responsive 2-row layout (V1.1)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui_python.acquisition.session_manager import SessionSummaryCounters
from gui_python.core.models import OperatorMetadata, SamplingMode, SessionState
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import (
    COLORS,
    SESSION_STATE_LABELS_IT,
    build_badge_style,
)


TS_PRESETS: tuple[tuple[str, float], ...] = (
    ("0.2 s", 0.2),
    ("0.5 s", 0.5),
    ("1 s", 1.0),
    ("2 s", 2.0),
    ("5 s", 5.0),
    ("10 s", 10.0),
    ("30 s", 30.0),
    ("60 s", 60.0),
    ("Personalizzato", -1.0),
)


class OperatorMetadataDialog(QDialog):
    """Optional operator experimental metadata editor (all fields may remain blank)."""

    def __init__(self, current: OperatorMetadata, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Metadati Sperimentali (Opzionali)")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.experiment_edit = QLineEdit(current.experiment_name)
        self.location_edit = QLineEdit(current.location)
        self.height_edit = QLineEdit(current.sensor_height_m)
        self.env_edit = QLineEdit(current.environmental_conditions)
        self.orient_edit = QLineEdit(current.mounting_orientation)
        self.notes_edit = QPlainTextEdit(current.notes)
        self.notes_edit.setMaximumHeight(90)

        form.addRow("Nome esperimento:", self.experiment_edit)
        form.addRow("Luogo:", self.location_edit)
        form.addRow("Altezza sensore [m]:", self.height_edit)
        form.addRow("Condizioni ambientali:", self.env_edit)
        form.addRow("Orientamento montaggio:", self.orient_edit)
        form.addRow("Note sperimentali:", self.notes_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_metadata(self) -> OperatorMetadata:
        return OperatorMetadata(
            experiment_name=self.experiment_edit.text().strip(),
            location=self.location_edit.text().strip(),
            sensor_height_m=self.height_edit.text().strip(),
            environmental_conditions=self.env_edit.text().strip(),
            mounting_orientation=self.orient_edit.text().strip(),
            notes=self.notes_edit.toPlainText().strip(),
        )


class MeasurementPanel(QGroupBox):
    """Controls for configuring, starting, stopping, and resetting measurement periods."""

    start_measurement_requested = Signal(float, str, bool)  # ts_s, mode, save_raw
    stop_measurement_requested = Signal()
    reset_period_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Controllo Periodo di Misurazione", parent)
        self._operator_metadata = OperatorMetadata()
        self._syncing_ts = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_ui()

    @property
    def operator_metadata(self) -> OperatorMetadata:
        return self._operator_metadata

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, max(6, m), m, max(4, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        for btn in (self.start_btn, self.stop_btn, self.reset_btn, self.meta_btn):
            btn.setMinimumHeight(tokens.button_min_height)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 5)
        root.setSpacing(4)

        # Rate warning banner (hidden unless sensor rate < 1/Ts)
        self.rate_warn_label = QLabel("")
        self.rate_warn_label.setObjectName("WarnBanner")
        self.rate_warn_label.setWordWrap(True)
        self.rate_warn_label.setVisible(False)
        root.addWidget(self.rate_warn_label)

        # Row 1: Sampling configuration (Ts preset, custom Ts, mode, raw save, metadata)
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("Ts:"))
        self.ts_preset_combo = QComboBox()
        self.ts_preset_combo.setMinimumWidth(100)
        for label, val in TS_PRESETS:
            self.ts_preset_combo.addItem(label, val)
        idx_1s = self.ts_preset_combo.findData(1.0)
        if idx_1s >= 0:
            self.ts_preset_combo.setCurrentIndex(idx_1s)
        self.ts_preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        row1.addWidget(self.ts_preset_combo)

        self.ts_spin = QDoubleSpinBox()
        self.ts_spin.setRange(0.2, 3600.0)
        self.ts_spin.setSingleStep(0.1)
        self.ts_spin.setDecimals(2)
        self.ts_spin.setValue(1.0)
        self.ts_spin.setSuffix(" s")
        self.ts_spin.setMinimumWidth(84)
        self.ts_spin.valueChanged.connect(self._on_ts_spin_changed)
        row1.addWidget(self.ts_spin)

        row1.addWidget(QLabel("Modalità:"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(175)
        self.mode_combo.addItem("SNAPSHOT (ultimo campione)", SamplingMode.SNAPSHOT.value)
        self.mode_combo.addItem("MEDIA INTERVALLO", SamplingMode.INTERVAL_MEAN.value)
        row1.addWidget(self.mode_combo)

        self.save_raw_cb = QCheckBox("Salva dati grezzi")
        self.save_raw_cb.setChecked(True)
        row1.addWidget(self.save_raw_cb)

        self.meta_btn = QPushButton("Metadati...")
        self.meta_btn.setObjectName("SecondaryBtn")
        self.meta_btn.clicked.connect(self._open_metadata_dialog)
        row1.addWidget(self.meta_btn)

        row1.addStretch(1)

        self.session_id_label = QLabel("Sessione: —")
        self.session_id_label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        row1.addWidget(self.session_id_label)

        root.addLayout(row1)

        # Row 2: Action buttons + Recording badge + Session ID + Duration
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self.start_btn = QPushButton("Inizia misurazione")
        self.start_btn.setObjectName("SuccessBtn")
        self.start_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.start_btn.clicked.connect(self._on_start_clicked)
        row2.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Termina misurazione")
        self.stop_btn.setObjectName("DangerBtn")
        self.stop_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_measurement_requested.emit)
        row2.addWidget(self.stop_btn)

        self.reset_btn = QPushButton("Reset periodo")
        self.reset_btn.setObjectName("SecondaryBtn")
        self.reset_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.reset_btn.clicked.connect(self.reset_period_requested.emit)
        row2.addWidget(self.reset_btn)

        row2.addStretch(1)

        self.rec_badge = QLabel("INATTIVA")
        self.rec_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        row2.addWidget(self.rec_badge)

        self.duration_label = QLabel("Durata: 00:00:00")
        self.duration_label.setStyleSheet("font-weight: 700;")
        row2.addWidget(self.duration_label)

        root.addLayout(row2)

        # Row 3: Live measurement counters (cleanly separated so buttons never shrink on 720p/DPI)
        row3 = QHBoxLayout()
        row3.setSpacing(14)

        self.lut_count_label = QLabel("Righe LUT: 0")
        row3.addWidget(self.lut_count_label)

        self.raw_count_label = QLabel("Grezzi: 0")
        row3.addWidget(self.raw_count_label)

        self.valid_count_label = QLabel("Validi: 0")
        self.valid_count_label.setStyleSheet(f"color: {COLORS['ok_green']};")
        row3.addWidget(self.valid_count_label)

        self.missing_count_label = QLabel("Mancanti LUT: 0")
        self.missing_count_label.setStyleSheet(f"color: {COLORS['warn_amber']};")
        row3.addWidget(self.missing_count_label)

        self.invalid_count_label = QLabel("Invalidi: 0")
        self.invalid_count_label.setStyleSheet(f"color: {COLORS['err_red']};")
        row3.addWidget(self.invalid_count_label)

        row3.addStretch(1)
        root.addLayout(row3)

    def _on_preset_changed(self) -> None:
        if self._syncing_ts:
            return
        val = float(self.ts_preset_combo.currentData())
        if val > 0:
            self._syncing_ts = True
            self.ts_spin.setValue(val)
            self._syncing_ts = False

    def _on_ts_spin_changed(self, value: float) -> None:
        if self._syncing_ts:
            return
        self._syncing_ts = True
        matched = False
        for idx in range(self.ts_preset_combo.count()):
            data = float(self.ts_preset_combo.itemData(idx))
            if data > 0 and abs(data - value) < 1e-6:
                self.ts_preset_combo.setCurrentIndex(idx)
                matched = True
                break
        if not matched:
            custom_idx = self.ts_preset_combo.findData(-1.0)
            if custom_idx >= 0:
                self.ts_preset_combo.setCurrentIndex(custom_idx)
        self._syncing_ts = False

    def _open_metadata_dialog(self) -> None:
        dlg = OperatorMetadataDialog(self._operator_metadata, self)
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._operator_metadata = dlg.get_metadata()
        finally:
            dlg.deleteLater()

    def _on_start_clicked(self) -> None:
        self.start_measurement_requested.emit(
            float(self.ts_spin.value()),
            str(self.mode_combo.currentData()),
            bool(self.save_raw_cb.isChecked()),
        )

    def update_state(
        self,
        counters: SessionSummaryCounters,
        *,
        source_operational: bool,
        effective_rate_hz: float,
    ) -> bool:
        total_s = int(counters.duration_s)
        req_hz = 1.0 / max(0.2, float(self.ts_spin.value()))
        rate_warn = bool(
            source_operational and effective_rate_hz > 0.1 and effective_rate_hz < (req_hz * 0.92)
        )
        state_key = (
            counters.state,
            counters.session_id,
            total_s,
            counters.n_lookup_rows,
            counters.n_raw_samples,
            counters.n_valid_samples,
            counters.n_missing_lut,
            counters.n_invalid_samples,
            bool(source_operational),
            rate_warn,
            round(effective_rate_hz, 2) if rate_warn else None,
        )
        if getattr(self, "_last_state_key", None) == state_key:
            return False
        self._last_state_key = state_key

        label, color = SESSION_STATE_LABELS_IT.get(
            counters.state, (counters.state.value, COLORS["muted"])
        )
        fg = "#FFFFFF" if color in (COLORS["muted"], COLORS["err_red"]) else "#0B1220"
        badge_txt = "● REC" if counters.state == SessionState.RECORDING else label
        badge_style = build_badge_style(color, fg)
        if self.rec_badge.text() != badge_txt:
            self.rec_badge.setText(badge_txt)
        if self.rec_badge.styleSheet() != badge_style:
            self.rec_badge.setStyleSheet(badge_style)

        recording = counters.state == SessionState.RECORDING
        # Lock Ts, mode, raw save, metadata during active recording
        if self.ts_preset_combo.isEnabled() == recording:
            self.ts_preset_combo.setEnabled(not recording)
            self.ts_spin.setEnabled(not recording)
            self.mode_combo.setEnabled(not recording)
            self.save_raw_cb.setEnabled(not recording)
            self.meta_btn.setEnabled(not recording)

        can_start = bool(source_operational and not recording)
        if self.start_btn.isEnabled() != can_start:
            self.start_btn.setEnabled(can_start)
        if self.stop_btn.isEnabled() != recording:
            self.stop_btn.setEnabled(recording)

        sess_txt = f"Sessione: {counters.session_id or '—'}"
        if self.session_id_label.text() != sess_txt:
            self.session_id_label.setText(sess_txt)
        h, rem = divmod(total_s, 3600)
        m, s = divmod(rem, 60)
        dur_txt = f"Durata: {h:02d}:{m:02d}:{s:02d}"
        if self.duration_label.text() != dur_txt:
            self.duration_label.setText(dur_txt)
        self.lut_count_label.setText(f"Righe LUT: {counters.n_lookup_rows}")
        self.raw_count_label.setText(f"Grezzi: {counters.n_raw_samples}")
        self.valid_count_label.setText(f"Validi: {counters.n_valid_samples}")
        self.missing_count_label.setText(f"Mancanti LUT: {counters.n_missing_lut}")
        self.invalid_count_label.setText(f"Invalidi: {counters.n_invalid_samples}")

        # Warn user if sensor effective rate is lower than required LUT frequency (1 / Ts)
        if rate_warn:
            self.rate_warn_label.setText(
                f"Attenzione: frequenza effettiva sensore ({effective_rate_hz:.2f} Hz) inferiore "
                f"alla frequenza LUT richiesta ({req_hz:.2f} Hz, Ts={self.ts_spin.value():.2f} s). "
                "Alcuni intervalli potranno risultare MISSING."
            )
            if not self.rate_warn_label.isVisible():
                self.rate_warn_label.setVisible(True)
        elif self.rate_warn_label.isVisible():
            self.rate_warn_label.setVisible(False)
        return True
