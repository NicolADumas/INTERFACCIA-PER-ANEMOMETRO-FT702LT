# Stato Finale del Sistema — FT702LT Wind DAQ (V1.3.1)

**Documento principale di riferimento per lo studio del progetto universitario (*Sensors and Transducers*).**

---

## 1. Obiettivo dell'Applicazione

FT702LT Wind DAQ è un'applicazione desktop scientifica in Python dedicata esclusivamente all'acquisizione, alla validazione metrologica, all'elaborazione statistica e alla visualizzazione in tempo reale delle misure reali di velocità e direzione del vento rilevate dall'anemometro ultrasonico digitale **FT Technologies FT702LT**.

L'applicazione opera interamente in **memoria RAM temporanea**: non include database, salvataggi permanenti di misure, esportazioni di file né simulatori runtime del vento.

---

## 2. Versione Corrente e Stato di Completamento

- **Versione software:** `1.3.1` (*Single Hardware Source — University Edition*)
- **Branch Git attivo:** `v1.3-university-edition`
- **Baseline pre-riduzione preservata:** tag `v1.2.1-pre-v1.3-baseline` (commit `eacc2c9` su `main`)
- **Stato software:** **Completo e verificato** (`169/169` test Pytest PASS, benchmark V1.3.1 e soak test software da 10 minuti superati, `0` errori di importazione, `0` cicli di dipendenza).
- **Stato validazione fisica hardware (`FA05`):** **`NOT RUN / PENDING HARDWARE`** (sensore FT702LT e convertitore DSD TECH USB-RS485 non collegati in questo ambiente).
- **Stato complessivo:** **`V1.3.1 — SOFTWARE COMPLETE — HARDWARE VALIDATION PENDING`**

---

## 3. Architettura Hardware

### Configurazione Primaria (V1.3.1)

```text
Alimentatore 24 V DC ──► FT702LT (RS485 digitale) ──► DSD TECH USB-RS485 ──► Porta COM Windows ──► Python (PySerial)
```

- Alimentazione sensore: `24 V DC` esterna (mai collegare `24 V` al convertitore USB-RS485 o al PC).
- Interfaccia seriale diretta: `19200` baud predefinito (configurabile anche `9600`), `8N1`, nessun flow control, terminazione `CR/LF`.
- Nessuna dipendenza da Arduino né da LabVIEW nella modalità primaria.

### Percorso Legacy Temporaneo (in attesa del gate fisico `FA05`)

Il firmware C++ per Arduino Uno R3 + MAX485 (`firmware/ft702lt_uno/`, `1.277` LOC) e i relativi moduli seriali (`serial_worker.py`, `serial_protocol.py`) sono conservati temporaneamente come opzione legacy selezionabile finché la comunicazione fisica Direct USB-RS485 non sarà provata sul trasduttore reale.

---

## 4. Architettura Software

Architettura a 4 livelli netti con dipendenze rigorosamente acicliche (`0` cicli in `gui_python/`):

1. **Core (`gui_python/core/`):** modelli immutabili (`WindSample`, `LookupRow`, `DiagnosticsSnapshot`), astrazione `Clock` monotono/UTC, configurazione JSON, eventi tipizzati, stato condiviso thread-safe e preferenze puramente grafiche.
2. **Communication (`gui_python/communication/`):** interfaccia `DataSource`, framing seriale limitato, parser autonomo NMEA `$WIMWV` / Polar `$WVWVP` con checksum XOR, worker PySerial `DirectRS485DataSource`, enumerazione porte COM (+ legacy Arduino isolato).
3. **Analysis & Acquisition (`gui_python/analysis/`, `gui_python/acquisition/`):** validazione fisica, offset direzionale, gestione calma, statistiche lineari/circolari/vettoriali batch e online `O(1)`, ring buffer NumPy `O(1)`, scheduler temporale monotono senza deriva, registratore `SNAPSHOT`/`INTERVAL_MEAN`, gestore periodo RAM-only (FIFO 2.000 righe), dispatcher `AcquisitionController`.
4. **GUI (`gui_python/gui/`):** finestra principale `MainWindow` a singola istanza di widget, Design System centralizzato con 5 profili responsive, cache QSS, gestione High-DPI, Display Settings e rendering **Zero-Work** basato su contatori di revisione.

