# V1.3 Phase A — Arduino Removal Plan (FA03)

**Data:** 2026-12-14  
**Prerequisito Obbligatorio:** **La rimozione effettiva del codice Arduino è subordinata alla validazione fisica della sorgente Direct USB-RS485 (DSD TECH + FT702LT reale)** oppure ad autorizzazione esplicita dell'utente dopo consolidamento Git (`FA00`).

---

## 1. Classificazione a 4 Livelli del Codice Legato ad Arduino

### Livello 1 — Codice Esclusivo Arduino (`REMOVE` in FA03)
| Elemento | Percorso | LOC | Note |
|---|---|---:|---|
| Firmware C++ completo | `firmware/ft702lt_uno/*` (`9` file: `.ino`, `config.h`, `rs485_transport.*`, `ft702lt_protocol.*`, `polling_controller.*`, `wind_sample.h`) | `1,277` | Include AltSoftSerial, MAX485 DE/RE, polling 5 Hz |
| Worker seriale Arduino | `gui_python/communication/serial_worker.py` (`SerialDataSource`) | `437` | Gestione DTR reset, `#READY`, `ArduinoMillisUnwrapper` |
| Parser CSV Arduino-PC | `parse_arduino_line`, `parse_control_line`, `ParsedCsvRow`, `ParsedHeaderLine`, `ParsedProtocolError`, `SerialLineAssembler`, `format_arduino_csv_row`, `build_ft702lt_wv_query` in `serial_protocol.py` | ~`270` | Non utilizzato da Direct RS485 |
| Unwrapper 32-bit millis() | `ArduinoMillisUnwrapper`, `UINT32_MOD`, `ROLLOVER_THRESHOLD_MS` in `core/clock.py` | ~`75` | Direct RS485 ha `arduino_ms = None` |
| Stato connessione & comandi `#` | `ConnectionState.ARDUINO_CONNECTED`, `QualityCode.ARDUINO_RESET`, pulsanti `#PING`/`#INFO`/`#PROBE_BAUD`, etichette `Reset Arduino` / `Stato Arduino` in `diagnostics_panel.py`, `theme.py`, `acquisition_controller.py` | ~`110` | Esclusivi del firmware Arduino |
| Scenari simulazione Arduino | `SimulationScenario.ARDUINO_RESET`, `SimulationScenario.MILLIS_ROLLOVER` in `wind_generator.py` / `fault_generator.py` | ~`35` | Sostituibili con scenari di disconnessione / framing RS485 |
| Config Arduino | `usb_baud`, `ready_timeout_s` in `SerialConfig` (`config.py`, `default_config.json`) | ~`10` | Non usati da Direct RS485 |
| Test esclusivi Arduino/Firmware | `tests/test_firmware_protocol.cpp`, `tests/test_serial_protocol.py`, parte di `test_data_validation.py` (`rollover`) e `test_v121_protocol_daq_correctness.py` (`rollover`) | ~`300` | Rimuovere/adattare insieme al codice |

### Livello 2 — Codice Oggi Condiviso con Direct RS485 (`EXTRACT` prima della rimozione!)
> [!WARNING]
> **Rischio critico individuato dall'audit:** eliminare `serial_protocol.py` senza estrazione preventiva romperebbe immediatamente `ft702lt_direct_protocol.py` e `SimulatedDataSource`!

1. **In `gui_python/communication/serial_protocol.py`:**
   - `compute_xor_checksum(payload)`
   - `format_xor_checksum(payload)`
   - `ParsedWvpFrame` e `parse_ft702lt_wvp_frame(...)` + `build_ft702lt_wvp_frame(...)`
   - **Azione FA03.1:** spostare queste primitive pure FT702LT dentro `ft702lt_direct_protocol.py` (o rinominarlo `ft702lt_protocol.py`) e aggiornare gli import.
