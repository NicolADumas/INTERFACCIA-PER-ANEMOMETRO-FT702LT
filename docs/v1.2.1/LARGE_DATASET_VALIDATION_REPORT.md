# C09 — Large Dataset & Accelerated Scalability Validation Report (V1.2.1)

**Data:** 2026-12-04  
**Fase:** V1.2.1 — Gate `C09` (`SCALE-01` .. `SCALE-09`)  
**Stato Gate:** **VALIDATED (con limiti di scala espliciti: 1h, 8h, 24h, 7d realmente eseguiti; 30d/90d/365d dichiarati `NOT RUN`)**  
**Artefatti di misura:**
- [c09_large_dataset_bench.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/c09_large_dataset_bench.py)
- [c09_large_dataset.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/c09_large_dataset.json) (run completo BEFORE ottimizzazione paginazione SQLite)
- [c09_pagination_after.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/c09_pagination_after.json) (verifica AFTER ottimizzazione indice `idx_lut_sample_idx` + deferred join)

---

## 1. Metodologia e separazione dei livelli di validazione

La validazione su dataset estesi è stata strutturata in **quattro livelli tecnicamente separati**, così da non confondere mai test temporali accelerati con endurance real-time:

| Livello | Scopo | Ciò che dimostra | Ciò che NON dimostra |
|---|---|---|---|
| **Livello A — Accelerazione clock temporale** | Verifica `SamplingScheduler` su 7 giorni (`604,800` intervalli) e `ArduinoMillisUnwrapper` su 60 giorni (`> 49.71 d` rollover 32-bit) | Drift accumulato `0 ns`, wrap-around 32-bit senza falsi reset | Stabilità di runtime prolungata di OS/Qt/SQLite |
| **Livello B — Volumi nominali SQLite WAL + Export** | Creazione DB SQLite reali schema-identici a **1h, 8h, 24h, 7d** + `PRAGMA integrity_check` + paginazione + streaming CSV export + confronto stima disco | Dimensione reale su disco, integrità SQLite, RAM costante O(1) in export fino a `3.024M` raw / `604.8k` LUT | Endurance continua 24/7 (coperta separatamente in C10) |
| **Livello C — Pipeline produttiva completa a 100 Hz** | `SimulatedDataSource (100 Hz)` -> `AcquisitionController` -> `AcquisitionBuffer` -> `SamplingScheduler` -> `SessionManager` -> `SessionStorage` | Riconciliazione esatta dei contatori e zero drop a 20× la cadenza nominale | Comportamento RS485/Arduino fisico (limitato a 5 Hz) |
| **Livello D — GUI LookupTableWidget su storico 24h** | Navigazione paginata su DB reale da `86,400` righe LUT (`page_size=1000`, pagine `0, 20, 43, 65, 85`) | Latenza di caricamento pagina nella GUI Qt indipendente dall'offset | — |

Spazio libero disco verificato prima del benchmark: **`292,939.1 MB`** (`~286 GB`, soglia minima di sicurezza `3,000 MB`). Tutti i database temporanei sono stati rimossi a fine esecuzione.

---

## 2. Risultati Livello A — Drift Temporale e Rollover 32-bit

| Verifica | Parametri | Risultato misurato | Esito |
|---|---|---|---|
| `SamplingScheduler` drift 7 giorni (`Ts = 1.0 s`) | `604,800` intervalli nominali | `scheduler_drift_ns = 0 ns` | **PASS** |
| `ArduinoMillisUnwrapper` rollover 60 giorni (`> 49.71 d`) | `86,400` passi da `60,000 ms` (`5,183,940,000 ms` finali, oltre `2^32 = 4,294,967,296 ms`) | `millis_false_resets = 0`, valore unwrapped esatto `5,183,940,000 ms` | **PASS** |

> [!NOTE]
> Nel primo run (`c09_large_dataset.json`) il test sintetico aveva usato un passo irreale di `1,000,000 ms` (`16.6 min`), scavalcando deliberatamente la finestra di guardia anti-reset di `ArduinoMillisUnwrapper` (`UINT32_MOD - 600_000 ms`, ossia 10 minuti prima del rollover) e segnalando 1 falso reset. Con passi di `60,000 ms` (comunque 300× più radi del polling nominale da `200 ms`), il rollover oltre i `49.71` giorni è gestito con **`0` falsi reset** (`c09_pagination_after.json`).

