# Stato Finale del Sistema — FT702LT V1.4 (*Real-Time Wind Monitoring*)

**Documento principale di riferimento per lo studio del progetto universitario (*Sensors and Transducers — Politecnico di Bari*).**

> **Versione:** `1.4.0` + **Rifinitura Scientifica e Metrologica V1.5** — *Real-Time Wind Monitoring* (Architettura **CU-Only**)  
> **Branch Git attivo:** `v1.4-essential-interface` (baseline V1.3.1: tag `v1.3.1-pre-v1.4-baseline`, `0c7e30f`; baseline V1.4: tag `v1.4-pre-v1.5-baseline`, `f71c892`)  
> **Stato software:** **Completo e verificato lato software** (`158/158` test Pytest PASS su `21` file, exit `0`, inclusi `6` test matematici/metrologici V1.5; soak test software da `600 s` `0,92%` CPU tot; qualità separata `Q1..Q4`, riferimento `SENSOR_RELATIVE`, Ring Buffer `D0/D1` lossless, grafico unificato lossless `3.600` pt `0,43 ms`, analisi offline `scientific_analysis.py`, acquisizione sperimentale offline `tools/experimental_capture.py`; Graphify sincronizzato, `0` cicli di importazione, `0` dipendenze Arduino/QUERY).  
> **Report Rifinitura V1.5:** [audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md](audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md).  
> **Stato bussola (Gate 1 + P1–P4 + Config D):** **`PROVISIONAL — SOFTWARE VERIFIED, PHYSICAL & METROLOGICAL ACCEPTANCE PENDING`** ([audit/WIND_COMPASS_VALIDATION.md](audit/WIND_COMPASS_VALIDATION.md), [audit/COMPASS_RENDERING_OPTIMIZATION.md](audit/COMPASS_RENDERING_OPTIMIZATION.md)).  
> **Stato hardware:** **`PHYSICAL EVIDENCE E01–E03 COMPLETED ON COM4 (4.199 SAMPLES) — E07 CALIBRATED REFERENCE PENDING`** (`7` acquisizioni reali da `120 s` @ `5,00 Hz` su DSD TECH FTDI `COM4`, `19200 8N1`, in `data_exp/` con grafici `docs/audit/assets/exp_E01..E03_*.png`; `E01` aria ferma `96–97%` calma, `E02` ventilatore `1,94 / 2,20 m/s` `R=0,94`, `E03` rotazione `R=0,77–0,79`; restano solo eventuale verifica power-cycle `CUD`/`CUE` e confronto con campione tarato `E07`).

---

## 1. Hardware e Principio Fisico del Trasduttore

*(Studio fisico completo in [FT702LT_SENSOR_STUDY.md](FT702LT_SENSOR_STUDY.md); schema cablaggio e sicurezza `24 V DC` in [WIRING.md](WIRING.md).)*

- **Trasduttore:** anemometro ultrasonico a stato solido **FT Technologies FT702LT** (versione digitale RS485; manuale primario **A4781, Issue 4, August 2005**, fonte complementare **A4206-4-EN, Luglio 2017** solo per caratteristiche compatibili).
- **Principio fisico:** **risonanza acustica (*Acu-Res®*)** in cavità aperta — **non** tempo di volo (ToF). Un anello di controllo mantiene l'onda acustica stazionaria in risonanza compensando automaticamente temperatura, pressione e umidità dell'aria; il flusso orizzontale induce uno sfasamento differenziale proporzionale a $(v_x, v_y)$, da cui velocità (`0–50 m/s`, risoluzione `0,1 m/s`) e direzione (`0–359°`, risoluzione `1°`).
- **Catena hardware finale:**
  ```text
  Alimentatore 24 V DC (manuale ON/OFF)
          │
          ▼
  FT702LT (RS485 digitale, CU) ──► DSD TECH USB-RS485 ──► Porta COM Windows (es. COM4) ──► PySerial (Python V1.4)
  ```
- **Rimozione definitiva Arduino legacy:** `firmware/ft702lt_uno/` (`1.277` LOC C++), `serial_worker.py`, `serial_protocol.py` e tutti i riferimenti esclusivi Arduino sono stati **rimossi definitivamente** ([audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md)); restano preservati nello storico Git (tag `v1.3.1-pre-v1.4-baseline`, `0c7e30f`).

---

## 2. Tecnologie e Librerie Impiegate

*(Audit dettagliato in [audit/GUI_TECHNOLOGY_AUDIT.md](audit/GUI_TECHNOLOGY_AUDIT.md).)*

