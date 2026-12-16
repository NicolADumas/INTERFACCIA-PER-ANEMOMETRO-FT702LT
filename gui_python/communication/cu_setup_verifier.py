"""CU-only Serial Setup Verifier for FT702LT V1.4 — Real-Time Wind Monitoring.

Handles strictly the temporary COM connection and Continuous Update (CU) verification
used during `GuidedSensorSetupDialog`:
1. Open / close a single PySerial handle (DSD TECH USB-RS485, 8N1, no flow control).
2. Passive CU stream verification (zero TX bytes while the sensor is already streaming).
3. Automatic CU configuration when the sensor is silent:
   - Technical `SV?` handshake check -> `CUEsssss` -> periodic frame verification.
   - Documented 4 s `CUD` power-up window -> `SV?` confirmation -> `CUEsssss` ->
     periodic MWV/WVP stream verification.
4. Releases the COM handle cleanly before `MainWindow` starts `DirectRS485DataSource`,
   guaranteeing strictly ONE open COM handle at every instant.
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any, Callable, Optional

import serial

from gui_python.communication.ft702lt_direct_protocol import (
    CU_MIN_INTERVAL_S,
    FT702LTStreamFramingBuffer,
    ParsedDirectFrame,
    build_ft702lt_cud_command,
    build_ft702lt_cue_command,
    format_xor_checksum,
    parse_ft702lt_direct_frame,
    validate_ft702lt_id,
)
from gui_python.communication.port_manager import normalize_port_name


@dataclass(frozen=True)
class CUSetupVerificationResult:
    """Outcome of an automated Continuous Update setup verification step."""

    ok: bool
    status_code: str  # "VERIFIED", "NO_CU_STREAM", "CUD_NOT_CONFIRMED", "TIMEOUT", "CANCELLED", "IO_ERROR"
    message_it: str
    tx_log: tuple[str, ...] = ()
    rx_log: tuple[str, ...] = ()
    verified_frames: tuple[ParsedDirectFrame, ...] = ()


def _verify_ascii_frame_checksum(frame_text: str) -> tuple[bool, str]:
    """Validate `$<payload>*<XX>` XOR checksum and return `(checksum_ok, payload)`."""
    s = frame_text.strip()
    if not s.startswith("$") or "*" not in s:
        return False, ""
    star = s.rfind("*")
    payload = s[1:star]
    rx_cs = s[star + 1 :].strip().upper()
    if len(rx_cs) != 2:
        return False, payload
    try:
        int(rx_cs, 16)
    except ValueError:
        return False, payload
    return rx_cs == format_xor_checksum(payload), payload


def _build_sv_handshake_command(listener_id: str) -> str:
    """Build minimal read-only `$<id>,SV?*<CS>\\r\\n` technical handshake frame."""
    lid = validate_ft702lt_id(listener_id)
    payload = f"{lid},SV?"
    return f"${payload}*{format_xor_checksum(payload)}\r\n"


class FT702LTCUSetupVerifier:
    """Single-owner serial verifier exclusively for Continuous Update (CU) setup."""

    def __init__(
        self,
        *,
        serial_factory: Optional[Callable[..., Any]] = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
        read_chunk_bytes: int = 64,
        talker_id: str = "WI",
    ) -> None:
        self._serial_factory = serial_factory or serial.Serial
        self._monotonic = monotonic_fn
        self._sleep = sleep_fn
        self._read_chunk_bytes = max(16, int(read_chunk_bytes))
        self._talker_id = talker_id
        self._framer = FT702LTStreamFramingBuffer()
        self._lock = threading.RLock()

        self._ser: Any = None
        self._port: str = ""
        self._baud_rate: int = 19200
        self._listener_id: str = "01"

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._ser is not None and bool(getattr(self._ser, "is_open", True))

    @property
    def port(self) -> str:
        with self._lock:
            return self._port

    @property
    def baud_rate(self) -> int:
        with self._lock:
            return self._baud_rate

    @property
    def listener_id(self) -> str:
        with self._lock:
            return self._listener_id

    def open(
        self,
        port: str,
        baud_rate: int = 19200,
        *,
        listener_id: str = "01",
    ) -> tuple[bool, str]:
        """Open single COM handle for CU setup verification (8N1, no flow control)."""
        with self._lock:
            if self.is_open:
                return False, f"Porta {self._port} già aperta."
            norm_port = normalize_port_name(port) or str(port).strip()
            if not norm_port:
                return False, "Nessuna porta COM selezionata."
            try:
                lid = validate_ft702lt_id(listener_id)
            except ValueError as exc:
                return False, str(exc)

            try:
                ser = self._serial_factory(
                    port=norm_port,
                    baudrate=int(baud_rate),
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=0.05,
                    write_timeout=1.0,
                    xonxoff=False,
                    rtscts=False,
                    dsrdtr=False,
                )
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                if "access is denied" in low or "permissionerror" in low or "busy" in low:
                    return (
                        False,
                        f"Porta {norm_port} occupata da un altro processo (chiudere eventuali altri software seriali): {msg}",
                    )
                return False, f"Impossibile aprire {norm_port} a {baud_rate} baud: {msg}"

            self._ser = ser
            self._port = norm_port
            self._baud_rate = int(baud_rate)
            self._listener_id = lid
            self._framer.reset()
            return True, f"Porta {norm_port} aperta ({baud_rate} baud, 8N1)."

    def close(self) -> None:
        """Close the temporary COM handle safely and idempotently."""
        with self._lock:
            ser = self._ser
            self._ser = None
            self._framer.reset()
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # CU Verification Primitives
    # ------------------------------------------------------------------

    def verify_cu_stream(
        self,
        *,
        expected_interval_s: float = CU_MIN_INTERVAL_S,
        min_valid_frames: int = 2,
        timeout_s: Optional[float] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> CUSetupVerificationResult:
        """Passively listen on open COM port and verify periodic checksum-valid MWV/WVP frames."""
        if not self.is_open:
            return CUSetupVerificationResult(
                ok=False,
                status_code="IO_ERROR",
                message_it="Porta COM non aperta.",
            )

        eff_timeout = (
            float(timeout_s)
            if timeout_s is not None
            else max(2.0, float(expected_interval_s) * (min_valid_frames + 2.0))
        )
        deadline = self._monotonic() + eff_timeout
        verified: list[ParsedDirectFrame] = []
        rx_log: list[str] = []

        with self._lock:
            self._framer.reset()
            while self._monotonic() < deadline and len(verified) < min_valid_frames:
                if cancel_event is not None and cancel_event.is_set():
                    return CUSetupVerificationResult(
                        ok=False,
                        status_code="CANCELLED",
                        message_it="Verifica flusso CU annullata.",
                        rx_log=tuple(rx_log),
                    )
                try:
                    chunk = self._ser.read(self._read_chunk_bytes)
                except Exception as exc:
                    return CUSetupVerificationResult(
                        ok=False,
                        status_code="IO_ERROR",
                        message_it=f"Errore lettura seriale durante verifica CU: {exc}",
                        rx_log=tuple(rx_log),
                    )
                if not chunk:
                    if self._serial_factory is not serial.Serial:
                        self._sleep(0.005)
                    continue

                for item in self._framer.feed(chunk):
                    if item.frame_text:
                        rx_log.append(item.frame_text)
                        parsed = parse_ft702lt_direct_frame(
                            item.frame_text, expected_talker_id=self._talker_id
                        )
                        if parsed.ok and parsed.checksum_ok is True:
                            verified.append(parsed)
                            if len(verified) >= min_valid_frames:
                                break

        if len(verified) >= min_valid_frames:
            last = verified[-1]
            spd_txt = (
                f"{last.wind_speed_mps:.1f} m/s" if last.wind_speed_mps is not None else "N/D"
            )
            dir_txt = (
                f"{last.wind_dir_deg:03d}°" if last.wind_dir_deg is not None else "---°"
            )
            return CUSetupVerificationResult(
                ok=True,
                status_code="VERIFIED",
                message_it=(
                    f"Continuous Update verificato ({len(verified)} frame validi: "
                    f"{last.protocol}, {spd_txt}, {dir_txt})."
                ),
                rx_log=tuple(rx_log),
                verified_frames=tuple(verified),
            )

        return CUSetupVerificationResult(
            ok=False,
            status_code="NO_CU_STREAM",
            message_it=(
                f"Nessun flusso Continuous Update valido rilevato entro {eff_timeout:.1f} s "
                f"(frame ricevuti: {len(verified)}/{min_valid_frames})."
            ),
            rx_log=tuple(rx_log),
            verified_frames=tuple(verified),
        )

    def _probe_sv_handshake(
        self,
        *,
        listener_id: str,
        timeout_s: float = 1.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> tuple[bool, str, tuple[str, ...], tuple[str, ...]]:
        """Send technical read-only `SV?` handshake to verify sensor responsiveness before CUE."""
        sv_cmd = _build_sv_handshake_command(listener_id)
        tx_log: list[str] = []
        rx_log: list[str] = []

        with self._lock:
            if not self.is_open:
                return False, "IO_ERROR", (), ()
            self._framer.reset()
            try:
                self._ser.write(sv_cmd.encode("ascii"))
                if hasattr(self._ser, "flush"):
                    self._ser.flush()
                tx_log.append(sv_cmd.strip())
            except Exception:
                return False, "IO_ERROR", tuple(tx_log), ()

            deadline = self._monotonic() + max(0.05, float(timeout_s))
            while self._monotonic() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    return False, "CANCELLED", tuple(tx_log), tuple(rx_log)
                try:
                    chunk = self._ser.read(self._read_chunk_bytes)
                except Exception:
                    return False, "IO_ERROR", tuple(tx_log), tuple(rx_log)
                if not chunk:
                    if self._serial_factory is not serial.Serial:
                        self._sleep(0.005)
                    continue
                for item in self._framer.feed(chunk):
                    if item.frame_text:
                        rx_log.append(item.frame_text)
                        cs_ok, payload = _verify_ascii_frame_checksum(item.frame_text)
                        if cs_ok and ",SV=" in payload.upper():
                            return True, "VERIFIED", tuple(tx_log), tuple(rx_log)

        return False, "TIMEOUT", tuple(tx_log), tuple(rx_log)

    def _run_cud_powerup_window(
        self,
        *,
        listener_id: str,
        window_s: float = 3.5,
        pulse_interval_s: float = 0.35,
        verify_timeout_s: float = 1.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> tuple[bool, str, tuple[str, ...], tuple[str, ...]]:
        """Execute documented <4 s CUD power-up window followed by mandatory SV? confirmation."""
        cud_cmd = build_ft702lt_cud_command(listener_id=listener_id)
        tx_log: list[str] = []
        rx_log: list[str] = []

        t0 = self._monotonic()
        with self._lock:
            if not self.is_open:
                return False, "IO_ERROR", (), ()
            self._framer.reset()
            while (self._monotonic() - t0) < max(0.1, float(window_s)):
                if cancel_event is not None and cancel_event.is_set():
                    return False, "CANCELLED", tuple(tx_log), tuple(rx_log)
                try:
                    self._ser.write(cud_cmd.encode("ascii"))
                    if hasattr(self._ser, "flush"):
                        self._ser.flush()
                    tx_log.append(cud_cmd.strip())
                except Exception:
                    return False, "IO_ERROR", tuple(tx_log), tuple(rx_log)

                pulse_end = self._monotonic() + max(0.03, float(pulse_interval_s))
                got_cu_ack = False
                while self._monotonic() < pulse_end:
                    if cancel_event is not None and cancel_event.is_set():
                        return False, "CANCELLED", tuple(tx_log), tuple(rx_log)
                    try:
                        chunk = self._ser.read(self._read_chunk_bytes)
                    except Exception:
                        break
                    if chunk:
                        for item in self._framer.feed(chunk):
                            if item.frame_text:
                                rx_log.append(item.frame_text)
                                cs_ok, payload = _verify_ascii_frame_checksum(item.frame_text)
                                if cs_ok and ",CU" in payload.upper():
                                    got_cu_ack = True
                    elif self._serial_factory is not serial.Serial:
                        self._sleep(0.005)
                if got_cu_ack:
                    break

        ok_sv, sv_code, sv_tx, sv_rx = self._probe_sv_handshake(
            listener_id=listener_id,
            timeout_s=verify_timeout_s,
            cancel_event=cancel_event,
        )
        all_tx = tuple(tx_log) + sv_tx
        all_rx = tuple(rx_log) + sv_rx
        if ok_sv:
            return True, "VERIFIED", all_tx, all_rx
        return (
            False,
            "CANCELLED" if sv_code == "CANCELLED" else "CUD_NOT_CONFIRMED",
            all_tx,
            all_rx,
        )

    def _send_cue_and_verify(
        self,
        *,
        interval_s: float,
        listener_id: str,
        min_valid_frames: int,
        verify_timeout_s: Optional[float],
        cancel_event: Optional[threading.Event],
    ) -> CUSetupVerificationResult:
        """Transmit `$<id>,CUEsssss*<CS>\\r\\n` and require real periodic valid frames."""
        cue_cmd = build_ft702lt_cue_command(interval_s=interval_s, listener_id=listener_id)
        tx_log: list[str] = []
        with self._lock:
            if not self.is_open:
                return CUSetupVerificationResult(
                    ok=False,
                    status_code="IO_ERROR",
                    message_it="Porta COM non aperta.",
                )
            try:
                self._ser.write(cue_cmd.encode("ascii"))
                if hasattr(self._ser, "flush"):
                    self._ser.flush()
                tx_log.append(cue_cmd.strip())
            except Exception as exc:
                return CUSetupVerificationResult(
                    ok=False,
                    status_code="IO_ERROR",
                    message_it=f"Errore invio comando CUE: {exc}",
                    tx_log=tuple(tx_log),
                )

        stream_res = self.verify_cu_stream(
            expected_interval_s=interval_s,
            min_valid_frames=min_valid_frames,
            timeout_s=verify_timeout_s,
            cancel_event=cancel_event,
        )
        return CUSetupVerificationResult(
            ok=stream_res.ok,
            status_code=stream_res.status_code,
            message_it=(
                f"CUE ({cue_cmd.strip()}) configurato e verificato: {stream_res.message_it}"
                if stream_res.ok
                else f"CUE inviato ma verifica flusso CU non riuscita: {stream_res.message_it}"
            ),
            tx_log=tuple(tx_log) + stream_res.tx_log,
            rx_log=stream_res.rx_log,
            verified_frames=stream_res.verified_frames,
        )

    def auto_verify_or_configure_cu(
        self,
        *,
        interval_s: float = CU_MIN_INTERVAL_S,
        listener_id: Optional[str] = None,
        min_valid_frames: int = 2,
        passive_timeout_s: Optional[float] = None,
        handshake_timeout_s: float = 1.0,
        cud_window_s: float = 3.5,
        pulse_interval_s: float = 0.35,
        verify_timeout_s: Optional[float] = None,
        cancel_event: Optional[threading.Event] = None,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> CUSetupVerificationResult:
        """Automated CU verification and configuration pipeline.

        1. Passive listen first (zero TX bytes): succeeds immediately if sensor already streams CU.
        2. Technical `SV?` handshake if silent: if responsive, configures `CUE` and verifies stream.
        3. Documented 4 s `CUD` power-up window -> `SV?` confirmation -> `CUE` -> stream verification.
        """
        if not self.is_open:
            return CUSetupVerificationResult(
                ok=False,
                status_code="IO_ERROR",
                message_it="Porta COM non aperta. Aprire prima la porta seriale.",
            )

        lid = listener_id or self._listener_id
        all_tx: list[str] = []
        all_rx: list[str] = []

        def _notify(msg: str) -> None:
            if status_callback is not None:
                status_callback(msg)

        # Phase 1: Passive listen (strictly zero TX while sensor may already be in CU)
        _notify("Ascolto passivo flusso Continuous Update in corso...")
        passive_t = (
            float(passive_timeout_s)
            if passive_timeout_s is not None
            else max(1.5, min(3.0, float(interval_s) * (min_valid_frames + 2.0)))
        )
        passive_res = self.verify_cu_stream(
            expected_interval_s=interval_s,
            min_valid_frames=min_valid_frames,
            timeout_s=passive_t,
            cancel_event=cancel_event,
        )
        all_rx.extend(passive_res.rx_log)
        if passive_res.ok or passive_res.status_code in ("CANCELLED", "IO_ERROR"):
            return passive_res

        # Phase 2: Silent line -> technical SV? handshake before activating CUE
        _notify("Nessun flusso CU attivo: verifica risposta tecnica sensore (SV?)...")
        ok_sv, sv_code, sv_tx, sv_rx = self._probe_sv_handshake(
            listener_id=lid,
            timeout_s=handshake_timeout_s,
            cancel_event=cancel_event,
        )
        all_tx.extend(sv_tx)
        all_rx.extend(sv_rx)
        if sv_code == "CANCELLED":
            return CUSetupVerificationResult(
                ok=False,
                status_code="CANCELLED",
                message_it="Verifica CU annullata.",
                tx_log=tuple(all_tx),
                rx_log=tuple(all_rx),
            )
        if ok_sv:
            _notify("Sensore pronto: attivazione Continuous Update (CUE) e verifica flusso...")
            cue_res = self._send_cue_and_verify(
                interval_s=interval_s,
                listener_id=lid,
                min_valid_frames=min_valid_frames,
                verify_timeout_s=verify_timeout_s,
                cancel_event=cancel_event,
            )
            all_tx.extend(cue_res.tx_log)
            all_rx.extend(cue_res.rx_log)
            return CUSetupVerificationResult(
                ok=cue_res.ok,
                status_code=cue_res.status_code,
                message_it=cue_res.message_it,
                tx_log=tuple(all_tx),
                rx_log=tuple(all_rx),
                verified_frames=cue_res.verified_frames,
            )

        # Phase 3: Documented 4 s CUD power-up window -> SV? confirmation -> CUE -> verify stream
        _notify(
            "Nessuna risposta dal sensore: accendere (o riavviare) l'alimentazione 24 V DC ora "
            "(procedura CUD entro 4 s → CUE)..."
        )
        ok_cud, cud_code, cud_tx, cud_rx = self._run_cud_powerup_window(
            listener_id=lid,
            window_s=cud_window_s,
            pulse_interval_s=pulse_interval_s,
            verify_timeout_s=handshake_timeout_s,
            cancel_event=cancel_event,
        )
        all_tx.extend(cud_tx)
        all_rx.extend(cud_rx)
        if not ok_cud:
            return CUSetupVerificationResult(
                ok=False,
                status_code=cud_code,
                message_it=(
                    "Verifica CU annullata."
                    if cud_code == "CANCELLED"
                    else "Verifica CU non riuscita: nessun flusso attivo e nessuna conferma al "
                    "comando CUD/SV?. Verificare cablaggio RS485, baud rate e alimentazione 24 V DC."
                ),
                tx_log=tuple(all_tx),
                rx_log=tuple(all_rx),
            )

        _notify("Sensore sincronizzato: attivazione Continuous Update (CUE) e verifica frame...")
        final_res = self._send_cue_and_verify(
            interval_s=interval_s,
            listener_id=lid,
            min_valid_frames=min_valid_frames,
            verify_timeout_s=verify_timeout_s,
            cancel_event=cancel_event,
        )
        all_tx.extend(final_res.tx_log)
        all_rx.extend(final_res.rx_log)
        return CUSetupVerificationResult(
            ok=final_res.ok,
            status_code=final_res.status_code,
            message_it=final_res.message_it,
            tx_log=tuple(all_tx),
            rx_log=tuple(all_rx),
            verified_frames=final_res.verified_frames,
        )
