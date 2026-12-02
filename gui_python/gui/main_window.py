"""Main PySide6 desktop window for FT702LT Wind Acquisition & Analysis System."""

from __future__ import annotations

from datetime import datetime
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gui_python.acquisition.acquisition_controller import AcquisitionController
from gui_python.communication.serial_worker import SerialDataSource
from gui_python.core.config import AppConfig
from gui_python.core.models import (
    ConnectionState,
    DirectionReference,
    QualityCode,
    SamplingMode,
    SessionState,
    StatisticsSource,
)
from gui_python.gui.theme import COLORS
from gui_python.gui.widgets.connection_panel import ConnectionPanel
from gui_python.gui.widgets.diagnostics_panel import DiagnosticsPanel
from gui_python.gui.widgets.lookup_table import LookupTableWidget
from gui_python.gui.widgets.measurement_panel import MeasurementPanel
from gui_python.gui.widgets.statistics_panel import StatisticsPanel
from gui_python.gui.widgets.wind_compass import WindCompassWidget
from gui_python.gui.widgets.wind_speed_plot import WindSpeedPlotWidget
from gui_python.simulation.simulated_source import SimulatedDataSource
from gui_python.simulation.wind_generator import SimulationScenario
from gui_python.storage.exporter import (
    ExportProfile,
    build_default_export_filename,
    export_full_session_bundle,
    export_lookup_csv,
)
from gui_python.storage.recovery import RecoveredSessionInfo, recover_interrupted_sessions


logger = logging.getLogger(__name__)


class _UiSignalBridge(QObject):
    """Marshals background thread callbacks onto the Qt GUI thread safely."""

    log_received = Signal(str)
    alert_received = Signal(str, str)