| Libreria / Tecnologia | Strato | Ruolo nel Sistema |
|---|---|---|
| **Python 3.11+ (`3.14.0`)** | Runtime | Linguaggio principale; `threading`, `queue.Queue`, `collections.deque`, `dataclasses`, `time.monotonic_ns`, fallback Registro Windows `SERIALCOMM`. |
| **`pyserial`** | Comunicazione | Accesso diretto alle porte COM Windows/Linux (`8N1`, flow control `None`, timeout non bloccante), zero dipendenza LabVIEW/VISA. |
| **`numpy`** | Buffer & Grafico | Ring buffer circolare `O(1)` (`12.000` campioni) con separazione livelli `D0/D1/D3` (`get_raw_snapshot()`), grafico lossless `3.600` pt e downsampling simmetrico peak-preserving. |
| **`PySide6` (Qt 6)** | GUI Desktop | Interfaccia nativa Windows High-DPI, Design System V1.1, Signal/Slot thread-safe, `QPainter`/`QPixmap` (bussola), `QTimer`, QSS. |
| **`pyqtgraph`** | Grafico Unificato | Doppio asse Y a bassa latenza (`t ≥ 0 s`, velocità ciano a sinistra, direzione arancione `0–360°` a destra, lossless `600 s @ 5 Hz = 3.000` pt in `0,43 ms`, gap `NaN`). |
| **`pytest`** *(solo dev)* | Validazione | Suite riproducibile di `158` test su `21` file con mock seriali confinati esclusivamente in `tests/`. |

---

## 3. Protocollo FT702LT (Sottoinsieme CU-Only)

*(Dettaglio completo in [FT702LT_PROTOCOL_REPORT.md](FT702LT_PROTOCOL_REPORT.md), [FT702LT_PROTOCOL_COMPLIANCE.md](FT702LT_PROTOCOL_COMPLIANCE.md) e [FT702LT_OPERATING_MODES.md](FT702LT_OPERATING_MODES.md).)*

- **Trasporto:** RS485 half-duplex, ASCII puro (`0x20..0x7E` + `\r\n`), `8N1`, baud `19200` (default) o `9600` / `38400`, framing limitato `128 B` frame / `512 B` buffer (`FT702LTStreamFramingBuffer`), rigetto esplicito `NON_ASCII`.
- **Checksum XOR obbligatorio:** XOR a 8 bit tra `$` e `*`, due cifre hex maiuscole (`format_xor_checksum`). Wildcard `//` e `*//` disabilitati nell'uso ordinario.
- **Formati misure Continuous Update conformi ad A4206-4-EN:**
  - NMEA 0183 primario (osservato su `COM4`): **`$WIMWV,045,R,020.0,M,A*3D\r\n`** (unità esclusivamente `M`, stato `A`/`V`).
  - Polar FT702LT: **`$WI,WVP=020.0,045,0*73\r\n`** (stato `"0"` valido).
- **Primitivi tecnici di setup CU (`FT702LTCUSetupVerifier`):** ascolto passivo prioritario (`0` TX), handshake tecnico `SV?` solo su linea silenziosa, `CUD` nella finestra `< 4 s` dall'accensione `24 V DC`, attivazione `CUEsssss` e verifica obbligatoria di almeno 2 frame validi. Nessun ambiente QUERY o modifica permanente di parametri interni del sensore.

---

## 4. Flusso Operativo Diretto (CU-Only)

```mermaid
flowchart TB
    APP["gui_python/main.py"] --> SETUP["GuidedSensorSetupDialog\nCOM (auto / hot-plug / manuale) → Apri porta COM\nFT702LTCUSetupVerifier: Passivo → SV? → CUD 4 s / CUE\nContinua abilitato solo se verificato → chiude COM setup"]
    SETUP --> MW["MainWindow (CU — Real-Time Wind Monitoring)\nDirectRS485DataSource → AcquisitionController → RingBuffer(12000)\nGrafico Unificato (Vel. ciano + Dir. arancione) + Bussola (Nord geogr.)\nKPI Essenziali + Diagnostica Collassabile (nascosta di default)"]
```

- **Nessun Mode Selector, nessuna finestra QUERY, un solo handle COM aperto in ogni istante.**
- **Accesso subordinato alla verifica reale:** il pulsante `Continua` si abilita esclusivamente dopo verifica positiva della comunicazione CU; `Annulla` e la chiusura finestra interrompono il worker e rilasciano la porta COM in sicurezza.

---

## 5. Architettura, Inventario Moduli e Responsabilità

