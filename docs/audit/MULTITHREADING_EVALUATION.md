# Valutazione dell'Architettura Multithreading — FT702LT V1.4 (*Real-Time Wind Monitoring*)

> **Aggiornamento:** 2026-12-16 (Architettura finale **CU-Only** — vedi [FINAL_CU_ONLY_SIMPLIFICATION.md](FINAL_CU_ONLY_SIMPLIFICATION.md))  
> **Vincolo operativo (Fase 4):** Nessuna modifica ai meccanismi di concorrenza funzionanti senza approvazione esplicita dell'utente.

---

## 1. Contesto Operativo CU-Only

L'applicazione avvia direttamente il `GuidedSensorSetupDialog` e, dopo verifica positiva del flusso Continuous Update, apre `MainWindow` per il monitoraggio continuo (`5 Hz` nominali, ~`140 B/s`, grafico unificato, bussola e diagnostica collassabile). Esiste **un solo proprietario dell'handle PySerial** su un'unica porta COM in ogni istante.

---

## 2. Inventario Concorrenza Effettiva

### 2.1 Setup Iniziale (`GuidedSensorSetupDialog`)
- `1` thread GUI Qt + `1` worker daemon temporaneo (`FT702LTCUSetupWorker`) durante la verifica automatica CU (`FT702LTCUSetupVerifier`), con cancellazione cooperativa (`threading.Event`), `join()` deterministico, `QCoreApplication.removePostedEvents(self)` e chiusura obbligatoria della COM prima del passaggio a `MainWindow`.

### 2.2 Monitoraggio Live (`MainWindow` — 3 Thread)

| Thread | Modulo / Classe | Responsabilità | Risorse possedute / Lock |
|---|---|---|---|
| **Thread 1 — Qt Main Thread (GUI)** | `MainWindow` (`QTimer` `66 ms` Zero-Work + `QTimer` opzionale `33 ms` bussola fermo a riposo) | Rendering widget, eventi utente, lettura snapshot | Legge `ApplicationState` (`RLock`), `AcquisitionBuffer` (`RLock`) |
| **Thread 2 — Serial Worker** | `DirectRS485DataSource` | Lettura non bloccante PySerial (`read(64)`, `timeout=0.05 s`), framing `FT702LTStreamFramingBuffer` (`512 B`), parsing frame | Unico proprietario dell'handle `serial.Serial`; push su `_event_queue` (`queue.Queue(maxsize=2048)`) |
| **Thread 3 — Dispatcher Acquisizione** | `AcquisitionController._run_loop` | Estrazione da `_event_queue`, validazione fisica, aggiornamento `ApplicationState`, scrittura `AcquisitionBuffer` e diagnostica | Unico writer su stato/buffer; gestisce `SAMPLE_QUEUE_OVERFLOW` esplicitamente |

---

## 3. Confronto delle Alternative Architetturali (Fase 4 — In Attesa di Decisione Utente)

- **Opzione A (Attuale — 3 Thread):** già collaudata da `150` test, `0,92%` CPU tot su soak `600 s`, `0` drop, 100% testabile headless senza `QApplication`, netta separazione tra I/O seriale RS485 e aggiornamento stato/buffer.
- **Opzione B (Consolidamento futuro — 2 Thread):** un solo worker seriale/validazione che aggiorna direttamente `ApplicationState` e `AcquisitionBuffer`, eliminando `_run_loop` e `_event_queue` (~`120` LOC in meno). Richiede approvazione esplicita utente e aggiornamento dei test di overflow/concorrenza.
