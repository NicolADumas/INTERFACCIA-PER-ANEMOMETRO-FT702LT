# V1.3 Phase A — Functional & Developer Feature Inventory

**Data:** 2026-12-14  
**Scopo:** Censimento completo di ogni funzionalità oggi presente nell'applicazione, distinguendo chiaramente le funzionalità applicative rivolte all'utente dagli strumenti tecnici per sviluppo e validazione.

---

## 1. Funzionalità Applicative Core (da Preservare — `KEEP`)

| ID | Funzionalità | Moduli Principali | Motivazione |
|---|---|---|---|
| **F-01** | Acquisizione Hardware **Direct USB-RS485 (DSD TECH)** via PySerial (`19200`/`9600`/`38400` 8N1) | `direct_rs485_source.py`, `port_manager.py` | Sorgente hardware primaria dell'architettura finale |
| **F-02** | Parsing stretto **NMEA 0183 MWV** (`$WIMWV`) + opzionale Polar WVP + framing buffer limitato (`512 B`) | `ft702lt_direct_protocol.py` | Correttezza e integrità dei dati sensore |
| **F-03** | **Continuous Update** (ascolto passivo predefinito + attivazione esplicita `CUE` in passi da `0,2 s`) | `direct_rs485_source.py`, `ft702lt_direct_protocol.py` | Comportamento funzionale di riferimento FT702LT |
| **F-04** | **Simulatore integrato** deterministico senza hardware (flag `--simulate` e selettore manuale GUI) | `simulated_source.py`, `wind_generator.py`, `fault_generator.py` | Sviluppo, test e dimostrazione offline (da adattare a NMEA MWV) |
| **F-05** | Avvio sicuro **Hardware Disconnesso** (mai apertura COM automatica, mai fallback a simulazione) | `main_window.py`, `connection_panel.py`, `reconnect_manager.py` | Invariante di sicurezza sperimentale |
| **F-06** | Validazione fisica misure (`0–50 m/s`, `0–359°`, stato `A`/`V`, `CALM`, mai `None -> 0`) | `data_validation.py` | Integrità metrologica |
| **F-07** | Ring Buffer NumPy O(1) (`AcquisitionBuffer`) + peak-preserving downsampling | `acquisition_buffer.py` | Memoria strettamente limitata in RAM |
| **F-08** | **Sampling Scheduler** drift-free `(t_(n-1), t_n]` + **Lookup Table** `SNAPSHOT` / `INTERVAL_MEAN` | `sampling_scheduler.py`, `period_lookup_recorder.py` | Acquisizione temporale configurabile in RAM |
| **F-09** | **Statistiche sperimentali** (media, min, max, std campionaria, media circolare, `R`, std circolare, media vettoriale) | `wind_statistics.py`, `circular_statistics.py` | Analisi scientifica in tempo reale |
| **F-10** | **Grafico velocità (e direzione opzionale)** PyQtGraph (`t >= 0`, scala manuale `0.1–50 m/s` + auto con isteresi, banner out-of-scale) | `wind_speed_plot.py` | Visualizzazione real-time |
| **F-11** | **Bussola meteorologica dinamica** 4 aree con cache `QPixmap`, offset e riferimento | `wind_compass.py` | Visualizzazione direzionale e correzione orientamento |
| **F-12** | **Design System V1.1**, 5 profili responsive, High-DPI, **Impostazioni Visualizzazione** (risoluzioni, Finestra/Massimizzata/Schermo intero, conferma 15 s) | `design_system.py`, `responsive_controller.py`, `display_settings_dialog.py`, `preferences.py`, `theme.py` | Usabilità desktop Windows 10/11 |
| **F-13** | Gestione affidabile connessione/disconnessione/timeout + `ReconnectManager` opt-in hardware-only | `reconnect_manager.py`, `acquisition_controller.py` | Robustezza operativa su bus USB-RS485 |

---

## 2. Funzionalità Applicative da Semplificare (`SIMPLIFY`)

