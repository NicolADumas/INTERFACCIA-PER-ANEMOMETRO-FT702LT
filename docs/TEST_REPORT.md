# Report di Verifica e Test — FT702LT V1.4 (*Real-Time Wind Monitoring*)

**Data:** 2026-12-16  
**Versione verificata:** `1.4.0` (*Real-Time Wind Monitoring*, architettura **CU-Only**, branch `v1.4-essential-interface`)  
**Ambiente:** Windows 11 (`10.0.26300`), Python `3.14.0`, Pytest `9.2.0`, 8 CPU logiche, Qt `offscreen` per test/benchmark automatici.

---

## 1. Riepilogo Generale delle Verifiche

| Verifica | Esito | Evidenza |
|---|---|---|
| Audit statico & Graphify (`gui_python/`) | **PASS** | `32` file Python (`25` operativi), `9.577` LOC, `55` classi, `384` funzioni, `0` cicli di importazione, `0` riferimenti Arduino/QUERY orfani |
| Suite automatica Pytest completa | **152 / 152 PASS** | `0` failed, `0` skipped, `0` xfailed (exit `0`) su `20` file di test (inclusi test P1–P4, 60 FPS e `CircularDirectionFilter`) |
| Stabilizzazione Segnale Circolare & 60 FPS (`COMPASS_RENDERING_OPTIMIZATION.md`) | **PASS** | `CircularDirectionFilter` ($\tau_{\text{signal}} = 800\text{ ms}$, coerenza $R$, cap `240°/s`): `±5°/±15°/±45°` ridotti dell'`84–87%`, opposte `20↔200°` ridotte da `2.004,5°` a `0,0°` (`-100%`), disperse ridotte del `96%`, rotazioni reali `360°` preservate (`R_min = 0,76`), `~62,5 FPS`, `0` rebuild `QPixmap`, Zero-Work intatto |
| Benchmark & Soak Test Software CU `10 min` (`600,01 s`) | **PASS** | `benchmarks/results/v14_monitoring_soak_600s.json`: CU Live `5 Hz` `0,83%` CPU tot; Soak `600 s` `0,92%` CPU tot, `3.000/3.000` campioni validi nel Ring Buffer, `0` errori, `0` drop, `3/3` thread |
| Evidenza hardware preliminare CU (`COM4` reale) | **PRELIMINARY POSITIVE** | DSD TECH FTDI su `COM4`, `19200 8N1`: `987/987` validi, `0` errori checksum, `0` timeout, `0` persi (`$WIMWV,266,R,000.0,M,A*3C`) |
| Prove fisiche residue (bussola vento `> 0 m/s` & power-cycle `CUD`/`CUE`) | **PENDING** | Richiede prova fisica bussola con vento reale `> 0 m/s` e verifica fisica `CUD`/`CUE` su power-cycle `24 V DC` reale |

---

## 2. Suite Automatica Pytest (`152 / 152 PASS` su 20 File)

Sono stati rimossi esclusivamente i test dedicati all'ambiente QUERY (`test_v14_protocol_and_command_manager.py`, `test_v14_modes_and_control_gui.py`) e al protocollo legacy Arduino (`test_firmware_protocol.cpp` + 6 unit test CSV Arduino / `ArduinoMillisUnwrapper`); sono stati consolidati i test CU-only (`test_v14_cu_setup_and_startup.py`, `test_v14_cu_window_refinement.py`) e l'igiene teardown Qt (`tests/conftest.py`).

