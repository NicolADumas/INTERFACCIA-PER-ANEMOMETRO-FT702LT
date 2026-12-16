# Stato Finale del Sistema — FT702LT V1.4 (*Real-Time Wind Monitoring*)

**Documento principale di riferimento per lo studio del progetto universitario (*Sensors and Transducers — Politecnico di Bari*).**

> **Versione:** `1.4.0` — *Real-Time Wind Monitoring* (Architettura **CU-Only**)  
> **Branch Git attivo:** `v1.4-essential-interface` (baseline V1.3.1 preservata nel tag `v1.3.1-pre-v1.4-baseline`, commit `0c7e30f`)  
> **Stato software:** **Completo e verificato** (`152/152` test Pytest PASS su `20` file, exit `0`; soak test software da `600 s` `0,92%` CPU tot; stabilizzazione circolare `CircularDirectionFilter` + `60 FPS` + P1–P4 verificata; Graphify sincronizzato, `0` cicli di importazione, `0` dipendenze Arduino/QUERY).  
> **Stato bussola (Gate 1 + P1–P4):** **`COMPASS SOFTWARE VERIFIED & OPTIMIZED — PHYSICAL VISUAL ACCEPTANCE PENDING`** ([audit/WIND_COMPASS_VALIDATION.md](audit/WIND_COMPASS_VALIDATION.md), [audit/COMPASS_RENDERING_OPTIMIZATION.md](audit/COMPASS_RENDERING_OPTIMIZATION.md)).  
> **Stato hardware:** **`PRELIMINARY CU EVIDENCE ON COM4 (987/987) — PHYSICAL VISUAL ACCEPTANCE & POWER-CYCLE VERIFICATION PENDING`** (evidenza preliminare positiva in CU su DSD TECH FTDI `COM4`, `19200 8N1`, ultimo frame `$WIMWV,266,R,000.0,M,A*3C`; accettazione visiva fisica bussola con vento `> 0 m/s` e verifica `CUD`/`CUE` su power-cycle reale ancora aperte).

---

## 1. Hardware e Principio Fisico del Trasduttore

*(Studio fisico completo in [FT702LT_SENSOR_STUDY.md](FT702LT_SENSOR_STUDY.md); schema cablaggio e sicurezza `24 V DC` in [WIRING.md](WIRING.md).)*

- **Trasduttore:** anemometro ultrasonico a stato solido **FT Technologies FT702LT** (versione digitale RS485, manuale **A4206-4-EN**).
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
| **`numpy`** | Buffer & Grafico | Ring buffer circolare `O(1)` (`12.000` campioni), downsampling peak-preserving e gestione salti `359°↔0°`. |
| **`PySide6` (Qt 6)** | GUI Desktop | Interfaccia nativa Windows High-DPI, Design System V1.1, Signal/Slot thread-safe, `QPainter`/`QPixmap` (bussola), `QTimer`, QSS. |
| **`pyqtgraph`** | Grafico Unificato | Doppio asse Y a bassa latenza (`t ≥ 0 s`, velocità ciano a sinistra, direzione arancione `0–360°` a destra, gap `NaN`). |
| **`pytest`** *(solo dev)* | Validazione | Suite riproducibile di `152` test su `20` file con mock seriali confinati esclusivamente in `tests/`. |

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

Totale codice applicativo `gui_python/`: **32 file Python** (`25` moduli operativi + `7` `__init__.py`), **`9.577` LOC**, **`55` classi**, **`384` funzioni/metodi**, **`0` cicli di importazione**, **`0` dipendenze da Arduino, QUERY, SQLite, export, simulazione runtime o DAQ statistico**.

### 5.1 Nucleo Scientifico e Comunicazione (Indipendente dalla GUI)

