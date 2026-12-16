# Changelog — FT702LT Real-Time Wind Monitoring

Cronologia completa dell'evoluzione del progetto universitario (*Sensors and Transducers*).

---

## [1.4.0] — 2026-12-16 — Real-Time Wind Monitoring (CU-Only Final Simplification)

### Rimozione Definitiva Ambiente QUERY & Architettura CU-Only ([audit/FINAL_CU_ONLY_SIMPLIFICATION.md](audit/FINAL_CU_ONLY_SIMPLIFICATION.md))
- Eliminati integralmente `mode_selector.py` (*Mode Selector*), `sensor_control_window.py` (*Sensor Control*), `ft702lt_protocol_manager.py` (catalogo 18 famiglie), `command_manager.py` (gestore interrogazioni QUERY), i test QUERY dedicati (`test_v14_protocol_and_command_manager.py`, `test_v14_modes_and_control_gui.py`) e `docs/FT702LT_COMMAND_REFERENCE.md`.
- Introdotto `gui_python/communication/cu_setup_verifier.py` (`FT702LTCUSetupVerifier`): gestore minimale CU-only che preserva ascolto passivo prioritario (`0` TX), handshake tecnico `SV?`, finestra `CUD` `< 4 s`, attivazione `CUEsssss` e verifica obbligatoria di `>= 2` frame validi.
- Flusso di avvio diretto: `main.py` → `GuidedSensorSetupDialog` (compatto `600×430`, verifica obbligatoria prima di abilitare `Continua`, rilascio sicuro COM) → `MainWindow`.

### Rifinitura Finale GUI Finestra CU ([audit/CU_WINDOW_GUI_REFINEMENT.md](audit/CU_WINDOW_GUI_REFINEMENT.md))
- Rimossi i KPI ridondanti *Stato sensore / Qualità* e *Integrità Checksum* (validazione e checksum preservati integralmente nel backend e in diagnostica).
- Resa collassabile e nascosta di default la sezione *Diagnostica Essenziale Comunicazione FT702LT* tramite pulsante toggle **`Mostra diagnostica` / `Nascondi diagnostica`**, recuperando integralmente lo spazio verticale per grafico e bussola.
- Unificati velocità del vento (curva principale ciano, asse Y sinistro) e direzione geografica (curva sovrapposta arancione `#FB923C`, asse Y destro `0–360°`, asse X condiviso `t ≥ 0 s` con break `NaN` su `359°↔0°`) in un singolo grafico.
- Rimosso il selettore riferimenti della bussola adottando **`Nord geografico verificato`** come unico riferimento fisso, preservando coerenza dell'offset e smorzamento circolare puramente grafico.

### Validazione Bussola, COM Hardening e Rimozione DAQ Statistico
- Validata la bussola su frame reale `$WIMWV,266,R,000.0,M,A*3C` (DSD TECH FTDI `COM4`, `987/987` campioni validi), soglia calma rigorosamente `0,0 m/s`, smorzamento circolare opzionale Zero-Work ([audit/WIND_COMPASS_VALIDATION.md](audit/WIND_COMPASS_VALIDATION.md)).
- Aggiunti fallback Registro Windows `SERIALCOMM`, combo COM editabile (`COM4`) e hot-plug USB `1,5 s`.
- Eliminato integralmente il sottosistema DAQ statistico (`measurement_panel.py`, `lookup_table.py`, `statistics_panel.py`, `sampling_scheduler.py`, `period_lookup_recorder.py`, `measurement_period.py`, `wind_statistics.py`, `circular_statistics.py`; archiviato in [archive/STATISTICAL_DAQ_ARCHIVED.md](archive/STATISTICAL_DAQ_ARCHIVED.md)).

### Pulizia Finale Repository & Rimozione Definitiva Arduino ([audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md))
- Eliminati definitivamente `5` file benchmark superati, `10` documenti di audit pre-V1.4, l'intera directory `firmware/ft702lt_uno/` (`9` file C++, `1.277` LOC), `serial_protocol.py`, `serial_worker.py`, `test_firmware_protocol.cpp` e tutti i riferimenti/campi esclusivi Arduino (`DataSourceType.HARDWARE`, `ArduinoMillisUnwrapper`, `arduino_ms`, `ARDUINO_CONNECTED`, pulsanti diagnostici Arduino).
- Storico completo preservato nei tag Git annotati `v1.2.1-pre-v1.3-baseline` (`eacc2c9`) e `v1.3.1-pre-v1.4-baseline` (`0c7e30f`).

### Validazione Software & Metriche Finali
- Codebase finale `gui_python/`: `32` file Python (`25` moduli operativi), **`9.105` LOC**, `54` classi, `361` funzioni, `0` cicli di importazione, `0` codice morto, `0` dipendenze Arduino/QUERY.
- Suite Pytest: **`150 / 150 PASS`** (`20` file, `69,48 s`, exit `0`, igiene teardown Qt in `tests/conftest.py`).
- Soak test `600,01 s` @ `5 Hz`: **`7,38%` 1-core (`0,92%` tot)**, `3.000/3.000` campioni validi, `0` errori, `0` drop.
- Evidenza reale preliminare su `COM4` (`987/987` validi); accettazione fisica bussola (vento `> 0 m/s`) e verifica power-cycle `CUD`/`CUE` ancora `PENDING`.

---

## [1.3.1] — 2026-12-14 — Single Hardware Source (Tag `v1.3.1-pre-v1.4-baseline`, `0c7e30f`)

- Rimossa integralmente la simulazione runtime del vento (`gui_python/simulation/`), banner/controlli/CLI `--simulate`.
- Introdotta diagnostica essenziale a `12` indicatori + traccia RAM `150` righe; mock confinati in `tests/helpers/mock_rs485.py`.

---

## [1.3.0] — 2026-12-14 — University Edition (RAM-Only Simplification)

- Rimossi SQLite/WAL (`gui_python/storage/`), esportazioni CSV/Excel/JSON, campagne multi-segmento, `SessionManager`, `ReconnectManager`, `raw_logger.py`, log rotanti su disco e `tools/serial_simulator.py`.

---

## [1.2.1 + Direct USB-RS485] — 2026-12-12 — Tag `v1.2.1-pre-v1.3-baseline` (`eacc2c9`)

- Integrata sorgente `DirectRS485DataSource` + protocollo NMEA `$WIMWV` e `CUE`/`CUD` per convertitore DSD TECH USB-RS485.

---

## [1.2.0 / 1.2.1] — 2026-12-04 — Long-Running DAQ & Performance Hardening

- Ring buffer NumPy `O(1)` con downsampling peak-preserving, rendering Zero-Work con contatori di revisione e cache `QPixmap` bussola.

---

## [1.1.0] — 2026-12-02 — GUI Refinement, Responsive Architecture & Display Settings

- Asse temporale `t ≥ 0 s`, scala Y manuale/automatica, bussola a 4 aree, Design System centralizzato con 5 profili responsive (`Compact`..`Ultra`), High-DPI e dialog Impostazioni Visualizzazione (`⚙`).

---

## [1.0.0] — 2026-12-01 — Release Iniziale

- Prima implementazione completa con firmware Arduino Uno R3 (`AltSoftSerial` + MAX485), protocollo Polar FT702LT, validazione fisica e GUI PySide6/PyQtGraph.