2. **In `gui_python/simulation/simulated_source.py` e `fault_generator.py`:**
   - Attualmente `SimulatedDataSource` passa le letture simulate attraverso `format_arduino_csv_row()` -> `parse_arduino_line()` -> `ArduinoMillisUnwrapper`.
   - **Azione FA03.2:** far emettere a `FaultGenerator` / `SimulatedDataSource` frame nativi NMEA **`$WIMWV`** (e opzionalmente Polar WVP) facendoli passare per **`FT702LTStreamFramingBuffer` + `parse_ft702lt_direct_frame()`**! Vantaggio enorme: il simulatore testerà end-to-end il **vero parser Direct RS485** invece del vecchio parser CSV Arduino!
3. **In `gui_python/communication/port_manager.py`:**
   - `SerialPortInfo.is_likely_arduino` controlla `("arduino", "ch340", "cp210", "ftdi", "usb-serial")`, che rileva già i chip FTDI/CH340/CP210x dei convertitori DSD TECH USB-RS485.
   - **Azione FA03.3:** rinominare in `is_likely_usb_serial` rimuovendo la parola chiave `arduino` (o tenendo `ftdi`, `ch340`, `cp210`, `usb-serial`, `rs485`, `prolific`).

### Livello 3 — Codice Scientifico Indipendente (`KEEP` intatto)
- `circular_statistics.py`, `wind_statistics.py`, `sampling_scheduler.py`, `period_lookup_recorder.py` (salvo campo `arduino_ms`), `acquisition_buffer.py`, `data_validation.py` (salvo rimozione campi `arduino_ms`/`arduino_unwrapped_ms` da `WindSample` e `LookupRow`).

### Livello 4 — Gestione Generica delle Sorgenti (`KEEP` e semplificare)
- `data_source.py` (`DataSource` ABC): `send_command()` può essere rimosso se nessun worker lo usa.
- `models.py` (`DataSourceType`): ridurre da 3 valori (`HARDWARE`, `DIRECT_RS485`, `SIMULATION`) a **2 valori chiari** (`DIRECT_RS485`, `SIMULATION` — oppure mantenere `HARDWARE` come alias/valore per Direct RS485 se preferito per semplicità; raccomandato `DIRECT_RS485` + `SIMULATION` con `DIRECT_RS485` come default all'avvio!).
- `reconnect_manager.py`: resta 100% valido per la porta COM del DSD TECH USB-RS485.

---

## 2. Sequenza Sicura di Rimozione (`FA03`)

1. **FA03.0 (Gate):** Verifica fisica DSD TECH USB-RS485 + FT702LT (o deroga esplicita utente) + backup/tag Git `v1.2.1-pre-v1.3`.
2. **FA03.1:** Spostare `compute_xor_checksum`, `format_xor_checksum`, `parse_ft702lt_wvp_frame`, `build_ft702lt_wvp_frame` in `ft702lt_direct_protocol.py`.
3. **FA03.2:** Migrare `FaultGenerator` e `SimulatedDataSource` dal protocollo CSV Arduino a NMEA `$WIMWV` attraverso `parse_ft702lt_direct_frame()` (rimuovendo `ArduinoMillisUnwrapper` e `#BOOT/#CONFIG/#READY`).
4. **FA03.3:** Rimuovere `SerialDataSource` da `main_window.py`, `connection_panel.py` (lasciando *Direct USB-RS485* come voce 0 predefinita e *Simulazione* come voce 1) e `diagnostics_panel.py` (rimuovere `#PING/#INFO/#PROBE_BAUD` e `Reset Arduino`).
5. **FA03.4:** Rimuovere `serial_worker.py`, `serial_protocol.py`, `ArduinoMillisUnwrapper`, campi `arduino_ms`/`arduino_unwrapped_ms` da `WindSample`/`LookupRow`, e directory `firmware/`.
6. **FA03.5:** Aggiornare `tools/serial_simulator.py` (o rimuoverlo) e verificare con Pytest + `graphify update .`.
