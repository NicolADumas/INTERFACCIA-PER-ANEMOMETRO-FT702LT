"""Measurement period control panel (V1.3 RAM-only, essential controls)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui_python.acquisition.measurement_period import PeriodCounters
from gui_python.core.models import SamplingMode, SessionState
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


class MeasurementPanel(QGroupBox):
    """Controls for configuring, starting, stopping, and resetting temporary measurement periods."""

    start_measurement_requested = Signal(float, str)  # ts_s, mode
    stop_measurement_requested = Signal()
    reset_period_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Controllo Periodo di Misurazione (RAM temporanea)", parent)
        self._syncing_ts = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_ui()

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, max(6, m), m, max(4, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        for btn in (self.start_btn, self.stop_btn, self.reset_btn):
            btn.setMinimumHeight(tokens.button_min_height)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 5)
        root.setSpacing(4)

        self.rate_warn_label = QLabel("")
        self.rate_warn_label.setObjectName("WarnBanner")
        self.rate_warn_label.setWordWrap(True)
        self.rate_warn_label.setVisible(False)
        root.addWidget(self.rate_warn_label)

        # Row 1: Sampling configuration + action buttons + state badge + duration
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("Ts:"))
        self.ts_preset_combo = QComboBox()
        self.ts_preset_combo.setMinimumWidth(96)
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
        self.ts_spin.setMinimumWidth(82)
        self.ts_spin.valueChanged.connect(self._on_ts_spin_changed)
        row1.addWidget(self.ts_spin)

        row1.addWidget(QLabel("Modalità:"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(170)
        self.mode_combo.addItem("SNAPSHOT (ultimo campione)", SamplingMode.SNAPSHOT.value)
        self.mode_combo.addItem("MEDIA INTERVALLO", SamplingMode.INTERVAL_MEAN.value)
        row1.addWidget(self.mode_combo)

        self.start_btn = QPushButton("Inizia misurazione")
        self.start_btn.setObjectName("SuccessBtn")
        self.start_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.start_btn.clicked.connect(self._on_start_clicked)
        row1.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Termina misurazione")
        self.stop_btn.setObjectName("DangerBtn")
        self.stop_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_measurement_requested.emit)
        row1.addWidget(self.stop_btn)

        self.reset_btn = QPushButton("Reset periodo")
        self.reset_btn.setObjectName("SecondaryBtn")
        self.reset_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.reset_btn.clicked.connect(self.reset_period_requested.emit)
        row1.addWidget(self.reset_btn)

        row1.addStretch(1)
        root.addLayout(row1)

        # Row 2: State badge + duration + live measurement counters (plenty of horizontal room)
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        self.rec_badge = QLabel("INATTIVO")
        self.rec_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        row2.addWidget(self.rec_badge)

        self.duration_label = QLabel("Durata: 00:00:00")
        self.duration_label.setStyleSheet("font-weight: 700;")
        row2.addWidget(self.duration_label)

        self.lut_count_label = QLabel("Righe LUT: 0")
        row2.addWidget(self.lut_count_label)

        self.raw_count_label = QLabel("Campioni: 0")
        row2.addWidget(self.raw_count_label)

        self.valid_count_label = QLabel("Validi: 0")
        self.valid_count_label.setStyleSheet(f"color: {COLORS['ok_green']};")
        row2.addWidget(self.valid_count_label)

        self.missing_count_label = QLabel("Mancanti LUT: 0")
        self.missing_count_label.setStyleSheet(f"color: {COLORS['warn_amber']};")
        row2.addWidget(self.missing_count_label)

        self.invalid_count_label = QLabel("Invalidi: 0")
        self.invalid_count_label.setStyleSheet(f"color: {COLORS['err_red']};")
        row2.addWidget(self.invalid_count_label)

        row2.addStretch(1)
        root.addLayout(row2)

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

    def _on_start_clicked(self) -> None:
        self.start_measurement_requested.emit(
            float(self.ts_spin.value()),
            str(self.mode_combo.currentData()),
        )

    def update_state(
        self,
        counters: PeriodCounters,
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
        badge_txt = "● ATTIVO" if counters.state == SessionState.RECORDING else label
        badge_style = build_badge_style(color, fg)
        if self.rec_badge.text() != badge_txt:
            self.rec_badge.setText(badge_txt)
        if self.rec_badge.styleSheet() != badge_style:
            self.rec_badge.setStyleSheet(badge_style)

        recording = counters.state == SessionState.RECORDING
        if self.ts_preset_combo.isEnabled() == recording:
            self.ts_preset_combo.setEnabled(not recording)
            self.ts_spin.setEnabled(not recording)
            self.mode_combo.setEnabled(not recording)

        can_start = bool(source_operational and not recording)
        if self.start_btn.isEnabled() != can_start:
            self.start_btn.setEnabled(can_start)
        if self.stop_btn.isEnabled() != recording:
            self.stop_btn.setEnabled(recording)

        h, rem = divmod(total_s, 3600)
        m, s = divmod(rem, 60)
        dur_txt = f"Durata: {h:02d}:{m:02d}:{s:02d}"
        if self.duration_label.text() != dur_txt:
            self.duration_label.setText(dur_txt)
        self.lut_count_label.setText(f"Righe LUT: {counters.n_lookup_rows}")
        self.raw_count_label.setText(f"Campioni: {counters.n_raw_samples}")
        self.valid_count_label.setText(f"Validi: {counters.n_valid_samples}")
        self.missing_count_label.setText(f"Mancanti LUT: {counters.n_missing_lut}")
        self.invalid_count_label.setText(f"Invalidi: {counters.n_invalid_samples}")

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
