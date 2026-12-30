# FT702LT V1.4 — Checkpoint di Avanzamento (`V14_PROGRESS.md`)

> **Ultimo aggiornamento:** 2026-12-16  
> **Versione finale:** **`FT702LT V1.4 — REAL-TIME WIND MONITORING`** (Architettura **CU-Only**)  
> **Branch Git attivo:** `v1.4-essential-interface`  
> **Baseline V1.3.1 preservata:** tag `v1.3.1-pre-v1.4-baseline` (commit `0c7e30f`)  
> **Baseline V1.4 preservata:** tag `v1.4-pre-v1.5-baseline` (commit `f71c892`)  
> **Stato corrente:** **V1.5 SCIENTIFIC & METROLOGICAL REFINEMENT SOFTWARE COMPLETE (`158/158 PASS`) — PHYSICAL EXPERIMENTAL PROTOCOL E01–E07 PENDING**

---

## 1. Stato delle Fasi e Gate Finali V1.4

| Fase | Contenuto | Stato | Gate |
|---|---|---|---|
| **Hardening Rilevamento COM** | Fallback Registro Windows `SERIALCOMM`, combo COM editabile (`COM4`), auto-refresh hot-plug USB `1,5 s` | **COMPLETATO & VERIFICATO SU COM4** | **PASSED** |
| **Validazione Bussola** | Audit `$WIMWV,266,R,000.0,M,A*3C`, calma rigorosa `0.0 m/s`, smorzamento grafico circolare opzionale (`shortest_angular_delta`, Zero-Work), `9` test dedicati + `WIND_COMPASS_VALIDATION.md` | **COMPLETATO LATO SOFTWARE** | **GATE 1: COMPASS SOFTWARE VERIFIED — PHYSICAL ACCEPTANCE PENDING** |
| **Rimozione DAQ Statistico** | Rimossi `8` moduli (MeasurementPanel, LUT, Statistiche, Scheduler, Recorder, PeriodManager, Statistics), `QTabWidget`/`lower_splitter` (`docs/archive/STATISTICAL_DAQ_ARCHIVED.md`) | **COMPLETATO** | **GATE 2: STATISTICAL DAQ REMOVED — NO ORPHAN DEPENDENCIES** |
| **Semplificazione Finale Sensor Setup** | Rimossi radio strategia, nota arancione, `Avvia disconnesso`, `Interrompi verifica`, `--skip-setup`; dialog compatto (`600×430`), `Continua` solo dopo verifica, annullamento sicuro COM | **COMPLETATO** | **SENSOR SETUP SIMPLIFIED — SAFE SERIAL LIFECYCLE VERIFIED** |
| **Rifinitura Finale GUI Finestra CU** | Rimossi KPI *Stato sensore / Qualità* e *Integrità Checksum*, diagnostica nascosta di default con toggle `Mostra/Nascondi diagnostica`, grafico unificato doppio asse Y (velocità ciano + direzione arancione `0–360°`), riferimento bussola unico `Nord geografico verificato` (`docs/audit/CU_WINDOW_GUI_REFINEMENT.md`) | **COMPLETATO** | **CU WINDOW REFINED — UNIFIED GRAPH & DIAGNOSTICS TOGGLE ENABLED** |
| **Rimozione Definitiva Ambiente QUERY** | Rimossi `mode_selector.py`, `sensor_control_window.py`, `ft702lt_protocol_manager.py`, `command_manager.py` (`-3.069` LOC) e creati `cu_setup_verifier.py` + avvio diretto `App → Sensor Setup → MainWindow` (`docs/audit/FINAL_CU_ONLY_SIMPLIFICATION.md`) | **COMPLETATO** | **QUERY ENVIRONMENT REMOVED — CU-ONLY ARCHITECTURE VERIFIED** |
| **Pulizia Finale Repository & Rimozione Arduino** | Eliminati 5 benchmark obsoleti, 10 audit superati, intera `firmware/` (9 file C++), `serial_protocol.py`, `serial_worker.py`, `test_firmware_protocol.cpp` e tutti i riferimenti Arduino (`docs/audit/FINAL_REPOSITORY_CLEANUP.md`) | **COMPLETATO** | **REPOSITORY CLEAN — ARDUINO COMPLETELY REMOVED** |
| **Audit Forense Bussola (Data vs Rendering)** | Evidenza pre-fix su 9 scenari controllati + `Segoe UI` reale (`docs/audit/COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md`, preservato) | **COMPLETATO (EVIDENZA STORICA)** | **ROOT CAUSE IDENTIFIED** |
| **Ottimizzazione Bussola P1–P4, 60 FPS & Stabilizzazione Circolare** | P1–P4 + `16 ms` `Qt.PreciseTimer` (`~62,5 FPS`) + `CircularDirectionFilter` $O(1)$ ($\tau_{\text{signal}} = 800\text{ ms}$, coerenza $R$ con isteresi `0,25/0,35`, cap grafico `240°/s`, bypass completo su checkbox OFF): opposte `20↔200°` `-100%` (`0,0°`), disperse `-96%`, oscillazioni `±5..±45°` `-84..87%`, rotazioni reali `360°` preservate (`docs/audit/COMPASS_RENDERING_OPTIMIZATION.md`) | **COMPLETATO LATO SOFTWARE** | **CIRCULAR SIGNAL FILTER IMPLEMENTED — PHYSICAL VISUAL ACCEPTANCE PENDING** |
| **Validazione & Graphify** | **`158/158 PASS`** (`21` file, exit `0`), soak `600 s` (`0,92%` CPU tot, `0` err, `0` drop), `graphify update .` sincronizzato (`0` cicli), documentazione aggiornata | **COMPLETATO** | **PASS** |
| **Rifinitura Scientifica e Metrologica V1.5 (`R01–R12`) & Compliance Check `A4781` (2005)** | Modello 10 stadi (`R01–R02`), conformità manuale primario **A4781 Issue 4 (Aug 2005)** + rivalutazione `FL` §3.8.9 p. 24 (media 8 letture, ~1 s), qualità separata `Q1..Q4` (`R03`), convenzione $(u_E,u_N)$ e calma `0,0 m/s` (`R04`), default `SENSOR_RELATIVE`/`UNVERIFIED_OFFSET` (`R05`), `AcquisitionBuffer` `D0/D1` lossless (`R06`), `scientific_analysis.py` offline (`R07–R09`), confronto R10 A/B/C/D (`PROVISIONAL`), grafico lossless `3.600` pt `0,43 ms` (`R11`), CLI offline `tools/experimental_capture.py` (`R12`), `158/158 PASS` (`docs/audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md`) | **COMPLETATO LATO SOFTWARE** | **ORIGINAL HANDBOOK COMPLIANCE — E01–E07 PENDING** |
| **Validazione Fisica Hardware (`data_exp/`)** | **`7` acquisizioni reali `E01–E03` completate su `COM4`** (`4.199` campioni @ `5,00 Hz`, `0` err su `6/7`, grafici `assets/exp_E01..E03_*.png` e tabella GUM/VIM integrati in `docs/`); restano eventuale power-cycle `CUD`/`CUE` e campione tarato `E07` | **E01–E03 COMPLETED — E07 PENDING** | **PARTIAL PASS** |

---

## 2. Decisioni Aperte per l'Utente

1. Accettazione fisica bussola (Gate 1) e completamento prove fisiche residue (vento reale `> 0 m/s`, verifica `CUD`/`CUE` su power-cycle `24 V DC`).
2. Conferma architetturale: mantenere i `3` thread CU attuali (`0,92%` CPU tot, `0` drop) oppure consolidare a `2` thread ([audit/MULTITHREADING_EVALUATION.md](audit/MULTITHREADING_EVALUATION.md)).
3. Consolidamento Git locale (commit definitivo della V1.4 pulita) ed eventuale rimozione opzionale di `docs/archive/STATISTICAL_DAQ_ARCHIVED.md`.
