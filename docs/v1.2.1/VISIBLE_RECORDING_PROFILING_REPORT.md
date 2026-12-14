# FT702LT WIND DAQ — C03 REPORT
## VISIBLE RECORDING DIFFERENTIAL PROFILING (`VISIBLE_RECORDING_PROFILING_REPORT.md`)

**Data**: 2026-12-04  
**Commit profilato**: `0d7676f2bb85c5a220781d93628c9db00a7ef3cd` (`versione 1.2A`)  
**Dataset sorgente**: [c03_differential_profile.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/c03_differential_profile.json)  
**Condizioni uniformi**: `5.0 Hz`, `RANDOM_CONTROLLED`, `seed=42`, `Ts=1.0 s`, `save_raw=True`, finestra `60 s`, `1920×1080` (`offscreen`, 8 CPU logiche), warm-up `1.5 s`, misura `10.0 s` per caso.  
**Stato Gate C03**: **VALIDATED**

---

## 1. Matrice Differenziale `PROF-A` .. `PROF-J` (`PROF-01` .. `PROF-10`)

| Case | Scenario | X-scroll (`t>60s`) | CPU 1-core | CPU Totale | `gui_rendered` / `skipped` | `plot_rend` | `diag_rend` |
|---|---|---|---:|---:|---:|---:|---:|
| **PROF-A1** | Live senza registrazione (`t=0..15 s`) | No | **`9.84%`** | `1.23%` | `56 / 71` | `50` | `0` |
| **PROF-A2** | Live senza registrazione (`t>60 s`) | **Sì** | **`26.55%`** | `3.32%` | `59 / 68` | `50` | `0` |
| **PROF-B1** | Registrazione LUT visibile (`t=0..15 s`) | No | **`12.97%`** | `1.62%` | `59 / 68` | `50` | `0` |
| **PROF-B2** | Registrazione LUT visibile (`t>60 s`) | **Sì** | **`29.05%`** | `3.63%` | `56 / 72` | `50` | `0` |
| **PROF-C** | Registrazione Statistiche visibili | Sì | `24.06%` | `3.01%` | `61 / 66` | `50` | `0` |
| **PROF-D** | Registrazione Diagnostica visibile | Sì | `21.87%` | `2.73%` | `67 / 59` | `50` | `50` |
| **PROF-E** | Registrazione solo grafico velocità | Sì | `23.74%` | `2.97%` | `62 / 65` | `50` | `50` |
| **PROF-F** | Registrazione con grafico direzione attivo | Sì | `22.81%` | `2.85%` | `61 / 67` | `50` | `50` |
| **PROF-G** | **Registrazione minimizzata** | Sì | **`4.06%`** | `0.51%` | **`0 / 127`** | **`0`** | **`0`** |
| **PROF-H** | Registrazione `THREE_PANE` (`2560×1440`) | Sì | **`38.12%`** | `4.77%` | `54 / 73` | `50` | `50` |
| **PROF-I** | Registrazione auto-scroll LUT attivo | Sì | `23.89%` | `2.99%` | `69 / 58` | `50` | `50` |
| **PROF-J** | Registrazione consultazione manuale LUT | Sì | `22.34%` | `2.79%` | `57 / 71` | `50` | `50` |

---

## 2. Attribuzione Quantitativa dei Colli di Bottiglia (Ordinati per Contributo Reale)

Il profiling differenziale smentisce l'ipotesi intuitiva che la Lookup Table sia il principale colpevole: la differenza tra `PROF-A1` (`9.84%`) e `PROF-B1` (`12.97%`, con LUT + SQLite attivi) è solo **`+3.13%`** 1-core (`+0.39%` totale), mentre la differenza tra `PROF-A1` (`9.84%`) e `PROF-A2` (`26.55%`, **senza registrazione!**) è **`+16.71%`** 1-core!

### Classifica Reale dei Colli di Bottiglia (`cProfile` su `PROF-A2` e `PROF-B2`, finestra 10 s)

