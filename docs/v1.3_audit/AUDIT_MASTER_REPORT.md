# FT702LT Wind DAQ — V1.3 Phase A: Audit Master Report

**Data:** 2026-12-14  
**Fase:** V1.3 — Final Audit, Reduction & Consolidation (**Phase A — FULL AUDIT ONLY**)  
**Stato Finale:** **`AUDIT COMPLETE — AWAITING USER DECISIONS`**  
**Vincolo rispettato:** **Zero modifiche al codice sorgente, zero rimozioni, zero commit/push, zero alterazioni a database/dati utente.**

---

## 1. Sintesi Esecutiva

L'audit integrale del repository **FT702LT Wind DAQ (V1.2.1 + Direct USB-RS485)** conferma che l'applicazione è attualmente **solida lato software (`185 / 185` Pytest PASS)**, priva di cicli di importazione (`0` cicli su `52` moduli Python) e già pienamente predisposta per operare con il convertitore **DSD TECH USB-RS485** senza Arduino né LabVIEW.

Tuttavia, l'evoluzione incrementale V1.0 → V1.1 → V1.2 → V1.2.1 → Direct RS485 ha stratificato **quattro sottosistemi oggi non più desiderati** nell'architettura finale (Arduino/firmware C++, persistenza SQLite WAL, esportazione file CSV/Excel/JSON, e gestione multi-sessione/campagne storiche), che insieme rappresentano **~42–48% del codice sorgente applicativo** (`gui_python/` + `firmware/`).

### Impatto quantitativo stimato della riduzione V1.3 (dopo approvazione utente)

| Metrica | Stato Attuale (V1.2.1 + RS485) | Target Stimato V1.3 | Riduzione |
|---|---:|---:|---:|
| Moduli Python applicativi (`gui_python/`) | `52` file (`15,902` LOC) | `~36` file (`~9,200` LOC) | **-31% file / -42% LOC** |
| Firmware Arduino C++ (`firmware/`) | `9` file (`1,277` LOC) | `0` file (`0` LOC) | **-100%** |
| Thread a runtime in acquisizione | `4` (Source, Controller, SQLiteWriter, GUI) | `3` (Source, Controller, GUI) | **-1 thread I/O** |
| Code inter-thread | `2` (`event_queue`, `storage_queue`) | `1` (`event_queue`) | **-50%** |
| Dipendenze runtime esterne | `4` (`PySide6-Essentials`, `pyqtgraph`, `pyserial`, `numpy`) | `4` (invariate, zero DB/export) | `0` extra |
| Database / file misure su disco | SQLite WAL + `metadata.json` + CSV export | **Nessuno** (solo RAM temporanea) | **-100% I/O disco misure** |

---

## 2. Verifica Diretta della Baseline Dichiarata

### 2.1 Stato Git (read-only)
- **Branch corrente:** `main`
- **Commit HEAD:** `0d7676f` (`versione 1.2A`, precede `519c22c Versione 1.1` e `60d9041 IMPLEMENTAZIONE V.1`)
- **Modifiche locali non committate:** `16` file tracciati modificati (ottimizzazioni V1.2.1 + integrazione Direct RS485) e `26` percorsi non tracciati (`direct_rs485_source.py`, `ft702lt_direct_protocol.py`, test/benchmark/docs V1.2.1 e Direct RS485, più `benchmarks/results/lv28_labview_tcp_bench.json` lasciato intatto).
- **Dati utente su disco:** `recordings/` (`2` elementi) e `logs/` (`2` elementi) non alterati.

### 2.2 Regressione Pytest rieseguita in Phase A
- Comando: `.\.venv\Scripts\python.exe -m pytest -v --tb=short`
- Esito verificato: **`185 / 185 PASS`** in **`128.06 s`** (`0` fail, `0` skip, `0` xfail), di cui **`9 / 9 PASS`** nella suite dedicata `tests/test_direct_rs485_integration.py`.
- **Stato Validazione Hardware Fisico:** **`NOT RUN / BLOCKED`** (nessun FT702LT né convertitore DSD TECH fisicamente collegato in questo ambiente; tutte le evidenze Direct RS485 derivano da mock seriale deterministico).