---

## 5. Diagramma Completo del Flusso dei Dati

```mermaid
flowchart LR
    FT["FT702LT (24V DC)"] --> DSD["DSD TECH USB-RS485"]
    DSD -->|"PySerial 8N1 (Worker Thread)"| FRM["FT702LTStreamFramingBuffer\n(max 4096 B)"]
    FRM --> PARSE["parse_ft702lt_direct_frame\n($WIMWV / $WVWVP + XOR)"]
    PARSE --> VAL["build_validated_sample\n(range, calma, offset)"]
    VAL -->|"queue.Queue(2048)"| CTRL["AcquisitionController\n(Dispatcher Thread)"]

    CTRL --> STATE["ApplicationState\n(ultimo campione, stato)"]
    CTRL --> RING["AcquisitionBuffer\n(NumPy Ring Buffer 12.000)"]
    CTRL --> PM["MeasurementPeriodManager"]

    PM --> SCHED["SamplingScheduler\n(t_n = t_0 + n*Ts, (t_(n-1), t_n])"]
    SCHED --> REC["PeriodLookupRecorder\n(SNAPSHOT / INTERVAL_MEAN)"]
    REC --> FIFO["deque(maxlen=2000)\nLookup Table RAM"]
    PM --> STATS["OnlineWindStatistics x2\n(RAW_VALID & LOOKUP_TABLE O(1))"]

    RING -->|"Zero-Work rev"| PLOT["WindSpeedPlotWidget\n(PyQtGraph, t >= 0)"]
    STATE -->|"Zero-Work rev"| COMP["WindCompassWidget\n(QPixmap cache)"]
    FIFO -->|"Sync incrementale"| LUT["LookupTableWidget"]
    STATS --> STATP["StatisticsPanel"]
    CTRL --> DIAG["DiagnosticsPanel\n(12 parametri essenziali)"]
```

---

## 6. Struttura delle Cartelle

```text
INTERFACCIA-PER-ANEMOMETRO-FT702LT/
├── gui_python/          # Codice applicativo (40 file Python, 11.175 LOC)
│   ├── core/            # Modelli, configurazione, eventi, clock, stato, preferenze
│   ├── communication/   # Direct RS485, protocollo FT702LT, porte COM (+ legacy Arduino)
│   ├── analysis/        # Validazione fisica, statistiche lineari/circolari/vettoriali
│   ├── acquisition/     # Ring buffer, scheduler, LUT recorder, periodo RAM, controller
│   └── gui/             # MainWindow, Design System, responsive controller, widget
├── tests/               # Suite Pytest (20 file di test + tests/helpers/mock_rs485.py)
├── docs/                # Documentazione tecnica sincronizzata + docs/audit/ + docs/archive/
├── benchmarks/          # Script e risultati JSON benchmark/soak V1.3 & V1.3.1
├── config/              # default_config.json e gui_preferences.json
├── firmware/            # Firmware C++ Arduino Uno R3 (legacy temporaneo pending FA05)
├── README.md
├── requirements.txt / requirements-dev.txt
└── setup_windows.bat / run_windows.bat
```

---

## 7. Inventario dei File Sorgente (`gui_python/` — 40 file, 11.175 LOC)

