# FT702LT WIND DAQ — C07 REPORT
## C++ PROTOCOL TESTING & DAQ CORRECTNESS (`DAQ_PROTOCOL_CORRECTNESS_REPORT.md`)

**Data**: 2026-12-04  
**Suite dedicata**: [tests/test_v121_protocol_daq_correctness.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_v121_protocol_daq_correctness.py) + suite V1.1 (`test_checksum.py`, `test_serial_protocol.py`, `test_data_validation.py`, `test_sampling.py`, `test_circular_statistics.py`)  
**Stato Gate C07**: **VALIDATED WITH LIMITATIONS** *(tutti i test Python DAQ/protocollo/LUT PASS; esecuzione host C++ `PROTO-01/02` classificata `BLOCKED` per assenza compilatore C++ nativo host `g++`/`cl`/`clang++`)*

---

## 1. Verifica Toolchain C++ Host (`PROTO-01`, `PROTO-02`)

- **Controllo eseguito**: `Get-Command g++, cl, clang++` → nessun compilatore C++ host nativo presente su `PATH` (è presente solo il cross-compilatore AVR dentro `Arduino15`, verificato con successo su `ft702lt_protocol.cpp` in **C06**).
- **Stato `PROTO-01`, `PROTO-02`**: **`BLOCKED`** (nessun compilatore C++ host).
- **Procedura riproducibile su host con `g++` (MSYS2/MinGW/Linux)**:
  ```bash
  g++ -std=c++11 -Ifirmware/ft702lt_uno tests/test_firmware_protocol.cpp firmware/ft702lt_uno/ft702lt_protocol.cpp -o test_fw_proto && ./test_fw_proto
  ```
- **Verifica diretta sorgente**: [tests/test_firmware_protocol.cpp](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_firmware_protocol.cpp) include e testa direttamente il codice produttivo `firmware/ft702lt_uno/ft702lt_protocol.cpp` (nessuna copia parallela).

---

## 2. Correttezza Protocollo, Timestamp, Deduplicazione & Riferimento Indipendente LUT (`PROTO-03` .. `PROTO-20`)

| Test / Verifica | Requisiti | Risultato |
|---|---|---|
| `test_c07_protocol_valid_malformed_checksum_bounds_and_status` | `PROTO-03..08`: frame di riferimento `$WI,WVP=020.0,045,0*73`, limiti `0.0/50.0/50.1 m/s` e `0/359/360°`, checksum errato/non-hex, frame troncato, talker mismatch, diagnostiche CSV (`TIMEOUT`, `FRAME_ERROR`, `BUFFER_OVERFLOW`) | **PASS** |
| `test_c07_arduino_millis_rollover_and_reset_detection` | `PROTO-09..10`: continuità 64-bit attraverso wrap `0xFFFFFF00 → 0x00000100` (`Δ = 512 ms`) + distinzione reset reale (`100_000 → 50 ms`) | **PASS** |
| `test_p01_duplicate_detection_preserves_identical_wind_values` | `PROTO-11..12`: duplicati `(connection_id, sequence_id, arduino_unwrapped_ms)` scartati; misure consecutive identiche con `sequence_id` distinti **sempre preservate** | **PASS** |
| `test_c07_scheduler_zero_cumulative_drift_across_ts_range` | `PROTO-14..15`: drift cumulativo `0.0 s` su `10.000` intervalli per `Ts = 0.2, 1.0, 10.0, 60.0, 3600.0 s`; confine esatto `(t_(n-1), t_n]` | **PASS** |
| `test_c07_lut_snapshot_and_interval_mean_match_independent_reference` | `PROTO-15..19`: confronto diretto con implementazione indipendente per `SNAPSHOT`, `INTERVAL_MEAN`, media circolare wrap-around `355°/358°/2°/5° → 0.0°`, `PARTIAL_VALID`, `MISSING` (mai convertito a `0.0`), `CALM` su confine, rifiuto campioni tardivi | **PASS** |

## 3. Limite Documentato della Deduplicazione (C07.4)

Il protocollo CSV USB emesso dal firmware Arduino (`arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok`) non trasmette un `attempt_id` esplicito; pertanto:
- Due misure fisicamente identiche consecutive hanno `sequence_id` e `arduino_unwrapped_ms` distinti e **non vengono mai eliminate**.
- La deduplicazione in `AcquisitionController` intercetta duplicazioni esatte della stessa chiave `(connection_id, sequence_id, arduino_unwrapped_ms)` lato trasporto/coda; eventuali duplicazioni a monte sul bus RS485 con `arduino_ms` differente non sono distinguibili senza estendere il formato firmware.

**Esito Gate C07**: **VALIDATED WITH LIMITATIONS** (`PROTO-01/02` `BLOCKED` per assenza `g++`/`cl` host).
