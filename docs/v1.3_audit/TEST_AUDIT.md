# V1.3 Phase A — Comprehensive Test Suite Audit

**Data:** 2026-12-14  
**Verifica eseguita in Phase A:** `.\.venv\Scripts\python.exe -m pytest -v --tb=short` (zero modifiche ai test o al codice)  
**Risultato Reale:** **`185 / 185 PASS`** in **`128.06 s`** (`0` FAIL, `0` SKIP, `0` XFAIL).

---

## 1. Classificazione Completa dei 24 File di Test

| File di Test | LOC | Casi Pytest | Dominio Testato | Classificazione V1.3 | Note Operazionali |
|---|---:|---:|---|---|---|
| `tests/test_circular_statistics.py` | 50 | 4 | Media circolare, wrap Nord, opposti, media vettoriale | **KEEP** | 100% scientifico indipendente |
| `tests/test_statistics.py` | 78 | 3 | Statistiche velocità/direzione e `RawLogger` online | **KEEP / ADAPT** | Adattare a `OnlineWindStatistics` unificato (FA08) |
| `tests/test_sampling.py` | 135 | 5 | `SamplingScheduler` + `PeriodLookupRecorder` (`SNAPSHOT`/`INTERVAL_MEAN`) | **KEEP** | Rimuovere solo eventuali campi `arduino_ms` (FA03) |
| `tests/test_checksum.py` | 70 | 5 | XOR checksum e Polar WVP | **ADAPT** | Importare da `ft702lt_direct_protocol.py` (togliere solo `WV?` query Arduino in FA03) |
| `tests/test_data_validation.py` | 96 | 4 | Validazione fisica, offset, CALM, errori + rollover Arduino | **ADAPT** | Preservare i 3 test scientifici; rimuovere `test_arduino_millis_rollover_vs_reset` in FA03 |
| `tests/test_direct_rs485_integration.py` | 760 | 9 | `RS485-01`..`RS485-28` (protocollo, framing, CU, GUI, reconnect, persistence) | **KEEP / ADAPT** | **Cuore della validazione V1.3**: adattare solo `RS485-25/26` da SQLite/Export a RAM-only in FA04/FA05 |
| `tests/test_display_settings.py` | 779 | 19 | `DisplaySettingsDialog`, risoluzioni, DPI, modalità finestra, preferenze | **KEEP** | 100% valido in V1.3 (nessuna dipendenza SQLite/Export) |
| `tests/test_responsive_architecture.py` | 862 | 61 | `ScreenMetrics`, 5 profili, Design System, zero overlap, single-instance | **KEEP** | 100% valido in V1.3 (verificare che rimozione controlli riduca solo ingombri) |
| `tests/test_gui_refinement.py` | 644 | 11 | Layout, asse `t>=0`, scala manuale/auto, bussola 4 aree, startup Hardware Disconnected | **ADAPT** | Aggiornare solo asserzione sorgente default (`DIRECT_RS485`) e pulsanti rimossi in FA03/FA05/FA10 |
| `tests/test_v12_daq_concurrency.py` | 196 | 6 | Anti-burst, duplicati vs valori costanti, jitter, overflow coda, 100 start/stop, shutdown | **KEEP / ADAPT** | Rimuovere solo riferimenti `recordings_dir`/SQLite in FA04 |
| `tests/test_v12_rendering_zerowork.py` | 269 | 6 | Plot skip, cache bussola `QPixmap`, Zero-Work, LUT sync incrementale, minimizzata/tab nascoste | **KEEP** | 100% valido in V1.3 |
| `tests/test_v121_gui_memory_lifecycle.py` | 378 | 5 | LUT autoscroll, plot gap/scroll, ring buffer 10M, 100 cicli start/stop, 25× dialog leak check | **ADAPT** | Adattare solo `test_c04_lut_autoscroll...` (togliere paginazione SQLite) e `100 cicli` (senza DB) |
| `tests/test_v121_protocol_daq_correctness.py` | 210 | 8 | Protocollo, rollover Arduino, drift 0 ns (`Ts=0.2..3600 s`), verifica numerica LUT | **ADAPT** | Preservare i 6 test scheduler/LUT/validazione; togliere test Arduino rollover/CSV in FA03 |
| `tests/test_performance.py` | 158 | 2 | Stress 50 Hz + teardown pulito thread | **ADAPT** | Rimuovere dipendenza `recordings_dir`/SQLite in FA04 |
| `tests/test_integration.py` | 224 | 2 | Pipeline end-to-end 2 periodi indipendenti + export | **ADAPT** | Convertire in pipeline end-to-end 2 periodi RAM indipendenti (zero SQLite/Export) |
| `tests/test_v12_buffer_storage.py` | 255 | 6 | 3 test `AcquisitionBuffer` (ring buffer 1M, downsampling, wrap) + 3 test SQLite/Export | **SPLIT -> ADAPT** | **KEEP** i 3 test `AcquisitionBuffer`; **REMOVE** i 3 test SQLite/WAL/Export in FA04/FA05 |
| `tests/test_v12_reliability_health_campaigns.py` | 337 | 5 | Reconnect, fault storm/watchdog, health status, **CampaignManager**, stress 100 Hz | **SPLIT -> ADAPT** | **KEEP** Reconnect, fault storm/watchdog, health, stress 100 Hz; **REMOVE** `test_p09_campaign...` in FA06 |
| `tests/test_v121_campaign_diagnostics_integration.py` | 302 | 4 | Campaign multisegment, authorized reconnect, diagnostics overhead, GUI mixed ops | **SPLIT -> ADAPT** | **KEEP** reconnect, diagnostics overhead, GUI mixed ops; **REMOVE** `test_c11_controller_campaign...` in FA06 |
| `tests/test_firmware_protocol.cpp` | 100 | 0 *(C++)* | Parser C++ AVR | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere con `firmware/` in FA03 |
| `tests/test_serial_protocol.py` | 115 | 4 | Parser CSV Arduino-PC | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere con `serial_protocol.py` in FA03 |
| `tests/test_session_storage.py` | 141 | 3 | SQLite WAL, commit, query | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere con `session_storage.py` in FA04 |
| `tests/test_recovery.py` | 78 | 1 | Recovery DB interrotto | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere con `recovery.py` in FA04 |
| `tests/test_exporter.py` | 173 | 4 | Export CSV Standard/Excel IT/Bundle | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere con `exporter.py` in FA05 |
| `tests/test_v121_persistence_fault_injection.py` | 324 | 4 | Crash kill SQLite, `SQLITE_FULL`, export concorrente, Arduino reset | **REMOVE AFTER FEATURE REMOVAL** | Rimuovere in FA04/FA05 (conservando solo copertura `no_sim_fallback` già presente in `test_direct_rs485_integration.py`) |

