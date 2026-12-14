# V1.3 Phase A — SQLite, Persistence, Sessions & Campaigns Removal Plan (FA04 & FA06)

**Data:** 2026-12-14  
**Garanzia Dati Utente:** **La rimozione riguarda esclusivamente il codice applicativo. Nessun database, CSV o cartella già presente in `recordings/` o `%LOCALAPPDATA%/FT702LT-WindDAQ` verrà mai eliminato o modificato.**

---

## 1. Inventario Completo delle Dipendenze SQLite & Persistenza

| Componente / Simbolo | File | Righe / Quantità | Dipendenti Diretti |
|---|---|---:|---|
| `import sqlite3` (app) | `session_storage.py`, `recovery.py`, `campaign_manager.py` | `3` moduli | — |
| Schema SQL (4 tabelle + 3 indici) | `SCHEMA_SQL` in `session_storage.py` (`session_metadata`, `raw_samples`, `lookup_rows`, `campaign_segments`, `interruption_events`, `idx_raw_session_seq`, `idx_lut_session_idx`, `idx_lut_sample_idx`) | `80` righe SQL | `SessionStorage` |
| Writer thread + coda persistenza | `SessionStorage._writer_loop`, `self._queue` (`maxsize=4096`), WAL, `PRAGMA wal_checkpoint`, `online_backup`, `verify_integrity`, `estimate_storage_planning`, `fetch_lookup_page` | `935` LOC | `SessionManager`, `LookupTableWidget`, `Exporter`, `CampaignManager` |
| Crash Recovery DB | `gui_python/storage/recovery.py` (`recover_interrupted_sessions`, `RecoveredSessionInfo`) | `130` LOC | `MainWindow.__init__`, `MainWindow._notify_recovered_sessions` |
| Campagne persistenti | `gui_python/acquisition/campaign_manager.py` (`CampaignManager`, `CampaignMetadata`, `SegmentRecord`, `InterruptionRecord`, `CampaignAggregateReport`) | `761` LOC | `AcquisitionController` |
| Metadati persistenti | `SessionMetadata`, `OperatorMetadata`, `StorageMetrics`, `write_metadata_json_atomic` | ~`110` LOC | `SessionManager`, `MeasurementPanel`, `SessionStorage` |
| Controllo spazio disco & WAL | `shutil.disk_usage`, `storage_wal_bytes`, `storage_db_bytes`, `storage_rows_*`, `storage_queue_*`, `storage_state`, `disk_free_mb` | ~`90` LOC in `acquisition_controller.py`, `models.py`, `diagnostics_panel.py` | `DiagnosticsPanel`, `HealthStatus` |
| Configurazione persistenza | `StorageConfig` (`recordings_dir`, `commit_interval_s`, `commit_batch_size`, `sqlite_journal_mode`, `sqlite_synchronous`), `storage_queue_maxsize`, `save_raw_by_default` | `config.py`, `default_config.json`, `main.py` | `AcquisitionController`, `SessionManager`, `MainWindow` |

---

## 2. Separazione Chiara: Ciclo di Vita Temporaneo vs Sessione Persistente

| Aspetto | Persistenza Storica (`REMOVE`) | Acquisizione Temporanea in RAM (`KEEP / SIMPLIFY`) |
|---|---|---|
| Avvio / Arresto / Reset del periodo | Creazione cartella `recordings/<id>/`, `session.sqlite3`, `metadata.json` | **`MeasurementPeriodManager`** in RAM: `start_period(ts_s, mode)`, `stop_period()`, `reset_period()` |
| Tempo relativo & scheduling | `SamplingScheduler` *(già 100% indipendente da SQLite!)* | **KEEP intatto**: `(t_(n-1), t_n]` drift-free in nanosecondi monotoni |
| Righe Lookup Table | Scrittura su tabella `lookup_rows` + paginazione `_load_db_page()` | **Ring buffer `deque(maxlen=N)`** in RAM (vedi `RAM_BUFFER_AUDIT.md`) |
| Statistiche del periodo | `RawLogger` + `_OnlineLutStats` + query streaming SQLite | Unico **`OnlineWindStatistics`** O(1) in RAM (azzerato su `reset_period()`) |
| Identificazione connessione & discontinuità | `CampaignSegment` + `interruption_events` su SQLite | `connection_id` + contatore discontinuità in memoria + avviso utente su disconnessione |
| Stato applicazione alla chiusura | Finalizzazione DB, `PRAGMA wal_checkpoint(TRUNCATE)`, `metadata.json` | Arresto pulito worker seriale e controller; **le misure temporanee in RAM vengono rilasciate** (le sole preferenze visuali `GuiPreferences` restano opzionalmente salvate) |

