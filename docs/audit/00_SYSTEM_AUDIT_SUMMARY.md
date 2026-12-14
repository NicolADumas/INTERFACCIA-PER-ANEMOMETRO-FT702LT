# Audit Stato dell'Arte — FT702LT Wind DAQ (V1.3.1)

**Data audit:** 2026-12-14
**Versione attuale:** `1.3.1` — *Single Hardware Source — University Edition*
**Branch Git:** `v1.3-university-edition`
**Baseline storica preservata in Git:** tag `v1.2.1-pre-v1.3-baseline` (commit `eacc2c9` su `main`)
**Stato documentale:** **`DOCUMENTATION COMPLETE — SYNCHRONIZED WITH CURRENT CODEBASE`**
**Stato progetto:** **`V1.3.1 — SOFTWARE COMPLETE — HARDWARE VALIDATION PENDING`**

---

## 1. Indice dell'Audit (`docs/audit/`)

| Documento | Contenuto |
|---|---|
| `00_SYSTEM_AUDIT_SUMMARY.md` | Sintesi esecutiva, confronto quantitativo V1.2.1 → V1.3 → V1.3.1, perimetro attivo vs eliminato |
| `01_REPOSITORY_AND_ARCHITECTURE_AUDIT.md` | Inventario esatto dei 40 moduli Python, 3 thread, 1 coda, 0 cicli di importazione, Graphify |
| `02_SCIENTIFIC_AND_PROTOCOL_AUDIT.md` | Protocollo Direct USB-RS485 (`$WIMWV`/`$WVWVP`, `CUE`/`CUD`, XOR), calma (`<= 0.0 m/s`), `(t_(n-1), t_n]`, `SNAPSHOT` |
| `03_MEMORY_AND_PERFORMANCE_AUDIT.md` | Garanzie RAM-only (FIFO 2.000 righe, 0 file su disco), benchmark V1.3.1 (30 s) e soak 10 minuti |
| `04_GUI_AND_RESPONSIVE_AUDIT.md` | Interfaccia V1.3.1 senza simulazione, comportamento senza sensore, diagnostica essenziale a 12 campi |
| `05_TEST_AND_HARDWARE_GATE_AUDIT.md` | Tracciabilità esatta dei `169/169` test Pytest su mock RS485 e checklist gate fisico `FA05` |

---

## 2. Confronto Quantitativo Misurato (V1.2.1 → V1.3 → V1.3.1)

| Dimensione | V1.2.1 (`eacc2c9`) | V1.3 (`1.3.0`) | **V1.3.1 (`1.3.1`)** | Variazione vs V1.2.1 |
|---|---:|---:|---:|---:|
| Moduli Python (`gui_python/`) | 52 | 44 | **40** (`33` operativi + `7` `__init__.py`) | `-12` (`-23,1%`) |
| Righe di codice Python (`gui_python/`) | 15.902 | 11.907 | **11.175** | **`-4.727` (`-29,7%`)** |
| Classi / Funzioni (`gui_python/`) | 110 / 585 | 80 / 453 | **72 / 427** | `-34,5%` / `-27,0%` |
| Simulazione runtime (`gui_python/simulation/`) | 4 file | 4 file | **0 (eliminata)** | **`-100%`** |
| Storage SQLite / Export / Campagne | Presenti | 0 | **0** | **`-100%`** |
| Firmware legacy Arduino (`firmware/ft702lt_uno/`) | 9 file (1.277 LOC) | 9 file | **9 file** | Preservato (`FA05 PENDING`) |
| Thread runtime (misurazione attiva) | 4 | 3 | **3** | `-25%` |
| Code runtime | 2 | 1 | **1** (`maxsize=2048`) | `-50%` |
| Import `sqlite3` / `csv` / `simulation` | Presenti | 0 / 0 / Presente | **0 / 0 / 0** | Pulito |
| Cicli di importazione (`gui_python/`) | 0 | 0 | **0** | Verificato via AST DFS |
| Knowledge Graph Graphify | 1.922 nodi / 6.087 archi | 1.735 / 5.051 | **1.370 nodi / 3.913 archi** | **`-28,7%` / `-35,7%`** |
| Suite Pytest | 185/185 PASS | 170/170 PASS | **169/169 PASS** (`0` fail, `0` skip) | Solo mock RS485 |
| CPU Idle (1-core / totale) | 1,67% / 0,21% | 0,83% / 0,10% | **0,42% / 0,05%** | **`-74,9%`** |
| CPU Live 5 Hz Direct RS485 mock (1-core / totale) | 8,40% / 1,05% | 4,95% / 0,62% | **6,82% / 0,85%** (`queue_hwm=0`) | `-18,8%` |
| CPU Misurazione RAM 5 Hz `Ts=1 s` (1-core / totale) | 27,89% / 3,49% | 9,37% / 1,17% | **11,41% / 1,43%** (`queue_hwm=0`) | **`-59,1%`** |
| Working Set Windows (misurazione) | 127,06 MB | 120,67 MB | **119,10 MB** (`private_delta=0,00 MB`) | `-6,3%` |
