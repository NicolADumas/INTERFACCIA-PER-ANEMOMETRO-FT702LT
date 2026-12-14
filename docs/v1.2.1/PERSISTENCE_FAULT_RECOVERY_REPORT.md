# FT702LT WIND DAQ — C08 REPORT
## PERSISTENCE, DURABILITY & FAULT INJECTION (`PERSISTENCE_FAULT_RECOVERY_REPORT.md`)

**Data**: 2026-12-04  
**Suite dedicata**: [tests/test_v121_persistence_fault_injection.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_v121_persistence_fault_injection.py) + `test_session_storage.py`, `test_recovery.py`, `test_exporter.py`, `test_v12_buffer_storage.py`  
**Stato Gate C08**: **VALIDATED**

---

## 1. Contratto Effettivo di Durabilità SQLite (C08.2)

Pipeline dei 6 stati di un campione verso la persistenza:
1. **Ricevuto**: frame letto da `SerialDataSource` / `SimulatedDataSource`.
2. **Accettato**: validato e inserito in `event_queue` (bounded `2048`).
3. **In coda storage**: accodato in `SessionStorage._queue` (bounded `4096`, `rows_enqueued`).
4. **Inserito in transazione**: eseguito `INSERT` SQLite nel batch corrente sul thread writer.
5. **Confermato dal commit**: `conn.commit()` completato (`rows_committed`, `last_commit_ms`); con `PRAGMA journal_mode=WAL` e `synchronous=NORMAL` (default) i dati confermati sopravvivono a crash del processo Python (`kill()`); con `synchronous=FULL` sopravvivono anche a interruzione improvvisa del sistema operativo (nei limiti della cache hardware del disco).
6. **Recuperato dopo crash**: all'avvio successivo, `recover_interrupted_sessions()` e `CampaignManager.recover_interrupted_campaigns()` aprono il DB WAL, eseguono checkpoint, aggiornano `metadata.json` e marcano la sessione `INTERRUPTED` con i conteggi reali confermati.

- **Finestra massima di dati non ancora confermati in condizioni nominali**: `min(commit_interval_s, commit_batch_size / rate_hz)` — con `commit_interval_s = 1.0 s` e `5 Hz` corrisponde al massimo a **≤ 1.0 s (~5 campioni raw / 1 riga LUT)** prima del commit. Nessuna garanzia assoluta viene dichiarata contro guasti hardware del disco o perdita alimentazione con write-back cache volatile.

---

## 2. Verifiche Fault Injection & Crash Cross-Process Reali (`FAULT-01` .. `FAULT-25`)

| Test | Requisiti | Scenario Eseguito | Esito |
|---|---|---|---|
| `test_c08_real_cross_process_crash_kill_and_recovery` | `FAULT-01..05` | Processo figlio Python reale ucciso con `proc.kill()` mentre scrive righe in-flight dopo 100 righe confermate → recovery nel processo padre: `PRAGMA integrity_check = ok`, `>= 100` righe preservate, **0 duplicati** su `sample_index` | **PASS** |
| `test_c08_sqlite_fault_injection_full_io_error_and_queue_saturation` | `FAULT-06..11` | Iniezione controllata `SQLITE_FULL` su `_insert_lookup` → callback `on_storage_error` invocato, 10 righe precedenti intatte (`integrity_check = ok`); writer rallentato su coda `maxsize=64` → backpressure + `dropped_items` + callback `on_queue_overflow` senza crash | **PASS** |
| `test_c08_concurrent_export_prolonged_reader_wal_checkpoint_and_cancel` | `FAULT-12..17` | Export `STANDARD` e `EXCEL_IT` durante scrittura attiva (`BEGIN DEFERRED`), backup online a caldo + `integrity_check`, annullamento mid-export con rimozione `.tmp`, WAL troncato a `0 B` a chiusura | **PASS** |
| `test_c08_arduino_reset_simulation_terminates_session_safely_and_no_sim_fallback` | `FAULT-19..24` | Scenario `ARDUINO_RESET` → sessione marcata `INTERRUPTED` senza perdita silenziosa; `ReconnectManager` rifiuta porta diversa e rifiuta rigorosamente `SIMULATION` | **PASS** |

**Esito Gate C08**: **VALIDATED** — Si procede al **Gate C09 (Large Dataset & Accelerated Validation)**.