| ID | Funzionalità | Stato Attuale | Stato Target V1.3 |
|---|---|---|---|
| **F-14** | Controllo Periodo di Misurazione (`MeasurementPanel` + `SessionManager`) | Legato a sessioni persistenti SQLite, `session_id`, `Salva dati grezzi`, `OperatorMetadataDialog` | Gestione **periodo temporaneo in RAM** (`Inizia`, `Termina`, `Reset periodo`, `Ts`, `SNAPSHOT`/`INTERVAL_MEAN`) |
| **F-15** | Lookup Table (`LookupTableWidget`) | Anteprima RAM (`2000` righe) + paginazione su SQLite (`_load_db_page`) | Vista esclusivamente su **Ring Buffer RAM limitato** con auto-scroll e ordinamento |
| **F-16** | Diagnostica (`DiagnosticsPanel` + `DiagnosticsSnapshot`) | Include contatori Arduino (`#PING/#INFO/#PROBE_BAUD`, `Reset Arduino`), WAL/commit/disco, export JSON | **Diagnostica essenziale** (frame ricevuti/validi, timeout, checksum, frame/range/sensor error, frequenza reale, jitter, stato coda, health badge, log limitato) |
| **F-17** | Statistiche cumulative (`RawLogger` + `_OnlineLutStats`) | Due accumulatori online quasi duplicati | Un solo accumulatore unificato `OnlineWindStatistics` in `wind_statistics.py` |

---

## 3. Funzionalità Applicative Raccomandate per Rimozione (`REMOVE`)

| ID | Funzionalità | Moduli / Controlli Coinvolti | Subordinazione / Vincolo |
|---|---|---|---|
| **F-18** | Acquisizione **Arduino Uno R3 + MAX485** e **Firmware C++** | `firmware/ft702lt_uno/*`, `serial_worker.py`, parte Arduino di `serial_protocol.py`, `ArduinoMillisUnwrapper`, voce combo Arduino, comandi `#PING/#INFO/#PROBE_BAUD` | **Subordinata a validazione fisica Direct RS485** |
| **F-19** | **Persistenza SQLite WAL** (`raw_samples`, `lookup_rows`, `session_metadata`, checkpoint, backup online, disk space monitor) | `session_storage.py`, `StorageConfig`, thread `SQLiteWriter`, `storage_queue` | Rimozione dal codice senza toccare DB già presenti in `recordings/` |
| **F-20** | **Crash Recovery Database** | `recovery.py`, `_notify_recovered_sessions()` in `main_window.py` | Non applicabile senza persistenza su disco |
| **F-21** | **Esportazione Dati** (CSV Standard, Excel IT, RAW CSV, JSON metadati/statistiche, pacchetto completo, apertura cartella `recordings/`) | `exporter.py`, 4 pulsanti in `StatisticsPanel`, slot `_export_*` in `MainWindow` | Eliminazione totale export misure |
| **F-22** | **Gestione Campagne Multi-Giorno & Segmenti Persistenti** | `campaign_manager.py`, tabelle `campaign_segments`/`interruption_events`, hook in `AcquisitionController` | Non applicabile senza persistenza |
| **F-23** | **Esportazione Report Diagnostico JSON** *(soggetto a conferma utente)* | `export_health_report_json()`, pulsante in `DiagnosticsPanel` | Consigliata rimozione se si vuole zero I/O export su disco |
| **F-24** | **Metadati Operatore Persistenti** *(soggetto a conferma utente)* | `OperatorMetadataDialog`, pulsante `Metadati...` in `MeasurementPanel` | Senza persistenza/export i metadati non vengono salvati |

---

## 4. Strumenti Tecnici per Sviluppo e Verifica (Distinti dalle Funzionalità Utente)

| Strumento | Percorso | Utilizzo | Raccomandazione |
|---|---|---|---|
| **Graphify Knowledge Graph** | `graphify-out/`, `.agents/rules/graphify.md` | Navigazione architetturale & controllo dipendenze | **KEEP** (strumento di ingegneria) |
| **Suite Pytest** | `tests/` (`23` file `.py`) | Verifica automatica regressioni | **KEEP / PRUNE** (rimuovere solo i test di feature rimosse) |
| **Benchmark prestazionali** | `benchmarks/` (`rs485_direct_bench.py`, `v121_baseline_and_profile.py`, `endurance_runner.py`, ecc.) | Verifica oggettiva CPU/RAM/latenza | **KEEP / ADAPT** (adattare i runner alla modalità RAM-only in FA12; archiviare/rimuovere `c09_large_dataset_bench.py` legato a SQLite) |
| **Packaging Windows** | `packaging/ft702lt_wind_daq.spec`, `build_windows_portable.bat` | Distribuzione standalone opzionale | **KEEP / UPDATE** |
| **Simulatore seriale CLI** | `tools/serial_simulator.py` | Emulazione stream su porte COM virtuali | **ADAPT** a NMEA `$WIMWV` oppure **REMOVE** (decisione utente) |
