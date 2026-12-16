"""Simplified CU-only Sensor Setup Dialog for FT702LT V1.4 — Real-Time Wind Monitoring.

Direct startup setup flow (zero mode selection, zero QUERY UI):
- Serial configuration: COM port (auto-detect, USB hot-plug, manual entry),
  Aggiorna porte, Baud rate, Listener ID, Intervallo CU.
- Sensor connection: Apri porta COM, Avvia verifica (automated passive CU ->
  SV? handshake -> documented 4 s CUD/CUE sequence), live dynamic status,
  and compact diagnostic log.
- Final controls: Annulla (safely aborts verification and releases COM) and
  Continua (enabled strictly after verified CU communication).
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui_python.communication.cu_setup_verifier import (
    CUSetupVerificationResult,
    FT702LTCUSetupVerifier,
)
from gui_python.communication.direct_rs485_source import VALID_RS485_BAUD_RATES
from gui_python.communication.ft702lt_direct_protocol import (
    CU_MIN_INTERVAL_S,
    validate_ft702lt_id,
)
from gui_python.communication.port_manager import PortManager, normalize_port_name
from gui_python.gui.theme import COLORS, DARK_DAQ_STYLESHEET


@dataclass(frozen=True)
class SensorSetupOutcome:
    """Verified CU handoff result from GuidedSensorSetupDialog to MainWindow."""

    connected_verified: bool
    port: str = ""
    baud_rate: int = 19200
    listener_id: str = "01"
    cu_interval_s: float = CU_MIN_INTERVAL_S
    verification_summary: str = ""


class _SetupSignalBridge(QObject):
    """Marshals background CU verification updates and completion safely onto the Qt GUI thread."""

    status_changed = Signal(str, str)  # (message, hex_color)
    finished = Signal(object)  # CUSetupVerificationResult


class GuidedSensorSetupDialog(QDialog):
    """Compact CU-only hardware setup dialog with automated verification."""

    def __init__(
        self,
        *,
        default_baud: int = 19200,
        default_interval_s: float = CU_MIN_INTERVAL_S,
        serial_factory: Optional[Callable[..., Any]] = None,
        passive_timeout_s: Optional[float] = None,
        handshake_timeout_s: float = 1.0,
        cud_window_s: float = 3.5,
        pulse_interval_s: float = 0.35,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._default_baud = int(default_baud)
        self._default_interval_s = float(default_interval_s)
        self._verifier = FT702LTCUSetupVerifier(serial_factory=serial_factory)

        # Production defaults preserve the 4 s CUD window; overridable by unit tests
        self._passive_timeout_s = passive_timeout_s
        self._handshake_timeout_s = float(handshake_timeout_s)
        self._cud_window_s = float(cud_window_s)
        self._pulse_interval_s = float(pulse_interval_s)

        self._verified: bool = False
        self._last_result: Optional[CUSetupVerificationResult] = None
        self._outcome: Optional[SensorSetupOutcome] = None
        self._closing: bool = False

        self._worker_thread: Optional[threading.Thread] = None
        self._bridge = _SetupSignalBridge(self)
        self._bridge.status_changed.connect(self._on_worker_status_changed)
        self._bridge.finished.connect(self._on_verification_finished)
        self._cancel_event = threading.Event()

        self.setWindowTitle("Setup Sensore FT702LT — Continuous Update")
        self.setModal(True)
        self.setMinimumSize(560, 390)
        self.resize(600, 430)
        self.setStyleSheet(DARK_DAQ_STYLESHEET)

        self._build_ui()
        self._last_port_devices: tuple[str, ...] = ()
        self.refresh_ports(log_result=True)

        # Gentle USB hot-plug watcher: active only while dialog is visible and COM is closed
        self._port_watch_timer = QTimer(self)
        self._port_watch_timer.setInterval(1500)
        self._port_watch_timer.timeout.connect(self._poll_ports_hotplug)

    @property
    def outcome(self) -> Optional[SensorSetupOutcome]:
        return self._outcome

    @property
    def verifier(self) -> FT702LTCUSetupVerifier:
        return self._verifier

    # ------------------------------------------------------------------
    # UI Construction (Compact & Essential)
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QLabel("Setup Sensore FT702LT — Continuous Update")
        hdr.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {COLORS['text_primary']};"
        )
        root.addWidget(hdr)

        # Group 1: Serial configuration
        grp_serial = QGroupBox("Configurazione seriale")
        serial_form = QFormLayout(grp_serial)
        serial_form.setContentsMargins(12, 10, 12, 10)
        serial_form.setSpacing(8)

        com_row = QHBoxLayout()
        com_row.setSpacing(8)
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.port_combo.setMinimumWidth(220)
        if self.port_combo.lineEdit() is not None:
            self.port_combo.lineEdit().setPlaceholderText("Seleziona o digita porta (es. COM4)")
        self.refresh_ports_btn = QPushButton("Aggiorna porte")
        self.refresh_ports_btn.setMinimumHeight(30)
        self.refresh_ports_btn.clicked.connect(lambda: self.refresh_ports(log_result=True))
        com_row.addWidget(self.port_combo, 1)
        com_row.addWidget(self.refresh_ports_btn)
        serial_form.addRow("Porta COM:", com_row)

        self.baud_combo = QComboBox()
        for b in VALID_RS485_BAUD_RATES:
            self.baud_combo.addItem(f"{b} baud (8N1)", b)
        b_idx = self.baud_combo.findData(self._default_baud)
        if b_idx >= 0:
            self.baud_combo.setCurrentIndex(b_idx)
        serial_form.addRow("Baud rate:", self.baud_combo)

        self.listener_edit = QLineEdit("01")
        self.listener_edit.setMaxLength(2)
        self.listener_edit.setMaximumWidth(80)
        self.listener_edit.setToolTip("Listener ID a 2 caratteri ASCII (default: 01)")
        serial_form.addRow("Listener ID:", self.listener_edit)

        self.cu_interval_spin = QDoubleSpinBox()
        self.cu_interval_spin.setRange(0.2, 60.0)
        self.cu_interval_spin.setSingleStep(0.2)
        self.cu_interval_spin.setDecimals(1)
        self.cu_interval_spin.setSuffix(" s")
        self.cu_interval_spin.setValue(self._default_interval_s)
        serial_form.addRow("Intervallo CU:", self.cu_interval_spin)

        root.addWidget(grp_serial)

        # Group 2: Sensor connection & automated CU verification
        grp_conn = QGroupBox("Connessione sensore")
        conn_lay = QVBoxLayout(grp_conn)
        conn_lay.setContentsMargins(12, 10, 12, 10)
        conn_lay.setSpacing(8)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.open_port_btn = QPushButton("Apri porta COM")
        self.open_port_btn.setObjectName("primaryBtn")
        self.open_port_btn.setMinimumHeight(34)
        self.open_port_btn.clicked.connect(self._on_open_or_close_port)

        self.verify_btn = QPushButton("Avvia verifica")
        self.verify_btn.setObjectName("startBtn")
        self.verify_btn.setMinimumHeight(34)
        self.verify_btn.setEnabled(False)
        self.verify_btn.clicked.connect(self._on_run_verification)

        btn_row.addWidget(self.open_port_btn, 1)
        btn_row.addWidget(self.verify_btn, 1)
        conn_lay.addLayout(btn_row)

        self.status_label = QLabel("Stato: Porta COM chiusa — selezionare la porta e aprirla.")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            f"font-weight: 700; color: {COLORS['text_secondary']};"
        )
        conn_lay.addWidget(self.status_label)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(90)
        self.log_box.setMaximumHeight(130)
        self.log_box.setPlaceholderText("Log diagnostico TX/RX...")
        conn_lay.addWidget(self.log_box, 1)

        root.addWidget(grp_conn, 1)

        # Footer: strictly Annulla and Continua
        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)

        self.cancel_btn = QPushButton("Annulla")
        self.cancel_btn.setMinimumSize(110, 34)
        self.cancel_btn.clicked.connect(self.reject)

        self.proceed_verified_btn = QPushButton("Continua")
        self.proceed_verified_btn.setObjectName("startBtn")
        self.proceed_verified_btn.setMinimumSize(110, 34)
        self.proceed_verified_btn.setEnabled(False)
        self.proceed_verified_btn.clicked.connect(self._on_proceed_verified)

        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.proceed_verified_btn)
        root.addLayout(footer)

    # ------------------------------------------------------------------
    # Port Discovery & Opening
    # ------------------------------------------------------------------

    def _poll_ports_hotplug(self) -> None:
        """Automatically refresh COM dropdown when a USB-RS485 converter is plugged/unplugged."""
        if self._verifier.is_open or self._closing:
            return
        if self.port_combo.lineEdit() is not None and self.port_combo.lineEdit().hasFocus():
            return
        ports = PortManager.list_available_ports()
        devices = tuple(p.device for p in ports)
        if devices != self._last_port_devices:
            self.refresh_ports(log_result=True, preloaded_ports=ports)

    def refresh_ports(
        self,
        *,
        log_result: bool = False,
        preloaded_ports=None,
    ) -> None:
        current_norm = self._selected_port()
        ports = (
            preloaded_ports
            if preloaded_ports is not None
            else PortManager.list_available_ports()
        )
        self._last_port_devices = tuple(p.device for p in ports)

        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        if not ports:
            self.port_combo.addItem("Nessuna porta COM rilevata", "")
        else:
            for p in ports:
                self.port_combo.addItem(p.display_label, p.device)
        if current_norm:
            idx = self.port_combo.findData(current_norm)
            if idx >= 0:
                self.port_combo.setCurrentIndex(idx)
            elif not ports:
                self.port_combo.setEditText(current_norm)
        self.port_combo.blockSignals(False)

        if log_result:
            if ports:
                labels = ", ".join(p.display_label for p in ports)
                self._append_log(f"[COM] Rilevate {len(ports)} porta/e: {labels}")
                if not self._verifier.is_open:
                    self._set_status(
                        f"Porta rilevata: {ports[0].display_label}. Premere 'Apri porta COM'.",
                        COLORS["ok_green"],
                    )
            else:
                self._append_log(
                    "[COM] Nessuna porta COM rilevata. Collegare DSD TECH USB-RS485 oppure digitare es. COM4."
                )

    def _selected_port(self) -> str:
        txt = self.port_combo.currentText().strip()
        norm_txt = normalize_port_name(txt)
        if norm_txt:
            return norm_txt
        data = self.port_combo.currentData()
        if data:
            return normalize_port_name(str(data)) or str(data).strip()
        return ""

    def _append_log(self, line: str) -> None:
        self.log_box.appendPlainText(line)

    def _on_open_or_close_port(self) -> None:
        if self._verifier.is_open:
            self._verifier.close()
            self._verified = False
            self.proceed_verified_btn.setEnabled(False)
            self.verify_btn.setEnabled(False)
            self.open_port_btn.setText("Apri porta COM")
            self._set_serial_inputs_enabled(True)
            self._set_status("Porta COM chiusa.", COLORS["text_secondary"])
            self._append_log("[COM] Porta chiusa.")
            return

        port = self._selected_port()
        if not port:
            self._set_status(
                "Nessuna porta COM selezionata. Collegare DSD TECH o digitare la porta (es. COM4).",
                COLORS["err_red"],
            )
            return

        try:
            lid = validate_ft702lt_id(self.listener_edit.text().strip())
        except ValueError as exc:
            self._set_status(str(exc), COLORS["err_red"])
            return

        baud = int(self.baud_combo.currentData() or 19200)
        ok, msg = self._verifier.open(port, baud, listener_id=lid)
        self._append_log(f"[COM] {msg}")
        if ok:
            self.open_port_btn.setText("Chiudi porta COM")
            self.verify_btn.setEnabled(True)
            self._set_serial_inputs_enabled(False)
            self._set_status(
                f"Porta {port} aperta ({baud} baud). Premere 'Avvia verifica'.",
                COLORS["accent_blue"],
            )
        else:
            self._set_status(msg, COLORS["err_red"])

    def _set_serial_inputs_enabled(self, enabled: bool) -> None:
        self.port_combo.setEnabled(enabled)
        self.refresh_ports_btn.setEnabled(enabled)
        self.baud_combo.setEnabled(enabled)
        self.listener_edit.setEnabled(enabled)
        self.cu_interval_spin.setEnabled(enabled)

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(f"Stato: {text}")
        self.status_label.setStyleSheet(f"font-weight: 700; color: {color};")

    # ------------------------------------------------------------------
    # Automated Asynchronous CU Verification (Non-blocking Qt Worker)
    # ------------------------------------------------------------------

    def _on_run_verification(self) -> None:
        if not self._verifier.is_open:
            self._set_status("Aprire prima la porta COM.", COLORS["err_red"])
            return
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return

        lid = self._verifier.listener_id
        interval_s = float(self.cu_interval_spin.value())
        self._cancel_event.clear()
        self._verified = False
        self.proceed_verified_btn.setEnabled(False)
        self.verify_btn.setEnabled(False)
        self.open_port_btn.setEnabled(False)

        def _report_status(msg: str) -> None:
            if not self._closing:
                color = (
                    COLORS["warn_amber"]
                    if "24 V" in msg or "CUD" in msg
                    else COLORS["accent_blue"]
                )
                self._bridge.status_changed.emit(msg, color)

        self._append_log(
            f"[VERIFICA CU] Avvio verifica automatica (intervallo {interval_s:.1f} s)..."
        )
        task = lambda: self._verifier.auto_verify_or_configure_cu(
            interval_s=interval_s,
            listener_id=lid,
            min_valid_frames=2,
            passive_timeout_s=self._passive_timeout_s,
            handshake_timeout_s=self._handshake_timeout_s,
            cud_window_s=self._cud_window_s,
            pulse_interval_s=self._pulse_interval_s,
            cancel_event=self._cancel_event,
            status_callback=_report_status,
        )
        self._start_worker(task)

    def _start_worker(self, task: Callable[[], CUSetupVerificationResult]) -> None:
        def _run() -> None:
            try:
                res = task()
            except Exception as exc:
                res = CUSetupVerificationResult(
                    ok=False,
                    status_code="IO_ERROR",
                    message_it=f"Errore imprevisto durante la verifica: {exc}",
                )
            if not self._closing:
                self._bridge.finished.emit(res)

        thread = threading.Thread(
            target=_run,
            name="FT702LTCUSetupWorker",
            daemon=True,
        )
        self._worker_thread = thread
        thread.start()

    def _on_worker_status_changed(self, msg: str, color: str) -> None:
        if self._closing:
            return
        self._set_status(msg, color)
        self._append_log(f"[INFO] {msg}")

    def _on_verification_finished(self, res: CUSetupVerificationResult) -> None:
        if self._closing:
            return
        self._last_result = res
        self.open_port_btn.setEnabled(True)
        self.verify_btn.setEnabled(self._verifier.is_open)

        for tx in res.tx_log[:6]:
            self._append_log(f"  TX → {tx}")
        if len(res.tx_log) > 6:
            self._append_log(f"  TX → ... ({len(res.tx_log)} frame inviati)")
        for rx in res.rx_log[:6]:
            self._append_log(f"  RX ← {rx}")

        if res.ok:
            self._verified = True
            self.proceed_verified_btn.setEnabled(True)
            self._set_status(res.message_it, COLORS["ok_green"])
            self._append_log(f"[OK] {res.message_it}")
        else:
            self._verified = False
            self.proceed_verified_btn.setEnabled(False)
            self._set_status(res.message_it, COLORS["err_red"])
            self._append_log(f"[ERRORE {res.status_code}] {res.message_it}")

    # ------------------------------------------------------------------
    # Completion & Safe Serial Lifecycle
    # ------------------------------------------------------------------

    def _stop_worker_if_running(self) -> None:
        if hasattr(self, "_port_watch_timer"):
            self._port_watch_timer.stop()
        self._cancel_event.set()
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.5)
        self._worker_thread = None
        if hasattr(self, "_bridge"):
            QCoreApplication.removePostedEvents(self._bridge)
        QCoreApplication.removePostedEvents(self)

    def _on_proceed_verified(self) -> None:
        if not self._verified:
            return
        self._closing = True
        self._stop_worker_if_running()
        port = self._verifier.port
        baud = self._verifier.baud_rate
        lid = self._verifier.listener_id
        interval_s = float(self.cu_interval_spin.value())
        summary = self._last_result.message_it if self._last_result else "Verificato"

        # Close setup COM handle BEFORE MainWindow opens DirectRS485DataSource
        # -> guarantees strictly ONE open handle on the COM port at every instant
        self._verifier.close()
        self._outcome = SensorSetupOutcome(
            connected_verified=True,
            port=port,
            baud_rate=baud,
            listener_id=lid,
            cu_interval_s=interval_s,
            verification_summary=summary,
        )
        self.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._closing and not self._port_watch_timer.isActive():
            self._port_watch_timer.start()

    def hideEvent(self, event) -> None:
        if hasattr(self, "_port_watch_timer"):
            self._port_watch_timer.stop()
        super().hideEvent(event)

    def done(self, result: int) -> None:
        self._closing = True
        self._stop_worker_if_running()
        self._verifier.close()
        super().done(result)

    def reject(self) -> None:
        self._closing = True
        self._stop_worker_if_running()
        self._verifier.close()
        self._outcome = None
        super().reject()

    def closeEvent(self, event) -> None:
        self._closing = True
        self._stop_worker_if_running()
        self._verifier.close()
        super().closeEvent(event)
