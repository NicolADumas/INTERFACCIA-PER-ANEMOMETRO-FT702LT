# Report di Verifica e Test — FT702LT Wind DAQ (V1.3.1)

**Data:** 2026-12-14
**Versione verificata:** `1.3.1` (*Single Hardware Source — University Edition*, branch `v1.3-university-edition`)
**Ambiente:** Windows 11 (`10.0.26300`), Python `3.14.0`, Pytest `9.2.0`, 8 CPU logiche, Qt `offscreen` per i test GUI automatici.

---

## 1. Riepilogo Verifiche

| Verifica | Esito | Evidenza |
|---|---|---|
| Audit statico & import (`gui_python/`) | **PASS** | `40/40` moduli importati, `0` simulazione, `0` `sqlite3`/`csv`, `0` cicli di importazione |
| Suite automatica Pytest | **169 / 169 PASS** | `0` failed, `0` skipped, `0` xfailed (`188,26 s`, solo mock seriali in `tests/helpers/`) |
| Benchmark prestazionale V1.3.1 (`30 s × 3`) | **PASS** | `benchmarks/results/v131_benchmark.json`, `0` drop, `queue_hwm = 0`, `0` file su disco |
| Soak test software continuo `10 min` (`600 s`) | **PASS** | `benchmarks/results/v13_soak_10m.json`, `3.011/3.011` validi, `0` drop, `3/3` thread, `0` file su disco |
| Validazione fisica Hardware (FT702LT + DSD TECH) | **NOT RUN / BLOCKED** | Hardware fisico non collegato in questo ambiente (`FA05 PENDING HARDWARE`) |

---

## 2. Dettaglio Effettivo della Suite Pytest (`169 / 169 PASS`)

Tutti i casi elencati corrispondono esattamente all'output di `pytest --collect-only` e alla run completa `169 passed in 188.26s`:

| File di Test | Test | Ambito Verificato | Esito |
|---|---:|---|---|
| `tests/test_checksum.py` | 5 | Checksum XOR FT702LT, wildcard, rigetto errori | PASS |
| `tests/test_circular_statistics.py` | 4 | Attraversamento Nord (`350°/10° → 0°`), opposti indeterminati, media vettoriale | PASS |
| `tests/test_data_validation.py` | 4 | Offset direzionale, calma, rigetto out-of-range/`NaN`/`Inf`, rollover millis | PASS |
| `tests/test_direct_rs485_integration.py` | 9 | `CUE`/`CUD`, `$WIMWV`, framing frammentato/concatenato, porta occupata, timeout, reconnect manuale, 500 frame RAM-only, GUI | PASS |
| `tests/test_display_settings.py` | 19 | Dialog Impostazioni, 9 preset risoluzione, clamp, conferma 15 s, modalità finestra/ESC, 100 cambi | PASS |
| `tests/test_gui_refinement.py` | 11 | Layout 5 risoluzioni, asse `t ≥ 0`, scala Y manuale/auto/isteresi, bussola 4 aree, avvio senza sensore e zero COM, preferenze | PASS |
| `tests/test_integration.py` | 5 | Due periodi RAM indipendenti, disconnessione preservando dati RAM (`INTERRUPTED`), salto NTP `+3600 s`, MainWindow headless, overflow coda | PASS |
| `tests/test_performance.py` | 2 | Equivalenza 24 h accelerata (`ManualClock`, `8.640` righe LUT, FIFO `2.000`, deriva `0 s`) + stress `50 Hz` | PASS |
| `tests/test_responsive_architecture.py` | 61 | Breakpoint, 5 profili, matrice 32 risoluzioni × DPI, preferenze, zero churn | PASS |
| `tests/test_sampling.py` | 8 | `SamplingScheduler` (`0.2..5.0 s`), rigetto `< 0.2 s`, `(t_(n-1), t_n]`, pre-start/tardivi, `SNAPSHOT`, `INTERVAL_MEAN`, `MISSING` | PASS |
| `tests/test_serial_protocol.py` | 4 | Parser legacy Arduino/WVP (preservato temporaneamente fino a `FA05`) | PASS |
| `tests/test_statistics.py` | 2 | Parità batch vs `OnlineWindStatistics`, esclusione calma dalla direzione | PASS |
| `tests/test_v121_campaign_diagnostics_integration.py` | 2 | Overhead `get_diagnostics()` `< 0.5 ms/call` + scenario GUI misto durante misurazione attiva | PASS |
| `tests/test_v121_gui_memory_lifecycle.py` | 5 | FIFO LUT senza `modelReset`, gap plot, `10M` scritture ring buffer `O(1)`, `100` cicli start/stop, `25×` dialog leak = 0 | PASS |
| `tests/test_v121_protocol_daq_correctness.py` | 8 | Protocollo/framing/checksum, rollover `uint32`, scheduler `0.2..3600 s`, parità LUT indipendente | PASS |
| `tests/test_v12_buffer_storage.py` | 3 | Ring buffer `O(1)` `1M` inserimenti (`≤ 1 MB`), downsampling peak-preserving, wrap-break | PASS |
| `tests/test_v12_daq_concurrency.py` | 6 | Sequenze monotone Direct RS485, guardia duplicati (preservando valori identici consecutivi), jitter/HWM, overflow, `100` cicli, shutdown | PASS |
| `tests/test_v12_reliability_health_campaigns.py` | 2 | Throttling log storm + stress `100 Hz` con riconciliazione RAM | PASS |
| `tests/test_v12_rendering_zerowork.py` | 6 | Zero-Work plot, cache QPixmap bussola, sync incrementale LUT, sospensione minimizzato/tab nascoste | PASS |
| `tests/test_v13_university_ram_only.py` | 3 | `V13-MEM-01` zero file su disco, `V13-MEM-02` FIFO `2.000` + stats cumulative su `2.600` righe, `V13.1` assenza simulazione runtime e avvio senza sensore | PASS |
| **TOTALE** | **169** | **20 file di test** (`+ tests/helpers/mock_rs485.py`) | **100% PASS** |

