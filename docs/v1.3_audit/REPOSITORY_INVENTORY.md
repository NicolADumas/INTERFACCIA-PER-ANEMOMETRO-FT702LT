# V1.3 Phase A — Complete Repository Inventory

**Data:** 2026-12-14  
**Esclusioni metriche:** `.venv/`, `__pycache__/`, `.pytest_cache/`, `graphify-out/`, `.git/`, `.agents/`, `recordings/`, `logs/`.

---

## 1. Riepilogo per Categoria

| Categoria | File | LOC Totali | Stato Target V1.3 |
|---|---:|---:|---|
| Applicazione Python (`gui_python/`) | `52` | `15,902` | Riduzione a ~`36` file (~`9,200` LOC) |
| Firmware Arduino C++ (`firmware/`) | `9` | `1,277` | **REMOVE** (dopo validazione fisica RS485) |
| Suite di Test (`tests/`) | `24` (`23` `.py` + `1` `.cpp`) | `6,734` | Adattamento & pulizia (`~14–16` file `.py`) |
| Benchmark & Risultati (`benchmarks/`) | `23` (`5` `.py` + `18` `.json`/`.jsonl`) | `5,421` | Conservazione selettiva / adattamento dev |
| Tool CLI (`tools/`) | `1` | `150` | Adattare a NMEA MWV o rimuovere (decisione utente) |
| Packaging (`packaging/`) | `2` | `96` | **KEEP / ADAPT** (aggiornare commenti/config) |
| Script Windows (`*.bat`) | `2` | `90` | **KEEP** (`setup_windows.bat`, `run_windows.bat`) |
| Configurazione (`config/`) | `2` | `97` | **SIMPLIFY** (`default_config.json`, `gui_preferences.json`) |
| Root Meta (`README`, `requirements*`, `.gitignore`) | `4` | `90` | **KEEP / UPDATE** |
| Documentazione (`docs/` + `2` report in root) | `42` | `2,799` | Consolidamento in `FA13` |
| **Totale censito** | **`161`** | **`32,656`** | — |

---

## 2. Inventario Applicazione Python (`gui_python/` — `52` file, `15,902` LOC)

### 2.1 Entry point & Core (`gui_python/main.py`, `gui_python/core/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/__init__.py` | 4 | 0 | 0 | 1 | Package init & versione | tutti | **KEEP** |
| `gui_python/main.py` | 131 | 0 | 3 | 3 | CLI (`--simulate`), logging, bootstrap `MainWindow` | `test_gui_refinement.py` | **SIMPLIFY** (togliere `recordings_dir`) |
| `gui_python/core/__init__.py` | 1 | 0 | 0 | 1 | Package init | tutti | **KEEP** |
| `gui_python/core/application_state.py` | 184 | 1 | 23 | 8 | Stato condiviso thread-safe connessione/periodo/offset | `test_integration.py`, GUI | **SIMPLIFY** (togliere campi Arduino/session_id) |
| `gui_python/core/clock.py` | 141 | 4 | 14 | 6 | `Clock`, `SystemClock`, `ManualClock`, `format_utc_iso`, `ArduinoMillisUnwrapper` | `test_data_validation.py`, `test_sampling.py`, `test_v121_protocol...` | **SIMPLIFY** (rimuovere `ArduinoMillisUnwrapper` in FA03) |
| `gui_python/core/config.py` | 106 | 6 | 2 | 4 | Dataclass config + JSON loader | tutti | **SIMPLIFY** (rimuovere `StorageConfig` SQLite & `usb_baud`) |
| `gui_python/core/events.py` | 55 | 6 | 0 | 1 | Eventi immutabili inter-thread | DAQ + RS485 | **SIMPLIFY** (togliere `arduino_reset_detected` in FA03) |
| `gui_python/core/health_report.py` | 83 | 0 | 2 | 8 | Builder/exporter JSON report diagnostico | `test_v12_reliability...` | **SIMPLIFY / REMOVE** (decisione utente su export JSON) |
| `gui_python/core/models.py` | 320 | 18 | 5 | 3 | Modelli dominio (`WindSample`, `LookupRow`, enum, `DiagnosticsSnapshot`, ecc.) | tutti | **SIMPLIFY** (togliere campi Arduino/SQLite/SessionMetadata persistenti) |
| `gui_python/core/preferences.py` | 281 | 1 | 9 | 19 | Persistenza visuale `GuiPreferences` (layout/display/plot) | `test_display_settings.py`, `test_responsive_architecture.py` | **KEEP** (solo preferenze visuali, zero misure) |

