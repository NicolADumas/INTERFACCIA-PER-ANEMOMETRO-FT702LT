# FT702LT WIND DAQ — C06 REPORT
## FIRMWARE ARDUINO VERIFICATION (`FIRMWARE_VERIFICATION_REPORT.md`)

**Data**: 2026-12-04  
**Firmware verificato**: `firmware/ft702lt_uno/` (`ft702lt_uno.ino`, `config.h`, `ft702lt_protocol.h/.cpp`, `rs485_transport.h/.cpp`, `polling_controller.h/.cpp`)  
**Stato Gate C06**: **VALIDATED** *(compilazione AVR reale PASS; validazione bus RS485 fisico separata e `BLOCKED` in P11)*

---

## 1. Diagnostica Causa Fallimento Precedente & Toolchain Verificata (`FW-01`, `FW-02`)

- **Causa del fallimento in sandbox rilevata e confermata**: `arduino-cli` (`v1.6.0`, Commit `50a0e80da`, `C:\Program Files\ARDUINO\resources\app\lib\backend\resources\arduino-cli.exe`) risultava installato sull'host, ma l'isolamento sandbox bloccava l'accesso in scrittura a `C:\Users\mashbull\AppData\Local\Arduino15\inventory.yaml` (`Access is denied`), impedendo la lettura del core `arduino:avr:uno` già installato.
- **Compilazione reale eseguita** (`FW-03` .. `FW-05`):
  ```powershell
  & 'C:\Program Files\ARDUINO\resources\app\lib\backend\resources\arduino-cli.exe' compile --fqbn arduino:avr:uno firmware\ft702lt_uno
  ```
- **Esito**: **PASS (exit code `0`, 0 errori, 0 warning)**
  - **Flash (Program Storage)**: **`8512 byte` (`26%`)** su `32256 byte` (identico alla compilazione V1.0 — firmware stabile e non degradato).
  - **SRAM (Variabili Globali)**: **`731 byte` (`35%`)** su `2048 byte` (`1317 byte` staticamente residui; nota: il margine di stack runtime dipende anche dalle chiamate annidate di `AltSoftSerial` e `Serial`, da valutare sul banco fisico).
  - **Libreria verificata**: `AltSoftSerial` (`user`).

---

## 2. Audit Sorgenti Firmware (`FW-06` .. `FW-10`)

| Area | Verifica Diretta Sorgenti | Esito |
|---|---|---|
| **Buffer statici** (`FW-06`) | `queryBuf_`, `rxBuf_` (`MAX_RX_FRAME_LEN`), `usbCmdBuf_` (`MAX_USB_CMD_LEN`) allocati staticamente; overflow RX marcato `rxOverflowed_` → `BUFFER_OVERFLOW`. Zero `String`, zero `malloc`/`new`. | **PASS** |
| **Scheduling anti-burst** (`FW-07`) | `lastPollStartMs_ = now` in `TRANSMITTING` e al termine di `RECOVERY_GUARD` (`polling_controller.cpp:297,423`): nessun catch-up burst su cicli ritardati. | **PASS** |
| **Rollover `millis()` 32-bit** (`FW-08`) | Helper `elapsed(now, start, duration)` utilizza sottrazione unsigned 32-bit (`static_cast<uint32_t>(now - start) >= duration`), immune al wrap-around a ~49,7 giorni. | **PASS** |
| **Timeout & risposte tardive** (`FW-09`) | `WAITING_RESPONSE` applica `effectiveTimeoutMs_` (≥ `DL + 50 + 100 ms`); dopo diagnostica/errore entra in `RECOVERY_GUARD` drenando i byte tardivi per `effectiveRecoveryGuardMs_` prima del polling successivo. | **PASS** |
| **RS485 Half-Duplex DE/RE** | `RS485Transport::begin()` forza `LOW` (RX) prima di `pinMode(OUTPUT)` evitando contesa bus; `transmit()` drena RX, porta DE/RE `HIGH`, attende `RS485_PRE_TX_US`, trasmette, chiama `serial_.flush()`, attende `RS485_POST_TX_US`, torna `LOW` (RX). | **PASS** |
| **Compatibilità CSV & Sola Lettura** (`FW-10`) | Emette `#BOOT`, `#CONFIG`, `#READY` e CSV a 5 colonne `arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok`. Comandi USB `#PING`, `#INFO`, `#PROBE_BAUD` strettamente in sola lettura (mai comandi `SET` verso FT702LT). | **PASS** |

## 3. Distinzione Firmware Reale vs Simulatore Python

- **Nel firmware Arduino**: polling RS485 reale half-duplex, parser `$WI,WVP=...*XX`, checksum XOR, timeout/recovery guard, `#PROBE_BAUD`, emissione CSV a 5 colonne con `arduino_ms` 32-bit (senza `attempt_id` esplicito nel CSV).
- **Solo lato Python (`SimulatedDataSource` / `AcquisitionController`)**: generazione scenari vento, iniezione guasti deterministici, `total_attempts`/`missed_deadlines` lato simulatore, unwrap 64-bit `arduino_unwrapped_ms`, assegnazione `sequence_id`, deduplicazione su `(connection_id, sequence_id, arduino_unwrapped_ms)`.

## 4. Modifiche & Upload

- Nessuna criticità rilevata nel firmware → **nessuna modifica apportata** e **nessun upload eseguito** (nessun Arduino collegato).

**Esito Gate C06**: **VALIDATED** — Si procede al **Gate C07 (C++ Protocol & DAQ Correctness)**.