| Modulo | LOC | Classi / Funzioni Chiave | Input → Output |
|---|---:|---|---|
| `core/models.py` / `config.py` / `clock.py` / `events.py` / `application_state.py` | 482 | `WindSample`, `DiagnosticsSnapshot`, `RevisionSnapshot` (`4` contatori), `AppConfig` (`1.4.0`, `calm = 0.0 m/s`), `SystemClock`, `ApplicationState` | Tipi immutabili condivisi, configurazione, tempo monotono/UTC, stato thread-safe |
| `communication/ft702lt_direct_protocol.py` | 891 | `compute_xor_checksum`, `validate_ft702lt_id`, `parse_nmea_mwv_frame`, `parse_ft702lt_wvp_frame`, `build_ft702lt_cue/cud_command`, `FT702LTStreamFramingBuffer` | Byte RS485 → frame ASCII e misure validate |
| `communication/cu_setup_verifier.py` | 570 | `FT702LTCUSetupVerifier`, `CUSetupVerificationResult` | Verifica automatica CU (passivo / `SV?` / `CUD` 4 s / `CUE`) + rilascio sicuro COM |
| `communication/direct_rs485_source.py` | 517 | `DirectRS485DataSource` | Stream PySerial CU → `SampleEvent` su `_event_queue` |
| `communication/port_manager.py` / `data_source.py` | 205 | `PortManager` (PySerial + Registry `SERIALCOMM`), `normalize_port_name`, `DataSource` | Scoperta robusta COM + contratto astratto |
| `analysis/data_validation.py` | 219 | `build_validated_sample`, `apply_direction_offset` | Range `[0..50] m/s`, `[0..359]°`, calma `<= 0.0 m/s`, offset |
| `acquisition/acquisition_buffer.py` | 277 | `AcquisitionBuffer` (Ring NumPy `12.000`), `downsample_peak_preserving`, `break_direction_wraps` | Campioni live → array `LivePlotData` |
| `acquisition/acquisition_controller.py` | 510 | `AcquisitionController` | Dispatcher coda eventi, guardia duplicati, Ring Buffer, diagnostica |

### 5.2 Strato GUI, Design System e Personalizzazioni Grafiche

| Modulo | LOC | Responsabilità |
|---|---:|---|
| `main.py` | 110 | Avvio diretto CU-only (`GuidedSensorSetupDialog` obbligatorio → `MainWindow`) |
| `gui/sensor_setup_dialog.py` | 529 | Setup compatto CU-only (COM editabile + hot-plug `1,5 s`, verifica automatica CU, `Annulla`/`Continua` solo se verificato) |
| `gui/main_window.py` | 1.072 | Finestra `CU — Real-Time Wind Monitoring` (Grafico unificato + Bussola + 2 KPI essenziali + `DiagnosticsPanel` collassabile via toggle, Zero-Work) |
| `gui/design_system.py` / `responsive_controller.py` / `theme.py` / `core/preferences.py` | 1.283 | Design System V1.1 preservato (5 profili, High-DPI, cache QSS, `gui_preferences.json`) |
| `gui/widgets/*` (5 file) | 2.968 | `ConnectionPanel` (con toggle diagnostica), `WindSpeedPlotWidget` (grafico unificato doppio asse Y: velocità ciano + direzione arancione `0–360°`), `WindCompassWidget` (`Nord geografico verificato`, `CircularDirectionFilter` $O(1)$ $\tau_{\text{signal}}=800\text{ ms}$ + coerenza $R$, geometria anti-thrashing P1, Zero-Work calma P2, continuità/isteresi P4, smorzamento `60 FPS` `Qt.PreciseTimer` $\tau=250\text{ ms}$ + cap `240°/s` + `QPixmap` cache), `DiagnosticsPanel` (12 campi + log RAM `150` righe), `DisplaySettingsDialog` |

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

- **Suite automatica Pytest:** **`152 / 152 PASS`** (`0` failed, `0` skipped, exit `0`) su **20 file di test**.
- **Soak Test Software Continuo `10 min` (`600,01 s` reali @ `5,00 Hz`):**
  - CPU **`7,38%` 1-core (`0,92%` tot)**, `3/3` thread stabili, `271 → 262` handle, Working Set picco `131,99 MB` (fine `61,07 MB`), Private RAM `320,48 → 322,35 MB` (`+1,87 MB`), **`3.000/3.000` campioni ricevuti e validi** nel Ring Buffer, **`0` errori**, **`0` drop**, `sample_queue_hwm = 1`.
- **Evidenza preliminare reale (`COM4`, DSD TECH FTDI, `19200 8N1`):** `987/987` campioni validi, `0` invalidi, `0` errori checksum, `0` timeout, `0` persi (`$WIMWV,266,R,000.0,M,A*3C`). **Prove fisiche residue (bussola con vento `> 0 m/s` e verifica `CUD`/`CUE` su power-cycle reale `24 V DC`) ancora `PENDING`.**
