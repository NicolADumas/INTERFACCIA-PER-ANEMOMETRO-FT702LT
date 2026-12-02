# P00 — Architectural Audit (Baseline V1.1 `519c22c`)

- **Commit di riferimento**: `519c22c3a235e8fa2274a809a36ff576235ca011` (`Versione 1.1`, `git status` pulito)
- **Verifica file non versionati**: `graphify-out/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `recordings/*`, `logs/*`, `config/gui_preferences.json`, `firmware/**/build/` correttamente esclusi via `.gitignore` (solo `.gitkeep` tracciati).
- **Query Graphify eseguite**:
  - `graphify query "AcquisitionController SessionManager SessionStorage AcquisitionBuffer SamplingScheduler"`
  - `graphify path "SerialDataSource" "SessionStorage"`
  - Lettura diretta di `graphify-out/GRAPH_REPORT.md` (1250 nodi, 3608 archi, 53 community, 0 cicli di importazione) e ispezione diretta dei sorgenti.

---

## 1. Mappatura dei 22 Sottosistemi V1.1

| # | Sottosistema | File Principale | Thread Proprietario | Capacità / Limite | Stato Audit P00 |
|---|---|---|---|---|---|
| 1 | Firmware Arduino Uno R3 | `firmware/ft702lt_uno/*.cpp, .h, .ino` | MCU single-thread | Buffer statici fissi (Flash 26%, SRAM 35%) | Buono; da verificare in P01 (timeout/deadline/host tests) |
| 2 | Protocollo FT702LT & CSV | `gui_python/communication/serial_protocol.py` | Worker acquisizione | `MAX_LINE_BYTES` limitato | Solido; aggiungere contabilizzazione tentativi/latenze in P01 |
| 3 | `SerialDataSource` | `gui_python/communication/serial_worker.py` | `SerialWorker-<port>` | `_event_queue` (bounded) | Solido; aggiungere riconnessione autorizzata con backoff in P07 |
| 4 | `SimulatedDataSource` | `gui_python/simulation/simulated_source.py` | `SimSource-<scenario>` | `_event_queue` (bounded) | Scheduling da verificare per zero drift e metriche jitter in P01 |
| 5 | `AcquisitionController` | `gui_python/acquisition/acquisition_controller.py` | `AcquisitionControllerLoop` | `_event_queue` (`4096`), `_rate_timestamps_ns` (`64`) | **CRITICO P02/P06**: sveglia ogni 50 ms anche in idle; mancano watchdog e health/reconciliation counters |
| 6 | `ApplicationState` | `gui_python/core/application_state.py` | Condiviso (`RLock`) | O(1) scalare | Solido; aggiungere contatori di revisione indipendenti in P06 |
| 7 | `AcquisitionBuffer` | `gui_python/acquisition/acquisition_buffer.py` | Condiviso (`Lock`) | `deque(maxlen=12000)`, `max_seconds=600` | **CRITICO P03**: dead code O(N) che alloca 4 liste Python da 12k elementi ad ogni frame e le scarta! Manca ring buffer NumPy preallocato + revision counter |
| 8 | `SamplingScheduler` | `gui_python/acquisition/sampling_scheduler.py` | Controller thread | `_buckets` svuotati da `advance_to()` | Eccellente aritmetica intera ns; consolidare statistiche late/boundary in P01 |
| 9 | `PeriodLookupRecorder` | `gui_python/acquisition/period_lookup_recorder.py` | Controller thread | O(1) per intervallo | Solido; preserva `MISSING`/`PARTIAL_VALID`/media circolare |
| 10 | `RawLogger` | `gui_python/acquisition/raw_logger.py` | Condiviso (`Lock`) | O(1) Welford + sin/cos | Eccellente memoria costante |
| 11 | `SessionManager` | `gui_python/acquisition/session_manager.py` | Controller (`RLock`) | `_preview_rows` (`deque(maxlen=1000)`) | Solido; da estendere in P09 con Campagne/Segmenti/Interruzioni |
| 12 | `WindStatistics` | `gui_python/analysis/wind_statistics.py` | Stateless | **SENZA LIMITE** in `compute_wind_statistics_from_samples` (`list(samples)`) | **CRITICO P03/P04**: materializza tutta la tabella `raw_samples` in RAM durante export statistiche! |
| 13 | `SessionStorage` | `gui_python/storage/session_storage.py` | `SQLiteWriter-<id>` | `_queue` (`4096`) | **CRITICO P04**: cartella `recordings/` dentro OneDrive; manca checkpoint WAL periodico durante lunghe sessioni; manca backup online `conn.backup()`; manca opzione `FULL` + metriche commit |
| 14 | `Exporter` | `gui_python/storage/exporter.py` | Chiamante (GUI!) | Streaming CSV, ma `export_statistics_summary` carica tutto in RAM | **CRITICO P04**: export sincrono sul main thread GUI, statistiche non-streaming, manca annullamento e snapshot isolato |
| 15 | `MainWindow` | `gui_python/gui/main_window.py` | Qt Main Thread | 336–388 `QWidget` fissi | **CRITICO P05/P06**: `_ui_timer` a 15 Hz aggiorna TUTTI i 7 widget, schede nascoste e finestra minimizzata ad ogni tick senza revision check |
| 16 | `WindSpeedPlotWidget` | `gui_python/gui/widgets/wind_speed_plot.py` | Qt Main Thread | Curve riutilizzate | **CRITICO P05**: chiama `setData`/`setXRange`/`setYRange` 15 volte/s anche senza nuovi dati; manca downsampling peak-preserving per finestre estese |
| 17 | `WindCompassWidget` | `gui_python/gui/widgets/wind_compass.py` | Qt Main Thread | 4 aree V1.1 | **P05**: `paintEvent` ridisegna l'intero quadrante statico ogni frame; `update_state` chiama `setStyleSheet` ad ogni tick |
| 18 | `LookupTableWidget` | `gui_python/gui/widgets/lookup_table.py` | Qt Main Thread | `QAbstractTableModel` + paginazione SQLite | **P05**: `set_rows()` chiama `beginResetModel()` integrale ad ogni nuova riga |
| 19 | `DiagnosticsPanel` | `gui_python/gui/widgets/diagnostics_panel.py` | Qt Main Thread | `max_log_lines` limitato | Solido; estendere in P08 con Health Status e metriche processo/storage/DAQ |
| 20 | `GuiPreferences` | `gui_python/core/preferences.py` | Main Thread | File JSON atomico | **VALIDATED** in V1.1.C |
| 21 | `ResponsiveLayoutController` | `gui_python/gui/responsive_controller.py` | Main Thread | Event-driven, debounce 60 ms | **VALIDATED** in V1.1.B/C |
| 22 | `DesignSystem` & `theme.py` | `gui_python/gui/design_system.py`, `theme.py` | Main Thread | Cache QSS 5 profili | **VALIDATED** in V1.1.B/C |

---

## 2. Flussi Dati, Thread, Lock e Risorse Senza Limite

### Thread presenti nella V1.1
1. **Qt Main Thread**: rendering GUI, `_ui_timer` (15 Hz = 66.7 ms), segnali `ResponsiveLayoutController` (debounce 60 ms).
2. **`AcquisitionControllerLoop`** (daemon): legge `_event_queue.get(timeout=0.05)`, aggiorna `ApplicationState`, `AcquisitionBuffer`, `DiagnosticsSnapshot`, `SessionManager`.
3. **`SerialWorker-<port>` / `SimSource-<scenario>`** (daemon): legge seriale o genera campioni, valida e inserisce in `_event_queue`.
4. **`SQLiteWriter-<session_id>`** (non-daemon): unico proprietario della connessione SQLite in scrittura, batch commit ogni `commit_batch_size` o `commit_interval_s`.

### Risorse potenzialmente non limitate identificate (AUDIT-03)
1. **File `-wal` SQLite durante sessioni multi-giorno**: in V1.1 `PRAGMA wal_checkpoint(TRUNCATE)` viene eseguito solo alla chiusura della sessione; un reader aperto a lungo o scritture continue possono far crescere il WAL senza checkpoint periodico controllato.
2. **RAM durante `export_statistics_summary()`**: `compute_wind_statistics_from_samples(iter_raw_samples)` materializza `list(samples)` in RAM → crescita `O(N_sessione)`.
3. **Cartella `recordings/` dentro OneDrive**: la sincronizzazione cloud può bloccare i file `.sqlite3-wal`/`.sqlite3-shm` su sessioni lunghe.

---

## 3. Elenco Criticità Ordinate per Priorità

| Priorità | ID | Modulo Target | Criticità Riscontrata | Impatto Misurato (P00) |
|---|---|---|---|---|
| **P0** | CRIT-01 | P06 / P05 (`MainWindow`, `ConnectionPanel`, `WindCompassWidget`, `WindSpeedPlotWidget`) | `_refresh_ui()` a 15 Hz esegue QSS reparsing, `setData()`, `setXRange()` e repaint anche in idle, su schede nascoste e a finestra minimizzata | **17.18% CPU single-core in idle**, **19.68% minimizzata**, **43.81% in registrazione 5 Hz** |
| **P0** | CRIT-02 | P03 (`AcquisitionBuffer`) | Dead code O(N) in `get_plot_data()` alloca 4 liste Python per frame; nessun ring buffer NumPy preallocato né revision counter | Allocazioni superflue 15×/s + picchi latenza GUI fino a `14.3 ms` |
| **P0** | CRIT-03 | P04 (`exporter.py`, `wind_statistics.py`) | `export_statistics_summary()` carica l'intera tabella `raw_samples` in RAM; export sincrono senza cancellazione né snapshot isolato | Rischio OOM su campagne da milioni di righe |
| **P1** | CRIT-04 | P04 (`session_storage.py`, `config.py`) | Database attivi in OneDrive; assenza di modalità `synchronous=FULL` documentata, checkpoint WAL periodico e backup online `conn.backup()` | Rischio lock cloud e crescita WAL su campagne 24/7 |
| **P1** | CRIT-05 | P01 / P02 (`acquisition_controller.py`, `simulated_source.py`, `serial_worker.py`) | Wakeup 50 ms in idle; assenza di contabilizzazione deadline/tentativi/jitter, watchdog software e riconnessione autorizzata con backoff | Visibilità incompleta di anomalie su campagne prolungate |
| **P2** | CRIT-06 | P05 (`wind_compass.py`, `lookup_table.py`, `wind_speed_plot.py`) | Assenza di cache `QPixmap` per il quadrante bussola, `beginResetModel()` integrale nella LUT e downsampling peak-preserving per finestre ampie | Carico rendering non necessario |
| **P2** | CRIT-07 | P09 (`session_manager.py`, `session_storage.py`) | Assenza di gerarchia `Campaign -> Session -> Segment` con tracciamento interruzioni e pianificazione spazio disco | Limita campagne multi-segmento 24/7 |
