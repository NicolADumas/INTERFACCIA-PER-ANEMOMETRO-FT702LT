# FT702LT V1.4 — Final Repository Cleanup Report (`FINAL_REPOSITORY_CLEANUP.md`)

**Data:** 2026-12-16  
**Branch Git:** `v1.4-essential-interface`  
**Autorizzazione:** Rimozione definitiva dei Blocchi 1 (benchmark e audit superati) e 2 (Arduino legacy integrale, anticipata senza attendere ulteriormente `FA05`), preservando intatti la comunicazione Direct USB-RS485 (DSD TECH), la GUI CU rifinita, il grafico unificato, la bussola e il Design System V1.1.

---

## 1. Recuperabilità Storica in Git (Verificata Prima della Cancellazione)

Nessun dato storico o codice precedente è andato perso; tutte le componenti rimosse (firmware Arduino C++, `serial_protocol.py`, `serial_worker.py`, test C++, benchmark/audit storici, DAQ statistico, SQLite, simulatore, ambiente QUERY) sono integralmente recuperabili tramite tag Git annotati:

| Tag Git | Commit | Contenuto Preservato |
|---|---|---|
| `v1.2.1-pre-v1.3-baseline` | `eacc2c9` | Versione completa V1.2.1 + Direct USB-RS485 (Arduino, SQLite/WAL, export, campagne, simulatore, 15 audit V1.3 Phase A) |
| `v1.3.1-pre-v1.4-baseline` | `0c7e30f` | Versione V1.3.1 (Arduino firmware + worker/parser, DAQ statistico, Lookup Table, benchmark/audit pre-V1.4) |

Nessuna operazione Git distruttiva (`reset`, `clean`, `push`) è stata eseguita.

---

## 2. Inventario Prima / Dopo

| Metrica | Prima del Cleanup (Pre-Cleanup V1.4) | Dopo il Cleanup (Finale V1.4 CU-Only) | Delta |
|---|---:|---:|---:|
| **File totali nel repository** *(escl. `.git`, `.venv`, cache, `graphify-out`)* | `113` | `88` *(incl. questo report e `tests/conftest.py`)* | **`-25`** (`-27` rimossi, `+2` aggiunti) |
| **Directory `firmware/` (C++ Arduino)** | `9` file (`1.277` LOC) | **`0` file (`0` LOC — directory rimossa)** | **`-9` file / `-1.277` LOC** |
| **File Python applicativi (`gui_python/`)** | `34` (`27` operativi + `7` `__init__.py`) | **`32` (`25` operativi + `7` `__init__.py`)** | **`-2` moduli operativi** |
| **LOC applicative `gui_python/`** | `10.069` | **`9.105`** | **`-964` LOC (`-9,6%`)** |
| **LOC totali applicative + firmware** | `11.346` | **`9.105`** | **`-2.241` LOC (`-19,8%`)** |
| **Classi (`gui_python/`)** | `60` | **`54`** | **`-6`** |
| **Funzioni e metodi (`gui_python/`)** | `388` | **`361`** | **`-27`** |
| **File di test (`tests/`)** | `20` Python + `1` C++ (`test_firmware_protocol.cpp`) | **`20` Python** (+ `tests/conftest.py` + `tests/helpers/mock_rs485.py`) | **`-1` file C++** |
| **Benchmark (`benchmarks/`)** | `2` script + `5` JSON | **`1` script + `1` JSON** (`v14_benchmark_and_soak.py`, `v14_monitoring_soak_600s.json`) | **`-5` file obsoleti** |
| **Audit (`docs/audit/`)** | `18` documenti | **`9` documenti** (8 V1.4 correnti + questo report) | **`-9` netti** (`-10` rimossi, `+1` report) |
| **Cicli di importazione (`gui_python/`)** | `0` | **`0`** | Stabile |
| **Knowledge Graph (`graphify-out/`)** | `1.438` nodi / `3.793` archi / `90` community | **`1.182` nodi / `3.261` archi / `80` community** | **`-256` nodi / `-532` archi** |

### Ripartizione Finale `gui_python/` per Package (`25` Moduli Operativi, `9.105` LOC)

