# FT702LT WIND DAQ — V1.2 P01 REPORT
## DAQ ACQUISITION HARDENING (`DAQ_ACQUISITION_REPORT.md`)

**Data**: 2026-12-02  
**Baseline di confronto**: V1.1 (`519c22c3a235e8fa2274a809a36ff576235ca011`)  
**Stato Gate P01**: `SOFTWARE_VALIDATED` (Hardware fisico FT702LT non collegato → vedi [HARDWARE_METROLOGICAL_VALIDATION_REPORT.md](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/docs/v1.2/HARDWARE_METROLOGICAL_VALIDATION_REPORT.md))

---

## 1. Interventi Implementati

1. **Scheduling Anti-Burst & Tracking Scadenze Mancate** ([simulated_source.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/simulation/simulated_source.py)):
   - Quando un risveglio del thread supera una o più deadline (`now > next_deadline`), il generatore salta le deadline scadute invece di generare raffiche artificiali ("catch-up burst") e incrementa `missed_deadlines` e `total_attempts`.
2. **Rilevazione Duplicati Distinta da Valori Costanti Reali** ([acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py)):
   - I duplicati di trasporto sono identificati mediante chiave univoca `(connection_id, sequence_id, arduino_unwrapped_ms)`.
   - Due misure consecutive con identica velocità e direzione del vento (es. vento stazionario o calma prolungata) ma `sequence_id`/timestamp distinti vengono **sempre** preservate come misure sperimentali valide.
   - I duplicati reali vengono scartati prima dell'inserimento nel buffer live/storage, incrementano `duplicate_samples` e generano un `FaultEvent` (`DUPLICATE_SAMPLE`, severità `WARNING`).
3. **Misura del Jitter Inter-Campione e Tracciabilità Tentativi** ([models.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/core/models.py), [acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py)):
   - Finestra scorrevole a 64 campioni per il calcolo di `jitter_ms_avg` e `jitter_ms_max` rispetto al periodo nominale di polling.
   - Campi opzionali `attempt_id` e `segment_id` su `WindSample` per riconciliazione end-to-end.
4. **Firmware Arduino Uno R3 (`firmware/ft702lt_uno/`)**:
   - Nessuna modifica distruttiva al protocollo V1 (`#BOOT/#CONFIG/#READY`, CSV a 5 colonne, checksum XOR NMEA, unwrap `millis()` 32-bit, watchdog/RS485 DE-RE).
   - **Nota onesta**: `DAQ-28` (unit test host C++) è classificato `NOT RUN` (nessun compilatore C++ `g++`/`cl` su `PATH` nel sistema corrente).

---

## 2. Validazione Automatica (Pytest)

Suite eseguita: [test_v12_daq_concurrency.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_v12_daq_concurrency.py) + test protocollo/checksum/validazione V1.1:

| Test | Requisiti | Esito |
|---|---|---|
| `test_p01_simulated_source_anti_burst_missed_deadlines` | DAQ-01, DAQ-05 | **PASS** |
| `test_p01_duplicate_detection_preserves_identical_wind_values` | DAQ-07, DAQ-08 | **PASS** |
| `test_p01_jitter_and_queue_hwm_tracked` | DAQ-09, DAQ-10 | **PASS** |
| Test V1.1 `test_checksum.py`, `test_serial_protocol.py`, `test_data_validation.py`, `test_sampling.py` | DAQ-02..06, DAQ-11..27 | **PASS (100%)** |
| Host C++ firmware test | DAQ-28 | **NOT RUN** (no `g++`/`cl` on host) |
| Acquisizione RS485 su sensore fisico FT702LT | DAQ-29, DAQ-30 | **BLOCKED** (hardware fisico non collegato) |
