"""V1.4 CU-Only Direct Startup & Sensor Setup Verification Tests.

Validates the definitive CU-only architecture:
- Absence of Mode Selector, SensorControlWindow, FT702LTProtocolManager, and FT702LTCommandManager
- Direct startup flow: App -> GuidedSensorSetupDialog -> MainWindow
- Exact simplified setup controls, COM detection & manual entry, serial open/close
- Automated passive CU verification (zero TX during active CU)
- Automated CU configuration via SV? -> CUE -> periodic frame verification
- Automated 4 s CUD power-up window requiring real SV? confirmation -> CUE -> stream verification
- Timeout rejection & strict inability to bypass without verified sensor
- Mid-verification cancellation (Annulla / reject) stopping worker and releasing COM cleanly
- Single open COM handle guarantee before MainWindow handoff
"""

from __future__ import annotations

import importlib.util
import os
import threading
import time
from typing import Any, Callable

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QPushButton, QRadioButton

from gui_python.communication.cu_setup_verifier import FT702LTCUSetupVerifier
from gui_python.communication.ft702lt_direct_protocol import (
    build_ft702lt_wvp_frame,
    build_nmea_mwv_frame,
    format_xor_checksum,
)
from gui_python.core.config import AppConfig
from gui_python.core.models import ConnectionState
from gui_python.gui.main_window import MainWindow
from gui_python.gui.sensor_setup_dialog import GuidedSensorSetupDialog
from gui_python.main import create_main_window, parse_args


class ScriptedCUSetupMockSerial:
    """In-memory mock serial port for deterministic CU setup verification tests."""

    def __init__(
        self,
        responder: Callable[[str, "ScriptedCUSetupMockSerial"], list[bytes]],
        *,
        initial_rx: bytes = b"",
        **kwargs: Any,
    ) -> None:
        self.open_kwargs = kwargs
        self.is_open = True
        self._responder = responder
        self._rx_buf = bytearray(initial_rx)
        self._lock = threading.Lock()
        self.tx_history: list[str] = []

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise OSError("Port closed")
        text = data.decode("ascii", errors="replace")
        with self._lock:
            self.tx_history.append(text)
            replies = self._responder(text, self)
            for chunk in replies:
                self._rx_buf.extend(chunk)
        return len(data)

    def flush(self) -> None:
        return None

    def read(self, size: int = 64) -> bytes:
        if not self.is_open:
            raise OSError("Port closed")
        with self._lock:
            if not self._rx_buf:
                return b""
            n = min(int(size), len(self._rx_buf))
            out = bytes(self._rx_buf[:n])
            del self._rx_buf[:n]
            return out

    def close(self) -> None:
        self.is_open = False


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _ft_frame(talker: str, body: str) -> str:
    payload = f"{talker},{body}"
    return f"${payload}*{format_xor_checksum(payload)}\r\n"


def _pump_until(cond, timeout_s: float = 2.5) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    QApplication.processEvents()
    return bool(cond())


def test_cu_only_architecture_has_zero_query_modules_or_mode_selector() -> None:
    """Verify QUERY environment & Mode Selector are completely removed from runtime."""
    removed_modules = (
        "gui_python.gui.mode_selector",
        "gui_python.gui.sensor_control_window",
        "gui_python.communication.ft702lt_protocol_manager",
        "gui_python.communication.command_manager",
    )
    for mod in removed_modules:
        assert importlib.util.find_spec(mod) is None, f"Obsolete QUERY module still exists: {mod}"

    args = parse_args([])
    assert not hasattr(args, "mode")
    assert not hasattr(args, "skip_setup")
    with pytest.raises(SystemExit):
        parse_args(["--mode", "query"])


def test_cu_setup_dialog_keeps_only_agreed_controls_and_compact_layout(
    qapp: QApplication,
) -> None:
    dlg = GuidedSensorSetupDialog(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(lambda _tx, _m: [], **kw),
    )
    try:
        assert len(dlg.findChildren(QRadioButton)) == 0
        assert not hasattr(dlg, "power_guide_label")
        assert not hasattr(dlg, "proceed_disconnected_btn")
        assert not hasattr(dlg, "cancel_verify_btn")
        assert dlg.cu_interval_spin is not None
        assert dlg.height() <= 460

        btn_texts = {b.text() for b in dlg.findChildren(QPushButton)}
        assert btn_texts == {
            "Aggiorna porte",
            "Apri porta COM",
            "Avvia verifica",
            "Annulla",
            "Continua",
        }
        assert dlg.verify_btn.isEnabled() is False
        assert dlg.proceed_verified_btn.isEnabled() is False

        # Manual COM entry normalization (e.g. "com4" -> "COM4")
        dlg.port_combo.setEditText("com4")
        assert dlg._selected_port() == "COM4"
    finally:
        dlg.close()
        dlg.deleteLater()
        QApplication.processEvents()


def test_cu_setup_auto_passive_zero_tx_and_closes_handle_before_handoff(
    qapp: QApplication,
) -> None:
    tx_seen: list[str] = []

    def spy(tx: str, _m: ScriptedCUSetupMockSerial) -> list[bytes]:
        tx_seen.append(tx)
        return []

    stream = (
        build_nmea_mwv_frame(45, 9.2, status="A")
        + build_ft702lt_wvp_frame(9.4, 46, sensor_status="0")
    ).encode("ascii")

    dlg = GuidedSensorSetupDialog(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(spy, initial_rx=stream, **kw),
        passive_timeout_s=0.4,
    )
    try:
        dlg.port_combo.setEditText("COM4")
        dlg._on_open_or_close_port()
        assert dlg.verifier.is_open is True
        dlg._on_run_verification()
        assert _pump_until(lambda: dlg.proceed_verified_btn.isEnabled(), timeout_s=2.5)
        # Strictly ZERO commands transmitted while sensor is already streaming CU
        assert tx_seen == []

        dlg._on_proceed_verified()
        assert dlg.outcome is not None
        assert dlg.outcome.connected_verified is True
        assert dlg.outcome.port == "COM4"
        # Setup handle MUST be closed before MainWindow takes ownership of COM4
        assert dlg.verifier.is_open is False
    finally:
        dlg.close()
        dlg.deleteLater()
        QApplication.processEvents()


