# Changelog — FT702LT Wind Acquisition & Analysis System

Cronologia completa dell'evoluzione del progetto universitario (*Sensors and Transducers*).

---

## [1.3.1] — 2026-12-14 — Single Hardware Source & Final Simplification

### Rimosso
- Eliminata integralmente la simulazione runtime del vento (`gui_python/simulation/`: `SimulatedDataSource`, `WindGenerator`, `FaultGenerator`, `SimulationScenario`).
- Rimossi argomenti CLI `--simulate`, `--scenario`, `--seed`, `--rate`, configurazione `SimulationConfig` e `DataSourceType.SIMULATION`.
- Rimossi tutti i widget, banner e segnali grafici di simulazione in `ConnectionPanel`, `MainWindow` e `theme.py`.

### Modificato
- **Diagnostica Essenziale (`DiagnosticsPanel`):** snellita ai 12 indicatori essenziali di comunicazione seriale (`Stato`, `Porta COM`, `Baud`, `Freq. reale/nom.`, `Ricevuti`, `Validi`, `Invalidi`, `Checksum`, `Timeout`, `Persi`, `Ultimo frame`, `Ultimo errore`) + traccia eventi RAM compatta (`150` righe).
- **Comportamento senza sensore:** frequenza visualizzata `N/D` da disconnesso, pulsante `Inizia misurazione` disabilitato, `Connetti`/`Disconnetti` chiari e zero sovrapposizioni a `1280×720`.
- **Test e mock confinati:** introdotto `tests/helpers/mock_rs485.py` (strictly test-only); tutta la suite (`169/169 PASS`) esercita ora la pipeline produttiva `DirectRS485DataSource`.
- **Coerenza scientifica e documentale (Fase 6 & Fase 10):** allineati codice, test e documentazione su soglia di calma (`<= 0.0 m/s` default), intervalli `(t_(n-1), t_n]`, semantica stretta `SNAPSHOT`, conteggio esatto dei test e riconciliazione benchmark. Aggiunto `docs/FINAL_SYSTEM_STATE.md`.

### In attesa di gate fisico (`FA05`)
- `firmware/ft702lt_uno/`, `serial_worker.py`, `serial_protocol.py` e voce `Arduino Uno R3 (legacy)` preservati temporaneamente fino alla validazione fisica Direct USB-RS485.

---

## [1.3.0] — 2026-12-14 — University Edition (RAM-Only Simplification)

- Rimossi SQLite/WAL (`gui_python/storage/`), esportazioni CSV/Excel/JSON, campagne multi-segmento (`CampaignManager`), `SessionManager`, `ReconnectManager`, `health_report.py`, `raw_logger.py`, log rotanti su disco e `tools/serial_simulator.py`.
- Introdotto `MeasurementPeriodManager` RAM-only con Lookup Table FIFO fissa a `2.000` righe (`deque(maxlen=2000)`) e due accumulatori `OnlineWindStatistics` `O(1)` (`RAW_VALID` e `LOOKUP_TABLE`).
- Disaccoppiato completamente `ft702lt_direct_protocol.py` da `serial_protocol.py`.
- Ripulita la struttura di repository (`recordings/`, `logs/`, `packaging/`, vecchi audit archiviati nel tag Git `v1.2.1-pre-v1.3-baseline`).
- Validazione software: `170/170` test PASS e soak test continuo software da `10` minuti (`600 s`) con `0` drop e `0` file su disco.

---

## [1.2.1 + Direct USB-RS485] — 2026-12-12 — Tag `v1.2.1-pre-v1.3-baseline` (`eacc2c9`)

- Integrata sorgente `DirectRS485DataSource` + protocollo NMEA `$WIMWV` e `CUE`/`CUD` per convertitore DSD TECH USB-RS485.
- Completato audit completo pre-semplificazione V1.3 Phase A (preservato nel tag Git `v1.2.1-pre-v1.3-baseline`).
- Suite verificata: `185/185` test PASS.

---

## [1.2.0 / 1.2.1] — 2026-12-04 — Long-Running DAQ & Performance Hardening

- Introdotti ring buffer NumPy `O(1)` con downsampling peak-preserving, rendering Zero-Work con contatori di revisione, cache `QPixmap` bussola, sync incrementale Lookup Table e riduzione drastica della CPU idle/live.

---

## [1.1.0] — 2026-12-02 — GUI Refinement, Responsive Architecture & Display Settings

- Correzione asse temporale (`t ≥ 0 s`), scala Y manuale/automatica con isteresi, bussola a 4 aree, avvio Hardware disconnesso, Design System centralizzato con 5 profili responsive (`Compact`..`Ultra`), High-DPI e dialog Impostazioni Visualizzazione (`⚙`).

---

## [1.0.0] — 2026-12-01 — Release Iniziale

- Prima implementazione completa con firmware Arduino Uno R3 (`AltSoftSerial` + MAX485), protocollo Polar FT702LT, validazione fisica, statistiche lineari/circolari/vettoriali, `SamplingScheduler` senza deriva e GUI PySide6/PyQtGraph.
