# FT702LT WIND DAQ — C11 REPORT
## CAMPAIGN MANAGEMENT & DIAGNOSTICS INTEGRATION (`CAMPAIGN_DIAGNOSTICS_INTEGRATION_REPORT.md`)

**Data**: 2026-12-04  
**Suite dedicata**: [tests/test_v121_campaign_diagnostics_integration.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_v121_campaign_diagnostics_integration.py) + `test_v12_reliability_health_campaigns.py`  
**Stato Gate C11**: **VALIDATED**

---

## 1. Integrazione Reale nei Flussi Applicativi (`INT-01` .. `INT-17`)

Durante l'audit C01 era emerso che `CampaignManager` e `ReconnectManager` esistevano come moduli testati isolatamente ma non erano ancora completamente collegati ai flussi di `AcquisitionController`. In C11 l'integrazione è stata completata in [acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py) senza introdurre nuove GUI o alterare l'avvio ordinario **Hardware Disconnesso**:

1. **Integrazione `CampaignManager` in `AcquisitionController`**:
   - Proprietà `controller.campaign_manager` inizializzata su `recordings_dir`.
   - `start_campaign()` / `close_campaign()` gestiscono il ciclo di vita della campagna attiva.
   - `start_measurement()` apre automaticamente il segmento `SEG_00N` se una campagna è attiva; `stop_measurement()` chiude il segmento con conteggi esatti.
   - `_notify_campaign_interruption()` registra automaticamente `InterruptionRecord` espliciti su tutti i percorsi di interruzione reale (`ARDUINO_RESET` via `#BOOT` o unwrap, `DISCONNECTED`/`ERROR`, `SOURCE_ERROR` fatale).
2. **Integrazione `ReconnectManager` in `AcquisitionController`**:
   - Metodo `attempt_authorized_reconnect(port_factory, available_ports, now_mono)`:
     - Verifica `should_attempt_now()` (backoff esponenziale) e `validate_candidate_port()` (porta esatta autorizzata presente tra le porte disponibili).
     - **Rifiuta categoricamente** qualsiasi `DataSource` con `source_type != DataSourceType.HARDWARE` (impossibile il fallback silenzioso a simulazione).
     - Registra `FaultEvent` (`RECONNECT_REJECTED` / `RECONNECT_FAILED`) e aggiorna la storia tentativi.
3. **Data Reconciliation & Health Monitor**:
   - `DataReconciliationSnapshot` mantiene categorie mutuamente esclusive (`total_attempts`, `responses_received`, `valid_samples`, `invalid_samples`, `duplicate_samples`, `missed_deadlines`, `dropped_sample_queue`, `dropped_storage_queue`, `raw_enqueued_storage`, `raw_committed_storage`, `lut_rows_generated`, `lut_rows_committed`, `interruptions_count`).
   - **Overhead `get_diagnostics()` misurato**: **`< 0.5 ms` per chiamata** su 1.000 chiamate consecutive (con `disk_usage` cached a 10 s e dimensioni DB/WAL cached sul thread writer: zero syscall di filesystem sul thread GUI!).

---

## 2. Verifiche Automatiche Eseguite (`INT-01` .. `INT-17`)

| Test | Requisiti | Esito |
|---|---|---|
| `test_c11_controller_campaign_multisegment_interruption_and_aggregate` | `INT-01..08`: campagna 2 segmenti via `AcquisitionController`, interruzione reale `ARDUINO_RESET`, chiusura pulita, statistiche aggregate & export bundle | **PASS** |
| `test_c11_authorized_reconnect_integration_and_strict_hardware_only` | `INT-08..09`: backoff `NOT_DUE`, rifiuto porta assente, rifiuto assoluto `SimulatedDataSource`, riconnessione pulita su `COM5` autorizzata | **PASS** |
| `test_c11_diagnostics_health_monitor_overhead_and_reconciliation` | `INT-10..15`: overhead `< 0.5 ms/call`, stato `HEALTHY`, export atomico JSON schema `1.2` | **PASS** |
| `test_c10_mixed_operational_gui_scenario_preserves_scientific_continuity` | `INT-16`, `C10.6`: scala manuale/auto, cambio profilo, cambio tab, minimize/restore, dialog open/close, export + backup a caldo durante registrazione attiva, `0` drop, SQLite `ok` | **PASS** |

**Esito Gate C11**: **VALIDATED**.
