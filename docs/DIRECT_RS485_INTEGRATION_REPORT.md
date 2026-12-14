# FT702LT Wind DAQ — Direct USB-RS485 Integration Report

**Data:** 2026-12-14  
**Baseline Git:** `0d7676f` (`versione 1.2A`) + consolidamento locale V1.2.1 (nessun commit/push eseguito senza autorizzazione)  
**Stato Software:** **SOFTWARE VALIDATED (`185 / 185` Pytest PASS, `0` fail, `0` skip, `0` xfail)**  
**Stato Hardware Fisico (DSD TECH USB-RS485 + FT702LT reale):** **NOT RUN / BLOCKED (hardware fisico non collegato in ambiente di test)**

---

## 1. Audit preliminare e stato repository

- **Graphify**: interrogato preliminarmente il Knowledge Graph (`graphify-out/graph.json`) su `DataSource`, `SerialDataSource`, `ConnectionPanel`, `AcquisitionController`, `ReconnectManager` e `SessionStorage`.
- **Verifica assenza residui LabVIEW TCP/IP**: nessuna implementazione parziale LabVIEW/TCP/IP presente in `gui_python/` o `tests/` (rilevato esclusivamente un file JSON untracked `benchmarks/results/lv28_labview_tcp_bench.json`, lasciato intatto nel rispetto del vincolo di non cancellare modifiche dell'utente).
- **Nessuna dipendenza esterna aggiunta**: nessun TCP/IP, nessun Python Node, nessun runtime LabVIEW, nessun CSV parallelo durante l'acquisizione.

---

## 2. Architettura implementata e file creati/modificati

### Nuovi moduli
1. [ft702lt_direct_protocol.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/ft702lt_direct_protocol.py):
   - Separazione netta dal parser Arduino-PC CSV (`serial_protocol.py`), riutilizzando `compute_xor_checksum`, `format_xor_checksum` e `parse_ft702lt_wvp_frame`.
   - Conversione intervallo CU in multipli di `0,2 s` (`interval_seconds_to_cu_steps`, `00001..59999`), generatori `build_ft702lt_cue_command` (`$aa,CUEsssss*xx\r\n`) e `build_ft702lt_cud_command` (`$aa,CUD*xx\r\n`).
   - Parser stretto NMEA 0183 MWV (`parse_nmea_mwv_frame` per `$WIMWV,045,R,020.0,M,A*3D`) con validazione talker ID, riferimento (`R`/`T`), unità strettamente `M` (m/s), stato (`A`/`V`), checksum XOR, limiti fisici e supporto opzionale Polar WVP (`parse_ft702lt_direct_frame`).
   - Buffer di framing strettamente limitato (`FT702LTStreamFramingBuffer`: max `128 B/frame`, max `512 B` buffer RX) per frame incompleti, concatenati (`\r\n` e `$...$...`), rigetto esplicito byte non-ASCII (senza `errors="ignore"`) e risincronizzazione.
2. [direct_rs485_source.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/direct_rs485_source.py):
   - Worker PySerial `DirectRS485DataSource(DataSource)` su thread dedicato (`8N1`, `19200` baud default, configurabile `9600`/`19200`/`38400`, nessun flow control, chunk fino a 64 byte).
   - Ascolto passivo predefinito (`enable_cu=False`: zero byte trasmessi) e attivazione esplicita CU (`enable_cu=True`: invio singolo di `$01,CUEsssss*xx\r\n`, zero polling `WV?`).
   - Nessun timestamp Arduino fabbricato (`arduino_ms = None`, `arduino_unwrapped_ms = None`), timestamp PC monotono + UTC, `sequence_id` locale PC, rilevazione timeout silenzio sensore (`QualityCode.TIMEOUT`), gestione `PORT_BUSY`/`PORT_NOT_FOUND`/`DISCONNECTED` senza mai passare alla simulazione.

### Integrazioni mirate nel DAQ Core e GUI esistenti
- [models.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/core/models.py): aggiunto `DataSourceType.DIRECT_RS485 = "DIRECT_RS485"` e proprietà `.is_hardware`.
- [data_validation.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/analysis/data_validation.py): parametro opzionale `valid_sensor_statuses=("0",)` (default invariato per Arduino/Polar WVP; `("A",)` per NMEA MWV) e classificazione `SENSOR_ERROR` anche per frame MWV con stato `V` e campi numerici vuoti (senza mai trasformare `None` in `0`).
- [acquisition_controller.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_controller.py): supporto `source_type.is_hardware` per `ReconnectManager` (escludendo sempre `SIMULATION`), metadati `DIRECT_RS485` in `ApplicationState`/`SessionMetadata`, registrazione fault e trigger `on_unexpected_disconnect()` su `DISCONNECTED`, più correzione dell'ordine `_notify_campaign_interruption()` prima di `stop_session()`.
- [recovery.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/storage/recovery.py): retry breve su `sqlite3.OperationalError` transitorio NTFS subito dopo crash di processo Windows.
- [connection_panel.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/connection_panel.py) & [main_window.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/main_window.py): terza sorgente selezionabile `Hardware — Direct USB-RS485 (DSD TECH)` con controlli dedicati (`Baud RS485`, `Attiva CU`, `Intervallo acquisizione [s]`, anteprima nominale/CUE), riutilizzo `port_combo` e `Aggiorna porte`, preservazione integrale del Design System V1.1 e dell'avvio predefinito Hardware Disconnesso.

---

## 3. Matrice di verifica `RS485-01` .. `RS485-30`

Test suite dedicata: [test_direct_rs485_integration.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_direct_rs485_integration.py) (`9/9 PASS` in `7.48 s`), benchmark: [rs485_direct_bench.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/rs485_direct_bench.py).

| Test ID | Requisito | Verifica eseguita | Ambiente | Esito |
|---|---|---|---|---|
| **RS485-01** | Selezione porta COM | `test_rs485_01_21_22_23_24_27_full_gui_integration_and_hardware_default` | GUI offscreen + mock | **PASS (SW)** |
| **RS485-02** | Connessione | `test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive` | Mock seriale | **PASS (SW)** |
| **RS485-03** | Disconnessione | `test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive` | Mock seriale | **PASS (SW)** |
| **RS485-04** | Configurazione 19200 baud (e 9600) 8N1 no flow control | `test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive` | Mock seriale | **PASS (SW)** |
| **RS485-05** | Porta occupata (`PORT_BUSY`, no fallback sim) | `test_rs485_05_busy_port_never_falls_back_to_simulation` | Mock `PermissionError` | **PASS (SW)** |
| **RS485-06** | Attivazione CU (`$01,CUEsssss*XX\r\n`, zero `WV?`) | `test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive` | Mock seriale | **PASS (SW)** |
| **RS485-07** | Conversione intervallo CU (multipli `0,2 s`) | `test_rs485_07_cu_interval_conversion_and_commands` | Unit test | **PASS (SW)** |
| **RS485-08** | Ascolto passivo (`0` byte scritti) | `test_rs485_02_03_04_06_08_connect_disconnect_baud_cu_and_passive` | Mock seriale | **PASS (SW)** |
| **RS485-09** | Parsing NMEA MWV (`$WIMWV,045,R,020.0,M,A*3D`) + WVP | `test_rs485_09_10_11_12_nmea_mwv_parsing_checksum_and_invalid_status` | Unit test | **PASS (SW)** |
| **RS485-10** | Checksum valido (`*3D`, `*3d`) | `test_rs485_09_10_11_12_nmea_mwv_parsing_checksum_and_invalid_status` | Unit test | **PASS (SW)** |
| **RS485-11** | Checksum errato (`CHECKSUM_ERROR`) | `test_rs485_09_10_11_12_nmea_mwv_parsing_checksum_and_invalid_status` | Unit test | **PASS (SW)** |
| **RS485-12** | Stato sensore invalido (`V` con e senza campi vuoti) | `test_rs485_09_10_11_12_nmea_mwv_parsing_checksum_and_invalid_status` | Unit test | **PASS (SW)** |
| **RS485-13** | Frame incompleto su chunk frammentati | `test_rs485_13_14_20_framing_incomplete_concatenated_non_ascii_and_bounded_buffer` | Unit test | **PASS (SW)** |
| **RS485-14** | Frame concatenati (`\r\n` e `$...$...`) | `test_rs485_13_14_20_framing_incomplete_concatenated_non_ascii_and_bounded_buffer` | Unit test | **PASS (SW)** |
| **RS485-15** | Timeout silenzio sensore (`QualityCode.TIMEOUT`) | `test_rs485_15_16_17_18_timeout_identical_samples_timestamps_and_effective_rate` | Mock seriale | **PASS (SW)** |
| **RS485-16** | Misure identiche consecutive preservate (`0` duplicati) | `test_rs485_15_16_17_18_timeout_identical_samples_timestamps_and_effective_rate` | Mock seriale | **PASS (SW)** |
| **RS485-17** | Timestamp PC reali, `arduino_ms=None`, `source=DIRECT_RS485` | `test_rs485_15_16_17_18_timeout_identical_samples_timestamps_and_effective_rate` | Mock seriale | **PASS (SW)** |
| **RS485-18** | Frequenza effettiva reale | `test_rs485_15_16_17_18_timeout_identical_samples_timestamps_and_effective_rate` | Mock seriale | **PASS (SW)** |
| **RS485-19** | Riconnessione autorizzata `DIRECT_RS485` (divieto sim) | `test_rs485_19_authorized_reconnect_after_unexpected_disconnect` | Mock seriale | **PASS (SW)** |
| **RS485-20** | Buffer limitato (`<= 512 B` su 100 KB rumore + non-ASCII) | `test_rs485_13_14_20_framing_incomplete_concatenated_non_ascii_and_bounded_buffer` | Unit test | **PASS (SW)** |
| **RS485-21..24, 27** | Grafico velocità, Bussola, Statistiche, LUT, Diagnostica | `test_rs485_01_21_22_23_24_27_full_gui_integration_and_hardware_default` | GUI offscreen + mock | **PASS (SW)** |
| **RS485-25** | Persistenza SQLite autorevole (`0` CSV paralleli, `arduino_ms NULL`) | `test_rs485_25_26_28_sqlite_persistence_export_and_prolonged_mock_recording` | Mock + SQLite | **PASS (SW)** |
| **RS485-26** | Esportazione (`STANDARD`, `EXCEL_IT`, pacchetto completo) | `test_rs485_25_26_28_sqlite_persistence_export_and_prolonged_mock_recording` | Mock + Exporter | **PASS (SW)** |
| **RS485-28** | Registrazione prolungata simulata (`500` frame @ `200 Hz`, `0` drop) | `test_rs485_25_26_28_sqlite_persistence_export_and_prolonged_mock_recording` | Mock + DAQ Core | **PASS (SW)** |
| **RS485-29** | Benchmark CPU e RAM dedicato (`30 s` live + `30 s` rec visibile) | `benchmarks/results/rs485_direct_bench.json` | GUI offscreen + mock | **PASS (SW)** |
| **RS485-30** | Regressione globale Arduino + Simulazione + V1.1/V1.2/V1.2.1 | `pytest -v` completo | **`185 / 185 PASS` (`155.10 s`)** | **PASS (SW)** |

---

## 4. Risultati Benchmark `RS485-29`

Artefatto machine-readable: [rs485_direct_bench.json](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/benchmarks/results/rs485_direct_bench.json) (`1920×1080`, offscreen, `8` CPU logiche, `5.0 Hz`, `Ts = 1.0 s`, `30 s` per fase):

| Scenario | CPU 1-core | CPU totale (8 core) | Working Set | Private Memory | Handle | `tracemalloc` peak | Riconciliazione / Integrità |
|---|---:|---:|---:|---:|---:|---:|---|
| **Direct RS485 Live 5 Hz (`30 s`)** | **`8.44%`** | **`1.05%`** | `115.31 MB` (`+0.36 MB`) | `306.09 MB` | `244` | — | `0` drop |
| **Direct RS485 Registrazione Visibile 5 Hz, `Ts = 1 s` (`30 s`)** | **`13.54%`** | **`1.69%`** | `105.68 MB` | `306.96 MB` | `251` | **`0.243 MB`** | `303/303` validi, `150/150` raw, `30/30` LUT, `5.00 Hz`, SQLite `ok` |

Le prestazioni risultano pienamente allineate alle ottimizzazioni V1.2.1 (`PROF-B2` = `14.53%` 1-core dopo C04; miglioramento di ~`3×` rispetto alla registrazione visibile V1.1 `43.81%`).

---

## 5. Stato Knowledge Graph (`Graphify`)

Eseguito `graphify update .` al termine di tutte le modifiche:
- **Nodi:** `1,922`
- **Relazioni:** `6,087`
- **Community:** `83`
- **Moduli Python (`gui_python/`):** `52` (`+2`: `ft702lt_direct_protocol.py`, `direct_rs485_source.py`)
- **Cicli di importazione:** **`0`** (verificato staticamente via AST su tutti i `52` moduli).

---

## 6. Verifiche fisiche hardware residue (`NOT RUN / BLOCKED`)

I test software con mock seriale certificano la correttezza del codice Python, del framing, del protocollo NMEA MWV/CUE, della pipeline DAQ e della GUI, ma **non sostituiscono la validazione sul banco fisico reale**. Restano da eseguire con hardware collegato:

1. **HW-RS485-01**: verifica elettrica alimentazione 24 V DC FT702LT + cablaggio differenziale A/B e Data Ground sul convertitore DSD TECH USB-RS485.
2. **HW-RS485-02**: apertura porta COM fisica DSD TECH a `19200` baud (o `9600` se sensore a default di fabbrica) in ascolto passivo (`Attiva CU` OFF) e con invio esplicito `Attiva CU` ON (`$01,CUE00001*XX\r\n`).
3. **HW-RS485-03**: verifica effettiva ricezione stream reale `$WIMWV,...,M,A*hh` (o Polar `$WI,WVP`) e coerenza della frequenza effettiva e della bussola rispetto all'orientamento fisico del sensore.
4. **HW-RS485-04**: verifica della procedura manuale di disattivazione CU (`$01,CUD*XX\r\n` entro 4 s dall'accensione 24 V) qualora si desideri riportare il sensore in modalità polling per l'uso con Arduino Uno R3.
5. **HW-RS485-05**: verifica scolastica/sperimentale di distacco USB a caldo del convertitore DSD TECH durante registrazione attiva e chiusura sicura della sessione SQLite.
