# FT702LT WIND DAQ — V1.2 P05 REPORT
## RENDERING SYSTEM OPTIMIZATION (`RENDERING_OPTIMIZATION_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P05**: `SOFTWARE_VALIDATED`

---

## 1. Ottimizzazioni di Rendering Implementate (Zero Modifiche Estetiche V1.1)

1. **`WindSpeedPlotWidget`** ([wind_speed_plot.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/wind_speed_plot.py)):
   - Gating tramite chiave di stato `(id(buffer), buffer.revision, window_s, live_follow, manual_max_speed_mps, autoscale_y, dir_visible, max_points)`: se invariata, `update_from_buffer()` salta completamente l'upload delle curve e incrementa `skipped_updates`.
   - Gestione mirata dell'isteresi di shrink dell'autoscale senza ri-eseguire `get_plot_data()` o `setData()`.
   - Downsampling visivo `max_points=2000` peak-preserving (preserva raffiche, minimi e gap `NaN`).
   - Guard su `out_of_scale_label.setVisible()` per evitare churn di layout.
2. **`CompassDialCanvas` & `WindCompassWidget`** ([wind_compass.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/wind_compass.py)):
   - Cache `QPixmap` statica DPR-aware (`devicePixelRatioF()`) del quadrante (cerchio esterno, anelli concentrici, croce, 36 tacche graduate, etichette cardinali/intercardinali N/NE/E/SE/S/SO/O/NO): viene rigenerata **solo** al cambio di dimensioni, DPR, font o bounds (`static_cache_builds`), mentre ogni rotazione del vettore vento effettua un singolo blit `drawPixmap()` + disegno del solo vettore direzionale (`static_cache_hits`).
   - Guard a epsilon `0.05°` in `set_reading()` + guard state-key in `WindCompassWidget.update_state()` che elimina ogni chiamata ridondante a `setText()` e `setStyleSheet()`.
3. **`LookupTableModel`** ([lookup_table.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/lookup_table.py)):
   - Introdotto `sync_live_rows()`: utilizza inserimenti incrementali (`beginInsertRows`/`endInsertRows`) e trimming incrementale (`beginRemoveRows`/`endRemoveRows`) invece di `beginResetModel()`, oltre a no-op immediato quando la finestra live è invariata.
4. **Eliminazione QSS Reparse Churn**:
   - Guard su `setStyleSheet()` e `setText()` applicate sistematicamente in `ConnectionPanel`, `WindCompassWidget`, `MeasurementPanel`, `StatisticsPanel`, `DiagnosticsPanel` e KPI strip di `MainWindow`.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p05_plot_skips_unchanged_buffer_revision` | RENDER-01, RENDER-02 | **PASS** (25/25 tick invariati saltati, re-render immediato su nuovo campione) |
| `test_p05_compass_static_pixmap_cache_hit_and_invalidation` | RENDER-06..09 | **PASS** (1 build su 15 rotazioni, 14+ cache hit, invalidazione pulita su resize) |
| `test_p05_compass_widget_zero_work_guard` | RENDER-10 | **PASS** (20/20 update identici saltati) |
| `test_p05_lookup_table_incremental_sync_no_full_reset` | RENDER-11..13 | **PASS** (`rowsInserted` emesso, 0 `modelReset`, no-op su slice identica) |
| Suite V1.1 `test_gui_refinement.py`, `test_responsive_architecture.py`, `test_display_settings.py` | RENDER-14..23 | **PASS (91/91, 0 regressioni estetiche/responsive)** |