*(Diagramma strutturale completo in [ARCHITECTURE.md](ARCHITECTURE.md); dettaglio semplificazioni in [audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md), [audit/FINAL_CU_ONLY_SIMPLIFICATION.md](audit/FINAL_CU_ONLY_SIMPLIFICATION.md) e [audit/CU_WINDOW_GUI_REFINEMENT.md](audit/CU_WINDOW_GUI_REFINEMENT.md).)*

Totale codice applicativo `gui_python/`: **33 file Python** (`26` moduli operativi + `7` `__init__.py`), **`10.182` LOC**, **`65` classi**, **`403` funzioni/metodi**, **`0` cicli di importazione**, **`0` dipendenze da Arduino, QUERY, SQLite, export GUI, simulazione runtime o DAQ statistico**. Tool CLI offline dedicato alle prove sperimentali: `tools/experimental_capture.py` (`241` LOC, invocabile esplicitamente, nessuna persistenza automatica in GUI).

### 5.1 Nucleo Scientifico e Comunicazione (Indipendente dalla GUI)

| Modulo | LOC | Classi / Funzioni Chiave | Input → Output |
|---|---:|---|---|
| `core/models.py` / `config.py` / `clock.py` / `events.py` / `application_state.py` | 611 | `WindSample`, `MetrologicalQuality` (`Q1..Q4`), `DirectionReference` (`SENSOR_RELATIVE` default), `DiagnosticsSnapshot`, `RevisionSnapshot` (`4` contatori), `AppConfig` (`calm = 0.0 m/s`), `SystemClock`, `ApplicationState` | Tipi immutabili condivisi, 4 dimensioni di qualità, tempo monotono/UTC, stato thread-safe |
| `communication/ft702lt_direct_protocol.py` | 891 | `compute_xor_checksum`, `validate_ft702lt_id`, `parse_nmea_mwv_frame`, `parse_ft702lt_wvp_frame`, `build_ft702lt_cue/cud_command`, `FT702LTStreamFramingBuffer` | Byte RS485 → frame ASCII e misure validate |
| `communication/cu_setup_verifier.py` | 570 | `FT702LTCUSetupVerifier`, `CUSetupVerificationResult` | Verifica automatica CU (passivo / `SV?` / `CUD` 4 s / `CUE`) + rilascio sicuro COM |
| `communication/direct_rs485_source.py` | 517 | `DirectRS485DataSource` | Stream PySerial CU → `SampleEvent` su `_event_queue` |
| `communication/port_manager.py` / `data_source.py` | 205 | `PortManager` (PySerial + Registry `SERIALCOMM`), `normalize_port_name`, `DataSource` | Scoperta robusta COM + contratto astratto |
| `analysis/data_validation.py` | 246 | `build_validated_sample`, `apply_direction_offset` | Range `[0..50] m/s`, `[0..359]°`, calma `<= 0.0 m/s`, offset, classificazione `Q1..Q4` |
| `analysis/scientific_analysis.py` | 369 | `compute_scalar_statistics`, `compute_circular_statistics`, `compute_vector_wind_statistics`, `effective_sample_size_ar1`, `compute_type_a/b_uncertainty`, `expanded_uncertainty` | Elaborazione offline scalare, circolare, vettoriale meteorologica $(u_E,u_N)$, AR(1) $N_{\text{eff}}$ e GUM/VIM |
| `acquisition/acquisition_buffer.py` | 350 | `AcquisitionBuffer` (Ring NumPy `12.000`, `get_raw_snapshot()` `D0/D1` lossless), `downsample_peak_preserving` (simmetrico vel+dir), `break_direction_wraps` | Campioni live → snapshot `D0/D1` lossless e `LivePlotData` (`D3`) |
| `acquisition/acquisition_controller.py` | 510 | `AcquisitionController` | Dispatcher coda eventi, guardia duplicati, Ring Buffer, diagnostica |

### 5.2 Strato GUI, Design System e Personalizzazioni Grafiche

| Modulo | LOC | Responsabilità |
|---|---:|---|
| `main.py` | 110 | Avvio diretto CU-only (`GuidedSensorSetupDialog` obbligatorio → `MainWindow`) |
| `gui/sensor_setup_dialog.py` | 529 | Setup compatto CU-only (COM editabile + hot-plug `1,5 s`, verifica automatica CU, `Annulla`/`Continua` solo se verificato) |
| `gui/main_window.py` | 1.072 | Finestra `CU — Real-Time Wind Monitoring` (Grafico unificato + Bussola + 2 KPI essenziali + `DiagnosticsPanel` collassabile via toggle, Zero-Work) |
| `gui/design_system.py` / `responsive_controller.py` / `theme.py` / `core/preferences.py` | 1.283 | Design System V1.1 preservato (5 profili, High-DPI, cache QSS, `gui_preferences.json`) |
| `gui/widgets/*` (5 file) | 2.976 | `ConnectionPanel` (con toggle diagnostica), `WindSpeedPlotWidget` (grafico unificato doppio asse Y lossless fino a `3.600` pt: velocità ciano + direzione arancione `0–360°`), `WindCompassWidget` (`Relativo al sensore (non verificato)` default R05, `CircularDirectionFilter` $O(1)$ $\tau_{\text{signal}}=800\text{ ms}$ + coerenza $R$ [`PROVISIONAL`], P1–P4, `60 FPS` `Qt.PreciseTimer` $\tau=250\text{ ms}$ + cap `240°/s` + `QPixmap` cache), `DiagnosticsPanel` (12 campi + log RAM `150` righe), `DisplaySettingsDialog` |

