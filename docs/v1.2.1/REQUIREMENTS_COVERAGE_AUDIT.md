# FT702LT WIND DAQ — C01 REPORT
## REQUIREMENTS TRACEABILITY & VALIDATION AUDIT (`REQUIREMENTS_COVERAGE_AUDIT.md`)

**Data**: 2026-12-04  
**Baseline Git verificata**: `0d7676f2bb85c5a220781d93628c9db00a7ef3cd` (`versione 1.2A`, working tree pulito)  
**Manifest non distruttivo**: [v12_baseline_manifest.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.2.1/v12_baseline_manifest.json) (71 file `.py`)  
**Stato Gate C01**: **VALIDATED**

---

## 1. Stato Iniziale & Verifica Coerenza Documentale (`TRACE-07`)

L'audit diretto dei sorgenti, della cronologia Git (`git diff 519c22c..0d7676f`), del Knowledge Graph (`graphify-out/GRAPH_REPORT.md`: `1582 nodi · 4785 archi · 82 community · 0 cicli`) e dei file JSON originali dei benchmark ha individuato **4 incongruenze documentali nella chiusura V1.2**, ora corrette e registrate con precisione:

1. **Discrepanza `tracemalloc` peak V1.1**: i riepiloghi testuali V1.2 riportavano `15.51 MB → 5.79 MB`, ma i file JSON originali ([p00_v11_baseline_60s.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p00_v11_baseline_60s.json) e [p00_v11_baseline_rep2.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p00_v11_baseline_rep2.json)) registrano in realtà `final_tracemalloc_mb.peak = 5.687 MB` (Rep 1) e `5.529 MB` (Rep 2) rispetto a `5.793 MB` in V1.2 ([p10_v12_after_60s_final.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/p10_v12_after_60s_final.json)). Il Working Set Windows è realmente diminuito da `142.15 MB` a `127.06 MB` (`-15.09 MB`), mentre il picco Python `tracemalloc` è rimasto stabile (~`5.7–5.8 MB`).
2. **Discrepanza mediana latenza GUI V1.1**: il valore reale nel JSON `p00_v11_baseline_60s.json` è `3.031 ms` (non `~3.4 ms`); in V1.2 è `0.229 ms` (`13.2× ↓`).
3. **Normalizzazione CPU**: confermata `logical_cpus = 8` in tutti i file JSON (`cpu_pct_total_system = cpu_pct_single_core / 8`).
4. **Matrice di tracciabilità e Roadmap V1.2 incomplete**: `docs/v1.2/REQUIREMENTS_TRACEABILITY.md` conteneva solo `P00` (12 righe) e `docs/v1.2/MASTER_ROADMAP.md` segnava ancora `TODO` per `P01`–`P12`. Entrambi i documenti sono stati aggiornati integralmente in questa fase C01.

---

## 2. Audit delle Modifiche ai Test V1.1 e V1.2 (`TRACE-05`, `TRACE-06`)

Verifica eseguita con `git diff 519c22c --stat -- tests/` e scansione regex `skip|xfail` su `tests/*.py`:

- **Modifiche ai 14 file di test V1.1 preesistenti (`132` test)**: **0 righe modificate** (nessuna asserzione eliminata, nessuna tolleranza ampliata, nessun test semplificato).
- **Decoratori `skip` / `xfail` nell'intera suite `tests/`**: **0 occorrenze** (le occorrenze testuali di `skip` corrispondono esclusivamente ai contatori Zero-Work `skipped_updates` e `gui_skipped_ticks`).
- **Nuovi file di test V1.2 aggiunti**: 4 file (`1057` righe, `23` funzioni test) che esercitano direttamente i percorsi produttivi (`SimulatedDataSource`, `AcquisitionController`, `AcquisitionBuffer`, `SessionStorage`, `exporter`, `WindSpeedPlotWidget`, `WindCompassWidget`, `LookupTableModel`, `MainWindow`, `ReconnectManager`, `CampaignManager`, `health_report`).
- **Criticità di copertura rilevate sui test V1.2**:
  1. `test_p03_ring_buffer_bounded_memory_1m_insertions` scrive direttamente negli array interni `_rx_ns/_speed/_direction` per velocizzare il loop 1M invece di esercitare `append()` (in C05 aggiungeremo anche verifica del percorso `append()` + 10M inserimenti e accessi concorrenti).
  2. Mancano ancora test automatici di crash cross-process **reali** (`subprocess` terminato forzatamente con `kill()`), fault injection SQLite (`SQLITE_FULL`, database bloccato, writer rallentato), e volumi dati nominali reali da 24 ore (`432k` raw / `86.4k` LUT) e 7 giorni (`3.024M` raw / `604.8k` LUT).
  3. `CampaignManager` è testato isolatamente ma non è ancora collegato operativamente ai flussi di `AcquisitionController` / `SessionManager` (da completare in C11).
  4. `ReconnectManager` è istanziato in `AcquisitionController`, ma la macchina a stati di tentativo di riconnessione in `_dispatch_loop` / callback porta COM va consolidata e testata end-to-end (C08/C11).

