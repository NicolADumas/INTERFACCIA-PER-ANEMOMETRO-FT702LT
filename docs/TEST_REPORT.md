# Report di Verifica e Test — FT702LT V1.4 (*Real-Time Wind Monitoring*)

**Data:** 2026-12-16  
**Versione verificata:** `1.4.0` + **Rifinitura Scientifica e Metrologica V1.5** (*Real-Time Wind Monitoring*, architettura **CU-Only**, branch `v1.4-essential-interface`)  
**Ambiente:** Windows 11 (`10.0.26300`), Python `3.14.0`, Pytest `9.2.0`, 8 CPU logiche, Qt `offscreen` per test/benchmark automatici.

---

## 1. Riepilogo Generale delle Verifiche

| Verifica | Esito | Evidenza |
|---|---|---|
| Audit statico & Graphify (`gui_python/`) | **PASS** | `33` file Python (`26` operativi), `10.182` LOC, `65` classi, `403` funzioni, `0` cicli di importazione, `0` riferimenti Arduino/QUERY orfani (+ `tools/experimental_capture.py` offline `241` LOC) |
| Suite automatica Pytest completa | **158 / 158 PASS** | `0` failed, `0` skipped, `0` xfailed (exit `0`) su `21` file di test (inclusi `6` test V1.5: `Q1..Q4`, `D0/D1`, `scientific_analysis.py`, `experimental_capture.py`) |
| Confronto Filtri R10 (A/B/C/D) & Grafico Lossless R11 (`SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md`) | **PASS (PROVISIONAL)** | Verifica analitica $R(t)=|2e^{-t/\tau}-1|$ con `max_abs_diff = 0,00000`; Config D riduce opposte `20↔200°` da `5.220°` (A) / `1.457°` (C) a `0,0°` preservando rotazione `360°` (`PROVISIONAL` in attesa di `E01–E06`); grafico unificato lossless `3.000` pt (`600 s @ 5 Hz`) in `0,43 ms` medi (`P95 = 0,40 ms`) |
| Benchmark & Soak Test Software CU `10 min` (`600,01 s`) | **PASS** | `benchmarks/results/v14_monitoring_soak_600s.json`: CU Live `5 Hz` `0,83%` CPU tot; Soak `600 s` `0,92%` CPU tot, `3.000/3.000` campioni validi nel Ring Buffer, `0` errori, `0` drop, `3/3` thread |
| Evidenza sperimentale reale (`COM4`, `data_exp/`) | **E01–E03 COMPLETED (`4.199` campioni)** | `7` acquisizioni reali `120 s @ 5,00 Hz` (aria ferma `96–97%` calma, ventilatore `1,94/2,20 m/s` `R=0,94`, rotazione `R=0,77–0,79`); grafici `docs/audit/assets/exp_E01..E03_*.png` |
| Prove residue (power-cycle `CUD`/`CUE` & campione tarato `E07`) | **PENDING** | Richiede eventuale verifica fisica `CUD`/`CUE` su power-cycle `24 V DC` e riferimento campione tarato (`E07`) |

---

## 2. Suite Automatica Pytest (`158 / 158 PASS` su 21 File)

Sono stati rimossi esclusivamente i test dedicati all'ambiente QUERY (`test_v14_protocol_and_command_manager.py`, `test_v14_modes_and_control_gui.py`) e al protocollo legacy Arduino (`test_firmware_protocol.cpp` + 6 unit test CSV Arduino / `ArduinoMillisUnwrapper`); sono stati consolidati i test CU-only (`test_v14_cu_setup_and_startup.py`, `test_v14_cu_window_refinement.py`) e l'igiene teardown Qt (`tests/conftest.py`).