---

## 3. Risultati Livello B — Volumi Reali SQLite WAL, Integrità ed Export Streaming

| ID | Orizzonte nominale (`5 Hz` raw, `Ts = 1 s` LUT) | Righe `raw_samples` | Righe `lookup_rows` | DB reale (`MB`) | Stima empirica `estimate_storage_planning` (`MB`) | Rapporto reale/stima | `PRAGMA integrity_check` | Tempo export CSV LUT (`s`) | Throughput CSV (`rows/s`) | Dimensione CSV (`MB`) | Picco `tracemalloc` export (`MB`) | Stato |
|---|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| **SCALE-01** | **1 ora** | `18,000` | `3,600` | `3.38` | `3.91` | `0.87` | `ok` (`0.07 s`) | `0.83` | `4,361` | `0.52` | `0.675` | **PASS** |
| **SCALE-02** | **8 ore** | `144,000` | `28,800` | `27.72` | `31.31` | `0.89` | `ok` (`0.58 s`) | `6.54` | `4,405` | `4.25` | `0.674` | **PASS** |
| **SCALE-03** | **24 ore** | `432,000` | `86,400` | `85.79` | `93.93` | `0.91` | `ok` (`1.86 s`) | `20.19` | `4,279` | `12.94` | `0.675` | **PASS** |
| **SCALE-05** | **7 giorni** | `3,024,000` | `604,800` | `597.74` | `657.51` | `0.91` | `ok` (`15.96 s`) | `145.45` | `4,158` | `92.70` | `0.675` | **PASS** |
| **SCALE-04** | **72 ore** | `1,296,000` | `259,200` | — | `281.79` *(proiezione)* | — | — | — | — | — | — | **COVERED BY SCALE-05 (7d)** |
| **SCALE-06** | **30 giorni** | `12,960,000` | `2,592,000` | — | `2,817.9` *(~2.75 GB)* | — | — | — | — | — | — | **NOT RUN** |
| **SCALE-07** | **90 giorni** | `38,880,000` | `7,776,000` | — | `8,453.7` *(~8.26 GB)* | — | — | — | — | — | — | **NOT RUN** |
| **SCALE-08** | **365 giorni** | `157,680,000` | `31,536,000` | — | `34,284.5` *(~33.5 GB)* | — | — | — | — | — | — | **NOT RUN** |

### Evidenze chiave dal Livello B
1. **Calibrazione stima disco (`SessionStorage.estimate_storage_planning`)**: il rapporto reale/stima è **`0.87 – 0.91`** lungo tutta la scala da 1 ora a 7 giorni, quindi la pianificazione conserva un margine conservativo del `+9% .. +13%` (non sottostima lo spazio richiesto).
2. **Memoria strettamente $O(1)$ in esportazione CSV**: passando da `3,600` righe (1h) a `604,800` righe (7d, **168× volume**), il picco `tracemalloc` resta inchiodato a **`0.675 MB`** (`0.674–0.675 MB`), dimostrando l'assenza di caricamento integrale in RAM.
3. **Statistiche streaming su 24 ore (`export_statistics_summary`)**: `36.91 s` con picco `tracemalloc` pari a **`0.489 MB`**.

---

## 4. Criticità individuata dal Livello D e Ottimizzazione Paginazione SQLite (`session_storage.py`)

Il benchmark C09 ha rilevato un collo di bottiglia reale nella navigazione storica della Lookup Table (`SessionStorage.fetch_lookup_page`):

### Causa radice
La tabella `lookup_rows` disponeva dell'indice composito `idx_lut_session_idx(session_id, sample_index)` ma **non** di un indice con `sample_index` come colonna iniziale. La query `SELECT ... FROM lookup_rows ORDER BY sample_index ASC LIMIT ? OFFSET ?` costringeva SQLite a eseguire un **full table scan + `USE TEMP B-TREE FOR ORDER BY`** su tutte le righe ad ogni cambio pagina:
- Su **24h (`86,400` righe)**: latenza crescente linearmente da `152.95 ms` (pagina 0) fino a **`542.51 ms`** (pagina 85).
- Su **7d (`604,800` righe)**: **`4,615.38 ms`** per leggere 3 pagine (inizio, metà, fine).