### 2.2 Comunicazione (`gui_python/communication/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/communication/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/communication/data_source.py` | 56 | 1 | 8 | 1 | Contratto astratto `DataSource` | tutti i worker | **KEEP** |
| `gui_python/communication/direct_rs485_source.py` | 523 | 1 | 21 | 25 | Worker PySerial **Direct USB-RS485 (DSD TECH)** | `test_direct_rs485_integration.py` | **KEEP** (cuore hardware V1.3) |
| `gui_python/communication/ft702lt_direct_protocol.py` | 774 | 3 | 14 | 43 | Parser NMEA MWV + Polar WVP + CUE/CUD + framing buffer limitato | `test_direct_rs485_integration.py` | **KEEP / SIMPLIFY** (incorporare XOR/WVP prima di rimuovere `serial_protocol.py`) |
| `gui_python/communication/port_manager.py` | 57 | 2 | 4 | 4 | Enumerazione porte COM Windows/Linux | `test_direct_rs485_integration.py`, GUI | **KEEP / SIMPLIFY** (rinominare `is_likely_arduino` -> `is_likely_usb_serial`) |
| `gui_python/communication/serial_protocol.py` | 415 | 5 | 11 | 30 | Checksum XOR, parser Polar WVP + **parser CSV Arduino-PC** | `test_checksum.py`, `test_serial_protocol.py` | **SPLIT -> REMOVE** (spostare XOR+WVP in `ft702lt_direct_protocol.py`, rimuovere parte Arduino CSV) |
| `gui_python/communication/serial_worker.py` | 437 | 1 | 12 | 34 | Worker PySerial **Arduino Uno R3** | `test_integration.py` | **REMOVE** (in FA03 dopo validazione fisica RS485) |

### 2.3 Acquisizione (`gui_python/acquisition/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/acquisition/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/acquisition/acquisition_buffer.py` | 277 | 2 | 11 | 11 | Ring buffer NumPy O(1) + peak-preserving downsampling | `test_v12_buffer_storage.py`, `test_v121_gui_memory...` | **KEEP** |
| `gui_python/acquisition/acquisition_controller.py` | 1100 | 1 | 49 | 21 | Orchestratore thread-safe sorgenti/buffer/periodo/diagnostica | quasi tutti | **SIMPLIFY** (rimuovere SQLite, CampaignManager, Arduino reset/diag) |
| `gui_python/acquisition/campaign_manager.py` | 761 | 5 | 23 | 16 | Gestione campagne multi-giorno persistenti su disco | `test_v12_reliability...`, `test_v121_campaign...` | **REMOVE** (FA06) |
| `gui_python/acquisition/period_lookup_recorder.py` | 245 | 1 | 5 | 18 | Costruttore righe LUT (`SNAPSHOT`, `INTERVAL_MEAN`) | `test_sampling.py`, `test_v121_protocol...` | **KEEP / SIMPLIFY** (rimuovere `arduino_ms`, `session_id` persistente) |
| `gui_python/acquisition/raw_logger.py` | 166 | 1 | 6 | 11 | Accumulatore online Welford + circolare/vettoriale su RAW | `test_statistics.py`, `test_integration.py` | **MERGE** (unificare con `_OnlineLutStats` in `wind_statistics.py`) |
| `gui_python/acquisition/reconnect_manager.py` | 241 | 3 | 16 | 10 | State machine opt-in reconnect con backoff e divieto simulazione | `test_v12_reliability...`, `test_direct_rs485...` | **KEEP** (affidabilità hardware RS485) |
| `gui_python/acquisition/sampling_scheduler.py` | 162 | 2 | 12 | 6 | Scheduler monotono drift-free `(t_(n-1), t_n]` | `test_sampling.py`, `test_v121_protocol...` | **KEEP** (rimuovere `Optional` inutilizzato) |
| `gui_python/acquisition/session_manager.py` | 637 | 3 | 28 | 13 | Ciclo vita periodo di misurazione + orchestrazione SQLite + `_OnlineLutStats` | `test_session_storage.py`, `test_integration.py` | **SIMPLIFY** -> `MeasurementPeriodManager` puramente in RAM (zero SQLite) |

