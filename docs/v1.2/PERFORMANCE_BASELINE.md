# P00 — Performance Baseline V1.1 & Soglie di Accettazione V1.2

- **Baseline Commit**: `519c22c3a235e8fa2274a809a36ff576235ca011` (`Versione 1.1`, nessuna modifica V1.2 applicata)
- **Script riproducibile**: `benchmarks/v12_baseline.py`
- **Artefatti machine-readable**:
  - `benchmarks/results/p00_v11_baseline_60s.json` (Rep 1: 60 s idle + 60 s 5 Hz + 20 s recording + 10 s minimized)
  - `benchmarks/results/p00_v11_baseline_rep2.json` (Rep 2: metriche OS native Win32 Working Set, Private Memory, Handles, GDI/USER)

## 1. Ambiente di Misura

| Parametro | Valore Registrato |
|---|---|
| Sistema Operativo | `Windows-11-10.0.26300-SP0` (AMD64) |
| CPU | `Intel64 Family 6 Model 140 Stepping 1` — **8 CPU logiche** |
| Python | `3.14.0` (64-bit) |
| Librerie | `PySide6 6.12.1`, `PyQtGraph 0.14.0`, `NumPy 2.5.5`, `PySerial 3.5`, `SQLite 3.50.4` |
| Display / QPA Benchmark | `offscreen` (`1920 × 1080` DIP), Warm-up `2.0 s`, Simulatore `5.0 Hz`, LUT `Ts = 1.0 s` |
| Display Fisico Host | `1920 × 1080` fisico @ `125%` DPI OS (`1536 × 864` DIP) |

---

## 2. Risultati Baseline V1.1 (Misurati Prima di Qualsiasi Modifica V1.2)

| Scenario / Metrica | Rep 1 (60 s stabile) | Rep 2 (Win32 native) | Note |
|---|---:|---:|---|
| **Tempo avvio `MainWindow`** | `667.59 ms` | `333.44 ms` | Cold vs warm cache OS/Python |
| **CPU Idle Disconnesso (1-core / totale 8-core)** | **`17.18%` / `2.15%`** (`10.312 s` / `60.009 s`) | **`17.02%` / `2.13%`** (`1.703 s` / `10.005 s`) | Scarto < 0.16%: riproducibile |
| **CPU Minimizzata Idle (1-core / totale)** | **`19.68%` / `2.46%`** | **`14.96%` / `1.87%`** | Nessuna sospensione rendering |
| **CPU Simulazione 5 Hz Live (1-core / totale)** | **`28.57%` / `3.57%`** (`17.141 s` / `60.002 s`) | **`24.20%` / `3.02%`** | `5.00 Hz` effettivi, `0` dropped |
| **CPU Registrazione 5 Hz + Ts=1s (1-core / totale)** | **`43.81%` / `5.48%`** (`8.766 s` / `20.010 s`) | **`32.62%` / `4.08%`** | WAL attivo: `559.3 KB` → `0 KB` post-close |
| **CPU Minimizzata in Registrazione (1-core / totale)** | **`40.13%` / `5.02%`** | **`38.10%` / `4.76%`** | Rendering completo eseguito anche da minimizzata |
| **Jitter 5 Hz (scarto da 200 ms: med / P95 / max)** | `1.57 / 12.43 / 27.03 ms` | `3.42 / 8.88 / 13.36 ms` | Dipendente da timer OS Windows |
| **Latenza `_refresh_ui()` (media / P95 / max)** | `3.58 / 6.27 / 7.08 ms` | `6.11 / 7.23 / 14.32 ms` | Include dead-code O(N) in `AcquisitionBuffer` |
| **Resize intra-profilo (media / max)** | `60.63 / 80.15 ms` | `63.05 / 77.80 ms` | Con 336 `QWidget` |
| **Resize cross-profilo (media / max)** | `171.62 / 285.32 ms` | `168.14 / 270.21 ms` | Include repolish QSS |
| **Working Set OS (idle → finale / picco)** | — | **`117.14 → 122.58 MB`** (picco `142.15 MB`) | Win32 `GetProcessMemoryInfo` |
| **Private Memory OS (idle → finale)** | — | **`306.30 → 315.75 MB`** | Win32 `PrivateUsage` |
| **Python Heap (`tracemalloc` cur / peak)** | `0.834 / 5.687 MB` | `0.680 / 5.529 MB` | Include picco export 10k righe |
| **Thread / OS Handles / `QWidget`** | `2–3` / — / `336` | `2–3` / `265–267` / `336` | Costanti durante tutta la prova |
| **SQLite Write Throughput (10.000 righe LUT)** | **`12,699 rows/s`** (`0.787 s`, `2172 KB`) | **`12,125 rows/s`** (`0.825 s`) | Batch 200 righe, WAL NORMAL |
| **CSV Export Throughput (10.000 righe LUT)** | **`11,838 rows/s`** (`0.845 s`, `1469.5 KB`) | **`11,048 rows/s`** (`0.905 s`) | Streaming `iter_lookup_rows` |

