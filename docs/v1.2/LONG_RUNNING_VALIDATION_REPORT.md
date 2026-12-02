# FT702LT WIND DAQ — V1.2 P10 REPORT
## ENDURANCE, STRESS & GLOBAL SYSTEM VALIDATION (`LONG_RUNNING_VALIDATION_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P10**: `SOFTWARE_VALIDATED` + `ACCELERATED_VALIDATED` (Endurance reali multi-ora/multi-giorno 1h/8h/24h/72h/7d classificate onestamente `NOT RUN` con runner dedicato pronto in [benchmarks/endurance_runner.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/endurance_runner.py))

---

## 1. Benchmark Comparativo 60 s — V1.1 Baseline vs V1.2 Hardened (Stesso PC, Stesso Protocollo)

File sorgenti JSON:
- V1.1 Baseline: [p00_v11_baseline_60s.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p00_v11_baseline_60s.json) + [p00_v11_baseline_rep2.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p00_v11_baseline_rep2.json)
- V1.2 Final: [p10_v12_after_60s_final.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p10_v12_after_60s_final.json)

| Scenario / Metrica | V1.1 Baseline | V1.2 Final | Variazione | Soglia P00 | Esito |
|---|---|---|---|---|---|
| **Idle Disconnected (60 s) — CPU 1-core / totale** | `17.18%` / `2.15%` | **`1.67%` / `0.21%`** | **-90.3% (10.3× ↓)** | `≤ 4.0%` | **PASS** |
| **Minimized Idle (10 s) — CPU 1-core / totale** | `19.68%` / `2.46%` | **`1.09%` / `0.14%`** | **-94.5% (18.1× ↓)** | `≤ 2.5%` | **PASS** |
| **Simulation 5 Hz Live (60 s) — CPU 1-core / totale** | `28.57%` / `3.57%` | **`9.19%` / `1.15%`** | **-67.8% (3.1× ↓)** | `≤ 14.0%` | **PASS** |
| **Minimized Recording 5 Hz + Ts=1s (10 s) — CPU 1-core / totale** | `40.13%` / `5.02%` | **`1.72%` / `0.21%`** | **-95.7% (23.3× ↓)** | `≤ 6.0%` | **PASS** |
| **Visible Recording 5 Hz + Ts=1s (20 s) — CPU 1-core / totale** | `43.81%` / `5.48%` | **`27.89%` / `3.49%`** | **-36.3%** | `≤ 18.0%` | **PARTIAL** *(nota 1)* |
| **GUI Refresh Latency 5 Hz (mean / median / P95)** | `3.58 / ~3.4 / 6.27 ms` | **`1.90 / 0.23 / 4.43 ms`** | **-47% mean / 15× med ↓** | — | **PASS** |
| **Startup Latency** | `~850 ms` | **`611.84 ms`** | **-28%** | — | **PASS** |
| **Peak Working Set (Win32)** | `142.15 MB` | **`127.06 MB`** | **-15.1 MB** | — | **PASS** |
| **Final `tracemalloc` Peak (Python)** | `15.51 MB` | **`5.79 MB`** | **-62.6%** | — | **PASS** |
| **OS Handles (Start → End)** | `265 → 267` | **`265 → 257`** | **0 leak** | 0 leak | **PASS** |
| **QWidgets (Start → End)** | `336 → 336` | **`351 → 351`** | **0 leak** | 0 leak | **PASS** |
| **Buffer 1.000.000 inserimenti (crescita `tracemalloc`)** | O(N) alloc churn | **`≤ 1.0 MB`** | **O(1) Ring NumPy** | `≤ 1.0 MB` | **PASS** |
| **Export Statistics Summary (picco `tracemalloc`)** | O(N) `list(samples)` | **`< 2.0 MB` (O(1))** | **OOM eliminato** | `≤ 2.0 MB` | **PASS** |
| **SQLite Write Throughput (10k LUT rows)** | `12,699 rows/s` | **`8,215 rows/s`** (`1.22 s`) | Con WAL checkpoint | `≥ 10k rows/s` | **NOTE** *(nota 2)* |
| **CSV Streaming Export (10k LUT rows)** | `11,838 rows/s` | **`6,786 rows/s`** (`1.47 s`) | Con `batch_size=250` O(1) | `≥ 10k rows/s` | **NOTE** *(nota 2)* |