| Gruppo / File di Test | Ambito Verificato | Esito |
|---|---|---|
| Avvio Diretto & Setup CU-Only (`tests/test_v14_cu_setup_and_startup.py` — **5 test**) | Assenza moduli QUERY / Mode Selector, controlli concordati e layout compatto, rilevamento/inserimento manuale COM, verifica passiva CU (`0` TX), configurazione automatica `SV?→CUE` e finestra `CUD < 4 s`, timeout e blocco ingresso senza verifica, annullamento mid-verifica con chiusura sicura COM, rilascio COM pre-handoff | **5/5 PASS** |
| Rifinitura Finestra CU (`tests/test_v14_cu_window_refinement.py` — **5 test**) | Rimozione KPI *Stato sensore / Qualità* e *Integrità Checksum* (backend intatto), diagnostica nascosta di default + toggle `Mostra/Nascondi diagnostica` + recupero spazio, grafico unificato doppio asse Y (velocità ciano + direzione arancione `0–360°` + break `NaN`), riferimento di default `Relativo al sensore (non verificato)` (R05) + coerenza offset + smorzamento circolare, zero sovrapposizioni | **5/5 PASS** |
| Rifinitura Scientifica e Metrologica V1.5 (`tests/test_v15_scientific_metrology.py` — **6 test**) | Qualità separata `Q1..Q4` + `CALMA` (`$WIMWV,266,R,000.0,M,A*3C`), riferimento `SENSOR_RELATIVE`/`UNVERIFIED_OFFSET`, `D0/D1` lossless `get_raw_snapshot()`, grafico `3.600` pt lossless + decimation simmetrica, statistica scalare/circolare/vettoriale $(u_E,u_N)$/AR(1) $N_{\text{eff}}$/GUM-VIM, verifica analitica $R(t)=|2e^{-t/\tau}-1|$, `tools/experimental_capture.py` CSV + `.meta.json` | **6/6 PASS** |
| Bussola V1.4, P1–P4, 60 FPS & `CircularDirectionFilter` (`tests/test_v14_compass_validation.py` — **5 test**) | Frame reale `$WIMWV,266,R,000.0,M,A*3C`, P1–P4, `16 ms` `Qt.PreciseTimer`, filtro circolare $O(1)$ (`τ_signal = 800 ms`), coerenza $R$, direzioni opposte (`0°` spin), rotazione reale `360°`, calma prolungata, bypass OFF | **5/5 PASS** |
| Protocollo, Validazione & Direct RS485 (`test_checksum.py`, `test_data_validation.py`, `test_serial_protocol.py`, `test_direct_rs485_integration.py`) | XOR checksum, `$WIMWV`/`$WI,WVP=`, `CUE`/`CUD`, framing `512 B`, validazione fisica, calma `0.0 m/s`, offset, ricezione continua | **PASS** |
| GUI, Responsive, Display Settings & Zero-Work (`test_gui_refinement.py`, `test_responsive_architecture.py`, `test_display_settings.py`, `test_v12_rendering_zerowork.py`, `test_v121_gui_memory_lifecycle.py`) | 5 profili responsive (`1280×720 .. 3840×2160`), zero clipping e zero sovrapposizioni, Display Settings, Zero-Work, memoria limitata | **PASS** |
| Concorrenza, Buffer, Integrazione & Prestazioni (`test_integration.py`, `test_performance.py`, `test_v12_buffer_storage.py`, `test_v12_daq_concurrency.py`, `test_v12_reliability_health_campaigns.py`, `test_v121_campaign_diagnostics_integration.py`, `test_v121_protocol_daq_correctness.py`, `test_v13_university_ram_only.py`) | Ring Buffer NumPy `O(1)`, bounded queue, guardia duplicati, RAM-only, assenza simulazione runtime, gestione errori/porte occupate/disconnessione | **PASS** |
| **TOTALE** | **21 file di test** (`0` failed, `0` skipped, exit `0`) | **158 / 158 PASS** |

---

## 3. Benchmark CU e Soak Test Software `600 s` (`benchmarks/results/v14_monitoring_soak_600s.json`)

| Scenario / Metrica | Valore Misurato |
|---|---|
| **Idle CU (`15,00 s`)** | `0,52%` 1-core (`0,07%` tot), `2` thread, `268` handle, `112,32 MB` WS |
| **CU Live Monitoring `5 Hz` (`15,01 s`)** | **`6,66%` 1-core (`0,83%` tot)**, `3` thread, `5,00 Hz`, `0` drop, `131,42 MB` WS |
| **Soak Test Continuo `10 min` (`600,01 s` @ `5,00 Hz`)** | **`7,38%` 1-core (`0,92%` tot)**, `3 → 3` thread, `271 → 262` handle, WS picco `131,99 MB` (fine `61,07 MB`), Private `320,48 → 322,35 MB` (`+1,87 MB`), **`3.000/3.000` campioni validi** nel Ring Buffer, **`0` errori**, **`0` drop**, `sample_queue_hwm = 1` |

---

## 4. Distinzione Software vs Hardware

- **Validazione software:** completa (`158/158 PASS` + benchmark R10 A/B/C/D, R11 `3.000` pt lossless `0,43 ms` + soak `600 s` mediante mock seriali confinati in `tests/` e `benchmarks/`).
- **Evidenza reale preliminare (`COM4`):** `987/987` campioni validi su DSD TECH FTDI a `19200 8N1` (`$WIMWV,266,R,000.0,M,A*3C`).
- **Prove fisiche ancora `PENDING`:** protocollo sperimentale `E01–E07` ([audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md](audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md) §16: verifica configurazione interna sensore, calma `0,0 m/s`, flusso stazionario, step direzionali, oscillazioni, disconnessione/power-cycle `CUD`/`CUE`, durata prolungata).
