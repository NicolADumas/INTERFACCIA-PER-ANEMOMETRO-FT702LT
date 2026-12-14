# Architettura di Sistema — FT702LT Wind Acquisition & Analysis System

## 1. Panoramica End-to-End

Il sistema acquisisce velocità e direzione del vento da un anemometro ultrasonico digitale **FT Technologies FT702LT (versione RS485)** tramite un ponte embedded basato su **Arduino Uno R3 + MAX485**, verso un'applicazione desktop scientifica **Python (PySide6 + PyQtGraph + SQLite)**.

```mermaid
flowchart LR
    S["FT702LT RS485 (24V DC)"] -->|RS485 Half-Duplex 19200/9600 8N1| M["MAX485 Transceiver"]
    M -->|"AltSoftSerial D8(RX)/D9(TX) + D4(DE/RE)"| A["Arduino Uno R3 (ATmega328P)"]
    A -->|USB Serial 115200 8N1 CSV + #CTRL| W["SerialDataSource (Thread Acquisizione)"]
    SIM["SimulatedDataSource (16 scenari)"] -.->|"Stesso parser CSV + validazione"| Q
    W --> Q["Coda Eventi Limitata (2048)"]
    Q --> C["AcquisitionController (Dispatcher)"]
    C --> B["AcquisitionBuffer (Ring Buffer Live)"]
    C --> SM["SessionManager + SamplingScheduler"]
    SM --> ST["SessionStorage (Thread SQLite WAL)"]
    B --> GUI["Thread GUI PySide6 + PyQtGraph (15 Hz)"]
    SM --> GUI
    ST --> EX["Exporter Atomico (CSV UTF-8 / Excel IT / JSON)"]
```

## 2. Separazione delle Responsabilità

| Livello | Modulo | Responsabilità |
|---|---|---|
| Embedded | `firmware/ft702lt_uno/` | Polling non bloccante ≤ 5 Hz, controllo DE/RE half-duplex, verifica XOR checksum e campi WVP, emissione CSV ASCII 5 colonne + righe `#`. |
| Core | `gui_python/core/` | Modelli immutabili (`WindSample`, `LookupRow`), configurazione JSON, clock iniettabile (`SystemClock` / `ManualClock`), unwrapper `millis()` 32-bit, stato thread-safe. |
| Comunicazione | `gui_python/communication/` | Interfaccia comune `DataSource`, enumerazione porte COM, parser FT702LT/Arduino-PC, worker seriale non bloccante. |
| Analisi | `gui_python/analysis/` | Validazione rigorosa range/calma/offset, statistiche circolari (media circolare, risultante $R$, std circolare) e vettoriali ponderate, statistiche velocità. |
| Acquisizione | `gui_python/acquisition/` | Ring buffer live, scheduler monotono drift-free `(t_(n-1), t_n]`, registratore LUT (`SNAPSHOT` / `INTERVAL_MEAN`), online Welford `RawLogger`, `SessionManager`, `AcquisitionController`. |
| Persistenza | `gui_python/storage/` | Storage autorevole SQLite WAL con writer dedicato, export atomico (`.tmp` + `fsync` + `os.replace`), crash recovery sessioni interrotte. |
| Simulazione | `gui_python/simulation/` & `tools/serial_simulator.py` | Generatore vento riproducibile (16 scenari), fault injection, simulatore integrato e simulatore seriale CLI. |
| GUI Desktop | `gui_python/gui/` | Interfaccia PySide6 in italiano: connessione, grafico live PyQtGraph, bussola QPainter, controllo misurazione, QTableView paginata, statistiche/export, diagnostica. |

## 3. Architettura Concorrente e Integrità Dati

