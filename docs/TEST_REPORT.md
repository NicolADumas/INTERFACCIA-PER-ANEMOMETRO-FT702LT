# Report di Verifica e Test — FT702LT Wind Acquisition & Analysis System

**Data esecuzione**: 2026-12-02  
**Ambiente verificato**: Windows 10/11 (x64), Python `3.14.0`, `pytest 9.2.0`, `arduino-cli` (Arduino IDE 2.x backend), `arduino:avr:uno`

## 1. Dipendenze Python Effettivamente Installate e Verificate

| Pacchetto | Versione Verificata |
|---|---|
| `PySide6-Essentials` | `6.12.1` (`shiboken6 6.12.1`) |
| `pyqtgraph` | `0.14.0` |
| `pyserial` | `3.5` |
| `numpy` | `2.5.5` |
| `pytest` | `9.2.0` |

## 2. Compilazione Firmware Arduino Uno R3 (`arduino:avr:uno`)

- **Comando eseguito**:
  ```powershell
  arduino-cli compile --fqbn arduino:avr:uno "firmware\ft702lt_uno"
  ```
- **Libreria installata**: `AltSoftSerial@1.4.0`
- **Esito**: **COMPILAZIONE SUPERATA** (codice uscita `0`, zero errori, zero warning)
- **Utilizzo Memoria ATmega328P**:
  - **Flash (Program Storage)**: `8512 byte` su `32256 byte` (**26%**)
  - **SRAM (Variabili Globali)**: `731 byte` su `2048 byte` (**35%**, lasciando `1317 byte` liberi per stack e variabili locali)

### Test C++ Host-Side del Parser Firmware
- Il sorgente test `tests/test_firmware_protocol.cpp` è stato implementato per testare direttamente `firmware/ft702lt_uno/ft702lt_protocol.cpp` sul caso di riferimento `$WI,WVP=020.0,045,0*73`, query `$01,WV?*13`, checksum errati/non-hex, talker ID mismatch, range error e status sensore != `0`.
- **Stato esecuzione host-side**: `BLOCKED` nell'ambiente corrente poiché non è presente un compilatore C++ nativo host (`g++`/`cl`) nel `PATH` (è installato solo il cross-compilatore AVR `avr-g++`). Comando per eseguirlo su un host con `g++` (MSYS2/MinGW/Linux):
  ```bash
  g++ -std=c++11 -Ifirmware/ft702lt_uno tests/test_firmware_protocol.cpp firmware/ft702lt_uno/ft702lt_protocol.cpp -o test_fw_proto && ./test_fw_proto
  ```

## 3. Risultati Suite Test Automatici Python (`pytest -v`)

- **Esito complessivo**: **41 passed, 0 failed** in `17.98 s` (`QT_QPA_PLATFORM=offscreen`).

| Suite | Test | Stato | Copertura Principale |
|---|---:|---|---|
| `tests/test_checksum.py` | 5 | `PASSED` | Frame `$WI,WVP=020.0,045,0*73` (XOR `0x73`), query `$01,WV?*13`, rifiuto wildcard listener `//`, checksum errati/non-hex |
| `tests/test_serial_protocol.py` | 4 | `PASSED` | Frame incompleti/lunghi, Talker ID mismatch, NMEA rifiutato, CSV diagnostico, `#BOOT`/`#READY`, non-ASCII, righe frammentate |
| `tests/test_data_validation.py` | 4 | `PASSED` | Offset circolare, calma `0.0 m/s` (valida ma dir. non significativa), NaN/Inf/negativi/fuori scala, rollover `millis()` 32-bit vs reset |
| `tests/test_sampling.py` | 8 | `PASSED` | `Ts` `0.2, 0.5, 1.0, 2.5, 5.0 s`, rifiuto `< 0.2 s`, drift zero a 10.000 intervalli, campioni su confine/pre-start/tardivi/mancanti, `SNAPSHOT` & `INTERVAL_MEAN` |
| `tests/test_circular_statistics.py` | 4 | `PASSED` | `350°, 10° → 0°`, `0°, 180° → indeterminata (R=0)`, vuoto/singolo, differenza media circolare unitaria vs vettoriale ponderata |
| `tests/test_statistics.py` | 2 | `PASSED` | Dataset vuoti/singoli/tutti invalidi, esclusione calma dalle statistiche direzionali, parità batch vs online Welford `RawLogger` |
| `tests/test_session_storage.py` | 3 | `PASSED` | Creazione, commit progressivi, deduplicazione `UNIQUE`, divieto sovrascrittura, path inaccessibile, errore scrittura simulato (`disk is full`) |
| `tests/test_exporter.py` | 3 | `PASSED` | Naming automatico, CSV Standard UTF-8 (`,`/`.`), CSV Excel IT (`;`/`,`, UTF-8 BOM), pacchetto completo, integrità DB dopo export fallito |
| `tests/test_recovery.py` | 1 | `PASSED` | Recupero sessione lasciata in `RECORDING` → `INTERRUPTED` con conservazione righe committate e idempotenza |
| `tests/test_integration.py` | 5 | `PASSED` | Pipeline end-to-end (2 sessioni indipendenti + export + reset non distruttivo), interruzione su reset Arduino, immunità a salto orologio PC (+3600 s), GUI headless PySide6, arresto sicuro su `QUEUE_OVERFLOW` |
| `tests/test_performance.py` | 2 | `PASSED` | Equivalenza accelerata 24 h (8.640 righe LUT, drift = `0.0 s`, RAM limitata) e stress continuo 50 Hz (10× operativo, 0 perdite, arresto thread pulito) |