### 2.4 Analisi Scientifica (`gui_python/analysis/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/analysis/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/analysis/circular_statistics.py` | 155 | 2 | 2 | 6 | Media circolare unitaria, risultante `R`, std circolare, media vettoriale | `test_circular_statistics.py` | **KEEP** |
| `gui_python/analysis/data_validation.py` | 235 | 0 | 4 | 18 | Validazione limiti fisici, offset, CALM, `build_validated_sample` | `test_data_validation.py`, `test_direct_rs485...` | **KEEP / SIMPLIFY** (rimuovere `arduino_ms` opzionali in FA03) |
| `gui_python/analysis/wind_statistics.py` | 183 | 1 | 4 | 6 | Statistiche velocità + direzione su batch | `test_statistics.py` | **KEEP / MERGE** (ospitare `OnlineWindStatistics` unificato) |

### 2.5 Simulazione (`gui_python/simulation/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/simulation/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/simulation/wind_generator.py` | 147 | 3 | 5 | 10 | Generatore deterministico 16 scenari vento | `test_integration.py`, `test_performance.py` | **KEEP / SIMPLIFY** (togliere scenari `ARDUINO_RESET`/`MILLIS_ROLLOVER` in FA03) |
| `gui_python/simulation/fault_generator.py` | 153 | 3 | 3 | 21 | Iniezione guasti (timeout, checksum, frame, disconnect, reset) | `test_integration.py` | **SIMPLIFY** (emettere NMEA `$WIMWV` invece di CSV Arduino) |
| `gui_python/simulation/simulated_source.py` | 304 | 1 | 16 | 13 | Sorgente simulata hardware-free con anti-burst | `test_v12_daq_concurrency.py`, GUI | **SIMPLIFY** (passare da `$WIMWV` / `ft702lt_direct_protocol.py` senza `ArduinoMillisUnwrapper`) |

### 2.6 Storage & Persistenza (`gui_python/storage/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/storage/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **REMOVE** (intero package `storage/`) |
| `gui_python/storage/session_storage.py` | 935 | 7 | 36 | 32 | SQLite WAL, schema 4 tabelle, writer thread, backup, paginazione | `test_session_storage.py`, `test_v12_buffer_storage.py`, `test_v121_persistence...` | **REMOVE** (FA04) |
| `gui_python/storage/recovery.py` | 130 | 1 | 1 | 15 | Recovery database sessioni interrotte | `test_recovery.py`, `test_v121_persistence...` | **REMOVE** (FA04) |
| `gui_python/storage/exporter.py` | 387 | 3 | 12 | 12 | Export CSV Standard, Excel IT, JSON metadati/statistiche, bundle | `test_exporter.py`, `test_v12_buffer_storage.py` | **REMOVE** (FA05) |