| Package | Moduli Operativi | LOC | File Operativi |
|---|---:|---:|---|
| `core/` | `6` | `727` | `application_state.py`, `clock.py`, `config.py`, `events.py`, `models.py`, `preferences.py` |
| `communication/` | `5` | `2.183` | `cu_setup_verifier.py`, `data_source.py`, `direct_rs485_source.py`, `ft702lt_direct_protocol.py`, `port_manager.py` |
| `analysis/` | `1` | `219` | `data_validation.py` |
| `acquisition/` | `2` | `787` | `acquisition_buffer.py`, `acquisition_controller.py` |
| `gui/` | `10` | `5.069` | `design_system.py`, `main_window.py`, `responsive_controller.py`, `sensor_setup_dialog.py`, `theme.py` + 5 widget (`connection_panel.py`, `diagnostics_panel.py`, `display_settings_dialog.py`, `wind_compass.py`, `wind_speed_plot.py`) |
| `main.py` | `1` | `110` | `main.py` |
| `__init__.py` (7 file) | — | `10` | Package markers |
| **Totale** | **`25`** | **`9.105`** | **32 file Python — 0 codice morto, 0 dipendenze Arduino/QUERY** |

---

## 3. Elenco Completo File e Directory Eliminati (`27` File + `1` Directory)

### Blocco 1 — Benchmark e Audit Obsoleti (`15` file eliminati)
- **5 benchmark superati (V1.3 / V1.3.1 / duplicato JSON):**
  1. `benchmarks/v13_benchmark_and_soak.py`
  2. `benchmarks/results/v13_benchmark.json`
  3. `benchmarks/results/v13_soak_10m.json`
  4. `benchmarks/results/v131_benchmark.json`
  5. `benchmarks/results/v14_benchmark_and_soak_600s.json`
- **10 audit superati (V1.3.1 + fase valutativa V1.4.A):**
  6. `docs/audit/00_SYSTEM_AUDIT_SUMMARY.md`
  7. `docs/audit/01_ARCHITECTURE_AND_DEPENDENCIES_AUDIT.md`
  8. `docs/audit/02_PROTOCOL_AND_SCIENTIFIC_VALIDATION_AUDIT.md`
  9. `docs/audit/03_GUI_AND_RESPONSIVE_SYSTEM_AUDIT.md`
  10. `docs/audit/04_PERFORMANCE_AND_MEMORY_AUDIT.md`
  11. `docs/audit/05_TEST_AND_HARDWARE_GATE_AUDIT.md`
  12. `docs/audit/V14_TECHNICAL_EVALUATION.md`
  13. `docs/audit/V14_COST_BENEFIT_MATRIX.md`
  14. `docs/audit/V14_ARCHITECTURE_ALTERNATIVES.md`
  15. `docs/audit/V14_PROPOSED_ROADMAP.md`

### Blocco 2 — Rimozione Integrale Arduino Legacy (`12` file + directory `firmware/` eliminati)
- **Intera directory `firmware/` (`9` file C++ / `1.277` LOC):**
  16. `firmware/ft702lt_uno/ft702lt_uno.ino`
  17. `firmware/ft702lt_uno/config.h`
  18. `firmware/ft702lt_uno/rs485_transport.h`
  19. `firmware/ft702lt_uno/rs485_transport.cpp`
  20. `firmware/ft702lt_uno/ft702lt_protocol.h`
  21. `firmware/ft702lt_uno/ft702lt_protocol.cpp`
  22. `firmware/ft702lt_uno/wind_sample.h`
  23. `firmware/ft702lt_uno/polling_controller.h`
  24. `firmware/ft702lt_uno/polling_controller.cpp`
- **Moduli Python e test esclusivi Arduino (`3` file):**
  25. `gui_python/communication/serial_protocol.py` (`288` LOC — parser CSV 5 colonne Arduino-PC)
  26. `gui_python/communication/serial_worker.py` (`437` LOC — `SerialDataSource` Arduino)
  27. `tests/test_firmware_protocol.cpp` (test C++ host del firmware rimosso)

### Pulizie Chirurgiche nei Moduli Condivisi (Zero Modifiche a Direct RS485, GUI CU, Grafico e Bussola)
- `gui_python/core/models.py`: rimossi `DataSourceType.HARDWARE`, `QualityCode.ARDUINO_RESET`, `ConnectionState.ARDUINO_CONNECTED`, `WindSample.arduino_ms`, `WindSample.arduino_unwrapped_ms`, `DiagnosticsSnapshot.arduino_resets`.
- `gui_python/core/clock.py`: rimossi `UINT32_MOD`, `ROLLOVER_THRESHOLD_MS`, `ArduinoMillisUnwrapper`.
- `gui_python/core/events.py`: rimosso `SampleEvent.arduino_reset_detected`.
- `gui_python/core/config.py` e `config/default_config.json`: rimossi `usb_baud` e `ready_timeout_s`.
- `gui_python/communication/port_manager.py`: rimossi keyword `"arduino"` e alias `is_likely_arduino` (preservato `is_likely_usb_rs485`).
- `gui_python/analysis/data_validation.py` e `direct_rs485_source.py`: rimossi parametri e campi `arduino_ms` / `arduino_unwrapped_ms`.
- `gui_python/acquisition/acquisition_controller.py`: rimossi ramo legacy Arduino, `send_diagnostic_command`, contatore `arduino_resets` e chiave duplicati `arduino_unwrapped_ms`.
- `gui_python/gui/theme.py`, `connection_panel.py`, `diagnostics_panel.py`, `main_window.py`: rimossi stile `ARDUINO_CONNECTED`, voce combo `Arduino Uno R3 (legacy)`, pulsanti diagnostici Arduino (`PING`/`INFO`/`PROBE_BAUD`) e callback `SerialDataSource`. Preservati integralmente estetica CU, grafico unificato, bussola, toggle diagnostica e Design System V1.1.
- `tests/`: aggiornati i test per rimuovere le sole asserzioni sui campi/parser Arduino eliminati, aggiunte verifiche di assenza dei moduli Arduino in `test_v13_university_ram_only.py` e aggiunta igiene teardown Qt condivisa in `tests/conftest.py`.