### Verifica Simulatore Seriale Indipendente (`tools/serial_simulator.py`)
- Eseguito `python tools/serial_simulator.py --scenario NORTH_CROSSING --rate 50 --seed 42 --count 5`: ha emesso correttamente `#BOOT`, `#CONFIG`, `#READY` e 5 righe CSV conformi.

## 4. Test Prestazionali: Simulazione Accelerata vs Prova 24 h Reali

| Tipologia Prova | Stato | Risultato |
|---|---|---|
| **Simulazione accelerata equivalente 24 h** (`ManualClock`, 86.400 s, `Ts=10 s`, 8.640 righe LUT, 17.280 campioni) | `SOFTWARE_VALIDATED` | Superata: 8.640/8.640 righe in SQLite, `t_last = 86400.0 s` (drift cumulativo = 0), anteprima GUI bloccata a 500 righe, picco memoria < 40 MB |
| **Stress continuo in tempo reale 50 Hz** (10× frequenza operativa massima 5 Hz, con salvataggio raw + LUT) | `SOFTWARE_VALIDATED` | Superata: 0 campioni persi, 0 perdite storage, arresto pulito di tutti i thread |
| **Prova continuativa 24 ore reali con hardware FT702LT** | `NOT_STARTED` | Non eseguita (richiede 24 ore reali e hardware fisico collegato) |

## 5. Difetti Riscontrati e Corretti Durante la Verifica

1. **Installazione `PySide6` su connessione lenta (`ConnectionResetError 10054` sul pacchetto `PySide6_Addons` da 164,7 MB)**: sostituito il requisito con `PySide6-Essentials` (~81,9 MB), che fornisce tutti i moduli Qt effettivamente usati (`QtCore`, `QtGui`, `QtWidgets`) senza dipendenze superflue (WebEngine/3D/Multimedia).
2. **Saturazione coda SQLite nel test accelerato 24 h (`STORAGE_QUEUE_OVERFLOW`)**: il ciclo sincrono accelerato generava 8.640 righe in < 0,2 s (> 40.000 righe/s), saturando la coda limitata da 4.096 elementi e attivando correttamente il meccanismo di arresto di sicurezza (dimostrando che la perdita silenziosa è impossibile). Aggiunto metodo pubblico `SessionManager.flush_storage()` per sincronizzare il test accelerato a blocchi da 1.000 intervalli e aggiunto un test di regressione dedicato per l'overflow coda.

---

## 6. Aggiornamento GUI Refinement & Layout Correction — V1.1

