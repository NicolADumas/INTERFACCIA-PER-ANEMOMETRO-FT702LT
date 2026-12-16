# Report Finale — Rimozione Definitiva Ambiente QUERY e Architettura CU-Only (`FINAL_CU_ONLY_SIMPLIFICATION.md`)

> **Data:** 2026-12-16  
> **Versione finale:** **`FT702LT V1.4 — REAL-TIME WIND MONITORING`**  
> **Branch Git attivo:** `v1.4-essential-interface` (baseline V1.3.1 preservata nel tag `v1.3.1-pre-v1.4-baseline`, commit `0c7e30f`)  
> **Validazione software:** **`156 / 156 PASS`** (`20` file di test, `70,73 s`, exit `0`), Graphify `1.442` nodi / `3.797` archi / `95` community, **`0` cicli di importazione**, **`0` dipendenze orfane QUERY**.  
> **Validazione hardware (`FA05`):** Evidenza preliminare positiva in CU su `COM4` (DSD TECH FTDI, `19200 8N1`, `987/987` campioni validi, ultimo frame `$WIMWV,266,R,000.0,M,A*3C`); accettazione fisica bussola con vento `> 0 m/s` e gate completo `FA05` ancora **`PENDING`**.

---

## 1. Motivazione della Semplificazione

Con l'autorizzazione definitiva dell'utente, l'applicazione desktop del progetto universitario (*Sensors and Transducers — Politecnico di Bari*) è stata focalizzata su un **unico ambiente operativo essenziale**: il **monitoraggio continuo in tempo reale delle misure del trasduttore FT702LT in modalità Continuous Update (`CU`)**.

L'eliminazione dell'ambiente *QUERY / Sensor Control* e del *Mode Selector* intermedio:
- Riduce drasticamente la complessità del codice applicativo (**`-2.603` LOC / `-20,5%`** rispetto alla V1.4 dual-mode; **`-4.632` LOC / `-31,5%`** rispetto alla V1.4 pre-semplificazione DAQ).
- Rende il flusso di avvio immediato e lineare: **Avvio → Setup Sensore → Verifica CU → Monitoraggio Real-Time**.
- Elimina ogni duplicazione di interfacce seriali, cataloghi comandi e finestre di interrogazione manuale, preservando esclusivamente i primitivi tecnici (`CUD`, `CUE`, handshake `SV?`) indispensabili per configurare e verificare il flusso CU.

---

## 2. Componenti Eliminati vs Sostituiti

### 2.1 Moduli Runtime Rimossi Integralmente (4 moduli, `3.069` LOC)
| Modulo Eliminato | LOC | Responsabilità Rimossa |
|---|---:|---|
| `gui_python/gui/mode_selector.py` | 194 | Schermata iniziale `ModeSelectorDialog` ed enum `OperatingMode` |
| `gui_python/gui/sensor_control_window.py` | 701 | Finestra `SensorControlWindow`, catalogo comandi, TX/RX manuale, cronologia RAM `200` voci |
| `gui_python/communication/ft702lt_protocol_manager.py` | 994 | Catalogo 18 famiglie comandi, blocchi SET/reset/calibrazione, decoder risposte QUERY |
| `gui_python/communication/command_manager.py` | 1.180 | Gestore 1-pending QUERY (`send_query`), `DL`, risposte multi-linea `PR?`, tracking frame inattesi |

### 2.2 Moduli Nuovi e Rifattorizzati (CU-Only)
| Modulo | LOC | Responsabilità Effettiva |
|---|---:|---|
| `gui_python/communication/cu_setup_verifier.py` *(nuovo)* | 570 | Verificatore seriale CU-only (`FT702LTCUSetupVerifier`): apertura/chiusura COM temporanea, ascolto passivo prioritario (`0` TX), handshake tecnico `SV?`, finestra `CUD` `< 4 s`, attivazione `CUEsssss` e verifica obbligatoria di `>= 2` frame validi |
| `gui_python/gui/sensor_setup_dialog.py` *(rifattorizzato)* | 529 | Dialog compatto CU-only con i soli controlli concordati (`Porta COM`, `Aggiorna porte`, `Baud rate`, `Listener ID`, `Intervallo CU`, `Apri porta COM`, `Avvia verifica`, stato dinamico, log diagnostico, `Annulla`, `Continua` solo se verificato) |
| `gui_python/main.py` *(rifattorizzato)* | 110 | Avvio diretto `GuidedSensorSetupDialog → MainWindow` (rimossi `ModeSelectorDialog`, `--mode`, `SensorControlWindow`) |

### 2.3 Test e Documentazione Rimossi / Consolidati
- Rimossi test esclusivi QUERY: `tests/test_v14_protocol_and_command_manager.py`, `tests/test_v14_modes_and_control_gui.py`.
- Aggiunti test CU-only dedicati: `tests/test_v14_cu_setup_and_startup.py` (`5/5 PASS`).
- Aggiornato `benchmarks/v14_benchmark_and_soak.py` (rimossi scenari QUERY, preservati `idle_cu`, `cu_live_monitoring_5hz` e soak `600 s`).
- Rimossi `docs/FT702LT_COMMAND_REFERENCE.md` e `docs/audit/V14_IMPLEMENTATION_REPORT.md` (consolidati nel presente report).