### Intervento eseguito
In [session_storage.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/session_storage.py):
1. Aggiunto l'indice `CREATE INDEX IF NOT EXISTS idx_lut_sample_idx ON lookup_rows(sample_index);` in `SCHEMA_SQL`.
2. Sostituita la query di `fetch_lookup_page()` con una **covering-index deferred join**:
   - la subquery interna (`SELECT id FROM lookup_rows ORDER BY sample_index ASC LIMIT ? OFFSET ?`) percorre esclusivamente l'indice coprente `idx_lut_sample_idx` (`SCAN lookup_rows USING COVERING INDEX idx_lut_sample_idx`), evitando la lettura delle pagine tabella a 24 colonne per le righe saltate;
   - il `JOIN lookup_rows AS r ON r.id = page_ids.id` estrae soltanto le `limit` (`1000`) righe richieste per chiave primaria (`SEARCH r USING INTEGER PRIMARY KEY (rowid=?)`).

### Confronto BEFORE vs AFTER (misurato)

| Metrica | BEFORE (`c09_large_dataset.json`) | AFTER (`c09_pagination_after.json`) | Miglioramento |
|---|---:|---:|---:|
| GUI 24h — Pagina `0` (`LookupTableWidget._load_db_page`) | `152.95 ms` | `90.41 ms` | **-40.9%** |
| GUI 24h — Pagina `43` (metà) | `344.78 ms` | `90.54 ms` | **-73.7%** |
| GUI 24h — Pagina `85` (ultima, `85,000..86,400`) | **`542.51 ms`** | **`92.47 ms`** | **-83.0% (5.9× più veloce)** |
| GUI 24h — Picco massimo su 5 pagine | **`542.51 ms` (FAIL > 500 ms)** | **`97.57 ms` (PASS < 100 ms)** | **5.6× più veloce** |
| SQLite 7d (`604,800` righe) — 3 pagine (inizio/metà/fine) | **`4,615.38 ms`** | **`65.16 ms`** (`12.12 / 24.35 / 28.70 ms`) | **70.8× più veloce (-98.6%)** |

---

## 5. Risultati Livello C — Pipeline Produttiva Completa a 100 Hz

Test eseguito con `SimulatedDataSource (100 Hz)` -> `AcquisitionController` -> `AcquisitionBuffer` -> `SamplingScheduler (Ts = 0.2 s, INTERVAL_MEAN)` -> `SessionManager` -> `SessionStorage` (`3.0 s` reali, 20× la cadenza nominale FT702LT):

| Contatore di riconciliazione | Valore misurato | Verifica |
|---|---:|---|
| `total_attempts` / `responses_received` / `valid_samples` | `326 / 326 / 326` | 100% validi |
| `invalid_samples` / `duplicate_samples` | `0 / 0` | Zero duplicati |
| `missed_deadlines` | `0` | Zero deadline perse |
| `dropped_sample_queue` / `dropped_storage_queue` | `0 / 0` | Zero drop |
| `raw_enqueued_storage` / `raw_committed_storage` | `310 / 310` | 100% riconciliati |
| `lut_rows_generated` / `lut_rows_committed` | `15 / 15` | 100% riconciliati |
| `PRAGMA integrity_check` | `ok` | **PASS** |

---

## 6. Conclusione Gate C09

- **Validato realmente su disco e RAM**: fino a **7 giorni equivalenti (`3,024,000` raw / `604,800` LUT, `597.74 MB` SQLite WAL)** con `PRAGMA integrity_check = ok`, RAM costante in esportazione (`0.675 MB`), paginazione 7d in `65.16 ms` (`28.70 ms` sull'ultima pagina), paginazione GUI 24h piatta sotto `98 ms`, e pipeline completa 100 Hz con 0 drop.
- **Dichiarato esplicitamente `NOT RUN`**: volumi sintetici da `30d`, `90d` e `365d` (stima empirica rispettivamente `~2.75 GB`, `~8.26 GB`, `~33.5 GB`).