### 2.3 Verifica della Riconciliazione `303 validi` / `150 RAW` / `30 LUT` (`rs485_direct_bench.json`)
L'ispezione diretta di `benchmarks/rs485_direct_bench.py` conferma che **non esiste alcuna perdita di campioni né anomalia contabile**:
1. **Fase 1 (Live 5 Hz senza registrazione):** `0,5 s` warm-up + `30,0 s` live = **`153` campioni validi** acquisiti sulla connessione (contati in `total_attempts`, `responses_received`, `valid_samples`, **non** accodati a storage perché la registrazione non era attiva).
2. **Fase 2 (Registrazione Visibile 5 Hz, `Ts = 1,0 s`, `30,0 s`):** **`150` campioni validi** (`5 Hz × 30 s`) -> `raw_enqueued_storage = 150`, `raw_committed_storage = 150` (`100%`) e `lut_rows_generated = 30`, `lut_rows_committed = 30` (`30 s / 1,0 s = 30`, `100%`).
3. **Totale sulla connessione:** `153 + 150 = 303` (`valid_samples = 303`, `0` invalidi, `0` duplicati, `0` drop). Lo stesso meccanismo spiega `3,001` validi vs `2,998` raw nel soak da 10 minuti (`c10_soak_10m_5hz.json`: `3` campioni ricevuti nel warm-up iniziale).

### 2.4 Verifica Graphify
- Stato grafo: **`1,922` nodi · `6,087` archi · `83` community · `0` cicli di importazione** (confermato via AST su tutti i `52` moduli Python).
- God nodes principali: `MainWindow` (`113`), `DataSourceType` (`103`), `AcquisitionController` (`98`), `SessionStorage` (`97`), `SamplingMode` (`84`), `QualityCode` (`79`), `WindSample` (`72`).

---

## 3. Criticità Architetturali Principali Emerse dall'Audit

1. **Accoppiamento residuo verso Arduino in moduli non-Arduino:**
   - `ft702lt_direct_protocol.py` importa `compute_xor_checksum`, `format_xor_checksum` e `parse_ft702lt_wvp_frame` da `serial_protocol.py`.
   - `SimulatedDataSource` e `FaultGenerator` emettono righe CSV Arduino-PC (`#BOOT/#CONFIG/#READY`, `arduino_ms`, `ArduinoMillisUnwrapper`) invece di frame nativi NMEA `$WIMWV`.
   - **Soluzione (FA03):** spostare le primitive pure FT702LT (checksum + WVP) in `ft702lt_direct_protocol.py` e migrare `SimulatedDataSource` / `FaultGenerator` su `$WIMWV` prima di rimuovere `serial_worker.py` e `serial_protocol.py`.
2. **Duplicazione di codice nelle statistiche online:**
   - `_OnlineLutStats` (`session_manager.py`, `118` LOC) e `RawLogger` (`raw_logger.py`, `154` LOC) replicano lo stesso accumulatore Welford + circolare/vettoriale. Unificabili in un unico `OnlineWindStatistics` in `wind_statistics.py`.
3. **Accoppiamento GUI-Storage:**
   - `LookupTableWidget` importa `SessionStorage` per la paginazione storica SQLite (`_load_db_page`), e `StatisticsPanel` / `DiagnosticsPanel` / `MainWindow` contengono `30+` riferimenti diretti all'esportazione CSV/JSON e `recordings_dir`.
4. **Complessità concentrata:** `MainWindow` (`1,495` LOC, `_refresh_ui` CC=`43`), `AcquisitionController` (`1,100` LOC), `SessionStorage` (`935` LOC, removibile), `CampaignManager` (`761` LOC, removibile).
5. **Import inutilizzati individuati (6 file):** `sampling_scheduler.py`, `serial_protocol.py`, `display_settings_dialog.py`, `fault_generator.py`, `exporter.py`, `session_storage.py`.

---

## 4. Indice dei 15 Deliverable di Audit (`docs/v1.3_audit/`)

