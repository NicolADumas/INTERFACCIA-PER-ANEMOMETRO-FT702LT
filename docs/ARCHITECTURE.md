# Architettura Software — FT702LT V1.4 (*Real-Time Wind Monitoring*)

## 1. Principi Architetturali

**FT702LT V1.4 (+ Rifinitura Scientifica e Metrologica V1.5) — *Real-Time Wind Monitoring*** è un'applicazione desktop Python dedicata esclusivamente al **monitoraggio continuo in tempo reale in modalità Continuous Update (`CU`)** su collegamento diretto **FT702LT → DSD TECH USB-RS485 → PySerial** (**33 file Python** in `gui_python/`, di cui **26 moduli operativi**, `10.182` LOC, `65` classi, `403` funzioni/metodi, **`0` cicli di importazione**), affiancata dallo strumento CLI offline opzionale `tools/experimental_capture.py` (`241` LOC) per acquisizioni sperimentali su richiesta.

Non esistono firmware o codice Arduino, ambiente QUERY, Mode Selector, catalogo comandi, database SQLite, esportazioni CSV/Excel, campagne multi-segmento, simulatori runtime, periodi di misurazione separati, Lookup Table o statistiche cumulative (vedi [audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md), [audit/FINAL_CU_ONLY_SIMPLIFICATION.md](audit/FINAL_CU_ONLY_SIMPLIFICATION.md) e [archive/HISTORICAL_RELEASES.md](archive/HISTORICAL_RELEASES.md)). Le sole preferenze grafiche risiedono in `config/gui_preferences.json`; i mock sono confinati esclusivamente in `tests/` e `benchmarks/`.

```mermaid
flowchart TB
    START["main.py\n(QApplication + High-DPI + Theme/QSS)\nAvvio diretto — zero Mode Selector"] --> SETUP["GuidedSensorSetupDialog (Compatto CU-Only)\nCOM (auto / hot-plug / manuale), Baud, Listener ID, Intervallo CU\nFT702LTCUSetupVerifier: Passivo → SV? → CUD 4 s / CUE\nContinua abilitato solo dopo verifica reale → chiude COM setup"]

    subgraph SHARED["Livello Protocollo, Seriale e Design System"]
        PROTO["ft702lt_direct_protocol\n(Framing 512 B, XOR, $WIMWV / $WI,WVP=, CUE/CUD)"]
        PORT["PortManager\n(PySerial + Registry Windows SERIALCOMM)"]
        DS["Design System V1.1 + Responsive + Theme/QSS + Preferences"]
    end

    SETUP -->|"Unico handle COM rilasciato\nprima dell'avvio live"| CU["MainWindow (CU — 3 Thread)\nDirectRS485DataSource → Queue(2048) →\nAcquisitionController → RingBuffer(12000)\nGrafico Unificato + Bussola + Diagnostica Collassabile"]

    SETUP -.-> SHARED
    CU -.-> SHARED
```

---

## 2. Separazione dei Package (`gui_python/`)

| Package | File operativi | Responsabilità |
|---|---:|---|
| `core/` | 6 | Modelli immutabili (`models.py`), `AppConfig` (`config.py`), eventi tipizzati (`events.py`), `Clock` monotono/UTC (`clock.py`), stato thread-safe (`application_state.py`), preferenze grafiche (`preferences.py`). |
| `communication/` | 5 | Protocollo NMEA `$WIMWV` / Polar `$WI,WVP=` / `CUE`/`CUD` + framing `512 B` (`ft702lt_direct_protocol.py`), verificatore setup CU-only (`cu_setup_verifier.py`), worker CU `DirectRS485DataSource` (`direct_rs485_source.py`), `PortManager` con fallback Registro Windows (`port_manager.py`), `DataSource` (`data_source.py`). |
| `analysis/` | 2 | Validazione fisica, correzione offset, soglia di calma `0.0 m/s` e qualità separata `Q1..Q4` (`data_validation.py`); libreria offline pura per statistiche scalari, circolari, vettoriali meteorologiche $(u_E,u_N)$, autocorrelazione AR(1)/$N_{\text{eff}}$ e incertezze GUM/VIM (`scientific_analysis.py`). |
| `acquisition/` | 2 | Unico Ring Buffer NumPy `O(1)` (`12.000` campioni) con separazione livelli `D0/D1` lossless (`get_raw_snapshot()`) e `D3` grafico + decimation simmetrica (`acquisition_buffer.py`), orchestratore live `AcquisitionController` (`acquisition_controller.py`). |
| `gui/` | 10 | `GuidedSensorSetupDialog` (`sensor_setup_dialog.py`), `MainWindow` (`main_window.py`), Design System V1.1 (`design_system.py`, `responsive_controller.py`, `theme.py`) e **5 widget** in `gui/widgets/` (`ConnectionPanel`, `WindSpeedPlotWidget`, `WindCompassWidget`, `DiagnosticsPanel`, `DisplaySettingsDialog`). |
| `main.py` | 1 | Entry point diretto CU-only (`GuidedSensorSetupDialog` obbligatorio → `MainWindow`; opzioni `--config`, `--log-level`). |