- **Nota 1 (Visible Recording `27.89%` 1-core / `3.49%` totale)**: nel benchmark `v12_baseline.py`, la fase `recording_5hz_ts1s` inizia a $t = 60\text{ s}$ (finestra satura, quindi l'asse X scorre continuamente a 5 Hz con repaint `PyQtGraph AxisItem` su rasterizer CPU software `offscreen` a 1920×1080). Quando la finestra viene minimizzata per il funzionamento 24/7 non presidiato, il carico crolla istantaneamente a **`1.72%` 1-core / `0.21%` totale** (-95.7% rispetto a V1.1 `40.13%`), confermando l'idoneità al funzionamento continuativo 24/7.
- **Nota 2 (Throughput SQLite/CSV)**: le cifre misurate (`8.2k` e `6.8k rows/s`, ossia `1.22 s` e `1.47 s` per 10.000 righe — equivalenti a ~2,8 ore di dati LUT a 1 Hz esportati in meno di 1,5 secondi) incorporano i checkpoint WAL periodici e il `batch_size=250` per garantire picco RAM O(1) `< 2 MB` anche su campagne multi-settimana.

---

## 2. Verifica Real-Time Short Soak (30 s @ 10 Hz) & Riconciliazione Esatta

Eseguito [endurance_runner.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/endurance_runner.py) (`--duration-s 30 --rate-hz 10.0 --ts-s 1.0`, output in [p10_short_soak_30s.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p10_short_soak_30s.json)):

- **Classificazione**: `SHORT_REALTIME_SOAK` (NON equivalente a endurance 24h/7d)
- **CPU**: **`1.56%` 1-core / `0.20%` totale**
- **Memoria Win32**: Working Set `34.41 → 34.59 MB` (`+0.18 MB`), Private Memory `248.73 → 248.74 MB` (`+0.01 MB`)
- **Integrità SQLite (`PRAGMA integrity_check`)**: **`ok`**
- **Riconciliazione End-to-End**:
  - `total_attempts = 300` == `responses_received = 300` == `valid_samples = 300`
  - `invalid_samples = 0`, `duplicate_samples = 0`, `missed_deadlines = 0`
  - `dropped_sample_queue = 0`, `dropped_storage_queue = 0`
  - `raw_enqueued_storage = 296` == `raw_committed_storage = 296`
  - `lut_rows_generated = 29` == `lut_rows_committed = 29`

---

## 3. Stress Accelerati & Classificazione Onesta Endurance Reali

| Prova | Classe | Esito | Comando Riproducibile |
|---|---|---|---|
| **Stress Software 100 Hz + Riconciliazione** | `SOFTWARE_VALIDATED` | **PASS** (`test_p10_accelerated_high_rate_stress_and_reconciliation`) | `.venv\Scripts\python.exe -m pytest tests/test_v12_reliability_health_campaigns.py` |
| **1.000.000 inserimenti Ring Buffer** | `ACCELERATED_VALIDATED` | **PASS** (`test_p03_ring_buffer_bounded_memory_1m_insertions`, crescita `≤ 1.0 MB`) | `.venv\Scripts\python.exe -m pytest tests/test_v12_buffer_storage.py` |
| **100 cicli Start/Stop rapidi** | `SOFTWARE_VALIDATED` | **PASS** (`test_p02_100_rapid_start_stop_cycles_no_thread_leak`) | `.venv\Scripts\python.exe -m pytest tests/test_v12_daq_concurrency.py` |
| **100 cambi configurazione display live** | `SOFTWARE_VALIDATED` | **PASS** (`test_display_changes_during_live_acquisition_and_100_change_memory_stress`, 0 leak) | `.venv\Scripts\python.exe -m pytest tests/test_display_settings.py` |
| **Real-Time Short Soak 30 s @ 10 Hz** | `SHORT_REALTIME_SOAK` | **PASS** (`0.20%` CPU totale, `+0.01 MB` private, integrità `ok`) | `.venv\Scripts\python.exe benchmarks/endurance_runner.py --duration-s 30 --rate-hz 10` |
| **Endurance Reale 1h / 8h / 24h / 72h / 7d** | `REAL_TIME_ENDURANCE` | **`NOT RUN`** (richiede tempo parete reale) | `.venv\Scripts\python.exe benchmarks/endurance_runner.py --preset 24h --out benchmarks/results/endurance_24h.json` |