| File | LOC | Categoria |
|---|---:|---|
| `gui_python/main.py` | 69 | Entry point CLI |
| `gui_python/core/models.py` | 191 | Core |
| `gui_python/core/config.py` | 90 | Core |
| `gui_python/core/events.py` | 39 | Core |
| `gui_python/core/clock.py` | 141 | Core |
| `gui_python/core/application_state.py` | 176 | Core |
| `gui_python/core/preferences.py` | 281 | Core |
| `gui_python/communication/data_source.py` | 50 | Communication |
| `gui_python/communication/ft702lt_direct_protocol.py` | 884 | Communication (Primario) |
| `gui_python/communication/direct_rs485_source.py` | 523 | Communication (Primario) |
| `gui_python/communication/port_manager.py` | 57 | Communication |
| `gui_python/communication/serial_protocol.py` | 288 | Legacy Arduino (`FA05`) |
| `gui_python/communication/serial_worker.py` | 437 | Legacy Arduino (`FA05`) |
| `gui_python/analysis/data_validation.py` | 235 | Analysis |
| `gui_python/analysis/circular_statistics.py` | 155 | Analysis |
| `gui_python/analysis/wind_statistics.py` | 354 | Analysis |
| `gui_python/acquisition/acquisition_buffer.py` | 277 | Acquisition |
| `gui_python/acquisition/sampling_scheduler.py` | 161 | Acquisition |
| `gui_python/acquisition/period_lookup_recorder.py` | 245 | Acquisition |
| `gui_python/acquisition/measurement_period.py` | 353 | Acquisition |
| `gui_python/acquisition/acquisition_controller.py` | 699 | Acquisition |
| `gui_python/gui/design_system.py` | 530 | GUI |
| `gui_python/gui/theme.py` | 301 | GUI |
| `gui_python/gui/responsive_controller.py` | 178 | GUI |
| `gui_python/gui/main_window.py` | 1257 | GUI |
| `gui_python/gui/widgets/connection_panel.py` | 397 | GUI Widget |
| `gui_python/gui/widgets/wind_speed_plot.py` | 655 | GUI Widget |
| `gui_python/gui/widgets/wind_compass.py` | 620 | GUI Widget |
| `gui_python/gui/widgets/measurement_panel.py` | 265 | GUI Widget |
| `gui_python/gui/widgets/lookup_table.py` | 307 | GUI Widget |
| `gui_python/gui/widgets/statistics_panel.py` | 201 | GUI Widget |
| `gui_python/gui/widgets/diagnostics_panel.py` | 215 | GUI Widget |
| `gui_python/gui/widgets/display_settings_dialog.py` | 534 | GUI Dialog |
| *7 file `__init__.py`* | 7 | Package init |

---

## 8. Responsabilità di Ogni Modulo

- **`core/`:** definisce i contratti dati, l'astrazione temporale testabile (`SystemClock`/`ManualClock`), la configurazione e lo stato condiviso protetto da lock.
- **`communication/`:** isola il trasporto seriale RS485, il framing anti-corruzione e il parsing del protocollo FT702LT dal resto del DAQ.
- **`analysis/`:** racchiude tutta la logica metrologica pura (validazione, offset, calma, statistiche), priva di dipendenze GUI o I/O.
- **`acquisition/`:** gestisce l'ingestione asincrona, la memoria circolare live, la scansione temporale senza deriva e il ciclo di vita del periodo di misurazione temporaneo.
- **`gui/`:** presenta i dati in tempo reale con layout responsive e Zero-Work rendering, senza mai eseguire I/O seriale o calcoli statistici pesanti sul thread Qt.

---

## 9. Classi e Funzioni Principali