---

## 3. Piano Operativo di Rimozione (`FA04` + `FA06`)

### Fase `FA04` — Rimozione SQLite e Persistenza
1. **Rifattorizzare `SessionManager` -> `MeasurementPeriodManager`** (o semplificare `session_manager.py` in-place):
   - Rimuovere ogni riferimento a `SessionStorage`, `recordings_dir`, `db_path`, `session_dir`, `save_raw`, `flush_storage()`, `storage_queue_size`, `storage_dropped_items`, `StorageMetrics`, `SessionState.STORAGE_ERROR`.
   - Conservare: `SamplingScheduler`, `PeriodLookupRecorder`, `deque` limitato per LUT in RAM, accumulatore online statistiche O(1), contatori del periodo (`n_lookup_rows`, `n_raw_samples`, `n_valid_samples`, `n_missing_lut`, `n_invalid_samples`, `duration_s`, `late_samples`).
2. **Pulire `LookupTableWidget`**:
   - Rimuovere `from gui_python.storage.session_storage import SessionStorage`, `_db_path`, `_load_db_page()`, pulsanti `◀ Pag. prec.` / `Pag. succ. ▶` / `Ultime righe` (non più necessari senza archivio storico su disco; resta `Scorrimento automatico` + contatore righe in RAM).
3. **Pulire `AcquisitionController`**:
   - Rimuovere `recordings_dir`, `_handle_storage_error`, controlli `disk_free_mb`, campi `storage_*` da `DiagnosticsSnapshot` e `DataReconciliationSnapshot`.
4. **Pulire `MainWindow` e `main.py`**:
   - Rimuovere `recordings_dir`, `recover_interrupted_sessions()`, `_notify_recovered_sessions()`, e il dialogo di conferma "la sessione verrà salvata su disco" in `closeEvent` (sostituibile con una semplice chiusura pulita o conferma breve se periodo attivo).
5. **Eliminare i moduli:** `gui_python/storage/session_storage.py`, `gui_python/storage/recovery.py` (e l'intero package `gui_python/storage/` una volta rimosso anche `exporter.py` in `FA05`).
6. **Pulire `config.py` e `default_config.json`**: mantenere solo `logs_dir` / `log_max_bytes` / `log_backup_count` se si desidera conservare il log applicativo tecnico rotativo (oppure log solo su console + buffer UI).

### Fase `FA06` — Rimozione Campagne Multi-Giorno
1. Rimuovere `self._campaign_manager`, `start_campaign()`, `close_campaign()`, `_notify_campaign_interruption()` e tutti i riferimenti a `CampaignManager`/`CampaignMetadata` da `AcquisitionController`.
2. Eliminare `gui_python/acquisition/campaign_manager.py` (`761` LOC).
3. Conservare la gestione delle discontinuità live (arresto sicuro del periodo corrente su disconnessione hardware + notifica chiara all'operatore).

---

## 4. Verifica di Sicurezza sui Dati Esistenti
- Nessun comando in `FA04`/`FA06` toccherà mai la cartella `recordings/` o file `.sqlite3` dell'utente.
- I database storici eventualmente già acquisiti dall'utente rimangono integralmente leggibili da qualsiasi browser SQLite standard.