def test_cu_setup_auto_configures_via_sv_cue_and_cud_powerup_window() -> None:
    # Case 1: Sensor silent -> responds to SV? -> CUE -> periodic stream verified
    def sv_then_cue(tx: str, _m: ScriptedCUSetupMockSerial) -> list[bytes]:
        if ",SV?" in tx:
            return [_ft_frame("WI", "SV=FT702LT-24").encode("ascii")]
        if ",CUE00001" in tx:
            return [
                build_nmea_mwv_frame(120, 5.5, status="A").encode("ascii"),
                build_nmea_mwv_frame(121, 5.6, status="A").encode("ascii"),
            ]
        return []

    v1 = FT702LTCUSetupVerifier(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(sv_then_cue, **kw)
    )
    ok, _ = v1.open("COM4", 19200, listener_id="01")
    assert ok is True
    try:
        res = v1.auto_verify_or_configure_cu(
            interval_s=0.2,
            passive_timeout_s=0.08,
            handshake_timeout_s=0.3,
            cud_window_s=0.2,
            verify_timeout_s=0.3,
        )
        assert res.ok is True
        assert res.status_code == "VERIFIED"
        assert any(",CUE00001" in tx for tx in res.tx_log)
    finally:
        v1.close()
        assert v1.is_open is False

    # Case 2: Sensor wakes up during 4 s CUD window -> CUD ACK -> SV? -> CUE -> stream verified
    state = {"cud_seen": False}

    def cud_then_sv_then_cue(tx: str, _m: ScriptedCUSetupMockSerial) -> list[bytes]:
        if ",CUD" in tx:
            state["cud_seen"] = True
            return [_ft_frame("WI", "CUD").encode("ascii")]
        if ",SV?" in tx and state["cud_seen"]:
            return [_ft_frame("WI", "SV=FT702LT-24").encode("ascii")]
        if ",CUE00001" in tx:
            return [
                build_nmea_mwv_frame(200, 7.1, status="A").encode("ascii"),
                build_nmea_mwv_frame(201, 7.3, status="A").encode("ascii"),
            ]
        return []

    v2 = FT702LTCUSetupVerifier(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(cud_then_sv_then_cue, **kw)
    )
    ok, _ = v2.open("COM4", 19200, listener_id="01")
    assert ok is True
    try:
        res = v2.auto_verify_or_configure_cu(
            interval_s=0.2,
            passive_timeout_s=0.06,
            handshake_timeout_s=0.15,
            cud_window_s=0.3,
            pulse_interval_s=0.05,
            verify_timeout_s=0.3,
        )
        assert res.ok is True
        assert any(",CUD" in tx for tx in res.tx_log)
        assert any(",CUE00001" in tx for tx in res.tx_log)
    finally:
        v2.close()


def test_cu_setup_timeout_blocks_entry_and_cancel_releases_com_safely(
    qapp: QApplication, tmp_path
) -> None:
    # 1. Silent sensor -> timeout, Continua stays disabled, cannot bypass without verification
    dlg_timeout = GuidedSensorSetupDialog(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(lambda _tx, _m: [], **kw),
        passive_timeout_s=0.06,
        handshake_timeout_s=0.08,
        cud_window_s=0.12,
        pulse_interval_s=0.04,
    )
    try:
        dlg_timeout.port_combo.setEditText("COM4")
        dlg_timeout._on_open_or_close_port()
        dlg_timeout._on_run_verification()
        assert _pump_until(lambda: dlg_timeout.verify_btn.isEnabled(), timeout_s=2.5)
        assert dlg_timeout.proceed_verified_btn.isEnabled() is False
        dlg_timeout._on_proceed_verified()
        assert dlg_timeout.outcome is None
        dlg_timeout.reject()
        assert dlg_timeout.verifier.is_open is False
    finally:
        dlg_timeout.close()
        dlg_timeout.deleteLater()
        QApplication.processEvents()

    # 2. Mid-verification Annulla safely aborts worker and releases COM
    dlg_abort = GuidedSensorSetupDialog(
        serial_factory=lambda **kw: ScriptedCUSetupMockSerial(lambda _tx, _m: [], **kw),
        passive_timeout_s=2.0,
        handshake_timeout_s=1.0,
        cud_window_s=3.5,
    )
    try:
        dlg_abort.port_combo.setEditText("COM4")
        dlg_abort._on_open_or_close_port()
        assert dlg_abort.verifier.is_open is True
        dlg_abort._on_run_verification()
        time.sleep(0.05)
        dlg_abort.reject()
        assert dlg_abort._worker_thread is None
        assert dlg_abort.verifier.is_open is False
        assert dlg_abort.outcome is None
    finally:
        dlg_abort.close()
        dlg_abort.deleteLater()
        QApplication.processEvents()

    # 3. Direct MainWindow instantiation has zero QUERY / command_manager attributes
    win = create_main_window(AppConfig.load(), preferences_path=tmp_path / "prefs.json")
    try:
        assert isinstance(win, MainWindow)
        assert not hasattr(win, "command_manager")
        assert win.controller.app_state.connection_state == ConnectionState.DISCONNECTED
    finally:
        win.close()