- `DirectRS485DataSource`: thread worker PySerial per DSD TECH USB-RS485 (ascolto passivo o attivazione esplicita `CUE`).
- `FT702LTStreamFramingBuffer`, `parse_ft702lt_direct_frame`, `parse_nmea_mwv_frame`, `compute_xor_checksum`, `build_ft702lt_cue_command`: gestione completa del protocollo FT702LT.
- `build_validated_sample`, `apply_direction_offset`: validazione fisica e correzione direzionale.
- `OnlineWindStatistics`, `compute_wind_statistics_from_samples`, `compute_circular_statistics`: statistiche lineari, circolari e vettoriali.
- `AcquisitionBuffer`: ring buffer NumPy `O(1)` con `downsample_peak_preserving` e `break_direction_wraps`.
- `SamplingScheduler`, `PeriodLookupRecorder`, `MeasurementPeriodManager`: campionamento a periodo fisso `Ts` senza deriva e gestione FIFO `2.000` righe.
- `AcquisitionController`: dispatcher centrale eventi, guardia duplicati, contatori diagnostici e revisioni Zero-Work.
- `MainWindow`, `ResponsiveLayoutController`, `WindSpeedPlotWidget`, `WindCompassWidget`, `LookupTableWidget`, `StatisticsPanel`, `DiagnosticsPanel`, `ConnectionPanel`, `DisplaySettingsDialog`.

---

## 10. Librerie Utilizzate e Motivazioni

| Libreria | Ruolo | Motivazione tecnica |
|---|---|---|
| `PySide6` | Framework GUI desktop (Qt 6) | Supporto nativo Windows High-DPI, segnali thread-safe, `QAbstractTableModel`, layout responsive. |
| `pyqtgraph` | Grafici scientifici in tempo reale | Prestazioni fluide su serie temporali dinamiche con gestione nativa di `NaN` (gap) e limiti assi. |
| `numpy` | Buffer circolare e operazioni vettoriali | Ring buffer `O(1)` a bassa impronta RAM, downsampling peak-preserving e wrap-break vettorizzati. |
| `pyserial` | Comunicazione seriale RS485 | Controllo diretto porte COM Windows/Linux (8N1, timeout, nessuna dipendenza da LabVIEW/VISA). |
| `pytest` *(solo dev)* | Verifica automatica | Suite riproducibile di 169 test con mock seriali confinati in `tests/helpers/`. |

---

## 11. Protocollo di Comunicazione FT702LT

- **Frase primaria NMEA 0183 `$WIMWV`:** `$WIMWV,045,R,020.0,M,A*3D\r\n` (direzione `[0..359]°`, riferimento `R`/`T`, velocità `[0.0..50.0] m/s`, unità obbligatoriamente `M`, stato `A`=valido / `V`=invalido, checksum XOR esadecimale a 2 cifre).
- **Supporto secondario Polar `$WVWVP`:** `$WVWVP,<speed>,<dir>,<status>*<CS>\r\n`.
- **Modalità Continuous Update:** ascolto passivo predefinito (zero trasmissioni); attivazione esplicita opzionale tramite `$01,CUE{steps:05d}*{CS}\r\n` con `steps = round(interval_s / 0.2) ∈ [1, 59999]`. Nessun comando di configurazione persistente viene mai inviato automaticamente.

---

## 12. Algoritmi Scientifici Implementati

Dettaglio completo e formule in [docs/SCIENTIFIC_ALGORITHMS.md](SCIENTIFIC_ALGORITHMS.md):

- **Checksum XOR:** XOR bit-a-bit dei byte ASCII compresi strettamente tra `$` e `*`.
- **Soglia di calma:** configurabile via `calm_speed_threshold_mps` (default reale nel codice e in `default_config.json`: **`0.0 m/s`**, condizione `speed <= calm_threshold_mps`). I campioni `CALM` sono inclusi nelle statistiche di velocità ed esclusi dalle statistiche angolari.
- **Intervalli di campionamento:** finestre semiaperte **`(t_(n-1), t_n]`** ancorate a `t0_monotonic_ns` (`t_n = t_0 + round(n · Ts · 1e9)`), con deriva cumulativa esattamente nulla.
- **Semantica `SNAPSHOT`:** utilizza esclusivamente l'ultimo campione ricevuto dentro `(t_(n-1), t_n]`; se l'ultimo campione è invalido registra quell'errore senza sostituirlo con un campione valido precedente; se l'intervallo è vuoto emette `QualityCode.MISSING` con valori `None`.
- **Semantica `INTERVAL_MEAN`:** media/min/max/std campionaria (`ddof=1`) sulla velocità e media circolare + risultante `R` sulla direzione dei campioni validi in `(t_(n-1), t_n]`.
- **Statistiche cumulative `O(1)`:** algoritmo online di Welford per media e varianza velocità, somma `sin/cos` per direzione circolare e risultante `R`, somma `v·sin/v·cos` per media vettoriale pesata, mantenute separatamente per `RAW_VALID` e `LOOKUP_TABLE`.