---

## 2. Copertura Aggiuntiva Richiesta in V1.3 (`ADD REQUIRED COVERAGE` in FA12)

1. **Verifica "Zero file misure su disco" (`V13-MEM-01`):** test che durante e dopo un ciclo completo `start_period` -> acquisizione -> `stop_period` -> `reset_period` -> `close()` NON venga creato alcun `.sqlite3`, `.wal`, `.shm`, `.csv` o cartella sessione.
2. **Verifica Ring Buffer LUT FIFO + Statistiche Cumulative (`V13-MEM-02`):** generare `> 2.500` righe LUT in RAM (`maxlen=2000`), verificare che `len(lut_rows) == 2000` (FIFO) mentre `OnlineWindStatistics` riflette esattamente tutte le `> 2.500` righe generate, e che `reset_period()` azzeri entrambi a `0`.
3. **Verifica Simulatore NMEA MWV nativo (`V13-SIM-01`):** confermare che `SimulatedDataSource` (dopo `FA03`) attraversi realmente `FT702LTStreamFramingBuffer` + `parse_ft702lt_direct_frame()` senza alcun residuo CSV Arduino.
4. **Verifica Startup Direct RS485 Disconnesso (`V13-GUI-01`):** confermare che all'avvio senza `--simulate`, `selected_source_type == DIRECT_RS485`, stato `DISCONNECTED`, nessun COM aperto e nessun controllo Arduino/SQLite/Export presente in GUI.

---

## 3. Verifiche `INVESTIGATE` / Limiti
- **Test fisici hardware (`HW-RS485-01..05`)**: restano `NOT RUN / BLOCKED` finché non è disponibile il convertitore DSD TECH + FT702LT reale.
- **Coerenza requisiti/test**: tutti i 185 test attuali eseguono realmente codice produttivo (nessuno `skip`, nessuno `xfail`, nessun mock che mascheri eccezioni).
