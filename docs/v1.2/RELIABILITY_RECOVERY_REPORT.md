# FT702LT WIND DAQ — V1.2 P07 REPORT
## RELIABILITY, FAULT TOLERANCE & CRASH RECOVERY (`RELIABILITY_RECOVERY_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P07**: `SOFTWARE_VALIDATED`

---

## 1. Meccanismi di Affidabilità Implementati

1. **Tassonomia Strutturata degli Eventi di Guasto & Rate-Limiting** ([models.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/core/models.py), [acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py)):
   - `FaultEvent` + `FaultSeverity` (`INFO`, `WARNING`, `RECOVERABLE`, `CRITICAL`, `OPERATOR_ACTION`) in buffer circolare limitato (`maxlen=500`).
   - Protezione da *fault storm*: eventi ripetitivi `INFO`/`WARNING`/`RECOVERABLE` con stesso `code` entro `rate_limit_s=1.0` sono soppressi e contabilizzati in `_fault_suppressed_count`, mentre gli eventi `CRITICAL` sono sempre tracciati.
2. **Riconnessione Hardware Autorizzata con Backoff Esponenziale** ([reconnect_manager.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/reconnect_manager.py)):
   - **Disabilitata di default** (`ReconnectPolicy(enabled=False)`): nessuna riconnessione automatica silenziosa senza consenso esplicito.
   - **Divieto assoluto di fallback a simulazione**: `allow_simulation_fallback=True` solleva `ValueError`; `authorize_hardware_port("SIMULATION")` solleva `ValueError`.
   - **Protezione anti-dispositivo errato**: `validate_candidate_port()` impone match esatto sulla porta COM autorizzata (`require_same_port=True`) e presenza nella lista porte disponibili.
   - **Backoff esponenziale limitato**: progressione `initial_delay_s * backoff_factor^(k-1)` con tetto `max_delay_s` e limite `max_attempts`; revoca immediata su `stop_connection()` manuale o `shutdown()`.
3. **Watchdog Attivo & Crash Recovery Cross-Process**:
   - `AcquisitionController.check_watchdog(stall_threshold_s)` distingue correttamente idle disconnesso legittimo (`True`) da thread bloccato o sorgente in stallo (`False`).
   - Recovery automatico all'avvio per sessioni SQLite interrotte ([recovery.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/recovery.py)) e campagne multi-segmento interrotte (`CampaignManager.recover_interrupted_campaigns()`).

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p07_reconnect_policy_opt_in_backoff_and_strict_safety` | REL-04..12 | **PASS** (opt-in default off, divieto simulazione, backoff `1→2→4→8s`, blocco porta errata, revoca immediata) |
| `test_p07_fault_storm_rate_limiting_and_watchdog` | REL-01..03, REL-18 | **PASS** (300 guasti rapidi compressi a ≤ 5, watchdog idle OK) |
| Suite V1.1 `test_recovery.py` | REL-19..24 | **PASS (100%)** |
| Scollegamento fisico USB / blackout 24 V su FT702LT reale | REL-13..17 | **BLOCKED** (hardware fisico non collegato) |