---

## 6. Multithreading, Memoria e Algoritmi Scientifici

- **Multithreading** ([audit/MULTITHREADING_EVALUATION.md](audit/MULTITHREADING_EVALUATION.md)):
  - **Setup (`GuidedSensorSetupDialog`):** `1` thread GUI + `1` worker temporaneo (`FT702LTCUSetupWorker`) con cancellazione cooperativa e chiusura garantita COM.
  - **Monitoraggio (`MainWindow`):** `3` thread (`Qt MainThread`, `DirectRS485Worker`, `AcquisitionControllerLoop`) + `1` coda limitata `queue.Queue(maxsize=2048)`. *(Valutazione 2 vs 3 thread documentata in attesa di approvazione utente.)*
- **Memoria limitata RAM-only** ([audit/BUFFER_ARCHITECTURE_AUDIT.md](audit/BUFFER_ARCHITECTURE_AUDIT.md)):
  - Framing `512 B`, Event Queue `2.048`, Ring Buffer NumPy `12.000` (unico buffer di misura), Log diagnostico RAM `150` righe. **Zero file di misure o log scritti su disco** (solo `config/gui_preferences.json` per preferenze grafiche).
- **Algoritmi e Formule** ([SCIENTIFIC_ALGORITHMS.md](SCIENTIFIC_ALGORITHMS.md)):
  - Checksum XOR, validazione fisica, calma `speed <= 0.0 m/s`, offset geografico `(raw + off) mod 360°`, percorso angolare minimo della bussola `((target - current + 180) % 360) - 180`, timestamp monotoni e frequenza effettiva.

---

## 7. Test, Benchmark e Evidenza Hardware

*(Dettaglio completo in [TEST_REPORT.md](TEST_REPORT.md) e `benchmarks/results/v14_monitoring_soak_600s.json`.)*

- **Suite automatica Pytest:** **`158 / 158 PASS`** (`0` failed, `0` skipped, exit `0`) su **21 file di test** (inclusi `6` test analitici/metrologici V1.5).
- **Benchmark V1.5 (R10 A/B/C/D & R11 lossless `3.000` pt):** verifica analitica $R(t)=|2e^{-t/\tau}-1|$ con `max_abs_diff = 0,00000`; rendering grafico unificato lossless `3.000` pt (`600 s @ 5 Hz`) in **`0,43 ms` medi (`P95 = 0,40 ms`)**.
- **Soak Test Software Continuo `10 min` (`600,01 s` reali @ `5,00 Hz`):**
  - CPU **`7,38%` 1-core (`0,92%` tot)**, `3/3` thread stabili, `271 → 262` handle, Working Set picco `131,99 MB` (fine `61,07 MB`), Private RAM `320,48 → 322,35 MB` (`+1,87 MB`), **`3.000/3.000` campioni ricevuti e validi** nel Ring Buffer, **`0` errori**, **`0` drop**, `sample_queue_hwm = 1`.
- **Evidenza sperimentale reale (`COM4`, DSD TECH FTDI, `19200 8N1`, `data_exp/`):** `7` acquisizioni reali (`4.199` campioni validi a `5,00 Hz`, `0` errori in `6/7` prove): `E01` aria ferma (`96,2–97,3%` calma a sensore stabilizzato, `P95 = 0,00 m/s`), `E02` ventilatore fisso (`1,94 ± 0,65` e `2,20 ± 0,74 m/s`, direzione `1–3°`, `R = 0,93–0,94`, `u_A,eff ≈ 0,03 m/s`, `u_c ≈ 0,29 m/s`), `E03` rotazione manuale (`R = 0,77–0,79`). Grafici in `docs/audit/assets/exp_E01..E03_*.png`; dettaglio in [SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md §17](audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md). **Confronto con riferimento campione tarato (`E07`) e verifica power-cycle `CUD`/`CUE` ancora `PENDING`.**