---

## 3. Layout Rifinito della Finestra CU (`MainWindow`)

*(Dettaglio completo in [audit/CU_WINDOW_GUI_REFINEMENT.md](audit/CU_WINDOW_GUI_REFINEMENT.md).)*

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ ConnectionPanel (COM, Baud, CU, Connetti, [Mostra diagnostica], ⚙)      │
├───────────────────────────────────────────┬─────────────────────────────┤
│   WindSpeedPlotWidget (Grafico Unificato) │  WindCompassWidget (4 aree) │
│   • Y sx (ciano): Velocità [m/s]          │  Quadrante QPixmap / Valore │
│   • Y dx (arancione): Direzione [0–360°]  │  Offset [°]                 │
│   • Asse X condiviso t ≥ 0 s              │  Rif: Relativo al sensore   │
│                                           │  Smorzamento lancetta       │
├───────────────────────────────────────────┴─────────────────────────────┤
│ KPI Essenziali: [ Velocità istantanea ] | [ Direzione geografica ]      │
├─────────────────────────────────────────────────────────────────────────┤
│ [Collassabile — nascosta di default] DiagnosticsPanel (12 campi + RAM)  │
└─────────────────────────────────────────────────────────────────────────┘
```

Quando la diagnostica è nascosta (stato iniziale), grafico unificato e bussola occupano il **100% dell'altezza utile**; quando viene richiamata tramite toggle, `v_splitter` espande `DiagnosticsPanel` nello stesso ambiente (`72/28` in `COMPACT`/`STANDARD`, `76/24` in `FULL_HD`/`EXTENDED`/`ULTRA`) senza sovrapposizioni.

---

## 4. Concorrenza, Ownership e Risorse Condivise

- **Setup iniziale (`GuidedSensorSetupDialog`):** `1` thread GUI + `1` worker temporaneo (`FT702LTCUSetupWorker`) che rilascia obbligatoriamente l'handle seriale prima del passaggio a `MainWindow`.
- **Monitoraggio CU (`MainWindow`, `3` thread — vedi valutazione `2` vs `3` thread in [audit/MULTITHREADING_EVALUATION.md](audit/MULTITHREADING_EVALUATION.md)):**
  1. `DirectRS485Worker`: unico proprietario dell'handle `serial.Serial` e del framing buffer (`512 B`).
  2. `AcquisitionControllerLoop`: consumatore unico di `_event_queue` (`maxsize=2048`), aggiorna `ApplicationState`, `AcquisitionBuffer` e diagnostica.
  3. `MainThread` (Qt): rendering Zero-Work su `QTimer` (`66 ms`, `15 Hz`) basato su `RevisionSnapshot` (`4` contatori), più filtro vettoriale circolare $O(1)$ (`CircularDirectionFilter`, $\tau_{\text{signal}} = 800\text{ ms}$, coerenza $R$) aggiornato solo sui nuovi campioni validi e timer dedicato `16 ms` (`Qt.PreciseTimer`, `~60 FPS`) sulla sola lancetta ($\tau_{\text{graphical}} = 250\text{ ms}$, cap `240°/s`), con geometria readout bloccata anti-thrashing e Zero-Work completo in calma continua ([audit/COMPASS_RENDERING_OPTIMIZATION.md](audit/COMPASS_RENDERING_OPTIMIZATION.md)).

---

## 5. Architettura Hardware Unica (Arduino Completamente Rimosso)

Il canale **Direct USB-RS485 (`DSD TECH`)** è l'unica sorgente hardware dell'applicazione (`ft702lt_direct_protocol.py`, `cu_setup_verifier.py`, `direct_rs485_source.py`). Tutto il codice e il firmware Arduino legacy (`firmware/ft702lt_uno/`, `serial_protocol.py`, `serial_worker.py`, `ArduinoMillisUnwrapper`, `DataSourceType.HARDWARE`) è stato rimosso definitivamente nel cleanup finale V1.4 ([audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md)) ed è preservato nello storico Git (`v1.3.1-pre-v1.4-baseline`, `0c7e30f`).
