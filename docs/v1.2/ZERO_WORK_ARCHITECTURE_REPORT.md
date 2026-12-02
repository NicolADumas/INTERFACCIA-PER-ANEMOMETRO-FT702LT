# FT702LT WIND DAQ — V1.2 P06 REPORT
## GLOBAL ZERO-WORK ARCHITECTURE (`ZERO_WORK_ARCHITECTURE_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P06**: `SOFTWARE_VALIDATED`

---

## 1. Architettura a Revisioni Indipendenti e Visibilità

Per abbattere il consumo CPU sia a riposo sia durante campagne continue 24/7, il flusso di aggiornamento GUI in [main_window.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/main_window.py) è stato trasformato da polling incondizionato a 15 Hz in **architettura Zero-Work guidata da revisioni**:

1. **Snapshot Revisioni Lock-Free O(1)** ([models.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/core/models.py), [acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py), [session_manager.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/session_manager.py)):
   - `RevisionSnapshot(acquisition_rev, buffer_rev, connection_rev, session_rev, lut_rev, stats_rev, diagnostics_rev)`.
   - Quando l'applicazione è in stato `DISCONNECTED` e nessuna registrazione è attiva, nessun wall-clock tick è richiesto (`time_bucket = 0`): dopo il primo render, il fast-path confronta una tupla di 7 interi ed esce in pochi microsecondi (`gui_skipped_ticks`).
   - Durante acquisizione/registrazione attiva, i clock di durata/STALE e il watchdog avanzano al più a 1 Hz (`int(time.monotonic())`), mentre i tick intermedi senza nuovi campioni escono sul fast-path.
2. **Sospensione Rendering Finestra Minimizzata**:
   - Quando `MainWindow.isMinimized()` è attivo (`changeEvent` / `_render_suspended_minimized`), il rendering GUI è sospeso al 100% (`gui_minimized_skipped_ticks`), mentre acquisizione, scheduling LUT e scrittura SQLite WAL proseguono senza alcuna interruzione nei thread dedicati.
   - Al ripristino della finestra, `changeEvent` invoca immediatamente `_refresh_ui(force=True)` garantendo sincronizzazione visiva istantanea.
3. **Sospensione Tab Inferiori Nascoste**:
   - In modalità tabbed (`TABS_ALL` o `LUT_AND_TABS`), `_is_lower_panel_active()` salta l'aggiornamento di Lookup Table, Statistiche o Diagnostica quando il pannello si trova su una tab non selezionata; al segnale `tabs.currentChanged` esegue sincronizzazione immediata (`_refresh_ui(force=True)`).
   - Lo stato del pulsante Export (leggerissimo e zero-work guarded) resta sempre coerente anche su tab nascosta.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p06_mainwindow_idle_zero_work_and_minimized_suspension` | ZERO-01..12 | **PASS** (50/50 tick idle saltati; 15/15 tick minimizzati saltati con DAQ attivo; resync immediato al restore) |
| `test_p06_hidden_tab_suspension_and_immediate_resync` | ZERO-07, ZERO-08, RENDER-17 | **PASS** (0 update su Diagnostica nascosta; sync immediato su cambio tab) |
| Misura CPU/latenza comparativa 60 s V1.1 vs V1.2 | ZERO-13..15 | Vedi [LONG_RUNNING_VALIDATION_REPORT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.2/LONG_RUNNING_VALIDATION_REPORT.md) |