---

## 13. Gestione della Memoria Temporanea

Tutte le strutture dati di misura sono **strettamente limitate in RAM** e rilasciano i dati su `Reset periodo` o chiusura dell'applicazione:

- `AcquisitionBuffer`: `12.000` campioni in array NumPy preallocati (sovrascrittura circolare `O(1)`).
- `MeasurementPeriodManager`: Lookup Table in `collections.deque(maxlen=2000)` FIFO; statistiche cumulative scalari `O(1)`.
- `_event_queue`: `queue.Queue(maxsize=2048)`.
- `FT702LTStreamFramingBuffer`: `bytearray` limitato a `4.096` byte.
- `DiagnosticsPanel`: traccia eventi seriali in RAM limitata a `150` righe.
- **Scritture su disco per misure o log:** `0` byte (unico file opzionale di preferenze grafiche: `config/gui_preferences.json`).

---

## 14. Gestione dei Thread e della Concorrenza

Durante la misurazione attiva operano esattamente **3 thread**:
1. **Qt Main Thread (GUI):** lettura snapshot thread-safe su timer adattivo con Zero-Work guard; nessun I/O seriale.
2. **Source Worker Thread (`DirectRS485Source-*`):** lettura seriale non bloccante, framing, parsing e pubblicazione `put_nowait` in `_event_queue`.
3. **Controller Dispatcher Thread (`AcquisitionControllerLoop`):** unico consumer di `_event_queue`, aggiornamento buffer/scheduler/statistiche/diagnostica e incremento revisioni.

---

## 15. Funzionalità dell'Interfaccia Grafica

- **Barra Connessione:** scelta porta COM, aggiornamento porte, baud rate (`19200`/`9600`), checkbox `Attiva CU`, intervallo sensore (`0,2–60 s`), Connetti/Disconnetti, LED RX, frequenza effettiva, contatore errori e pulsante Impostazioni (`⚙`).
- **Avvio senza sensore:** stato `DISCONNESSO`, grafici vuoti, bussola senza ago (`---°`), velocità `--.- m/s`, frequenza `N/D`, Lookup Table vuota, statistiche `N/D`, pulsante `Inizia misurazione` disabilitato.
- **Grafici (`WindSpeedPlotWidget`):** velocità e direzione con origine fissa `t = 0 s` (mai tempi negativi), finestra configurabile, scala Y manuale (`0,1–50 m/s`) e automatica con isteresi, indicatore non invasivo fuori scala.
- **Bussola (`WindCompassWidget`):** 4 aree verticali separate (intestazione, quadrante circolare con `QPixmap` in cache, lettura numerica, controlli Offset e Riferimento).
- **Periodo di Misurazione, Lookup Table e Statistiche:** configurazione `Ts`, `SNAPSHOT`/`MEDIA INTERVALLO`, Inizia/Termina/Reset, tabella incrementale fino a `2.000` righe con contatore righe sostituite, pannello statistiche lineari/circolari/vettoriali (`RAW_VALID` vs `LOOKUP_TABLE`).
- **Diagnostica Essenziale:** 12 indicatori di comunicazione seriale + traccia compatta eventi RAM (`150` righe).
- **Layout Responsive & Display Settings:** 5 profili automatici (`Compact`..`Ultra`), supporto High-DPI e finestra `⚙` per risoluzione, modalità finestra (`Finestra`/`Massimizzata`/`Schermo intero` con `ESC`) e profilo.

