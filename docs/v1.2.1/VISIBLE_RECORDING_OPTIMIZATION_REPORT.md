# FT702LT WIND DAQ — C04 REPORT
## VISIBLE RECORDING & GUI UPDATE OPTIMIZATION (`VISIBLE_RECORDING_OPTIMIZATION_REPORT.md`)

**Data**: 2026-12-04  
**Confronto prima/dopo**: [c03_differential_profile.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/c03_differential_profile.json) vs [c04_after_profile.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/c04_after_profile.json)  
**Stato Gate C04**: **VALIDATED**

---

## 1. Modifiche Chirurgiche Applicate (Basate Esclusivamente sul Profiling C03)

1. **[wind_speed_plot.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/wind_speed_plot.py)**:
   - Guard su `_applied_y_max` in `_apply_y_range()`: elimina il 100% delle chiamate ridondanti `setYRange()` + `setLimits()` quando la scala verticale non varia.
   - Quantizzazione discreta del bordo destro X (`step = 1.0 s` per `window_s >= 30`, `0.5 s` altrimenti, con epsilon `1e-6 s` per esattezza su secondi interi) + guard `_applied_x_range`: riduce le invalidazioni `AxisItem.generateDrawSpecs` da `50×/10 s` a `10×/10 s` (**-80%**) mantenendo la curva in aggiornamento live a `5 Hz` e preservando `x_min >= 0.0`.
   - `antialias=False` + `setClipToView(True)` su `speed_curve` e `dir_curve`: sostituisce `QPainter.drawPath` (`840–945 ms`) con `QPainter.drawLines` (`121 ms`, **-85%**), preservando tutti i picchi, le discontinuità `NaN` e l'estetica V1.1.
2. **[lookup_table.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/lookup_table.py)**:
   - Preallocati i 5 `QBrush` (`_BRUSH_INVALID`, `_BRUSH_PARTIAL`, `_BRUSH_CALM`, `_FG_INVALID`, `_FG_PARTIAL`) come costanti di modulo (0 allocazioni in `LookupTableModel.data()`).
   - `scrollToBottom()` invocato solo quando `sync_live_rows()` ha effettivamente inserito nuove righe e `autoscroll_cb` è attivo; guard su `info_label.setText()`.
3. **[main_window.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/main_window.py)** (C04.6 — Separazione Frequenze):
   - `Plot` / `Compass` / `KPI`: reattivi ai nuovi campioni (`5 Hz`).
   - `LookupTableWidget`: aggiornato solo al cambio `lut_rev` (`1/Ts`).
   - `StatisticsPanel`: max `2 Hz` in flusso continuo, immediato su `force=True`, cambio tab o `session_changed`.
   - `DiagnosticsPanel`: max `1 Hz` in flusso continuo (`50 → 9` render/10 s), immediato su `force=True`, cambio tab, cambio connessione/sessione o stato `CRITICAL`.

---

## 2. Risultati Misurati Prima vs Dopo (`PROF-A` .. `PROF-J`, condizioni identiche)

| Case | Scenario | C03 BEFORE | C04 AFTER | Variazione | CPU Totale (8 core) |
|---|---|---:|---:|---|---:|
| **PROF-A1** | Live `t=0..15 s` | `9.84%` | **`8.28%`** | **-15.9%** | `1.03%` |
| **PROF-A2** | **Live `t>60 s` (X-scroll)** | `26.55%` | **`8.28%`** | **-68.8% (3.2× ↓)** | **`1.03%`** |
| **PROF-B2** | **Registrazione LUT visibile (`t>60 s`)** | `29.05%` | **`14.53%`** | **-50.0% (2.0× ↓)** | **`1.82%`** |
| **PROF-C** | **Registrazione Statistiche visibili** | `24.06%` | **`11.24%`** | **-53.3% (2.1× ↓)** | **`1.41%`** |
| **PROF-D** | **Registrazione Diagnostica visibile** | `21.87%` | **`8.91%`** | **-59.3% (2.5× ↓)** | **`1.11%`** |
| **PROF-E** | **Registrazione solo grafico velocità** | `23.74%` | **`11.87%`** | **-50.0% (2.0× ↓)** | **`1.48%`** |
| **PROF-F** | **Registrazione + grafico direzione** | `22.81%` | **`14.69%`** | **-35.6%** | **`1.84%`** |
| **PROF-G** | **Registrazione minimizzata** | `4.06%` | **`3.44%`** | **-15.3%** | **`0.43%`** |
| **PROF-H** | **Registrazione `THREE_PANE` (`2560×1440`)** | `38.12%` | **`16.25%`** | **-57.4% (2.3× ↓)** | **`2.03%`** |
| **PROF-I** | **Registrazione auto-scroll LUT** | `23.89%` | **`11.09%`** | **-53.6% (2.2× ↓)** | **`1.39%`** |
| **PROF-J** | **Registrazione consultazione manuale LUT** | `22.34%` | **`12.96%`** | **-42.0%** | **`1.62%`** |

### Breakdown `cProfile` (`PROF-B2`, 10 s)
- `GraphicsView.paintEvent`: `100` chiamate (`1.302 ms`) → **`60` chiamate (`335 ms`, -74.2%)**.
- `PlotCurveItem.paint`: `829 ms` → **`141 ms` (-83.0%)**.
- `AxisItem.generateDrawSpecs`: `50` chiamate (`228 ms`) → **`10` chiamate (`36 ms`, -84.0%)**.
- `ViewBox.setRange`: `150` chiamate (`128 ms`) → **eliminato dalla Top 20**.

---

## 3. Verifica Integrità & Regressioni

- `test_gui_refinement.py` + `test_v12_rendering_zerowork.py`: **17 / 17 PASS** (`14.19 s`).
- Nessuna alterazione ai dati sottostanti (`float64` in buffer e SQLite), nessun picco o campione invalido nascosto, `STALE` e finestra `LIVE` pienamente operativi.

**Esito Gate C04**: **VALIDATED** — Si procede al **Gate C05 (Memory, Resource & Lifecycle Hardening)**.