---

## 3. Inventario & Copertura Requisiti P00 – P12 (`TRACE-01` .. `TRACE-04`, `TRACE-08`)

La matrice riga-per-riga completa è mantenuta in [docs/v1.2/REQUIREMENTS_TRACEABILITY.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.2/REQUIREMENTS_TRACEABILITY.md).

| Fase | Dominio | Famiglie Requisiti | Coperti (PASS) | Parziali (C03–C12) | Non Verificati (`NOT RUN`) | Bloccati (`BLOCKED`) | Azione Pianificata V1.2.1 |
|---|---|---|---:|---:|---:|---:|---|
| **P00** | Audit & Baseline | `AUDIT-01..12` | 12 | 0 | 0 | 0 | Chiuso (discrepanza `tracemalloc` corretta in C01) |
| **P01** | DAQ Acquisition | `DAQ-01..30` | 24 | 3 | 1 (`DAQ-28` C++) | 2 (`DAQ-29..30` HW) | C06 (firmware), C07 (C++ & LUT/dedup) |
| **P02** | Concurrency | `EXEC-01..17` | 15 | 2 | 0 | 0 | C05 (lifecycle 100× + risorse native) |
| **P03** | Buffer & Memory | `BUF-01..19` | 16 | 3 | 0 | 0 | C05 (10M ring buffer, concurrency, budget) |
| **P04** | Persistence & Export | `STORE-01..30` | 22 | 8 | 0 | 0 | C08 (crash `kill()`, fault injection, WAL lock) |
| **P05** | Rendering | `RENDER-01..23` | 19 | 4 | 0 | 0 | C03–C04 (profiling + ottimizzazione rec visibile) |
| **P06** | Zero-Work | `ZERO-01..15` | 13 | 2 | 0 | 0 | C03–C04 (riduzione CPU registrazione visibile) |
| **P07** | Reliability & Recovery | `REL-01..24` | 14 | 5 | 0 | 5 (`REL-13..17` HW) | C08 & C11 (fault injection + reconnect loop) |
| **P08** | Health Monitor | `HEALTH-01..16` | 14 | 2 | 0 | 0 | C11 (overhead monitor & accuratezza completa) |
| **P09** | Campaign Mgmt | `CAMP-01..22` | 16 | 6 | 0 | 0 | C11 (integrazione flusso applicativo) |
| **P10** | Endurance & Scale | `SYS-*`, `SCALE-*`, `SOAK-*` | 6 | 4 | 5 (1h–7d endurance) | 0 | C09 (volumi 24h/7d) + C10 (10m real-time soak) |
| **P11** | HW & Metrology | `HW-01..07`, `MET-01..05` | 0 | 0 | 2 (`MET-04..05`) | 10 (`HW-01..07`, `MET-01..03`) | Resta `BLOCKED` senza sensore fisico |
| **P12** | Windows Release | `RELEASE-01..13` | 2 | 0 | 7 (clean Win VM) | 4 (PyInstaller assente) | C12 (audit packaging + code quality) |

---

## 4. Rischi Residui e Decisione Gate C01

- **Rischi individuati prima di iniziare le ottimizzazioni**:
  1. CPU registrazione visibile (`27.89%` 1-core vs `9.19%` live) richiede profiling differenziale controllato (C03) prima di qualunque intervento (C04).
  2. Mancanza di test reali di crash cross-process (`subprocess.kill`) e fault SQLite (C08).
  3. Mancanza di test a volume dati reale 24h / 7d (C09) e soak reale ≥ 10 min (C10).
  4. `CampaignManager` e `ReconnectManager` da verificare nell'integrazione end-to-end (C11).
- **Esito Gate C01**: **VALIDATED** — Si procede al **Gate C02 (Regressione completa `pytest -v` e Baseline V1.2.1 BEFORE)**.