- **Suite completa eseguita**: **52 passed, 0 failed** in `14.50 s` (`41` test di regressione preesistenti + `11` nuovi test parametrici in `tests/test_gui_refinement.py` che coprono integralmente i Gruppi A–F).
- **Verifica visiva su backend Qt nativo Windows (`QT_PLATFORM=windows`)**: catturati 4 screenshot reali a 1280×720, 1366×768 e 1920×1080 (su display Windows 1920×1080 con scaling 150%) verificando l'avvio Hardware disconnesso, l'asse tempi $t \ge 0$, la scala Y configurabile (`5`, `20`, `30 m/s`), l'indicatore non invasivo di superamento scala e la bussola a 4 aree verticali separate.
- **Aggiornamento Knowledge Graph (`graphify update .`)**: grafo aggiornato a `1003 nodi · 2875 archi · 50 community · 0 import cycles`, confermando la separazione tra GUI e DAQ Core.


---

## 5. V1.1 Responsive Desktop Architecture & Design System (Consolidamento Finale Pre-Commit)

- **Suite completa**: **113 / 113 test PASS** (`35.35 s`, `QT_QPA_PLATFORM=offscreen`, Python `3.14.0`, PySide6-Essentials `6.12.1`):
  - `41 / 41` test preesistenti DAQ/Protocollo/Storage/Statistiche/Recovery/Performance preservati.
  - `11 / 11` test V1.1 GUI Refinement preservati (`tests/test_gui_refinement.py`).
  - `61 / 61` nuovi test Responsive Desktop Architecture (`tests/test_responsive_architecture.py`):
    - Gruppo A (`SCREEN-01..06`): `ScreenMetrics` (distinzione pixel fisici vs DIP logici, area disponibile, resize, mock `screenChanged`, DPR `1.0/1.25/1.5/2.0`).
    - Gruppo B (`PROFILE-01..10`): 5 profili (`COMPACT`, `STANDARD`, `FULL_HD`, `EXTENDED`, `ULTRA`), vincoli verticali indipendenti, isteresi `32 DIP`, fallback degradato `< 1100×620 DIP`.
    - Gruppo C (`DESIGN-01..07`): `DesignTokens`, cache QSS per profilo, font esclusivamente in `pt`, zero duplicazione widget/controller.
    - Gruppo D (`WIDGET-01..12`): adattamento dei 7 widget + `QStatusBar`, 4 aree bussola, `t >= 0`, zero overlap pagine `QTabWidget`.
    - Gruppo E (`PREF-01..07`): persistenza splitter per profilo clamped `[0.15, 0.85]`, retrocompatibilità JSON legacy, recovery JSON corrotto, avvio Hardware disconnesso.
    - Gruppo F (`PERF-01..10`): stress resize, ciclo 5 profili, zero leak `QWidget`, zero duplicazione segnali Qt, zero perdita campioni in registrazione live durante cambi profilo, zero QSS churn intra-profilo.
    - Matrice geometrica headless **32 configurazioni** (`8 risoluzioni × 4 DPI`) + **4 sottoprocessi `QT_SCALE_FACTOR` emulati**.
- **Benchmark BEFORE vs AFTER (`benchmark_gui.py`)**: avvio `505.77 ms → 272.48 ms` (-46.1%), CPU idle `17.69% → 14.49%` (-18.1%), CPU 5 Hz `25.56% → 22.65%` (-11.4%), resize intra-profilo `19.44 ms` medio, transizione cross-profilo `46.74 ms` medio.
- **Rendering reale Windows nativo**: verificato su display fisico host `1920×1080 @ 125%` (`dpr = 1.25`, `COMPACT` ripristinata e `STANDARD` massimizzata). Test fisici OS DPI 100%/150%/200% e multi-monitor fisico classificati **NOT RUN** per vincolo hardware host.
- **Knowledge Graph (`graphify update .`)**: aggiornato a `1117 nodi · 3200 archi · 59 community · 0 cicli di importazione`.
- **Report completo**: vedere `RESPONSIVE_DESKTOP_ARCHITECTURE_REPORT.md` nella root del repository. Accettazione estetica finale utente: **PENDING**.


---

## 6. V1.1.C Display Settings & Manual Resolution Control