Sono isolati quattro domini esecutivi:
1. **Thread di Acquisizione** (`SerialDataSource` / `SimulatedDataSource`): I/O seriale con timeout finiti (`0.1 s`), ricostruzione righe, timestamping monotono + UTC, validazione, inserimento non bloccante nella coda eventi limitata (`sample_queue_maxsize = 2048`).
2. **Thread Controller** (`AcquisitionControllerLoop`): consuma eventi, aggiorna `ApplicationState`, `AcquisitionBuffer`, diagnostica e `SessionManager`, avanza lo scheduler per emettere righe `MISSING` anche in assenza di traffico.
3. **Thread di Persistenza** (`SQLiteWriter`): unico writer su `session.sqlite3`, commit periodici a batch (`1.0 s` o `50` righe), configurazione SQLite `PRAGMA journal_mode=WAL` e `PRAGMA synchronous=NORMAL`.
4. **Thread GUI** (`QApplication`): sola visualizzazione a 15 Hz tramite `QTimer` e bridge segnali Qt (`_UiSignalBridge`). Nessuna lettura seriale bloccante o scrittura pesante avviene nel thread GUI.

**Politica anti-perdita silenziosa**: in caso di saturazione della coda eventi o della coda storage, il contatore perdite viene incrementato esplicitamente, registrato nei log, segnalato all'utente e la sessione attiva viene arrestata in sicurezza (`INTERRUPTED`).

## 4. Gestione dei Tre Riferimenti Temporali

