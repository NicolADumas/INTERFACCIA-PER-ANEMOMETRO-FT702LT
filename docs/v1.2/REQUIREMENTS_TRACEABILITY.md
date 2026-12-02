# FT702LT Wind DAQ V1.2 — Requirements Traceability Matrix

| Requirement ID | Modulo | Test ID | File Test | Metodo / Verifica | Esito | Evidenza |
|---|---|---|---|---|---|---|
| P00-AUDIT-01 | P00 | AUDIT-01 | `docs/v1.2/ARCHITECTURAL_AUDIT.md` | Audit 22 sottosistemi + Graphify | **PASS** | Mappatura completa V1.1 `519c22c` |
| P00-AUDIT-02 | P00 | AUDIT-02 | `docs/v1.2/ARCHITECTURAL_AUDIT.md` | Mappatura thread, timer, lock, code | **PASS** | 4 thread + 2 timer censiti |
| P00-AUDIT-03 | P00 | AUDIT-03 | `docs/v1.2/ARCHITECTURAL_AUDIT.md` | Identificazione risorse senza limite | **PASS** | 3 criticità individuate (WAL, export stats, OneDrive) |
| P00-AUDIT-04 | P00 | AUDIT-04 | AST + Graphify | Verifica separazione GUI/DAQ e 0 cicli | **PASS** | 47 moduli, 0 cicli, 0 import DAQ→GUI |
| P00-AUDIT-05 | P00 | AUDIT-05 | `docs/v1.2/ARCHITECTURAL_AUDIT.md` | Audit percorsi di errore | **PASS** | Timeout, overflow, storage error, reset documentati |
| P00-AUDIT-06 | P00 | AUDIT-06 | `benchmarks/v12_baseline.py` | Baseline CPU 60 s + Rep2 | **PASS** | `p00_v11_baseline_60s.json` (`17.18%` idle, `28.57%` 5 Hz) |
| P00-AUDIT-07 | P00 | AUDIT-07 | `benchmarks/v12_baseline.py` | Baseline RAM Win32 Working Set + Private + tracemalloc | **PASS** | `117.1 MB` WS, `306.3 MB` Private, `0.49 MB` Python |
| P00-AUDIT-08 | P00 | AUDIT-08 | `benchmarks/v12_baseline.py` | Baseline latenza GUI & jitter 5 Hz | **PASS** | Jitter med `1.57 ms`, GUI med `3.03 ms` |
| P00-AUDIT-09 | P00 | AUDIT-09 | `benchmarks/v12_baseline.py` | Baseline storage 10k righe & export | **PASS** | `12,699 rows/s` write, `11,838 rows/s` CSV |
| P00-AUDIT-10 | P00 | AUDIT-10 | `benchmarks/v12_baseline.py` | Riproducibilità multi-run | **PASS** | Idle `17.18%` vs `17.02%` (< 0.16% scarto) |
| P00-AUDIT-11 | P00 | AUDIT-11 | `pytest` (intera suite) | 132 test preesistenti V1.1 | **PASS** | `132 / 132 PASS` |
| P00-AUDIT-12 | P00 | AUDIT-12 | `git rev-parse HEAD` / `git status` | Verifica commit V1.1 pulito | **PASS** | `519c22c3a235e8fa2274a809a36ff576235ca011` |