| Gruppo / File di Test | Ambito Verificato | Esito |
|---|---|---|
| Avvio Diretto & Setup CU-Only (`tests/test_v14_cu_setup_and_startup.py` — **5 test**) | Assenza moduli QUERY / Mode Selector, controlli concordati e layout compatto, rilevamento/inserimento manuale COM, verifica passiva CU (`0` TX), configurazione automatica `SV?→CUE` e finestra `CUD < 4 s`, timeout e blocco ingresso senza verifica, annullamento mid-verifica con chiusura sicura COM, rilascio COM pre-handoff | **5/5 PASS** |
| Rifinitura Finestra CU (`tests/test_v14_cu_window_refinement.py` — **5 test**) | Rimozione KPI *Stato sensore / Qualità* e *Integrità Checksum* (backend intatto), diagnostica nascosta di default + toggle `Mostra/Nascondi diagnostica` + recupero spazio, grafico unificato doppio asse Y (velocità ciano + direzione arancione `0–360°` + break `NaN`), riferimento unico `Nord geografico verificato` + coerenza offset + smorzamento circolare, zero sovrapposizioni | **5/5 PASS** |
| Bussola V1.4, P1–P4, 60 FPS & `CircularDirectionFilter` (`tests/test_v14_compass_validation.py` — **5 test**) | Frame reale `$WIMWV,266,R,000.0,M,A*3C`, P1–P4, `16 ms` `Qt.PreciseTimer`, filtro circolare $O(1)$ (`τ_signal = 800 ms`), coerenza $R$, direzioni opposte (`0°` spin), rotazione reale `360°`, calma prolungata, bypass OFF | **5/5 PASS** |
| Protocollo, Validazione & Direct RS485 (`test_checksum.py`, `test_data_validation.py`, `test_serial_protocol.py`, `test_direct_rs485_integration.py`) | XOR checksum, `$WIMWV`/`$WI,WVP=`, `CUE`/`CUD`, framing `512 B`, validazione fisica, calma `0.0 m/s`, offset, ricezione continua | **PASS** |
| GUI, Responsive, Display Settings & Zero-Work (`test_gui_refinement.py`, `test_responsive_architecture.py`, `test_display_settings.py`, `test_v12_rendering_zerowork.py`, `test_v121_gui_memory_lifecycle.py`) | 5 profili responsive (`1280×720 .. 3840×2160`), zero clipping e zero sovrapposizioni, Display Settings, Zero-Work, memoria limitata | **PASS** |
| Concorrenza, Buffer, Integrazione & Prestazioni (`test_integration.py`, `test_performance.py`, `test_v12_buffer_storage.py`, `test_v12_daq_concurrency.py`, `test_v12_reliability_health_campaigns.py`, `test_v121_campaign_diagnostics_integration.py`, `test_v121_protocol_daq_correctness.py`, `test_v13_university_ram_only.py`) | Ring Buffer NumPy `O(1)`, bounded queue, guardia duplicati, RAM-only, assenza simulazione runtime, gestione errori/porte occupate/disconnessione | **PASS** |
| **TOTALE** | **20 file di test** (`0` failed, `0` skipped, exit `0`) | **152 / 152 PASS** |

---

## 3. Benchmark CU e Soak Test Software `600 s` (`benchmarks/results/v14_monitoring_soak_600s.json`)

| Scenario / Metrica | Valore Misurato |
|---|---|
| **Idle CU (`15,00 s`)** | `0,52%` 1-core (`0,07%` tot), `2` thread, `268` handle, `112,32 MB` WS |
| **CU Live Monitoring `5 Hz` (`15,01 s`)** | **`6,66%` 1-core (`0,83%` tot)**, `3` thread, `5,00 Hz`, `0` drop, `131,42 MB` WS |
| **Soak Test Continuo `10 min` (`600,01 s` @ `5,00 Hz`)** | **`7,38%` 1-core (`0,92%` tot)**, `3 → 3` thread, `271 → 262` handle, WS picco `131,99 MB` (fine `61,07 MB`), Private `320,48 → 322,35 MB` (`+1,87 MB`), **`3.000/3.000` campioni validi** nel Ring Buffer, **`0` errori**, **`0` drop**, `sample_queue_hwm = 1` |

---

## 4. Distinzione Software vs Hardware

- **Validazione software:** completa (`152/152 PASS` + benchmark P1–P4 / 60 FPS / filtro circolare + soak `600 s` mediante mock seriali confinati in `tests/` e `benchmarks/`).
- **Evidenza reale preliminare (`COM4`):** `987/987` campioni validi su DSD TECH FTDI a `19200 8N1` (`$WIMWV,266,R,000.0,M,A*3C`).
- **Prove fisiche ancora `PENDING`:**
  1. Accettazione fisica bussola (Gate 1) con vento reale `> 0 m/s` e smorzamento circolare opzionale.
  2. Prova fisica completa `CUD`/`CUE` su power-cycle `24 V DC` e verifica disconnessione/riconnessione manuale del convertitore USB-RS485.
