# V1.3 Phase A — Export Subsystem Removal Plan (FA05)

**Data:** 2026-12-14  
**Obiettivo:** Rimuovere completamente ogni funzionalità applicativa di esportazione delle misure (CSV, Excel IT, RAW, LUT, bundle, campagne) senza compromettere gli strumenti di sviluppo/reportistica tecnica.

---

## 1. Inventario Completo del Codice Dedicato all'Esportazione Misure

| Componente | Percorso | LOC / Elementi | Utilizzato da | Destinazione V1.3 |
|---|---|---:|---|---|
| Modulo Exporter completo | `gui_python/storage/exporter.py` (`ExportProfile`, `ExportCancelledError`, `ExportBundleResult`, `export_lookup_csv`, `export_raw_csv`, `export_metadata_json`, `export_statistics_summary`, `export_full_session_bundle`, `build_default_export_filename`, `_atomic_write_csv`, `_atomic_write_json`, `format_ts_tag`) | `387` LOC | `MainWindow`, `CampaignManager` | **REMOVE** |
| Esportazione Campagne | `CampaignManager.export_campaign_bundle()` in `campaign_manager.py` | ~`115` LOC | Test C11/P09 | **REMOVE** (con FA06) |
| Controlli Export in `StatisticsPanel` | `export_std_btn` (*Esporta LUT CSV (UTF-8)*), `export_it_btn` (*Esporta CSV Excel IT (; ,)*), `export_bundle_btn` (*Esporta Pacchetto Completo*), `open_dir_btn` (*Apri cartella registrazioni*), segnali `export_*_requested` e `open_recordings_folder_requested`, `set_export_enabled()` | ~`55` LOC in `statistics_panel.py` | `MainWindow` | **REMOVE** |
| Slot & Dialog Export in `MainWindow` | `_export_single_lut()`, `_export_full_bundle()`, `_open_recordings_dir()`, `QFileDialog.getSaveFileName`, `QFileDialog.getExistingDirectory`, `subprocess`/`os.startfile`, import da `exporter.py` | ~`120` LOC in `main_window.py` | `StatisticsPanel` | **REMOVE** |
| Export Report Diagnostico JSON *(decisione utente)* | `gui_python/core/health_report.py` (`export_health_report_json`), `DiagnosticsPanel.export_report_btn` (*Esporta report diagnostico*), `MainWindow._export_diagnostic_report()` | ~`115` LOC | `DiagnosticsPanel` | **REMOVE (consigliato)** o **KEEP** solo se richiesto dall'utente |

---

## 2. Distinzione Rigorosa: Export Misure Utente vs Report Tecnici Dev

| Tipo | Esempi | Azione |
|---|---|---|
| **Export misure applicative** (da `gui_python/`) | `exporter.py`, pulsanti CSV/Excel/Pacchetto/Cartella in `StatisticsPanel`, `export_campaign_bundle` | **REMOVE** completamente in `FA05` |
| **Report tecnici, benchmark e test dev** (fuori da `gui_python/`) | `docs/`, `benchmarks/results/*.json`, `tests/` | **NON eliminare indiscriminatamente**; preservati come evidenza ingegneristica (i soli test di `exporter.py` vengono rimossi in `FA05` insieme al codice testato) |

---

## 3. Verifica Dipendenze Esterne
L'esportazione utilizzava esclusivamente moduli della libreria standard Python (`csv`, `json`, `os`, `subprocess`). Non esistono librerie terze parti (es. `pandas`, `openpyxl`) da rimuovere da `requirements.txt`.

---

## 4. Sequenza di Rimozione (`FA05`)
1. Rimuovere i 4 pulsanti, i 4 segnali e `set_export_enabled()` da `StatisticsPanel` (`statistics_panel.py`).
2. Rimuovere `_export_single_lut`, `_export_full_bundle`, `_open_recordings_dir`, i relativi `connect()` e gli import di `exporter.py`, `QFileDialog`, `subprocess` da `MainWindow` (`main_window.py`).
3. Su conferma utente, rimuovere anche `export_report_btn` da `DiagnosticsPanel`, `_export_diagnostic_report()` da `MainWindow`, e `core/health_report.py`.
4. Eliminare `gui_python/storage/exporter.py` (e l'intera cartella `gui_python/storage/` se `FA04` è già stata completata).
5. Rimuovere `tests/test_exporter.py` e aggiornare i test di integrazione (`test_integration.py`, `test_direct_rs485_integration.py`) eliminando le sole asserzioni di export CSV su disco.