---

## 16. Funzionalità Eliminate e Motivazioni

| Funzionalità eliminata | Versione di rimozione | Motivazione |
|---|---|---|
| Database SQLite / WAL / Recovery / Backup | V1.3 | L'applicazione universitaria è uno strumento di misura temporanea in RAM, non un archivio industriale. |
| Esportazione CSV / Excel IT / JSON / Bundle | V1.3 | Non richiesta dal perimetro didattico; riduce dipendenze, thread ausiliari e complessità GUI. |
| Campagne multi-segmento e metadati operatore | V1.3 | Sovradimensionate rispetto al progetto universitario. |
| Auto-reconnect e log rotanti su disco | V1.3 | Sostituiti da riconnessione manuale sicura e log console/RAM limitato. |
| Simulatore runtime del vento (`gui_python/simulation/`, `--simulate`, controlli UI) | **V1.3.1** | L'applicazione deve operare esclusivamente su misure reali del trasduttore; i mock seriali restano confinati in `tests/helpers/`. |

---

## 17. Gestione degli Errori

- **Porta occupata (`PORT_BUSY`):** errore esplicito senza fallback e senza blocco GUI.
- **Checksum errato / frame malformato / byte non ASCII / stato sensore `V`:** campione marcato invalido (`is_valid = False`, valori `None`, mai convertiti in `0`), contatori diagnostici incrementati.
- **Timeout sensore:** emissione campione `QualityCode.TIMEOUT` (`None`), transizione a `DEGRADED` dopo soglia errori consecutivi.
- **Disconnessione durante la misurazione:** arresto sicuro del periodo in stato `INTERRUPTED`, conservando tutte le misure già acquisite in RAM e consentendo la riconnessione manuale.
- **Overflow coda eventi (`SAMPLE_QUEUE_OVERFLOW`):** incremento `dropped_samples` e arresto del periodo attivo (`INTERRUPTED`) per impedire perdite silenziose.

---

## 18. Prestazioni Misurate (Software Mock — Windows 11, Python 3.14.0, 8 CPU logiche)

### Benchmark V1.3.1 (`benchmarks/results/v131_benchmark.json`, `30 s` per scenario)

| Scenario | CPU 1-Core | CPU Totale | Thread | Handle | Working Set | Private Δ | Drops | Queue HWM |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Idle disconnesso | **0,42%** | **0,05%** | 2 | 266 | 118,41 MB | 0,00 MB | 0 | 0 |
| Live Direct RS485 mock `5 Hz` | **6,82%** | **0,85%** | 3 | 269 | 118,72 MB | -0,11 MB | 0 | 0 |
| Misurazione attiva RAM `5 Hz`, `Ts=1 s`, GUI visibile | **11,41%** | **1,43%** | 3 | 269 | 119,10 MB | **0,00 MB** | 0 | 0 |

*Riconciliazione esatta nel benchmark:* nei `30 s` di misurazione attiva a `5 Hz` con `Ts = 1 s` vengono acquisiti esattamente **`150` campioni RAW** (`30 × 5`) e generate **`30` righe LUT** (`30 / 1`), media velocità `8,800 m/s` esatta e `0` file scritti su disco (`stray_disk_files = []`). I `158` campioni cumulativi nello scenario Live includono gli `~8` campioni ricevuti durante il warm-up di `1,5 s` più i `150` della finestra di `30 s`.

### Soak Test Software Continuo da 10 Minuti (`benchmarks/results/v13_soak_10m.json`, architettura RAM-only equivalente)