class MainWindow(QMainWindow):
    """Scientific DAQ main window coordinating all visualization and control widgets."""

    def __init__(
        self,
        config: AppConfig,
        *,
        recordings_dir: Optional[Path] = None,
        auto_simulate: bool = False,
        sim_scenario: Optional[str] = None,
        sim_seed: Optional[int] = None,
        sim_rate_hz: Optional[float] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._recordings_dir = Path(recordings_dir or config.storage.recordings_dir)
        self._recordings_dir.mkdir(parents=True, exist_ok=True)

        self.setWindowTitle(f"FT702LT — Wind Acquisition & Analysis System v{config.app_version}")
        self.resize(1320, 880)
        self.setMinimumSize(1024, 700)

        self._bridge = _UiSignalBridge(self)
        self._bridge.log_received.connect(self._on_log_message)
        self._bridge.alert_received.connect(self._on_session_alert)

        self._controller = AcquisitionController(
            config=config,
            recordings_dir=self._recordings_dir,
            on_log_message=self._emit_log_from_thread,
            on_session_alert=self._emit_alert_from_thread,
        )

        self._build_ui()
        self._connect_signals()

        # Recover any sessions interrupted by an unclean shutdown
        recovered = recover_interrupted_sessions(self._recordings_dir)
        if recovered:
            self._notify_recovered_sessions(recovered)

        # Periodic GUI refresh timer (default 15 Hz, independent of sensor polling rate)
        refresh_hz = max(5, min(30, int(config.gui.refresh_rate_hz)))
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(int(round(1000.0 / refresh_hz)))
        self._ui_timer.timeout.connect(self._refresh_ui)
        self._ui_timer.start()

        if auto_simulate:
            scenario = sim_scenario or config.simulation.default_scenario
            seed = sim_seed if sim_seed is not None else config.simulation.default_seed
            rate = sim_rate_hz if sim_rate_hz is not None else config.simulation.default_rate_hz
            self.connection_panel.set_simulation_mode(True, scenario=scenario, seed=seed)
            self.connection_panel.sim_rate_spin.setValue(float(rate))
            QTimer.singleShot(150, lambda: self._connect_simulation(scenario, float(rate), int(seed)))

    @property
    def controller(self) -> AcquisitionController:
        return self._controller

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # 1. Top Connection Bar
        self.connection_panel = ConnectionPanel(self)
        main_layout.addWidget(self.connection_panel)

        # Vertical splitter between upper visual section and lower control/table section
        v_splitter = QSplitter(Qt.Orientation.Vertical, self)

        # 2. Upper section: Plot + Compass + KPI strip
        upper_widget = QWidget()
        upper_layout = QVBoxLayout(upper_widget)
        upper_layout.setContentsMargins(0, 0, 0, 0)
        upper_layout.setSpacing(6)

        h_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.plot_widget = WindSpeedPlotWidget(
            default_window_s=self._config.gui.default_plot_window_s
        )
        self.compass_widget = WindCompassWidget()
        h_splitter.addWidget(self.plot_widget)
        h_splitter.addWidget(self.compass_widget)
        h_splitter.setStretchFactor(0, 7)
        h_splitter.setStretchFactor(1, 3)
        upper_layout.addWidget(h_splitter, stretch=1)

        # Live KPI Strip: Velocità | Direzione | Stato | Checksum
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self.kpi_speed = self._build_kpi_card("Velocità istantanea", "--.- m/s")
        self.kpi_dir = self._build_kpi_card("Direzione (corretta / grezza)", "---°")
        self.kpi_status = self._build_kpi_card("Stato sensore / Qualità", "DISCONNESSO")
        self.kpi_checksum = self._build_kpi_card("Integrità Checksum", "—")
        for card, _ in (self.kpi_speed, self.kpi_dir, self.kpi_status, self.kpi_checksum):
            kpi_row.addWidget(card, stretch=1)
        upper_layout.addLayout(kpi_row)

        v_splitter.addWidget(upper_widget)

        # 3. Lower section: Measurement Controls + Tabbed LUT / Statistics / Diagnostics
        lower_widget = QWidget()
        lower_layout = QVBoxLayout(lower_widget)
        lower_layout.setContentsMargins(0, 0, 0, 0)
        lower_layout.setSpacing(6)

        self.measurement_panel = MeasurementPanel()
        lower_layout.addWidget(self.measurement_panel)

        self.tabs = QTabWidget()
        self.lookup_widget = LookupTableWidget(
            page_size=min(1000, self._config.gui.lookup_preview_limit)
        )
        self.statistics_panel = StatisticsPanel()
        self.diagnostics_panel = DiagnosticsPanel(
            max_log_lines=self._config.gui.diagnostics_log_max_lines
        )

        self.tabs.addTab(self.lookup_widget, "Lookup Table")
        self.tabs.addTab(self.statistics_panel, "Statistiche ed Esportazione")
        self.tabs.addTab(self.diagnostics_panel, "Diagnostica")
        lower_layout.addWidget(self.tabs, stretch=1)

        v_splitter.addWidget(lower_widget)
        v_splitter.setStretchFactor(0, 5)
        v_splitter.setStretchFactor(1, 5)

        main_layout.addWidget(v_splitter, stretch=1)

    @staticmethod
    def _build_kpi_card(title: str, initial_value: str) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setObjectName("KpiCard")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(1)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 11px;")
        lbl_v = QLabel(initial_value)
        lbl_v.setStyleSheet("font-size: 15px; font-weight: 700;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_v)
        return frame, lbl_v

    def _connect_signals(self) -> None:
        self.connection_panel.connect_hardware_requested.connect(self._connect_hardware)
        self.connection_panel.connect_simulation_requested.connect(self._connect_simulation)
        self.connection_panel.stop_requested.connect(self._stop_connection)

        self.compass_widget.offset_changed.connect(self._on_offset_changed)
        self.compass_widget.reference_changed.connect(self._on_reference_changed)

        self.measurement_panel.start_measurement_requested.connect(self._start_measurement)
        self.measurement_panel.stop_measurement_requested.connect(self._stop_measurement)
        self.measurement_panel.reset_period_requested.connect(self._reset_period)

        self.statistics_panel.export_standard_csv_requested.connect(
            lambda: self._export_single_lut(ExportProfile.STANDARD)
        )
        self.statistics_panel.export_excel_it_csv_requested.connect(
            lambda: self._export_single_lut(ExportProfile.EXCEL_IT)
        )
        self.statistics_panel.export_full_bundle_requested.connect(self._export_full_bundle)
        self.statistics_panel.open_recordings_folder_requested.connect(self._open_recordings_dir)

        self.diagnostics_panel.send_command_requested.connect(self._send_diagnostic_cmd)

    # ------------------------------------------------------------------
    # Actions & slots
    # ------------------------------------------------------------------

    def _connect_hardware(self, port: str) -> None:
        if not port:
            QMessageBox.warning(
                self,
                "Porta COM mancante",
                "Nessuna porta COM selezionata. Collegare Arduino Uno R3 e premere 'Aggiorna porte', "
                "oppure selezionare la modalità Simulazione.",
            )
            self.connection_panel.refresh_ports()
            return

        source = SerialDataSource(
            port=port,
            baud_rate=self._config.serial.usb_baud,
            event_queue=self._controller.event_queue,
            ready_timeout_s=self._config.serial.ready_timeout_s,
            read_timeout_s=self._config.serial.read_timeout_s,
            direction_offset_deg=self._controller.app_state.direction_offset_deg,
            calm_threshold_mps=self._config.acquisition.calm_speed_threshold_mps,
            on_queue_overflow=self._controller.notify_sample_queue_overflow,
        )
        self._controller.connect_source(source)

    def _connect_simulation(self, scenario_name: str, rate_hz: float, seed: int) -> None:
        scenario = SimulationScenario(scenario_name)
        source = SimulatedDataSource(
            event_queue=self._controller.event_queue,
            scenario=scenario,
            rate_hz=rate_hz,
            seed=seed,
            direction_offset_deg=self._controller.app_state.direction_offset_deg,
            calm_threshold_mps=self._config.acquisition.calm_speed_threshold_mps,
            on_queue_overflow=self._controller.notify_sample_queue_overflow,
        )
        self._controller.connect_source(
            source,
            simulation_scenario=scenario.value,
            simulation_seed=seed,
        )

    def _stop_connection(self) -> None:
        self._controller.stop_connection()

    def _on_offset_changed(self, value: float) -> None:
        if not self._controller.set_direction_offset(value):
            self.compass_widget.offset_spin.blockSignals(True)
            self.compass_widget.offset_spin.setValue(
                self._controller.app_state.direction_offset_deg
            )
            self.compass_widget.offset_spin.blockSignals(False)

    def _on_reference_changed(self, ref_val: str) -> None:
        self._controller.set_direction_reference(DirectionReference(ref_val))

    def _start_measurement(self, ts_s: float, mode_str: str, save_raw: bool) -> None:
        try:
            self._controller.start_measurement(
                sampling_period_s=ts_s,
                sampling_mode=SamplingMode(mode_str),
                save_raw=save_raw,
                operator_metadata=self.measurement_panel.operator_metadata,
            )
            self.lookup_widget.clear()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Impossibile avviare la misurazione",
                str(exc),
            )

    def _stop_measurement(self) -> None:
        meta = self._controller.stop_measurement(reason="USER_STOP")
        if meta is not None:
            self._on_log_message(
                f"Sessione {meta.session_id} salvata in {self._controller.session_manager.current_session_dir}"
            )

    def _reset_period(self) -> None:
        counters = self._controller.get_session_counters()
        if counters.state == SessionState.RECORDING or counters.n_lookup_rows > 0:
            reply = QMessageBox.question(
                self,
                "Conferma Reset Periodo",
                "Vuoi azzerare l'anteprima e gli indicatori del periodo corrente?\n"
                "(Se una misurazione è attiva verrà prima finalizzata. I file già salvati su disco NON verranno cancellati.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self._controller.reset_measurement_period()
        self.lookup_widget.clear()

    def _export_single_lut(self, profile: ExportProfile) -> None:
        sm = self._controller.session_manager
        db_path = sm.current_db_path
        meta = sm.current_metadata
        if db_path is None or meta is None or not db_path.exists():
            QMessageBox.information(
                self,
                "Nessuna sessione da esportare",
                "Avviare e acquisire una sessione di misurazione prima di esportare.",
            )
            return

        default_name = build_default_export_filename(meta, ext="csv")
        default_dir = sm.current_session_dir or self._recordings_dir
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Esporta Lookup Table CSV",
            str(default_dir / default_name),
            "File CSV (*.csv)",
        )
        if not file_path:
            return

        try:
            out = export_lookup_csv(db_path, Path(file_path), profile=profile)
            QMessageBox.information(
                self,
                "Esportazione completata",
                f"Lookup Table esportata correttamente ({profile.value}):\n{out}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Errore esportazione",
                f"Esportazione fallita (i dati originali in SQLite sono preservati):\n{exc}",
            )

    def _export_full_bundle(self) -> None:
        sm = self._controller.session_manager
        db_path = sm.current_db_path
        meta = sm.current_metadata
        if db_path is None or meta is None or not db_path.exists():
            QMessageBox.information(
                self,
                "Nessuna sessione da esportare",
                "Nessuna sessione disponibile per l'esportazione.",
            )
            return

        default_dir = sm.current_session_dir or self._recordings_dir
        chosen_dir = QFileDialog.getExistingDirectory(
            self,
            "Seleziona cartella destinazione pacchetto completo",
            str(default_dir),
        )
        if not chosen_dir:
            return

        try:
            res = export_full_session_bundle(
                db_path=db_path,
                metadata=meta,
                output_dir=Path(chosen_dir),
                profile=ExportProfile.STANDARD,
            )
            files_msg = f"• LUT: {res.lookup_csv.name}\n• Metadati: {res.metadata_json.name}\n• Statistiche: {res.statistics_json.name}"
            if res.raw_csv is not None:
                files_msg += f"\n• Grezzi: {res.raw_csv.name}"
            QMessageBox.information(
                self,
                "Esportazione pacchetto completata",
                f"File creati in {chosen_dir}:\n{files_msg}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Errore esportazione",
                f"Errore durante l'esportazione (lo storage originale è preservato):\n{exc}",
            )

    def _open_recordings_dir(self) -> None:
        target = self._controller.session_manager.current_session_dir or self._recordings_dir
        target.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except Exception as exc:
            QMessageBox.warning(self, "Apertura cartella", f"Impossibile aprire {target}: {exc}")

    def _send_diagnostic_cmd(self, cmd: str) -> None:
        if not self._controller.send_diagnostic_command(cmd):
            QMessageBox.information(
                self,
                "Comando diagnostico non inviato",
                "Verificare che la sorgente sia connessa e che non sia in corso una registrazione.",
            )

    # ------------------------------------------------------------------
    # Periodic GUI refresh (runs strictly on Qt main thread)
    # ------------------------------------------------------------------

    def _refresh_ui(self) -> None:
        state = self._controller.app_state
        conn_state = state.connection_state
        diag = self._controller.get_diagnostics()
        counters = self._controller.get_session_counters()
        last_sample = state.last_sample
        last_valid = state.last_valid_sample

        # 1. Connection bar
        self.connection_panel.update_status(
            conn_state=conn_state,
            detail=state.connection_detail,
            source_type=state.source_type,
            diag=diag,
        )

        # 2. Live Plot
        self.plot_widget.update_from_buffer(self._controller.live_buffer)

        # 3. Compass (lock offset controls while recording)
        self.compass_widget.set_controls_locked(counters.state == SessionState.RECORDING)
        self.compass_widget.update_state(
            conn_state=conn_state,
            last_sample=last_sample,
            last_valid_sample=last_valid,
            is_stale=diag.is_stale,
            last_valid_age_s=diag.last_valid_age_s,
        )

        # 4. KPI Strip
        self._update_kpi_strip(conn_state, last_sample, last_valid, diag.is_stale, diag.last_valid_age_s)

        # 5. Measurement panel
        self.measurement_panel.update_state(
            counters=counters,
            source_operational=self._controller.is_connected_and_operational(),
            effective_rate_hz=diag.effective_rate_hz,
        )

        # 6. Lookup Table preview
        sm = self._controller.session_manager
        self.lookup_widget.update_preview(
            sm.get_preview_rows(),
            total_rows=counters.n_lookup_rows,
            db_path=sm.current_db_path,
        )

        # 7. Statistics & Export availability
        basis = self.statistics_panel.selected_basis()
        stats = self._controller.get_session_statistics(basis=basis)
        self.statistics_panel.update_statistics(stats)
        can_export = sm.current_db_path is not None and sm.current_db_path.exists()
        self.statistics_panel.set_export_enabled(can_export)

        # 8. Diagnostics
        allow_diag_cmds = (
            self._controller.is_connected_and_operational()
            and counters.state != SessionState.RECORDING
        )
        self.diagnostics_panel.update_diagnostics(diag, allow_commands=allow_diag_cmds)

    def _update_kpi_strip(
        self,
        conn_state: ConnectionState,
        last_sample,
        last_valid,
        is_stale: bool,
        last_valid_age_s: Optional[float],
    ) -> None:
        if conn_state in (ConnectionState.DISCONNECTED, ConnectionState.ERROR) or last_sample is None:
            self.kpi_speed[1].setText("--.- m/s")
            self.kpi_dir[1].setText("---°")
            self.kpi_status[1].setText(conn_state.value)
            self.kpi_checksum[1].setText("—")
            return

        if is_stale or not last_sample.is_valid:
            age_txt = f" (ult. val. {last_valid_age_s:.1f}s fa)" if last_valid_age_s is not None else ""
            self.kpi_speed[1].setText(f"—{age_txt}")
            self.kpi_dir[1].setText("—")
            status_txt = "STALE" if is_stale else f"{last_sample.sensor_status} ({last_sample.quality_code.value})"
            self.kpi_status[1].setText(status_txt)
            self.kpi_status[1].setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLORS['err_red']};")
        else:
            self.kpi_speed[1].setText(f"{last_sample.wind_speed_mps:.1f} m/s")
            if last_sample.quality_code == QualityCode.CALM:
                self.kpi_dir[1].setText(f"CALMA (grezza {last_sample.wind_dir_raw_deg}°)")
            else:
                self.kpi_dir[1].setText(
                    f"{last_sample.wind_dir_corrected_deg:.1f}° (grezza {last_sample.wind_dir_raw_deg}°)"
                )
            self.kpi_status[1].setText(f"{last_sample.sensor_status} ({last_sample.quality_code.value})")
            self.kpi_status[1].setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLORS['ok_green']};")

        if last_sample.checksum_ok is True:
            self.kpi_checksum[1].setText("OK (1)")
            self.kpi_checksum[1].setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLORS['ok_green']};")
        elif last_sample.checksum_ok is False:
            self.kpi_checksum[1].setText("ERRORE (0)")
            self.kpi_checksum[1].setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLORS['err_red']};")
        else:
            self.kpi_checksum[1].setText("N/V (—)")
            self.kpi_checksum[1].setStyleSheet(f"font-size: 14px; font-weight: 700; color: {COLORS['warn_amber']};")

    # ------------------------------------------------------------------
    # Thread-safe callbacks & lifecycle
    # ------------------------------------------------------------------

    def _emit_log_from_thread(self, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._bridge.log_received.emit(f"[{ts}] {text}")

    def _emit_alert_from_thread(self, title: str, message: str) -> None:
        self._bridge.alert_received.emit(title, message)

    def _on_log_message(self, line: str) -> None:
        self.diagnostics_panel.append_log(line)

    def _on_session_alert(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def _notify_recovered_sessions(self, recovered: list[RecoveredSessionInfo]) -> None:
        lines = [
            f"• {r.session_id}: {r.lookup_rows_preserved} righe LUT, {r.raw_rows_preserved} grezzi"
            for r in recovered
        ]
        msg = (
            "Sono state recuperate sessioni interrotte da una chiusura anomala precedente "
            "(contrassegnate come INTERRUPTED, conservando i dati già confermati su disco):\n\n"
            + "\n".join(lines)
        )
        self._on_log_message(f"Recuperate {len(recovered)} sessioni interrotte all'avvio.")
        QTimer.singleShot(300, lambda: QMessageBox.information(self, "Recupero Sessioni", msg))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._controller.session_manager.is_recording:
            reply = QMessageBox.question(
                self,
                "Chiusura con misurazione attiva",
                "È in corso una misurazione. Chiudendo l'applicazione la sessione verrà "
                "finalizzata e salvata su disco. Continuare?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        self._ui_timer.stop()
        self._controller.shutdown()
        event.accept()