---

## 3. Benchmark V1.3.1 e Riconciliazione Campioni / LUT

### 3.1 Benchmark V1.3.1 (`benchmarks/results/v131_benchmark.json`, `30 s` per scenario)

| Scenario | CPU 1-Core | CPU Totale | Thread | Handle | Working Set | Private Δ | Valid / RAW / LUT | Drops | Queue HWM |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| Idle disconnesso | 0,42% | 0,05% | 2 | 266 | 118,41 MB | 0,00 MB | `0 / 0 / 0` | 0 | 0 |
| Live Direct RS485 mock `5 Hz` | 6,82% | 0,85% | 3 | 269 | 118,72 MB | -0,11 MB | `158` cumulativi (`~8` warm-up + `150` misura) | 0 | 0 |
| Misurazione attiva RAM `5 Hz`, `Ts=1 s` | 11,41% | 1,43% | 3 | 269 | 119,10 MB | 0,00 MB | **`150` RAW / `30` LUT** (media `8,800 m/s`) | 0 | 0 |

- **File scritti su disco:** `stray_disk_files = []` (`0` file).
- **Riconciliazione esatta:** `30 s × 5 Hz = 150` campioni grezzi RAW; `30 s / 1 s = 30` righe LUT (`5` campioni per intervallo).

### 3.2 Soak Test Software Continuo `10 min` (`benchmarks/results/v13_soak_10m.json`)

- `600,01 s` reali @ `5,0 Hz` Direct RS485 mock + `Ts = 1 s`, CPU `9,44%` single-core (`1,18%` totale), `3/3` thread, `259` handle stabili, memoria privata `+1,45 MB` (piatta negli ultimi `5,5 min`), `3.011/3.011` risposte valide (`0` drop), `602` righe LUT, media RAW `8,798 m/s` vs LUT `8,799 m/s`, `0` file su disco.

---

## 4. Verifiche Hardware (`FA05`) e Limitazioni Dichiarate

| Prova Fisica | Stato |
|---|---|
| FT702LT (`24 V DC`) → DSD TECH USB-RS485 → PC Windows (ascolto passivo + `CUE`) | **NOT RUN / BLOCKED** |
| Verifica polarità `A`/`B`, baud rate reale (`19200`/`9600`) e stabilità con flusso d'aria reale | **NOT RUN / BLOCKED** |
| Rimozione definitiva moduli legacy Arduino (`firmware/ft702lt_uno/`, `serial_worker.py`, `serial_protocol.py`) | **PENDING (`FA05`)** |

**Limitazioni esplicite:** la validazione software con mock seriali su backend Qt `offscreen` **non sostituisce** la prova fisica in laboratorio sul trasduttore reale né certificazioni di funzionamento multi-giorno.