- **Suite completa**: **132 / 132 test PASS** (`41` V1.0 + `11` V1.1.A + `61` V1.1.B + `19` V1.1.C in `tests/test_display_settings.py`):
  - `SETTINGS-01..05`: apertura dialog estendibile `DisplaySettingsDialog`, accessibilità pulsante ingranaggio nei 5 profili e Fullscreen, `Applica`, `OK`, `Annulla`, `Ripristina impostazioni predefinite`.
  - `RES-01..12`: tutte le 9 opzioni di risoluzione (`AUTO`, `1280×720` .. `3840×2160`), clamping sicuro entro `availableGeometry()`, 4 livelli `QT_SCALE_FACTOR` emulati, conferma temporizzata 15 s con ripristino automatico reale (`DisplayConfirmDialog`).
  - `WINDOW-01..06`: `Finestra`, `Massimizzata`, `Schermo intero`, uscita tramite `ESC` e pulsante dedicato, conservazione geometria precedente.
  - `PROFILE-01..09`: selezione `Automatico` e manuale `Compact..Ultra`, fallback sicuro per viewport incompatibili, preservazione singole istanze dei 7 widget.
  - `PREF-01..06`: salvataggio/ripristino preferenze display, retrocompatibilità JSON legacy, recovery configurazioni corrotte, clamping sicuro su monitor diverso, avvio Hardware disconnesso.
  - `PERF-01..08`: cambio risoluzione/profilo/modalità durante acquisizione 5 Hz e registrazione attiva senza perdita campioni; stress 100 cambi consecutivi su Windows nativo (`30.83 ms` avg, `95.45 ms` max, `388 → 388` `QWidget`, `+62.74 KB` delta RAM `tracemalloc`, zero duplicazione segnali Qt).
- **Knowledge Graph (`graphify update .`)**: `1250 nodi · 3608 archi · 53 community · 0 cicli di importazione` su 47 moduli Python.
- **Report completo**: vedere `DISPLAY_SETTINGS_REPORT.md` nella root del repository. Accettazione estetica finale utente: **PENDING**.


---

## 7. V1.2 Professional Long-Running DAQ Architecture & Performance Hardening

- **Suite completa**: **155 / 155 test PASS** (`QT_QPA_PLATFORM=offscreen`, Python `3.14.0`, PySide6 `6.12.1`):
  - `132 / 132` test V1.0 + V1.1.A + V1.1.B + V1.1.C preservati senza regressioni.
  - `23 / 23` nuovi test V1.2:
    - `tests/test_v12_daq_concurrency.py` (6 test — P01/P02: anti-burst, duplicati vs valori costanti reali, jitter, queue HWM/overflow, 100 cicli start/stop senza thread leak, shutdown pulito in registrazione).
    - `tests/test_v12_buffer_storage.py` (6 test — P03/P04: ring buffer NumPy O(1) con 1M inserimenti `<= 1.0 MB`, peak-preserving downsampling, wrap direzione vettoriale, `synchronous=FULL`, WAL checkpoint, backup online + `integrity_check`, export statistiche streaming O(1) `< 2.0 MB`, cancellazione con cleanup `.tmp`, storage planning).
    - `tests/test_v12_rendering_zerowork.py` (6 test — P05/P06: plot skip su revisione invariata, cache `QPixmap` bussola statica + invalidazione, zero-work bussola, sync incrementale `LookupTableModel`, sospensione finestra minimizzata e tab nascoste con resync immediato).
    - `tests/test_v12_reliability_health_campaigns.py` (5 test — P07/P08/P09/P10: `ReconnectManager` opt-in con backoff esponenziale e divieto simulazione, rate-limiting fault storm, watchdog, `HealthStatus` + export JSON atomico, `CampaignManager` multi-segmento con interruzioni/crash recovery/statistiche circolari aggregate/export, stress 100 Hz con riconciliazione esatta).
- **Benchmark Comparativo 60 s (`v12_baseline.py`, V1.1 vs V1.2)**:
  - Idle Disconnected: `17.18% → 1.67%` 1-core (`0.21%` totale, `-90.3%`).
  - Minimized Idle: `19.68% → 1.09%` 1-core (`0.14%` totale, `-94.5%`).
  - Simulation 5 Hz Live: `28.57% → 9.19%` 1-core (`1.15%` totale, `-67.8%`).
  - Minimized Recording 5 Hz: `40.13% → 1.72%` 1-core (`0.21%` totale, `-95.7%`).
  - Visible Recording 5 Hz: `43.81% → 27.89%` 1-core (`3.49%` totale, `-36.3%`).
  - Peak `tracemalloc`: `15.51 MB → 5.79 MB` (`-62.6%`); Peak Working Set: `142.15 MB → 127.06 MB`; 0 leak handle/QWidget/thread.