---

## 3. Architettura Risultante (`CU-Only`)

```mermaid
flowchart TB
    START["gui_python/main.py\n(Avvio diretto, zero Mode Selector)"] --> SETUP["GuidedSensorSetupDialog\nCOM (auto / hot-plug / manuale) + Baud + ID + Intervallo CU\nFT702LTCUSetupVerifier: Passivo → SV? → CUD 4 s / CUE\nContinua abilitato solo dopo verifica CU → chiude COM setup"]
    SETUP --> MW["MainWindow (CU — Real-Time Wind Monitoring)\nDirectRS485DataSource → Queue(2048) → AcquisitionController → RingBuffer(12000)\nGrafico Unificato (Vel. ciano + Dir. arancione 0–360°) + Bussola (Nord geogr.)\nKPI Essenziali + Diagnostica Collassabile (nascosta di default) + Design System V1.1"]
```

- **Un solo flusso applicativo, una sola porta COM, un solo handle seriale aperto in ogni istante.**
- **Componenti protetti integralmente preservati:** DSD TECH USB-RS485, rilevamento COM + Registro Windows + hot-plug USB, PySerial, protocollo NMEA `$WIMWV` + Polar `$WI,WVP=`, checksum XOR, validazione fisica, calma `0,0 m/s`, grafico unificato doppio asse Y (velocità ciano + direzione arancione), Ring Buffer NumPy `O(1)`, bussola (`Nord geografico verificato` + offset + smorzamento circolare grafico opzionale + cache `QPixmap`), diagnostica collassabile + log RAM `150` righe, Design System V1.1, Responsive Controller, Display Settings, Preferences e Zero-Work.

---

## 4. Confronto Quantitativo Prima / Dopo

| Metrica (`gui_python/`) | V1.4 Pre-Rimozione DAQ | V1.4 Dual-Mode (CU + QUERY) | V1.4 Finale CU-Only (Attuale) | Delta vs Dual-Mode |
|---|---:|---:|---:|---:|
| File Python totali | `45` (`38` operativi) | `37` (`30` operativi) | **`34` (`27` operativi)** | **`-3` moduli (`-10,0%`)** |
| Righe di codice (`LOC`) | `14.701` | `12.672` | **`10.069`** | **`-2.603` LOC (`-20,5%`)** |
| Classi Python | `90` | `73` | **`60`** | **`-13` classi (`-17,8%`)** |
| Funzioni / Metodi | `510` | `437` | **`388`** | **`-49` funzioni (`-11,2%`)** |
| Nodi / Archi / Community Graphify | `1.749` / `4.917` / `90` | `1.601` / `4.240` / `103` | **`1.442` / `3.797` / `95`** | `-159` nodi, `-443` archi |
| Cicli di importazione | `0` | `0` | **`0`** | Invariato |
| Dipendenze ambiente QUERY | Presenti | Presenti | **`0` (verificato)** | Rimozione integrale |
| Thread attivi a regime (CU live) | `3` | `3` | **`3`** *(+1 effimero solo in setup)* | Invariato |
| Dipendenze runtime esterne | `PySide6, pyqtgraph, numpy, pyserial` | `PySide6, pyqtgraph, numpy, pyserial` | **`PySide6, pyqtgraph, numpy, pyserial`** | Nessuna nuova dipendenza |
| Suite Pytest completa | `180 / 180 PASS` | `163 / 163 PASS` | **`156 / 156 PASS`** (`20` file, `70,73 s`, exit `0`) | `100% PASS` |

---

## 5. Verifica Software vs Stato Hardware (`FA05`)

- **Validazione software (COMPLETA):** `156/156` test Pytest PASS (inclusi `test_v14_cu_setup_and_startup.py`, `test_v14_cu_window_refinement.py`, `test_v14_compass_validation.py`, `test_direct_rs485_integration.py`, `test_responsive_architecture.py`, `test_display_settings.py`, `test_v12_rendering_zerowork.py`, `test_v121_gui_memory_lifecycle.py`) + soak test software `600,01 s` @ `5 Hz` (`0,92%` CPU tot, `3.000/3.000` campioni validi, `0` errori, `0` drop).
- **Validazione hardware (`FA05`):** evidenza preliminare positiva in CU su `COM4` (`987/987` campioni validi, `$WIMWV,266,R,000.0,M,A*3C`); restano aperte l'accettazione fisica della bussola con vento reale `> 0 m/s`, la verifica fisica di `CUD`/`CUE` su power-cycle reale e la decisione utente sulla rimozione dei residui legacy Arduino (`firmware/ft702lt_uno/`, `serial_worker.py`, `serial_protocol.py`) al termine di `FA05`.