| Priorità | Sottosistema / Causa Reale | Tempo Cumulativo (su 10 s) | % CPU Reale | Meccanismo Osservato |
|---:|---|---:|---:|---|
| **#1** | **`QPainter.drawPath` su `PlotCurveItem` antialiased durante X-scroll (`t>60s`)** | **`945 ms` (`PROF-A2`) / `840 ms` (`PROF-B2`)** | **~35–40%** | `pg.setConfigOptions(antialias=True)` + `GraphicsView.paintEvent` chiamato **100×/10 s** (2 volte per campione invece di 1!) su 325 segmenti di curva (`35 ms` senza X-scroll → `945 ms` con X-scroll = **27×**!). |
| **#2** | **`AxisItem.paint` + `generateDrawSpecs` + `ViewBox.setRange` ridondanti** | **`470–490 ms` + `128 ms`** | **~22%** | `WindSpeedPlotWidget` chiama `setXRange` (5 Hz), `setYRange` (5 Hz, anche con scala manuale fissa!) e `setLimits` (5 Hz) = **`150` chiamate `ViewBox.setRange` in 10 s**, invalidando la `QPicture` degli assi 5×/s e causando doppio repaint. |
| **#3** | **Frequenza aggiornamento `DiagnosticsPanel` e `StatisticsPanel` accoppiata a 5 Hz** | `~150–200 ms` (in `THREE_PANE` `+9%`) | **~8–10%** | `diag_rendered = 50` in 10 s (`5 Hz`) anche in flusso nominale; in `THREE_PANE` (`PROF-H`: `38.12%`) LUT + Statistiche + Diagnostica aggiornano tutti insieme. |
| **#4** | **`LookupTableModel.data()` + `QBrush` allocati per cella + SQLite `_insert_raw`** | `57 ms` (`5.252` chiamate `data()`) + `141 ms` SQLite | **~7%** | `data()` crea un nuovo `QBrush(QColor(...))` per ogni cella dipinta invece di riutilizzare costanti; `scrollToBottom()` e `QSortFilterProxyModel` aggiungono `~1.5%` (`PROF-I` vs `PROF-J`). |
| **#5** | **Base DAQ + SQLite + Bussola (`PROF-G` Minimized)** | `406 ms` totali su tutti i thread | **~4.1%** | Costo fisiologico del simulatore 5 Hz + dispatcher + SQLite WAL writer. Già ottimale. |

---

## 3. Piano Mirato per Gate C04 (Basato Esclusivamente sui Dati C03)

1. **`WindSpeedPlotWidget`**:
   - Guardare `_apply_y_range()` su `_applied_y_max` (0 chiamate `setYRange`/`setLimits` quando `y_max` è invariato).
   - Quantizzare l'avanzamento della finestra X in LIVE a passi discreti (`step = 1.0 s` per `window_s >= 30`, `0.5 s` altrimenti) con `x_max >= t_now` così la curva aggiorna live a 5 Hz ma `AxisItem` rigenera i tick solo a 1 Hz (5× meno invalidazioni `AxisItem.generateDrawSpecs`, 1 solo `paintEvent` per frame!).
   - Rimuovere `antialias=True` globale sulla curva continua ad alta frequenza (`clipToView=True` + `antialias=False` sulla curva), preservando estetica pulita e abbattendo `QPainter.drawPath` di un ordine di grandezza su rasterizer software.
2. **`MainWindow._refresh_ui()` (C04.6 — Separazione Frequenze)**:
   - `StatisticsPanel`: max `2 Hz` durante flusso continuo (istantaneo su `force=True`, cambio tab o fine registrazione).
   - `DiagnosticsPanel`: max `1 Hz` durante flusso continuo (istantaneo su `force=True`, cambio tab, cambio stato connessione/sessione o fault `CRITICAL`).
3. **`LookupTableModel` & `LookupTableWidget`**:
   - Pre-allocare i `QBrush` di qualità come costanti di modulo (0 allocazioni in `data()`).
   - Invocare `scrollToBottom()` solo quando `sync_live_rows()` ha effettivamente inserito nuove righe in modalità live.

**Esito Gate C03**: **VALIDATED** — Si procede al **Gate C04**.
