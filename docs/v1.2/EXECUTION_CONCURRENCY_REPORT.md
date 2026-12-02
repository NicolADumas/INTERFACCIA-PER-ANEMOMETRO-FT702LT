# FT702LT WIND DAQ — V1.2 P02 REPORT
## EXECUTION & CONCURRENCY SYSTEM (`EXECUTION_CONCURRENCY_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P02**: `SOFTWARE_VALIDATED`

---

## 1. Architettura dei Thread e Invarianti di Concorrenza

Il sistema mantiene rigorosamente un'architettura multi-thread leggera (senza multiprocessing, senza race condition, senza I/O bloccante sul thread Qt):

| Thread | Responsabilità | Timeout Idle | Shutdown |
|---|---|---|---|
| **Qt Main Thread** | Rendering GUI Zero-Work, eventi utente, dialoghi | Event-driven + QTimer | `closeEvent()` → `_ui_timer.stop()` → `controller.shutdown()` |
| **`AcquisitionControllerLoop`** | Consuma `event_queue` limitata, aggiorna stato/buffer/sessione | `0.5 s` in idle (`0.05 s` in recording) | `_stop_dispatch.set()` + `join(timeout=3.0)` |
| **DataSource Worker** (`SerialDataSource` / `SimulatedDataSource`) | Acquisizione RS485/USB o simulazione | Wait su `Event` / serial timeout | `stop(timeout_s=3.0)` |
| **SQLite Writer Thread** (`SessionStorage`) | Batch commit transazionali WAL + checkpoint periodici | `commit_interval_s` su `queue.get` | Sentinella `_StopOp` + flush finale + `join(timeout=10.0)` |

---

## 2. Interventi Chiave P02

1. **Riduzione Wakeup in Idle** ([acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py)):
   - Timeout `event_queue.get(timeout=0.5)` quando nessuna sessione di registrazione è attiva (riduzione 10× dei wakeup inutili del dispatcher rispetto a V1.1 `0.05 s`), mantenendo `0.05 s` durante registrazione attiva per puntualità dello scheduler LUT.
2. **Osservabilità Code & Backpressure** ([acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py), [session_storage.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/session_storage.py)):
   - Tracking continuo di `sample_queue_hwm` e `storage_queue_hwm` (High-Water Mark).
   - Overflow sulla coda campioni (`notify_sample_queue_overflow`) registra immediatamente `FaultEvent(SAMPLE_QUEUE_OVERFLOW, CRITICAL)`, incrementa `dropped_samples` e termina in sicurezza la sessione attiva senza crash.
3. **Isolamento Eccezioni & Shutdown Deterministico**:
   - Ogni eccezione imprevista nel `_dispatch_loop` è catturata, tracciata come `FaultEvent(DISPATCH_EXCEPTION, CRITICAL)` e isolata senza terminare silenziosamente il processo.

---

## 3. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p02_queue_overflow_counted_without_crash` | EXEC-09, EXEC-10 | **PASS** |
| `test_p02_100_rapid_start_stop_cycles_no_thread_leak` | EXEC-04, EXEC-12, EXEC-14 | **PASS** (100 cicli rapidi, delta thread ≤ +2, stato finale `DISCONNECTED`) |
| `test_p02_graceful_shutdown_while_recording` | EXEC-15, EXEC-16 | **PASS** (shutdown < 3.5 s, SQLite integro) |
| `test_p10_accelerated_high_rate_stress_and_reconciliation` | EXEC-08, EXEC-17 | **PASS** (stress 100 Hz, 0 drop) |