---

## 4. Dipendenze Residue Verificate

- **Runtime (`requirements.txt`):** `PySide6`, `pyqtgraph`, `numpy`, `pyserial` (nessuna nuova dipendenza, zero dipendenze Arduino/AltSoftSerial/SQLite/LabVIEW/pandas/openpyxl).
- **Sviluppo / Test:** `pytest` (mock seriali confinati esclusivamente in `tests/helpers/mock_rs485.py`).
- **Verifica statica:** `0` occorrenze di `arduino`, `serial_protocol`, `serial_worker`, `ArduinoMillisUnwrapper` in `gui_python/`, `tests/` e `config/`; `0` nodi codice Arduino/QUERY residui in `graphify-out/graph.json`; `0` cicli di importazione.

---

## 5. Valutazione di `docs/archive/`

La cartella `docs/archive/` contiene **2 documenti leggeri** di puro raccordo storico (`~5 KB` totali):

| File | Dimensione | Valutazione |
|---|---|---|
| `docs/archive/HISTORICAL_RELEASES.md` | `~2 KB` | **UTILE (aggiornato):** funge da indice compatto dei due tag Git annotati (`v1.2.1-pre-v1.3-baseline` `eacc2c9` e `v1.3.1-pre-v1.4-baseline` `0c7e30f`) per recuperare firmware Arduino, DAQ statistico, SQLite o vecchi audit senza inquinare `docs/`. |
| `docs/archive/STATISTICAL_DAQ_ARCHIVED.md` | `~4 KB` | **OPZIONALE / SUPERFLUO SE NON SERVE IL DETTAGLIO:** duplica in forma più estesa quanto già riassunto in `HISTORICAL_RELEASES.md`, `FINAL_DAQ_SIMPLIFICATION.md` e `CHANGELOG.md`. È stato aggiornato per coerenza CU-only e segnalato all'utente come eliminabile a discrezione. |

---

## 6. Risultati della Regressione Completa & Stato Hardware

- **Suite automatica Pytest completa:** **`150 / 150 PASS`** (`0` failed, `0` skipped, `69,48 s`, exit code `0`) su `20` file di test (`-6` test rispetto ai `156` pre-cleanup, corrispondenti esattamente ai test rimossi dedicati al protocollo CSV 5 colonne Arduino e ad `ArduinoMillisUnwrapper`).
- **Comunicazione Direct USB-RS485 (DSD TECH) preservata:** tutti i `9/9` test `test_direct_rs485_integration.py`, `5/5` test `test_v14_cu_setup_and_startup.py`, `5/5` test `test_v14_cu_window_refinement.py` e `3/3` test `test_v14_compass_validation.py` superati al 100%.
- **Distinzione prove fisiche già effettuate vs ancora mancanti:**
  - **Già verificato fisicamente (evidenza preliminare positiva):** ricezione continua in CU su convertitore reale **DSD TECH FTDI `COM4`**, `19200 8N1`, `987/987` campioni validi, `0` invalidi, `0` errori checksum, `0` timeout, `0` campioni persi, ultimo frame `$WIMWV,266,R,000.0,M,A*3C`, rilevamento COM Windows / hot-plug / inserimento manuale.
  - **Ancora mancanti sul sensore fisico (`PENDING`):**
    1. Accettazione fisica della bussola (Gate 1) con flusso d'aria reale `> 0 m/s` e verifica visiva dello smorzamento circolare opzionale.
    2. Verifica fisica della finestra `CUD` `< 4 s` / `CUE` su power-cycle reale `24 V DC` e prova completa di disconnessione/riconnessione manuale del cavo USB/RS485.