### 2.7 Interfaccia Grafica (`gui_python/gui/`)
| Percorso | LOC | Cls | Fn | Max CC | Responsabilità | Test associati | Destinazione V1.3 |
|---|---:|---:|---:|---:|---|---|---|
| `gui_python/gui/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/gui/design_system.py` | 530 | 7 | 9 | 11 | `ScreenMetrics`, 5 `LayoutProfile`, `DesignTokens`, clamping | `test_responsive_architecture.py`, `test_display_settings.py` | **KEEP** |
| `gui_python/gui/responsive_controller.py` | 178 | 1 | 15 | 7 | Gestore event-driven breakpoint + isteresi + debounce | `test_responsive_architecture.py` | **KEEP** |
| `gui_python/gui/theme.py` | 313 | 0 | 2 | 2 | Palette, QSS cached per profilo, badge | `test_responsive_architecture.py` | **KEEP / SIMPLIFY** (togliere label `ARDUINO_CONNECTED`/`STORAGE_ERROR`) |
| `gui_python/gui/main_window.py` | 1495 | 2 | 57 | 43 | Finestra principale single-instance, layout responsive, orchestration UI | tutti i test GUI | **SIMPLIFY** (rimuovere Arduino, SQLite recovery, export, folder open) |
| `gui_python/gui/widgets/__init__.py` | 1 | 0 | 0 | 1 | Package init | — | **KEEP** |
| `gui_python/gui/widgets/connection_panel.py` | 477 | 1 | 12 | 28 | Selezione sorgente, COM, Baud RS485, CU, stato, RX, rate | `test_gui_refinement.py`, `test_direct_rs485...` | **SIMPLIFY** (2 sole sorgenti: Direct USB-RS485 default + Simulazione) |
| `gui_python/gui/widgets/diagnostics_panel.py` | 305 | 1 | 6 | 11 | Contatori diagnostici, health badge, log, comandi Arduino, export JSON | `test_v121_campaign...` | **SIMPLIFY** (rimuovere `#PING/#INFO/#PROBE_BAUD`, campi WAL/storage/Arduino) |
| `gui_python/gui/widgets/display_settings_dialog.py` | 534 | 2 | 25 | 5 | Dialog impostazioni risoluzione, modalità finestra, profilo, conferma 15s | `test_display_settings.py` | **KEEP** (rimuovere import `QRectF` inutilizzato) |
| `gui_python/gui/widgets/lookup_table.py` | 394 | 2 | 20 | 18 | `LookupTableModel` + vista tabella + paginazione SQLite | `test_v12_rendering...`, `test_v121_gui_memory...` | **SIMPLIFY** (rimuovere `SessionStorage` / `_load_db_page`, solo RAM ring buffer) |
| `gui_python/gui/widgets/measurement_panel.py` | 361 | 2 | 11 | 19 | Controllo `Ts`, modalità, Start/Stop/Reset, `save_raw`, `OperatorMetadataDialog` | `test_gui_refinement.py` | **SIMPLIFY** (rimuovere `Salva dati grezzi`, `Metadati...` opzionale, `Sessione ID`) |
| `gui_python/gui/widgets/statistics_panel.py` | 247 | 1 | 8 | 8 | Statistiche velocità/direzione + pulsanti export e cartella | `test_gui_refinement.py` | **SIMPLIFY** (rimuovere i 4 pulsanti export/cartella) |
| `gui_python/gui/widgets/wind_compass.py` | 620 | 2 | 20 | 24 | Bussola QPainter 4 aree con cache `QPixmap`, offset, riferimento | `test_gui_refinement.py`, `test_v12_rendering...` | **KEEP** |
| `gui_python/gui/widgets/wind_speed_plot.py` | 655 | 1 | 36 | 17 | Grafico velocità + direzione PyQtGraph, scala manuale/auto, asse t>=0 | `test_gui_refinement.py`, `test_v12_rendering...` | **KEEP** |

---

## 3. Firmware, Tool, Config, Packaging e Script

| Categoria | Percorso | LOC | Responsabilità | Destinazione V1.3 |
|---|---|---:|---|---|
| Firmware C++ | `firmware/ft702lt_uno/ft702lt_uno.ino` | 32 | Sketch principale Arduino Uno R3 | **REMOVE** (FA03) |
| Firmware C++ | `firmware/ft702lt_uno/config.h` | 62 | Parametri RS485/polling/pin MAX485 | **REMOVE** (FA03) |
| Firmware C++ | `firmware/ft702lt_uno/rs485_transport.{h,cpp}` | 118 | AltSoftSerial + DE/RE half-duplex | **REMOVE** (FA03) |
| Firmware C++ | `firmware/ft702lt_uno/ft702lt_protocol.{h,cpp}` | 495 | Parser WVP + XOR checksum AVR | **REMOVE** (FA03) |
| Firmware C++ | `firmware/ft702lt_uno/polling_controller.{h,cpp}` | 518 | Macchina a stati polling 5 Hz | **REMOVE** (FA03) |
| Firmware C++ | `firmware/ft702lt_uno/wind_sample.h` | 52 | Struct statica campione AVR | **REMOVE** (FA03) |
| Tool CLI | `tools/serial_simulator.py` | 150 | Simulatore seriale standalone (Arduino CSV) | **ADAPT (NMEA) / REMOVE** |
| Config | `config/default_config.json` | 54 | Parametri default serial/acq/storage/gui/sim | **SIMPLIFY** |
| Config | `config/gui_preferences.json` | 43 | Preferenze visuali salvate | **KEEP** |
| Packaging | `packaging/ft702lt_wind_daq.spec`, `build_windows_portable.bat` | 96 | Specifica PyInstaller onedir Windows | **KEEP / UPDATE** |
| Script | `setup_windows.bat`, `run_windows.bat` | 90 | Setup `.venv` e avvio Windows | **KEEP** |
| Root Meta | `requirements.txt` (4), `requirements-dev.txt` (2), `README.md` (50), `.gitignore` (34) | 90 | Dipendenze e metadata repo | **KEEP / UPDATE** |