| # | Documento | Contenuto Principale |
|---|---|---|
| 1 | [AUDIT_MASTER_REPORT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/AUDIT_MASTER_REPORT.md) | Sintesi esecutiva, verifica baseline, criticità e decisioni utente |
| 2 | [REPOSITORY_INVENTORY.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/REPOSITORY_INVENTORY.md) | Inventario completo file-per-file con LOC, classi, funzioni, CC e destinazione |
| 3 | [FEATURE_INVENTORY.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/FEATURE_INVENTORY.md) | Catalogo di tutte le funzionalità applicative e di sviluppo (KEEP/SIMPLIFY/REMOVE) |
| 4 | [ARCHITECTURE_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/ARCHITECTURE_AUDIT.md) | Graphify, dipendenze transitive, thread, timer, lock, code, CC e duplicazioni |
| 5 | [ARDUINO_REMOVAL_PLAN.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/ARDUINO_REMOVAL_PLAN.md) | Piano a 4 livelli per la rimozione sicura di Arduino (subordinato a test fisico RS485) |
| 6 | [SQLITE_REMOVAL_PLAN.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/SQLITE_REMOVAL_PLAN.md) | Rimozione completa SQLite/WAL/recovery/sessioni persistenti senza toccare dati esistenti |
| 7 | [EXPORT_REMOVAL_PLAN.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/EXPORT_REMOVAL_PLAN.md) | Rimozione esportazioni CSV/Excel/JSON/bundle e relativi controlli GUI |
| 8 | [RAM_BUFFER_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/RAM_BUFFER_AUDIT.md) | Analisi buffer RAM limitati, opzioni retention LUT temporanea e semantica statistiche |
| 9 | [SCIENTIFIC_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/SCIENTIFIC_AUDIT.md) | Verifica algoritmi scientifici, formule matematiche, Direct RS485 e test associati |
| 10 | [GUI_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/GUI_AUDIT.md) | Inventario completo dei controlli GUI e proposta interfaccia essenziale V1.3 |
| 11 | [PERFORMANCE_BASELINE.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/PERFORMANCE_BASELINE.md) | Baseline CPU/RAM/handle/latenza verificata e limiti dei benchmark brevi |
| 12 | [DEPENDENCY_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/DEPENDENCY_AUDIT.md) | Dipendenze runtime vs sviluppo/test/packaging e verifiche import effettivi |
| 13 | [TEST_AUDIT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/TEST_AUDIT.md) | Classificazione dei 24 file di test / 185 casi Pytest (`KEEP`/`ADAPT`/`REMOVE`/`ADD`) |
| 14 | [SIMPLIFICATION_MATRIX.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/SIMPLIFICATION_MATRIX.md) | Matrice decisionale completa per componente e funzionalità |
| 15 | [FINAL_CONSOLIDATION_ROADMAP.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.3_audit/FINAL_CONSOLIDATION_ROADMAP.md) | Roadmap sequenziale `FA00`–`FA13` con criteri di accettazione, rischi e rollback |

---

## 5. Decisioni Richieste all'Utente Prima di Iniziare la Fase B (Riduzione)

1. **Snapshot/Commit pre-riduzione (`FA00`)**: autorizzi il consolidamento Git (tag/commit della baseline V1.2.1 + Direct RS485 completa di Arduino/SQLite/Export) prima di qualunque rimozione, così da garantire rollback immediato?
2. **Gate fisico Direct RS485 (`FA00` -> `FA03`)**: confermi che la rimozione di Arduino (`FA03`) deve attendere la prova fisica reale del convertitore DSD TECH USB-RS485 con FT702LT, oppure desideri eseguire prima le rimozioni indipendenti (SQLite/Export/Campaigns) o procedere interamente lato software?
3. **Retention LUT temporanea in RAM (`FA07`)**: preferisci **Ring Buffer FIFO da `2.000` righe** (default attuale, ~0,8 MB RAM, consigliato), **`5.000` righe** (~2 MB RAM), oppure **finestra temporale configurabile** (es. ultime `1 h` / `10.000` righe)?
4. **Esportazione report diagnostico JSON (`DiagnosticsPanel`)**: confermi di rimuovere anche il pulsante *"Esporta report diagnostico"* (mantenendo zero I/O di export su disco) oppure vuoi mantenerlo come solo strumento tecnico?
5. **Metadati operatore (`OperatorMetadataDialog`)**: poiché non esisterà più persistenza su disco né export, confermi la rimozione del pulsante *"Metadati..."* dal `MeasurementPanel`?
6. **File `tools/serial_simulator.py`**: desideri convertirlo in simulatore NMEA `$WIMWV` per porte COM virtuali (utile per testare Direct RS485 senza hardware) oppure rimuoverlo mantenendo solo il simulatore integrato nella GUI?

---

**STATO FINALE:** `AUDIT COMPLETE — AWAITING USER DECISIONS`
