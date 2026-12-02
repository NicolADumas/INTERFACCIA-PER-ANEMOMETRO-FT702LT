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