---

## 3. Soglie Prestazionali di Accettazione V1.2 (Bloccate al Gate P00)

Le seguenti soglie sono definite **prima** dell'implementazione di P01–P12 e non saranno modificate retroattivamente:

| Metrica | Baseline V1.1 (Rep 1 60 s) | Soglia di Accettazione V1.2 | Motivazione |
|---|---:|---:|---|
| **CPU Idle Disconnesso (1-core / totale 8-core)** | `17.18%` / `2.15%` | **`<= 4.0%` 1-core (`<= 0.50%` totale)** | Riduzione > 75% tramite Zero-Work revision checks (P06) |
| **CPU Minimizzata Idle (1-core)** | `19.68%` | **`<= 2.5%` 1-core** | Sospensione rendering a finestra minimizzata (P05/P06) |
| **CPU Simulazione 5 Hz Live (1-core / totale)** | `28.57%` / `3.57%` | **`<= 14.0%` 1-core (`<= 1.75%` totale)** | Ring buffer NumPy + revision gating + cache bussola (P03/P05/P06) |
| **CPU Registrazione 5 Hz + Ts=1s (1-core / totale)** | `43.81%` / `5.48%` | **`<= 18.0%` 1-core (`<= 2.25%` totale)** | Eliminazione aggiornamenti ridondanti LUT/Stat/Diag + Zero-Work |
| **CPU Minimizzata in Registrazione 5 Hz (1-core)** | `40.13%` | **`<= 6.0%` 1-core** | Acquisizione + SQLite attivi, rendering GUI sospeso |
| **Crescita RAM Live (`AcquisitionBuffer` 1M inserimenti)** | N/A | **`<= 1.0 MB` crescita dopo warm-up** | Ring buffer NumPy a capacità fissa O(1) (P03) |
| **RAM Export Statistiche su 100k+ righe** | Crescita `O(N)` | **`<= 2.0 MB` picco `tracemalloc`** | Accumulatore streaming O(1) Welford/circolare (P04) |
| **Latenza `_refresh_ui()` in idle (no new data)** | `3.58–6.11 ms` | **`<= 0.50 ms` P95** | Short-circuit Zero-Work quando revision invariata (P06) |
| **Throughput SQLite Write (10k righe, `NORMAL`)** | `12,125–12,699 rows/s` | **`>= 10,000 rows/s`** | Nessuna regressione su persistenza batch (P04) |
| **Throughput CSV Streaming Export (10k righe)** | `11,048–11,838 rows/s` | **`>= 10,000 rows/s`** | Streaming con supporto cancellazione e snapshot coerente (P04) |
| **Leak Thread / Handle / `QWidget`** | `0` | **`0` crescita post-warm-up** | Stabilità 24/7 (P02/P10) |
| **Integrità dati / Perdite silenziose** | `0` | **`0` (non negoziabile)** | Gerarchia delle priorità Sezione 3 |

## 4. Stato Gate P00

- `AUDIT-01..12`: **PASS** (132/132 test preesistenti verificati, commit V1.1 `519c22c` pulito, baseline 60 s + Win32 native registrati, soglie bloccate).
- **Stato P00**: **VALIDATED** → Autorizzato il passaggio a **P01 — DAQ Acquisition Hardening**.
