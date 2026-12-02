# FT702LT WIND DAQ — V1.2 P08 REPORT
## PERFORMANCE & HEALTH MONITOR (`PERFORMANCE_HEALTH_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P08**: `SOFTWARE_VALIDATED`

---

## 1. Osservabilità Integrata nel Pannello Diagnostica Esistente

Nel rispetto del principio architetturale V1.2 (**nessuna dashboard parallela**), le nuove metriche di salute e prestazioni sono state integrate direttamente nel pannello [diagnostics_panel.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/diagnostics_panel.py) esistente:

- **Badge Stato Salute (`HealthStatus`)**:
  - `OFFLINE` (grigio): sorgente disconnessa.
  - `HEALTHY` (verde): flusso valido, nessun drop, disco sufficiente, watchdog OK.
  - `DEGRADED` (ambra): stato `DEGRADED`, dato `STALE` o spazio disco `< 250 MB`.
  - `CRITICAL` (rosso): `STORAGE_ERROR`, drop su coda campioni o storage, stato `ERROR`, watchdog fallito o spazio disco `< 50 MB`.
- **Nuovi Campi Diagnostici in Griglia Scrollabile**:
  - `Jitter (avg/max)` in ms.
  - `Scadenze / Dup.` (`missed_deadlines / duplicate_samples`).
  - `Disco libero` in MB (controllo `shutil.disk_usage` con cache 10 s per zero overhead).
  - `Picco coda (HWM)` (`sample_queue_hwm / sample_queue_maxsize`).
  - `Commit / WAL` (`storage_rows_committed`, dimensione WAL in MB, `storage_last_commit_ms`).
  - `Interruzioni` (`interruptions_count`).
- **Esportazione Atomica Report Diagnostico JSON** ([health_report.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/core/health_report.py)):
  - Pulsante *"Esporta report diagnostico"* nella barra comandi di `DiagnosticsPanel`.
  - Genera uno snapshot JSON schema `1.2` completo di runtime info, `health_status`, `diagnostics`, `session_counters`, `reconciliation` e ultimi 100 `FaultEvent`, scritto atomicamente via `.tmp` + `os.replace()`.
- **Zero-Work Guard**: `DiagnosticsPanel.update_diagnostics()` utilizza una chiave di stato completa (`_last_diag_key`) per saltare ogni aggiornamento DOM quando nessun contatore è cambiato.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p08_health_status_transitions_and_report_export` | HEALTH-01..14 | **PASS** (`OFFLINE → HEALTHY → CRITICAL` + export JSON atomico validato) |
| `test_p06_hidden_tab_suspension_and_immediate_resync` | HEALTH-15, HEALTH-16 | **PASS** (0 rendering su tab Diagnostica nascosta, sync immediato al click) |