1. **`arduino_ms` / `arduino_unwrapped_ms`**: tempo locale del microcontrollore al completamento della risposta (o al rilevamento dell'errore). Non rappresenta il timestamp interno esatto della misura ultrasonica; Arduino e PC non condividono un clock hardware sincronizzato. Il rollover a 32 bit (~49,71 giorni) viene gestito da `ArduinoMillisUnwrapper` distinguendolo dai reset inattesi tramite confronto con `monotonic_ns` e messaggi `#BOOT`.
2. **`received_monotonic_ns`**: `time.monotonic_ns()` del PC, immune da modifiche manuali dell'ora, NTP, ora legale (DST) e cambi di fuso orario. È l'unico riferimento usato per scheduling LUT (`t_n = t0 + n * Ts`) e durata sessione.
3. **`received_timestamp_utc`**: timestamp PC UTC in formato ISO 8601 (`YYYY-MM-DDTHH:MM:SS.mmmZ`).

## 5. Scelte SQLite (Durabilità vs Prestazioni)

- `journal_mode=WAL`: consente letture concorrenti dalla GUI (paginazione tabella) e dall'exporter mentre il writer thread scrive, riducendo la contesa di lock.
- `synchronous=NORMAL`: offre un ottimo equilibrio tra throughput (supporta facilmente >50 Hz di stress) e durabilità in modalità WAL. Tutte le transazioni confermate sopravvivono a crash dell'applicazione; in caso di improvvisa mancanza di corrente del sistema operativo, l'ultimo frame WAL non ancora checkpointato potrebbe andare perso (non si garantisce il recupero dei dati non committati).


---

## 7. Architettura GUI Responsive Desktop & Design System (V1.1)

La presentazione desktop (`gui_python/gui/`) adotta un'architettura responsive event-driven completamente disaccoppiata dal DAQ Core:

- **`gui_python/gui/design_system.py`**:
  - `ScreenMetrics`: distingue pixel fisici, DIP logici Qt (`QScreen.geometry()`), area disponibile (`availableGeometry()`), DPR, DPI logici e viewport interno (`contentsRect()`), evitando ogni doppia divisione per DPR.
  - `LayoutProfile` e `select_layout_profile()`: 5 profili (`COMPACT`, `STANDARD`, `FULL_HD`, `EXTENDED`, `ULTRA`) governati da soglie indipendenti su larghezza e altezza in DIP con banda di isteresi `32 DIP` e fallback degradato scrollabile sotto `1100 × 620 DIP`.
  - `DesignTokens` (`DESIGN_TOKENS_BY_PROFILE`): sorgente unica di verità per margini, spaziature, padding, altezze minime controlli/righe LUT, font in `pt`, dimensioni bussola/grafici e proporzioni splitter.
- **`gui_python/gui/responsive_controller.py`**:
  - `ResponsiveLayoutController`: ascolta `resizeEvent` e `QWindow.screenChanged` con debounce `60 ms`, isteresi e guardia zero-work (nessuna ricostruzione se il profilo non cambia).
- **`gui_python/gui/theme.py`**:
  - `build_stylesheet(tokens)`: genera e memorizza in cache (`_QSS_CACHE`) il foglio di stile per ciascun profilo con font espressi esclusivamente in `pt` per piena compatibilità High-DPI.
- **`gui_python/gui/main_window.py`**:
  - Gestisce i 7 widget come **singole istanze persistenti** (zero duplicazione di widget, controller o connessioni segnale Qt), riparentando i pannelli inferiori tra `TABS` (`COMPACT`/`STANDARD`/`FULL_HD`), `LUT_AND_TABS` (`EXTENDED`) e `THREE_PANE` (`ULTRA`), con `QStatusBar` dedicata a profilo, viewport, scaling, sorgente e sessione.
  - Persiste in `GuiPreferences` (`gui_python/core/preferences.py`) rapporti splitter normalizzati e protetti (`[0.15, 0.85]`) per singolo profilo, senza mai salvare un profilo fisso né abilitare la simulazione automatica all'avvio.


---

## 8. Controllo Manuale Visualizzazione e Risoluzione (V1.1.C)

- **`gui_python/gui/widgets/display_settings_dialog.py`**:
  - `DisplaySettingsDialog`: finestra `QDialog` estendibile (sidebar categorie `QListWidget` + `QStackedWidget` scrollabile) con la sezione **Visualizzazione** (risoluzione finestra, modalità finestra, profilo layout, informazioni live `ScreenMetrics` guidate da segnali, pulsanti `Ripristina`, `Applica`, `OK`, `Annulla`).
  - `DisplayConfirmDialog`: conferma temporizzata a 15 secondi con ripristino automatico dello snapshot precedente in caso di mancata conferma.
  - `build_gear_icon()`: icona vettoriale a ingranaggio resa via `QPainter` per il pulsante sempre accessibile nell'angolo superiore destro di `ConnectionPanel`.
- **`MainWindow` & `ResponsiveLayoutController`**:
  - Gestione atomica di `DisplaySettingsSnapshot` tramite `apply_display_settings()`, clamping sicuro entro `availableGeometry()` (`clamp_window_size_to_available()` + `_ensure_on_screen()`), profili manuali protetti da fallback geometrico (`resolve_effective_profile()`), modalità `Finestra`/`Massimizzata`/`Schermo intero` con uscita tramite `ESC` e pulsante grafico dedicato, persistenza retrocompatibile in `GuiPreferences` senza mai alterare l'avvio Hardware disconnesso né interrompere acquisizioni o registrazioni attive.

## 6. Integrazione Direct USB-RS485 (DSD TECH) — Terza Sorgente Hardware

- **Moduli aggiunti (`52` moduli Python totali, `0` cicli di importazione)**:
  - `gui_python/communication/ft702lt_direct_protocol.py`: parser dedicato NMEA 0183 `MWV` (`$WIMWV,045,R,020.0,M,A*3D`) + riutilizzo opzionale Polar `WVP`, conversione intervallo Continuous Update (`CUE` in multipli di `0,2 s`, `00001..59999`), builder `CUD` documentato, e framing buffer limitato (`FT702LTStreamFramingBuffer`, `128 B/frame`, `512 B` RX buffer).
  - `gui_python/communication/direct_rs485_source.py`: `DirectRS485DataSource(DataSource)` su thread PySerial dedicato (`19200`/`9600`/`38400` baud 8N1, ascolto passivo o attivazione esplicita `CUE`, nessun Arduino, nessun LabVIEW runtime, nessun TCP/IP).
- **Pipeline DAQ unificata**: `DataSourceType.DIRECT_RS485` alimenta integralmente `AcquisitionController`, `AcquisitionBuffer`, `SamplingScheduler`, `PeriodLookupRecorder`, `SessionManager`, `SessionStorage` (SQLite autorevole con `source="DIRECT_RS485"` e `arduino_ms=NULL`), `CampaignManager`, `ReconnectManager` (hardware-only), `Exporter` e tutti i widget GUI senza alcuna pipeline parallela.
- **Documentazione dedicata**: vedere `docs/DIRECT_RS485_PROTOCOL.md`, `docs/DIRECT_RS485_INTEGRATION_GUIDE.md` e `docs/DIRECT_RS485_INTEGRATION_REPORT.md`.