- **Short Real-Time Soak (`benchmarks/endurance_runner.py`, 30 s @ 10 Hz)**: `1.56%` 1-core (`0.20%` totale), `+0.01 MB` private memory, SQLite `integrity_check: ok`, riconciliazione esatta `300/300` campioni e `29/29` righe LUT.
- **Knowledge Graph (`graphify update .`)**: `1582 nodi · 4785 archi · 82 community · 0 cicli di importazione` su 50 moduli Python.
- **Attività esplicitamente `NOT RUN` / `BLOCKED`**:
  - Hardware & Metrologia P11 (`HW-01..07`, `MET-01..05`): `BLOCKED` / `NOT RUN` (nessun FT702LT/Arduino collegato).
  - Endurance reali 1h / 8h / 24h / 72h / 7d: `NOT RUN` (runner pronto in `benchmarks/endurance_runner.py`).
  - Build `.exe` PyInstaller (`RELEASE-01..13`): `BLOCKED` (`PyInstaller` non installato in `.venv`; spec e batch pronti in `packaging/`).
- **Report completi V1.2**: vedere `docs/v1.2/V1.2_FINAL_REPORT.md` e i report dedicati `P00`–`P12` in `docs/v1.2/`.

## 7. Consolidamento V1.2.1 + Integrazione Direct USB-RS485 (DSD TECH)

- **Suite di regressione globale (`pytest -v`)**: **`185 / 185 PASS`** (`0` fail, `0` skip, `0` xfail, durata `155.10 s`), composta da:
  - `155 / 155` test preesistenti V1.0 + V1.1 + V1.2 (tutti preservati).
  - `21 / 21` nuovi test V1.2.1 (`test_v121_gui_memory_lifecycle.py`, `test_v121_protocol_daq_correctness.py`, `test_v121_persistence_fault_injection.py`, `test_v121_campaign_diagnostics_integration.py`).
  - `9 / 9` nuovi test Direct USB-RS485 (`tests/test_direct_rs485_integration.py`, copertura `RS485-01`..`RS485-28`).
- **Benchmark dedicato Direct RS485 (`RS485-29`, `benchmarks/rs485_direct_bench.py`)**:
  - Direct RS485 Live 5 Hz (`30 s`): **`8.44%`** CPU 1-core (`1.05%` totale), Working Set `115.31 MB` (`+0.36 MB`), `244` handle.
  - Direct RS485 Registrazione Visibile 5 Hz, `Ts = 1 s` (`30 s`): **`13.54%`** CPU 1-core (`1.69%` totale), Working Set `105.68 MB`, `tracemalloc` peak **`0.243 MB`**, riconciliazione `303/303` validi, `150/150` raw, `30/30` LUT, `PRAGMA integrity_check = ok`.
- **Endurance Real-Time V1.2.1 (`C10 SOAK-01`)**: `600.03 s` (`10 min` @ `5 Hz`, `Ts = 1 s`) -> qualifica **`ENDURANCE_VALIDATED_10MIN`**, CPU `1.02%` 1-core (`0.13%` totale), `3,001/3,001` validi, `2,998/2,998` raw, `599/599` LUT, SQLite `ok`, `0` drop, `0` leak thread/handle.
- **Scalabilità SQLite V1.2.1 (`C09`)**: dataset reali fino a **7 giorni (`3,024,000` raw / `604,800` LUT, `597.74 MB`)**, export streaming CSV `O(1)` RAM (`0.675 MB` picco), paginazione 7d ottimizzata da `4,615.38 ms` a **`65.16 ms`** tramite indice `idx_lut_sample_idx` + deferred join.
- **Knowledge Graph (`graphify update .`)**: `1,922` nodi · `6,087` archi · `83` community · `52` moduli Python · `0` cicli di importazione.
- **Verifiche fisiche residue (`NOT RUN / BLOCKED`)**: test sul convertitore fisico DSD TECH USB-RS485 + FT702LT reale (`HW-RS485-01..05`), endurance reali `1h..7d`, e build `.exe` PyInstaller.
- **Report dedicati**: vedere `docs/DIRECT_RS485_INTEGRATION_REPORT.md`, `docs/DIRECT_RS485_PROTOCOL.md` e `docs/DIRECT_RS485_INTEGRATION_GUIDE.md`.