- Durata reale: `600,01 s` @ `5,0 Hz` Direct RS485 mock + `Ts = 1 s`, GUI visibile `1920×1080`.
- CPU `9,44%` single-core (`1,18%` totale), `3/3` thread, `259` handle stabili, memoria privata `+1,45 MB` (piatta negli ultimi 5,5 min), `3.011/3.011` risposte valide, `0` drop, `0` file su disco.

---

## 19. Risultati dei Test

- **Suite automatica Pytest:** **`169 / 169 PASS`** (`0` failed, `0` skipped, `0` xfailed) su **20 file di test** (`188,26 s`), utilizzando esclusivamente mock seriali Direct RS485 confinati in `tests/helpers/mock_rs485.py`.
- Dettaglio completo per singolo file in [docs/TEST_REPORT.md](TEST_REPORT.md).

---

## 20. Verifiche Hardware Effettuate

- **Validazione fisica Direct USB-RS485 (FT702LT 24 V DC + DSD TECH USB-RS485):** **`NOT RUN / BLOCKED`** (hardware non collegato in questo ambiente).
- **Validazione fisica Arduino Uno R3 (legacy):** non rieseguita nella presente fase; i file legacy restano intatti fino al superamento del gate `FA05`.

---

## 21. Limitazioni e Verifiche Ancora Necessarie

1. **Prova fisica obbligatoria (`FA05`):** verificare sul trasduttore reale alimentato a `24 V DC` polarità `A`/`B`, baud rate (`19200`/`9600`), ricezione `$WIMWV` in ascolto passivo, attivazione esplicita `CUE`, integrità checksum e disconnessione/riconnessione manuale.
2. **Rimozione finale residui Arduino:** da eseguire solo dopo l'esito positivo di `FA05` (`firmware/ft702lt_uno/`, `serial_worker.py`, `serial_protocol.py`, selettore legacy in `ConnectionPanel`).
3. **Limiti delle prove software:** i benchmark (30 s) e il soak test (10 min) impiegano mock seriali su Qt `offscreen` e non equivalgono a una qualificazione fisica multi-giorno.

---

## 22. Confronto Quantitativo tra V1.2.1, V1.3 e V1.3.1

| Metrica | V1.2.1 (`eacc2c9`) | V1.3 (`1.3.0`) | **V1.3.1 (`1.3.1`)** | Variazione V1.2.1 → V1.3.1 |
|---|---:|---:|---:|---:|
| Moduli Python (`gui_python/`) | 52 | 44 | **40** | `-12` (`-23,1%`) |
| LOC Python (`gui_python/`) | 15.902 | 11.907 | **11.175** | **`-4.727` (`-29,7%`)** |
| Classi (`gui_python/`) | 110 | 80 | **72** | `-38` (`-34,5%`) |
| Funzioni/Metodi (`gui_python/`) | 585 | 453 | **427** | `-158` (`-27,0%`) |
| Simulazione runtime | 4 file | 4 file | **0 file (0 LOC)** | **`-100%`** |
| Storage SQLite / Export / Campagne | Attivi | 0 | **0** | **`-100%`** |
| Thread runtime (misurazione attiva) | 4 | 3 | **3** | `-25%` |
| Code runtime | 2 | 1 | **1** | `-50%` |
| Graphify Nodi / Archi | 1.922 / 6.087 | 1.735 / 5.051 | **1.370 / 3.913** | **`-28,7%` / `-35,7%`** |
| Test Pytest PASS | 185/185 | 170/170 | **169/169** | `100% PASS` (solo mock RS485) |
| CPU Idle (1-core / totale) | 1,67% / 0,21% | 0,83% / 0,10% | **0,42% / 0,05%** | **`-74,9%`** |
| CPU Misurazione RAM 5 Hz `Ts=1 s` | 27,89% / 3,49% | 9,37% / 1,17% | **11,41% / 1,43%** | **`-59,1%`** |
| Working Set Windows (misurazione) | 127,06 MB | 120,67 MB | **119,10 MB** | `-6,3%` |
