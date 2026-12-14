# 03 — Audit Memoria RAM-Only e Prestazioni (V1.3.1)

## 1. Limiti Strutturali di Memoria (Bounded RAM)

| Componente | Struttura | Limite Fisso | Comportamento a Saturazione |
|---|---|---|---|
| `AcquisitionBuffer` (grafici live) | 4 array NumPy preallocati | `12.000` campioni | Sovrascrittura circolare `O(1)` (`≤ 1 MB` su `10M` inserimenti) |
| `MeasurementPeriodManager` (LUT) | `collections.deque(maxlen=2000)` | `2.000` righe | Eviction FIFO automatica; statistiche cumulative preservate sull'intero periodo |
| `OnlineWindStatistics` (`RAW` & `LUT`) | Scalari Welford / `sin,cos` / `u,v` | `O(1)` | Costante per qualsiasi durata |
| `_event_queue` | `queue.Queue(maxsize=2048)` | `2.048` eventi | Segnala `SAMPLE_QUEUE_OVERFLOW` e arresta il periodo (`INTERRUPTED`) |
| `FT702LTStreamFramingBuffer` | `bytearray` limitato | `4.096` byte | Scarto rumore `LINE_TOO_LONG` e risincronizzazione su `$` |
| `DiagnosticsPanel` (eventi seriali) | `QPlainTextEdit` | `150` righe | Scarto automatico righe più vecchie; zero salvataggio su disco |
| Persistenza dati sperimentali su disco | **Nessuna** | `0` byte | Nessun DB SQLite, nessun CSV, nessun log su file |

---

## 2. Benchmark V1.3.1 Uncontended (`benchmarks/results/v131_benchmark.json`)

**Condizioni:** Windows 11 (`10.0.26300`), Python `3.14.0`, 8 CPU logiche, Qt `offscreen`, durata `30 s` per scenario, mock seriale deterministico Direct RS485 `5,0 Hz`, `stray_disk_files = []`.

| Scenario (30 s) | CPU 1-Core | CPU Totale | Thread | Handle | Working Set | Private Δ | Campioni / LUT | Drops | Queue HWM |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| Idle disconnesso | **0,42%** | **0,05%** | 2 | 266 | 118,41 MB | **0,00 MB** | `0 / 0` | 0 | 0 |
| Live Direct RS485 mock `5 Hz` | **6,82%** | **0,85%** | 3 | 269 | 118,72 MB | `-0,11 MB` | `158` cumulativi (`~8` warm-up + `150`) | 0 | 0 |
| Misurazione attiva RAM `5 Hz`, `Ts=1 s` | **11,41%** | **1,43%** | 3 | 269 | 119,10 MB | **0,00 MB** | **`150` RAW / `30` LUT** (media `8,800 m/s`) | 0 | 0 |

---

## 3. Soak Test Software Continuo `10 min` (`benchmarks/results/v13_soak_10m.json`)

Eseguito sulla medesima pipeline Direct RS485 RAM-only (`600,01 s` reali @ `5,0 Hz` + `Ts = 1 s`, GUI visibile `1920×1080`):
- **CPU media:** `9,44%` single-core / `1,18%` totale.
- **Risorse:** `3 → 3` thread, `269 → 259` handle (costanti negli ultimi `7,5 min`), Working Set finale `64,48 MB`, Private Memory `+1,45 MB` (piatta negli ultimi `5,5 min`).
- **Integrità:** `3.011 / 3.011` risposte valide, `0` drop, `queue_hwm = 1`, `602` righe LUT, media RAW `8,798 m/s` vs LUT `8,799 m/s` (teorico `8,800 m/s`), **`0` file su disco**.
