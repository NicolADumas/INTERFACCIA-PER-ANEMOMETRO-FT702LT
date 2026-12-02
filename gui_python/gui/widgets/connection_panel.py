"""Connection control bar for Hardware Serial and Integrated Simulation modes."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gui_python.communication.port_manager import PortManager, SerialPortInfo
from gui_python.core.models import ConnectionState, DataSourceType, DiagnosticsSnapshot
from gui_python.gui.theme import (
    COLORS,
    CONNECTION_STATE_LABELS_IT,
    build_badge_style,
)
from gui_python.simulation.wind_generator import SCENARIO_LABELS_IT, SimulationScenario


class ConnectionPanel(QGroupBox):
    """Top connection bar managing COM ports, Simulation mode, Connect/Stop, and status."""

    connect_hardware_requested = Signal(str)
    connect_simulation_requested = Signal(str, float, int)  # scenario, rate_hz, seed
    stop_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Connessione e Sorgente Dati", parent)
        self._ports: list[SerialPortInfo] = []
        self._last_rx_total = 0
        self._rx_blink = False
        self._build_ui()
        self.refresh_ports()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(6)

        # Simulation prominent banner (shown when Simulation source is active)
        self.sim_banner = QLabel(
            "MODALITÀ SIMULAZIONE ATTIVA — I DATI ACQUISITI SONO SINTETICI (SENZA HARDWARE FT702LT)"
        )
        self.sim_banner.setObjectName("SimBanner")
        self.sim_banner.setVisible(False)
        root.addWidget(self.sim_banner)

        # Row 1: Mode selector + Hardware COM controls / Simulation controls + Connect/Stop
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("Modalità:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Hardware (Arduino/RS485)", DataSourceType.HARDWARE.value)
        self.mode_combo.addItem("Simulazione (senza hardware)", DataSourceType.SIMULATION.value)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        row1.addWidget(self.mode_combo)

        # Hardware widgets container
        self.hw_container = QWidget()
        hw_layout = QHBoxLayout(self.hw_container)
        hw_layout.setContentsMargins(0, 0, 0, 0)
        hw_layout.setSpacing(6)
        hw_layout.addWidget(QLabel("Porta COM:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(180)
        self.port_combo.currentIndexChanged.connect(self._on_port_selected)
        hw_layout.addWidget(self.port_combo)

        self.refresh_btn = QPushButton("Aggiorna porte")
        self.refresh_btn.setObjectName("SecondaryBtn")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        hw_layout.addWidget(self.refresh_btn)

        self.port_desc_label = QLabel("Nessuna periferica selezionata")
        self.port_desc_label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        hw_layout.addWidget(self.port_desc_label)
        row1.addWidget(self.hw_container)

        # Simulation widgets container
        self.sim_container = QWidget()
        sim_layout = QHBoxLayout(self.sim_container)
        sim_layout.setContentsMargins(0, 0, 0, 0)
        sim_layout.setSpacing(6)
        sim_layout.addWidget(QLabel("Scenario:"))
        self.scenario_combo = QComboBox()
        for sc in SimulationScenario:
            self.scenario_combo.addItem(SCENARIO_LABELS_IT[sc], sc.value)
        # Default to SINUSOIDAL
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
        sim_layout.addWidget(self.sim_rate_spin)

        sim_layout.addWidget(QLabel("Seed:"))
        self.sim_seed_spin = QSpinBox()
        self.sim_seed_spin.setRange(0, 999999)
        self.sim_seed_spin.setValue(42)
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

        root.addLayout(row1)

        # Row 2: Connection status badge, Sensor comm status, RX indicator, Rate, Errors
        row2 = QHBoxLayout()
        row2.setSpacing(14)

        row2.addWidget(QLabel("Stato connessione:"))
        self.conn_badge = QLabel("DISCONNESSO")
        self.conn_badge.setStyleSheet(build_badge_style(COLORS["muted"], "#FFFFFF"))
        row2.addWidget(self.conn_badge)

        self.sensor_comm_label = QLabel("Sensore: inattivo")
        self.sensor_comm_label.setStyleSheet(f"color: {COLORS['text_secondary']};")
        row2.addWidget(self.sensor_comm_label)

        self.rx_led = QLabel("● RX")
        self.rx_led.setStyleSheet(f"color: {COLORS['muted']}; font-weight: 700;")
        row2.addWidget(self.rx_led)

        self.rate_label = QLabel("Frequenza reale: 0.00 Hz")
        self.rate_label.setStyleSheet("font-weight: 600;")
        row2.addWidget(self.rate_label)

        self.errors_label = QLabel("Errori: 0")
        self.errors_label.setStyleSheet(f"color: {COLORS['text_secondary']}; font-weight: 600;")
        row2.addWidget(self.errors_label)

        row2.addStretch(1)
        root.addLayout(row2)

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
            self.port_desc_label.setText("Collegare Arduino Uno R3 o selezionare Simulazione")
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
                self.port_desc_label.setText(p.description or p.hwid)
                return
        self.port_desc_label.setText("")

    def _on_mode_changed(self) -> None:
        is_sim = self.mode_combo.currentData() == DataSourceType.SIMULATION.value
        self.hw_container.setVisible(not is_sim)
        self.sim_container.setVisible(is_sim)
        self.connect_btn.setText("Avvia Simulatore" if is_sim else "Connetti FT702LT")

    def _on_connect_clicked(self) -> None:
        is_sim = self.mode_combo.currentData() == DataSourceType.SIMULATION.value
        if is_sim:
            scenario = str(self.scenario_combo.currentData())
            rate_hz = float(self.sim_rate_spin.value())
            seed = int(self.sim_seed_spin.value())
            self.connect_simulation_requested.emit(scenario, rate_hz, seed)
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
        label, color = CONNECTION_STATE_LABELS_IT.get(
            conn_state, (conn_state.value, COLORS["muted"])
        )
        fg = "#FFFFFF" if color in (COLORS["muted"], COLORS["err_red"], COLORS["accent_blue"]) else "#0B1220"
        self.conn_badge.setText(label)
        self.conn_badge.setStyleSheet(build_badge_style(color, fg))

        is_active = conn_state not in (ConnectionState.DISCONNECTED, ConnectionState.ERROR)
        self.connect_btn.setEnabled(not is_active)
        self.stop_btn.setEnabled(is_active)
        self.mode_combo.setEnabled(not is_active)
        self.port_combo.setEnabled(not is_active)
        self.refresh_btn.setEnabled(not is_active)
        self.scenario_combo.setEnabled(not is_active)
        self.sim_rate_spin.setEnabled(not is_active)
        self.sim_seed_spin.setEnabled(not is_active)

        self.sim_banner.setVisible(is_active and source_type == DataSourceType.SIMULATION)

        if diag.is_stale and is_active:
            self.sensor_comm_label.setText(
                f"Sensore: DATO OBSOLETO ({diag.last_valid_age_s:.1f} s)"
                if diag.last_valid_age_s is not None
                else "Sensore: DATO OBSOLETO"
            )
            self.sensor_comm_label.setStyleSheet(f"color: {COLORS['warn_amber']}; font-weight: 700;")
        else:
            self.sensor_comm_label.setText(f"Sensore: {detail}")
            self.sensor_comm_label.setStyleSheet(f"color: {COLORS['text_secondary']};")

        # Pulse RX indicator when new packets arrive
        if diag.total_queries > self._last_rx_total:
            self._last_rx_total = diag.total_queries
            self._rx_blink = not self._rx_blink
            rx_color = COLORS["ok_green"] if self._rx_blink else COLORS["accent_cyan"]
            self.rx_led.setStyleSheet(f"color: {rx_color}; font-weight: 700;")
        elif not is_active:
            self._last_rx_total = 0
            self.rx_led.setStyleSheet(f"color: {COLORS['muted']}; font-weight: 700;")

        self.rate_label.setText(f"Frequenza reale: {diag.effective_rate_hz:.2f} Hz")

        err_total = (
            diag.timeouts
            + diag.checksum_errors
            + diag.frame_errors
            + diag.sensor_errors
            + diag.range_errors
            + diag.non_ascii_errors
        )
        self.errors_label.setText(f"Errori: {err_total}")
        err_color = COLORS["err_red"] if err_total > 0 else COLORS["text_secondary"]
        self.errors_label.setStyleSheet(f"color: {err_color}; font-weight: 600;")
