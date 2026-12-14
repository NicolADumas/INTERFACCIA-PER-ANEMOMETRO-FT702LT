# V1.3 Phase A — Architectural & Complexity Audit

**Data:** 2026-12-14  
**Fonti verificate:** `graphify-out/graph.json`, `graphify-out/GRAPH_REPORT.md`, analisi AST diretta su `52` moduli Python (`15,902` LOC) e `9` file firmware C++ (`1,277` LOC).

---

## 1. Analisi Knowledge Graph (`Graphify`)

- **Dimensione attuale:** `1,922` nodi · `6,087` archi · `83` community · `77% EXTRACTED` / `23% INFERRED`.
- **Cicli di importazione:** **`0`** (confermato sia da Graphify sia da DFS AST su `gui_python/`).
- **Nodi isolati:** `4` nodi a grado 0 (`50` simboli a grado `<= 1`, quasi tutti campi privati del firmware C++ `polling_controller.h`).
- **Top 10 God Nodes (più connessi):**
  1. `MainWindow` (`113` archi) — hub GUI, accoppiato a controller, widget, responsive, display settings, export e recovery.
  2. `DataSourceType` (`103` archi) — enum di dominio usato trasversalmente.
  3. `AcquisitionController` (`98` archi) — orchestratore DAQ + campagne + reconnect + diagnostica.
  4. `SessionStorage` (`97` archi) — **interamente rimovibile in FA04** (riduce drasticamente il grafo!).
  5. `SamplingMode` (`84` archi), `QualityCode` (`79`), `WindSample` (`72`), `AppConfig` (`66`), `LookupRow` (`59`), `SimulatedDataSource` (`58`).

---

## 2. Dipendenze Transitive Inverse (Impatto delle Rimozioni)

Calcolate via AST diretto sul grafo degli import interni di `gui_python/`:

| Gruppo Target di Rimozione | Moduli Dipendenti Diretti e Transitivi | Punto Critico di Disaccoppiamento |
|---|---|---|
| **Arduino** (`serial_worker.py`, `serial_protocol.py`) | `ft702lt_direct_protocol`, `direct_rs485_source`, `simulated_source`, `fault_generator`, `connection_panel`, `main_window`, `main` | `ft702lt_direct_protocol` importa `compute_xor_checksum`/`parse_ft702lt_wvp_frame` da `serial_protocol`; `simulated_source`/`fault_generator` usano CSV Arduino |
| **SQLite** (`session_storage.py`, `recovery.py`) | `session_manager`, `campaign_manager`, `acquisition_controller`, `exporter`, `lookup_table`, `measurement_panel`, `main_window`, `main` | `LookupTableWidget._load_db_page()` dipende da `SessionStorage.fetch_lookup_page()` |
| **Export** (`exporter.py`) | `campaign_manager`, `acquisition_controller` *(solo indiretto)*, `main_window`, `main` | `MainWindow` importa funzioni `export_*` e collega i 3 pulsanti di `StatisticsPanel` |
| **Campaign & Persistent Session** (`campaign_manager.py`, `session_manager.py`, `raw_logger.py`) | `acquisition_controller`, `measurement_panel`, `main_window`, `main`, `exporter` | `MeasurementPanel` importa `SessionSummaryCounters` da `session_manager.py` |

---

## 3. Concorrenza: Thread, Timer, Lock e Code

| Risorsa | Inventario Attuale (`gui_python/`) | Stato Target V1.3 |
|---|---|---|
| **Thread (`4`)** | 1. Main Qt GUI Thread<br>2. Worker Sorgente (`DirectRS485Worker` / `SerialWorker` / `SimSource`)<br>3. `AcquisitionControllerLoop` (dispatcher)<br>4. `SQLiteWriter` (`session_storage.py`) | **`3` thread** (eliminato `SQLiteWriter`) |
| **QTimer (`3`)** | 1. `MainWindow._ui_timer` (`66 ms`, ~15 Hz, Zero-Work)<br>2. `ResponsiveLayoutController._debounce_timer` (`90 ms` single-shot)<br>3. `DisplayConfirmDialog._timer` (`1 s` countdown solo durante conferma 15 s) | **`3` timer** (tutti event-driven / bounded) |
| **Code (`2`)** | 1. `AcquisitionController._event_queue` (`maxsize=2048`)<br>2. `SessionStorage._queue` (`maxsize=4096`) | **`1` coda** (`_event_queue`) |
| **Lock (`12`)** | `AcquisitionController` (3), `DirectRS485DataSource` (2), `SerialDataSource` (2), `AcquisitionBuffer` (1), `SessionManager` (1), `RawLogger` (1), `ReconnectManager` (1), `ApplicationState` (1), `ManualClock` (1), `SessionStorage` (1), `CampaignManager` (1), `SimulatedDataSource` (1) | Riduzione a **`8` lock** (rimossi `SerialDataSource`, `SessionStorage`, `CampaignManager`, `RawLogger`) |

