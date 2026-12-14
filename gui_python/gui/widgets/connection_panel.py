"""Connection control bar for Hardware Serial and Integrated Simulation modes (V1.1)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gui_python.communication.direct_rs485_source import VALID_RS485_BAUD_RATES
from gui_python.communication.ft702lt_direct_protocol import interval_seconds_to_cu_steps
from gui_python.communication.port_manager import PortManager, SerialPortInfo
from gui_python.core.models import ConnectionState, DataSourceType, DiagnosticsSnapshot
from gui_python.gui.design_system import DesignTokens
from gui_python.gui.theme import (
    COLORS,
    CONNECTION_STATE_LABELS_IT,
    build_badge_style,
)
from gui_python.gui.widgets.display_settings_dialog import build_gear_icon
from gui_python.simulation.wind_generator import SCENARIO_LABELS_IT, SimulationScenario


class ConnectionPanel(QGroupBox):
    """Top connection bar managing COM ports, Simulation mode, Connect/Stop, and status.

    Defaults strictly to HARDWARE mode, DISCONNECTED state, without opening any COM port
    or starting simulation automatically.
    """

    connect_hardware_requested = Signal(str)
    connect_direct_rs485_requested = Signal(str, int, bool, float)  # port, baud, enable_cu, interval_s
    connect_simulation_requested = Signal(str, float, int)  # scenario, rate_hz, seed
    stop_requested = Signal()
    settings_requested = Signal()
    exit_fullscreen_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Connessione e Sorgente Dati", parent)
        self._ports: list[SerialPortInfo] = []
        self._last_rx_total = 0
        self._rx_blink = False
        self._last_status_key: tuple = ()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_ui()
        self.refresh_ports()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 5)
        root.setSpacing(4)

        # Simulation prominent banner (shown ONLY when Simulation source is actively running)
        self.sim_banner = QLabel(
            "MODALITÀ SIMULAZIONE ATTIVA — I DATI ACQUISITI SONO SINTETICI (SENZA HARDWARE FT702LT)"
        )
        self.sim_banner.setObjectName("SimBanner")
        self.sim_banner.setWordWrap(True)
        self.sim_banner.setVisible(False)
        root.addWidget(self.sim_banner)

        # Row 1: Mode selector + Hardware COM controls / Simulation controls + Connect/Stop
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("Modalità:"))
        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumWidth(220)
        self.mode_combo.addItem("Hardware — Arduino (USB/RS485)", DataSourceType.HARDWARE.value)
        self.mode_combo.addItem(
            "Hardware — Direct USB-RS485 (DSD TECH)", DataSourceType.DIRECT_RS485.value
        )
        self.mode_combo.addItem("Simulazione (senza hardware)", DataSourceType.SIMULATION.value)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        row1.addWidget(self.mode_combo)

        # Hardware widgets container (compact so Connect/Stop never get pushed off-screen)
        self.hw_container = QWidget()
        hw_layout = QHBoxLayout(self.hw_container)
        hw_layout.setContentsMargins(0, 0, 0, 0)
        hw_layout.setSpacing(6)
        hw_layout.addWidget(QLabel("Porta COM:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(190)
        self.port_combo.currentIndexChanged.connect(self._on_port_selected)
        hw_layout.addWidget(self.port_combo)

        self.refresh_btn = QPushButton("Aggiorna porte")
        self.refresh_btn.setObjectName("SecondaryBtn")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        hw_layout.addWidget(self.refresh_btn)
        row1.addWidget(self.hw_container)

        # Simulation widgets container
        self.sim_container = QWidget()
        sim_layout = QHBoxLayout(self.sim_container)
        sim_layout.setContentsMargins(0, 0, 0, 0)
        sim_layout.setSpacing(6)
        sim_layout.addWidget(QLabel("Scenario:"))
        self.scenario_combo = QComboBox()
        self.scenario_combo.setMinimumWidth(200)
        for sc in SimulationScenario:
            self.scenario_combo.addItem(SCENARIO_LABELS_IT[sc], sc.value)
        idx_sin = self.scenario_combo.findData(SimulationScenario.SINUSOIDAL.value)
        if idx_sin >= 0:
            self.scenario_combo.setCurrentIndex(idx_sin)
        sim_layout.addWidget(self.scenario_combo)

        sim_layout.addWidget(QLabel("Freq [Hz]:"))
        self.sim_rate_spin = QDoubleSpinBox()
        self.sim_rate_spin.setRange(0.5, 50.0)
        self.sim_rate_spin.setSingleStep(0.5)
        self.sim_rate_spin.setValue(5.0)
        self.sim_rate_spin.setDecimals(1)
        self.sim_rate_spin.setMinimumWidth(68)
        sim_layout.addWidget(self.sim_rate_spin)

        sim_layout.addWidget(QLabel("Seed:"))
        self.sim_seed_spin = QSpinBox()
        self.sim_seed_spin.setRange(0, 999999)
        self.sim_seed_spin.setValue(42)
        self.sim_seed_spin.setMinimumWidth(68)
        sim_layout.addWidget(self.sim_seed_spin)

        self.sim_container.setVisible(False)
        row1.addWidget(self.sim_container)

        row1.addStretch(1)

        self.connect_btn = QPushButton("Connetti FT702LT")
        self.connect_btn.setObjectName("SuccessBtn")
        self.connect_btn.clicked.connect(self._on_connect_clicked)
        row1.addWidget(self.connect_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("DangerBtn")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_requested.emit)
        row1.addWidget(self.stop_btn)

        # Fullscreen accessible exit button (visible strictly while in FULLSCREEN mode)
        self.fullscreen_exit_btn = QPushButton("Esci Schermo Intero (ESC)")
        self.fullscreen_exit_btn.setObjectName("SecondaryBtn")
        self.fullscreen_exit_btn.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.fullscreen_exit_btn.setToolTip(
            "Esci dalla modalità Schermo intero (scorciatoia: tasto ESC)"
        )
        self.fullscreen_exit_btn.setVisible(False)
        self.fullscreen_exit_btn.clicked.connect(self.exit_fullscreen_requested.emit)
        row1.addWidget(self.fullscreen_exit_btn)

        # Always-accessible top-right Settings gear button (DISPLAY-01)
        self.settings_btn = QPushButton()
        self.settings_btn.setObjectName("SettingsGearBtn")
        self.settings_btn.setIcon(build_gear_icon(18, COLORS["text_primary"]))
        self.settings_btn.setIconSize(QSize(18, 18))
        self.settings_btn.setToolTip("Impostazioni visualizzazione e applicazione")
        self.settings_btn.setAccessibleName("Impostazioni")
        self.settings_btn.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.settings_btn.setFixedWidth(34)
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        row1.addWidget(self.settings_btn)

        root.addLayout(row1)

        # Optional Direct USB-RS485 configuration strip (visible ONLY when DIRECT_RS485 is selected)
        self.direct_rs485_container = QWidget()
        rs485_layout = QHBoxLayout(self.direct_rs485_container)
        rs485_layout.setContentsMargins(0, 2, 0, 2)
        rs485_layout.setSpacing(8)

        rs485_layout.addWidget(QLabel("Baud RS485:"))
        self.rs485_baud_combo = QComboBox()
        self.rs485_baud_combo.setMinimumWidth(90)
        for b in VALID_RS485_BAUD_RATES:
            self.rs485_baud_combo.addItem(f"{b}", b)
        idx_19200 = self.rs485_baud_combo.findData(19200)
        if idx_19200 >= 0:
            self.rs485_baud_combo.setCurrentIndex(idx_19200)
        rs485_layout.addWidget(self.rs485_baud_combo)

        self.cu_enable_checkbox = QCheckBox("Attiva CU")
        self.cu_enable_checkbox.setChecked(False)
        self.cu_enable_checkbox.setToolTip(
            "Invia esplicitamente il comando $01,CUEsssss alla connessione per attivare "
            "Continuous Update (se disattivo: ascolto passivo senza inviare comandi al sensore)."
        )
        rs485_layout.addWidget(self.cu_enable_checkbox)

        rs485_layout.addWidget(QLabel("Intervallo acquisizione [s]:"))
        self.cu_interval_spin = QDoubleSpinBox()
        self.cu_interval_spin.setRange(0.2, 60.0)
        self.cu_interval_spin.setSingleStep(0.2)
        self.cu_interval_spin.setDecimals(1)
        self.cu_interval_spin.setValue(0.2)
        self.cu_interval_spin.setMinimumWidth(72)
        self.cu_interval_spin.setToolTip(
            "Intervallo del sensore FT702LT in multipli di 0,2 s (0,2 s = 5,0 Hz nominale). "
            "Distinto dal periodo Ts della Lookup Table."
        )
        self.cu_interval_spin.valueChanged.connect(self._update_cu_nominal_preview)
        rs485_layout.addWidget(self.cu_interval_spin)

        self.cu_nominal_label = QLabel("Nominale: 5.00 Hz (CUE00001)")
        self.cu_nominal_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-weight: 600;")
        rs485_layout.addWidget(self.cu_nominal_label)
        rs485_layout.addStretch(1)

        self.direct_rs485_container.setVisible(False)
        root.addWidget(self.direct_rs485_container)

        # Row 2: Connection status badge, device/sensor status, RX indicator, Rate, Errors
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        row2.addWidget(QLabel("Stato:"))
        self.conn_badge = QLabel("DISCONNESSO")
        self.conn_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        row2.addWidget(self.conn_badge)

        self.sensor_comm_label = QLabel("Sensore: Disconnesso")
        self.sensor_comm_label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        self.sensor_comm_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        row2.addWidget(self.sensor_comm_label, stretch=1)

        self.port_desc_label = QLabel("")
        self.port_desc_label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        row2.addWidget(self.port_desc_label)

        self.rx_led = QLabel("● RX")
        self.rx_led.setStyleSheet(f"color: {COLORS['muted']}; font-weight: 700;")
        row2.addWidget(self.rx_led)

        self.rate_label = QLabel("Frequenza reale: — Hz")
        self.rate_label.setStyleSheet("font-weight: 600;")
        row2.addWidget(self.rate_label)

        self.errors_label = QLabel("Errori: 0")
        self.errors_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-weight: 600;")
        row2.addWidget(self.errors_label)

        root.addLayout(row2)

    @property
    def selected_source_type(self) -> DataSourceType:
        return DataSourceType(str(self.mode_combo.currentData()))

    def apply_tokens(self, tokens: DesignTokens) -> None:
        lay = self.layout()
        if lay is not None:
            m = max(6, tokens.panel_padding - 2)
            lay.setContentsMargins(m, max(6, m), m, max(4, m - 2))
            lay.setSpacing(max(4, tokens.widget_spacing - 2))
        self.connect_btn.setMinimumHeight(tokens.button_min_height)
        self.stop_btn.setMinimumHeight(tokens.button_min_height)
        self.refresh_btn.setMinimumHeight(tokens.button_min_height)
        self.fullscreen_exit_btn.setMinimumHeight(tokens.button_min_height)
        self.settings_btn.setMinimumHeight(tokens.button_min_height)
        self.settings_btn.setFixedWidth(max(34, tokens.button_min_height + 6))

    def set_fullscreen_active(self, active: bool) -> None:
        self.fullscreen_exit_btn.setVisible(bool(active))

    def set_simulation_mode(
        self,
        enabled: bool,
        scenario: str | None = None,
        seed: int | None = None,
    ) -> None:
        target = DataSourceType.SIMULATION.value if enabled else DataSourceType.HARDWARE.value
        idx = self.mode_combo.findData(target)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        if scenario:
            sidx = self.scenario_combo.findData(scenario)
            if sidx >= 0:
                self.scenario_combo.setCurrentIndex(sidx)
        if seed is not None:
            self.sim_seed_spin.setValue(int(seed))

    def refresh_ports(self) -> None:
        current_dev = self.port_combo.currentData()
        self.port_combo.clear()
        self._ports = PortManager.list_available_ports()
        if not self._ports:
            self.port_combo.addItem("Nessuna porta COM rilevata", "")
            self.port_desc_label.setText("Nessun dispositivo COM rilevato")
            return

        for p in self._ports:
            prefix = "★ " if p.is_likely_arduino else ""
            self.port_combo.addItem(f"{prefix}{p.device}", p.device)

        if current_dev:
            idx = self.port_combo.findData(current_dev)
            if idx >= 0:
                self.port_combo.setCurrentIndex(idx)
        self._on_port_selected()

    def _on_port_selected(self) -> None:
        dev = self.port_combo.currentData()
        for p in self._ports:
            if p.device == dev:
                desc = p.description or p.hwid
                self.port_desc_label.setText(desc[:48] + ("…" if len(desc) > 48 else ""))
                self.port_desc_label.setToolTip(desc)
                return
        self.port_desc_label.setText("")
        self.port_desc_label.setToolTip("")

    def _update_cu_nominal_preview(self) -> None:
        val = float(self.cu_interval_spin.value())
        try:
            steps = interval_seconds_to_cu_steps(val)
            eff_s = steps * 0.2
            hz = 1.0 / eff_s if eff_s > 0 else 0.0
            self.cu_nominal_label.setText(f"Nominale: {hz:.2f} Hz (CUE{steps:05d})")
        except ValueError:
            self.cu_nominal_label.setText("Nominale: —")

    def _on_mode_changed(self) -> None:
        mode = str(self.mode_combo.currentData())
        is_sim = mode == DataSourceType.SIMULATION.value
        is_direct = mode == DataSourceType.DIRECT_RS485.value
        self.hw_container.setVisible(not is_sim)
        self.direct_rs485_container.setVisible(is_direct)
        self.sim_container.setVisible(is_sim)
        self.port_desc_label.setVisible(not is_sim)
        if is_sim:
            self.connect_btn.setText("Avvia Simulatore")
        elif is_direct:
            self.connect_btn.setText("Connetti Direct RS485")
        else:
            self.connect_btn.setText("Connetti FT702LT")

    def _on_connect_clicked(self) -> None:
        mode = str(self.mode_combo.currentData())
        if mode == DataSourceType.SIMULATION.value:
            scenario = str(self.scenario_combo.currentData())
            rate_hz = float(self.sim_rate_spin.value())
            seed = int(self.sim_seed_spin.value())
            self.connect_simulation_requested.emit(scenario, rate_hz, seed)
        elif mode == DataSourceType.DIRECT_RS485.value:
            port = str(self.port_combo.currentData() or "")
            baud = int(self.rs485_baud_combo.currentData() or 19200)
            enable_cu = bool(self.cu_enable_checkbox.isChecked())
            interval_s = float(self.cu_interval_spin.value())
            self.connect_direct_rs485_requested.emit(port, baud, enable_cu, interval_s)
        else:
            port = str(self.port_combo.currentData() or "")
            self.connect_hardware_requested.emit(port)

    def update_status(
        self,
        conn_state: ConnectionState,
        detail: str,
        source_type: DataSourceType,
        diag: DiagnosticsSnapshot,
    ) -> None:
        err_total = (
            diag.timeouts
            + diag.checksum_errors
            + diag.frame_errors
            + diag.sensor_errors
            + diag.range_errors
            + diag.non_ascii_errors
        )
        status_key = (
            conn_state,
            detail,
            source_type,
            diag.is_stale,
            round(diag.last_valid_age_s, 1) if (diag.is_stale and diag.last_valid_age_s is not None) else None,
            diag.total_queries,
            round(diag.effective_rate_hz, 2),
            err_total,
        )
        if status_key == self._last_status_key:
            return
        self._last_status_key = status_key

        label, color = CONNECTION_STATE_LABELS_IT.get(
            conn_state, (conn_state.value, COLORS["muted"])
        )
        fg = (
            "#FFFFFF"
            if color in (COLORS["muted"], COLORS["err_red"], COLORS["accent_blue"])
            else "#0B1220"
        )
        if self.conn_badge.text() != label:
            self.conn_badge.setText(label)
        badge_css = build_badge_style(color, fg)
        if self.conn_badge.styleSheet() != badge_css:
            self.conn_badge.setStyleSheet(badge_css)

        is_active = conn_state not in (ConnectionState.DISCONNECTED, ConnectionState.ERROR)
        if self.connect_btn.isEnabled() != (not is_active):
            self.connect_btn.setEnabled(not is_active)
            self.stop_btn.setEnabled(is_active)
            self.mode_combo.setEnabled(not is_active)
            self.port_combo.setEnabled(not is_active)
            self.refresh_btn.setEnabled(not is_active)
            self.rs485_baud_combo.setEnabled(not is_active)
            self.cu_enable_checkbox.setEnabled(not is_active)
            self.cu_interval_spin.setEnabled(not is_active)
            self.scenario_combo.setEnabled(not is_active)
            self.sim_rate_spin.setEnabled(not is_active)
            self.sim_seed_spin.setEnabled(not is_active)

        show_sim = is_active and source_type == DataSourceType.SIMULATION
        if self.sim_banner.isVisible() != show_sim:
            self.sim_banner.setVisible(show_sim)

        if diag.is_stale and is_active:
            comm_txt = (
                f"Sensore: DATO OBSOLETO ({diag.last_valid_age_s:.1f} s)"
                if diag.last_valid_age_s is not None
                else "Sensore: DATO OBSOLETO"
            )
            comm_css = f"color: {COLORS['warn_amber']}; font-weight: 700;"
        else:
            comm_txt = f"Sensore: {detail}"
            comm_css = f"color: {COLORS['text_secondary']};"
        if self.sensor_comm_label.text() != comm_txt:
            self.sensor_comm_label.setText(comm_txt)
        if self.sensor_comm_label.styleSheet() != comm_css:
            self.sensor_comm_label.setStyleSheet(comm_css)

        # Pulse RX indicator when new packets arrive (text glyph toggle avoids per-packet QSS reparse!)
        if diag.total_queries > self._last_rx_total:
            self._last_rx_total = diag.total_queries
            self._rx_blink = not self._rx_blink
            rx_css = f"color: {COLORS['ok_green']}; font-weight: 700;"
            if self.rx_led.styleSheet() != rx_css:
                self.rx_led.setStyleSheet(rx_css)
            self.rx_led.setText("● RX" if self._rx_blink else "◉ RX")
        elif not is_active:
            self._last_rx_total = 0
            rx_css = f"color: {COLORS['muted']}; font-weight: 700;"
            if self.rx_led.styleSheet() != rx_css:
                self.rx_led.setStyleSheet(rx_css)
            if self.rx_led.text() != "● RX":
                self.rx_led.setText("● RX")

        if is_active and source_type == DataSourceType.DIRECT_RS485:
            nom_hz = 1.0 / max(0.2, float(self.cu_interval_spin.value()))
            rate_txt = f"Frequenza reale: {diag.effective_rate_hz:.2f} Hz (nom. {nom_hz:.1f} Hz)"
        elif is_active:
            rate_txt = f"Frequenza reale: {diag.effective_rate_hz:.2f} Hz"
        else:
            rate_txt = "Frequenza reale: — Hz"
        if self.rate_label.text() != rate_txt:
            self.rate_label.setText(rate_txt)

        err_txt = f"Errori: {err_total}"
        if self.errors_label.text() != err_txt:
            self.errors_label.setText(err_txt)
        err_color = COLORS["err_red"] if err_total > 0 else COLORS["text_secondary"]
        err_css = f"color: {err_color}; font-weight: 600;"
        if self.errors_label.styleSheet() != err_css:
            self.errors_label.setStyleSheet(err_css)
