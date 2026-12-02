# FT702LT WIND DAQ — V1.2 P04 REPORT
## PERSISTENCE & DURABILITY SYSTEM (`PERSISTENCE_DURABILITY_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P04**: `SOFTWARE_VALIDATED`

---

## 1. Interventi Implementati su SQLite & Exporter

1. **Durabilità Configurabile & WAL Checkpoint Periodico** ([session_storage.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/session_storage.py)):
   - Supporto esplicito a `PRAGMA synchronous=NORMAL|FULL|EXTRA` con documentazione del trade-off (default `NORMAL` in WAL, `FULL` selezionabile per massima durabilità contro blackout OS).
   - Esecuzione periodica di `PRAGMA wal_checkpoint(PASSIVE)` ogni `checkpoint_every_commits` (default 20 commit) per impedire la crescita illimitata del file `-wal` su campagne multi-giorno.
   - Osservabilità completa tramite `StorageMetrics` (`rows_enqueued`, `rows_committed`, `raw_committed`, `lut_committed`, `commit_count`, `last_commit_ms`, `max_commit_ms`, `queue_size`, `queue_hwm`, `wal_checkpoints`, `db_bytes`, `wal_bytes`).
2. **Backup Online Consistente & Verifica Integrità** ([session_storage.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/session_storage.py)):
   - `create_online_backup(src_db, dest_db)` basato su `sqlite3.Connection.backup()` (mai copia grezza di file WAL aperti!) con scrittura su `.tmp`, verifica automatica `PRAGMA integrity_check` e sostituzione atomica `os.replace()`.
   - `verify_integrity(db_path)` disponibile per controlli pre/post backup e chiusura sessione.
3. **Directory Dati Locale Fuori da OneDrive & Storage Planning**:
   - `default_local_data_dir()` risolve `%LOCALAPPDATA%/FT702LT-WindDAQ/` su Windows per evitare lock/conflitti OneDrive durante scrittura continua 24/7.
   - `estimate_storage_planning()` stima crescita giornaliera (MB/giorno) e autonomia residua sul disco.
4. **Risoluzione Bug O(N) RAM in `export_statistics_summary()` & Cancellazione Pulita** ([exporter.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/exporter.py)):
   - Eliminata la materializzazione `list(samples)` che in V1.1 caricava tutti i campioni grezzi in RAM; ora le statistiche vengono calcolate in streaming O(1) RAM via `RawLogger` con `batch_size=250` e transazioni `BEGIN DEFERRED` (lettura concorrente sicura durante registrazione attiva).
   - Supporto a `cancel_event: threading.Event` con eccezione `ExportCancelledError` e rimozione garantita del file `.tmp`.
5. **Schema Esteso Retrocompatibile**:
   - Aggiunte tabelle `campaign_segments` e `interruption_events` in `SCHEMA_SQL` senza alterare alcuna colonna V1.1.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p04_durability_wal_checkpoint_online_backup_and_integrity` | STORE-01..15 | **PASS** (`synchronous=FULL`, WAL checkpoint ≥ 1, backup a caldo integro) |
| `test_p04_streaming_export_stats_o1_ram_and_cancel_cleanup` | STORE-18..24 | **PASS** (picco RAM `< 2.0 MB`, `.tmp` eliminato su cancellazione) |
| `test_p04_storage_planning_and_local_data_dir` | STORE-25, STORE-28 | **PASS** |
| Suite V1.1 `test_session_storage.py`, `test_exporter.py`, `test_recovery.py` | STORE-16, STORE-17, STORE-29..30 | **PASS (100%)** |