---

## 4. Complessità Ciclomatica (Top 15 Funzioni in `gui_python/`)

| CC | File | Funzione | Note V1.3 |
|---:|---|---|---|
| **43** | `gui_python/gui/main_window.py:1221` | `MainWindow._refresh_ui` | Si riduce rimuovendo export/storage/Arduino |
| **43** | `gui_python/communication/ft702lt_direct_protocol.py:151` | `parse_nmea_mwv_frame` | Validazione stretta campo-per-campo (leggibile, divisibile in helper se utile) |
| **34** | `gui_python/gui/main_window.py:455` | `MainWindow.apply_display_settings` | **KEEP** (clamping/fallback/revert) |
| **34** | `gui_python/communication/serial_worker.py:156` | `SerialDataSource._run` | **REMOVE** (FA03) |
| **32** | `gui_python/storage/session_storage.py:472` | `SessionStorage._writer_loop` | **REMOVE** (FA04) |
| **30** | `gui_python/communication/serial_protocol.py:79` | `parse_ft702lt_wvp_frame` | Spostare (o semplificare) in `ft702lt_direct_protocol.py` |
| **28** | `gui_python/gui/widgets/connection_panel.py:369` | `ConnectionPanel.update_status` | Si riduce con 2 sole sorgenti |
| **25** | `gui_python/communication/serial_protocol.py:220` | `parse_arduino_line` | **REMOVE** (FA03) |
| **25** | `gui_python/communication/direct_rs485_source.py:213` | `DirectRS485DataSource._run` | **KEEP** (gestione errori COM + CU + framing) |
| **24** | `gui_python/gui/widgets/wind_compass.py:455` | `WindCompassWidget.update_state` | **KEEP** |
| **21** | `gui_python/simulation/fault_generator.py:56` | `FaultGenerator.generate_output` | Si semplifica rimuovendo fault Arduino |
| **21** | `gui_python/acquisition/acquisition_controller.py:635` | `AcquisitionController.get_diagnostics` | Si dimezza rimuovendo metriche SQLite/WAL/disk |
| **20** | `gui_python/communication/ft702lt_direct_protocol.py:622` | `FT702LTStreamFramingBuffer._drain_buffer` | **KEEP** (framing robusto) |
| **19** | `gui_python/gui/widgets/measurement_panel.py:281` | `MeasurementPanel.update_state` | Si semplifica rimuovendo sessione persistente |
| **19** | `gui_python/acquisition/acquisition_controller.py:783` | `AcquisitionController._handle_sample_event` | Si semplifica rimuovendo `ARDUINO_RESET` + `CampaignManager` |

---

## 5. Duplicazioni, Codice Morto e Import Inutilizzati

1. **Duplicazione diretta confermata:** `SessionManager._OnlineLutStats` (`118` LOC) e `RawLogger` (`154` LOC) implementano la stessa logica online Welford + circolare/vettoriale. Unificando in `OnlineWindStatistics` si eliminano ~`140` LOC duplicati e un intero file (`raw_logger.py`).
2. **Duplicazione di scaffolding seriale:** `SerialDataSource._run` e `DirectRS485DataSource._run` duplicano la gestione errori `PORT_NOT_FOUND`/`PORT_BUSY`/`PORT_OPEN_ERROR`; scompare naturalmente con la rimozione di `SerialDataSource`.
3. **Import inutilizzati rilevati via AST (`6` file):**
   - `gui_python/acquisition/sampling_scheduler.py`: `typing.Optional`
   - `gui_python/communication/serial_protocol.py`: `format_utc_iso` *(file in rimozione)*
   - `gui_python/gui/widgets/display_settings_dialog.py`: `PySide6.QtCore.QRectF`
   - `gui_python/simulation/fault_generator.py`: `typing.Optional`
   - `gui_python/storage/exporter.py`: `LookupRow`, `QualityCode` *(file in rimozione)*
   - `gui_python/storage/session_storage.py`: `datetime`, `timezone` *(file in rimozione)*
4. **File obsoleti/fuori posizione:** `DISPLAY_SETTINGS_REPORT.md` e `RESPONSIVE_DESKTOP_ARCHITECTURE_REPORT.md` si trovano in root anziché in `docs/`; `benchmarks/results/lv28_labview_tcp_bench.json` è un residuo storico non referenziato dal codice.
5. **Configurazioni obsolete in `default_config.json`:** `app_version` riporta ancora `"1.0.0"`, `serial.usb_baud` e `ready_timeout_s` sono esclusivi Arduino, `storage.*` (eccetto `logs_dir`/`log_*`) sono esclusivi SQLite.
