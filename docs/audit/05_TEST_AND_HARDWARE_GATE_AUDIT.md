# 05 — Audit Suite di Test e Gate Hardware FA05 (V1.3.1)

## 1. Tracciabilità Esatta della Suite Pytest (`169 / 169 PASS`)

Comando eseguito: `.\.venv\Scripts\python.exe -m pytest -q`
Esito: **`169 passed in 188.26s` (`0` failed, `0` skipped, `0` xfailed)** su **20 file di test** (`+ tests/helpers/mock_rs485.py` confinato esclusivamente in `tests/`).

| File di Test | Casi | Ambito Verificato |
|---|---:|---|
| `tests/test_checksum.py` | 5 | Checksum XOR, wildcard, framing WVP |
| `tests/test_circular_statistics.py` | 4 | Attraversamento Nord, opposti indeterminati, media vettoriale |
| `tests/test_data_validation.py` | 4 | Range fisici, offset, calma, rollover millis |
| `tests/test_direct_rs485_integration.py` | 9 | `CUE`/`CUD`, `$WIMWV`, framing, porta occupata, timeout, reconnect manuale, 500 frame RAM-only, GUI |
| `tests/test_display_settings.py` | 19 | Dialog Impostazioni, 9 preset, clamp, conferma 15 s, modalità finestra/ESC, 100 cambi |
| `tests/test_gui_refinement.py` | 11 | Layout 5 risoluzioni, asse `t ≥ 0`, scala Y, bussola 4 aree, avvio senza sensore/COM, preferenze |
| `tests/test_integration.py` | 5 | Periodi RAM indipendenti, disconnessione preservando dati RAM (`INTERRUPTED`), salto NTP, MainWindow headless, overflow |
| `tests/test_performance.py` | 2 | 24 h accelerate (`ManualClock`, 8.640 righe, FIFO 2.000, deriva `0 s`), stress 50 Hz |
| `tests/test_responsive_architecture.py` | 61 | Breakpoint, 5 profili, matrice 32 risoluzioni × DPI, preferenze, zero churn |
| `tests/test_sampling.py` | 8 | Scheduler (`0.2..5.0 s`), rigetto `< 0.2 s`, `(t_(n-1), t_n]`, pre-start/tardivi, `SNAPSHOT`/`INTERVAL_MEAN`/`MISSING` |
| `tests/test_serial_protocol.py` | 4 | Parser legacy Arduino/WVP (attivo fino a `FA05`) |
| `tests/test_statistics.py` | 2 | Parità `OnlineWindStatistics` vs batch, esclusione calma |
| `tests/test_v121_campaign_diagnostics_integration.py` | 2 | Overhead `get_diagnostics()` `< 0.5 ms/call`, scenario misto GUI in misurazione attiva |
| `tests/test_v121_gui_memory_lifecycle.py` | 5 | FIFO LUT senza reset, gap plot, 10M scritture ring buffer, 100 cicli, 25× dialog leak = 0 |
| `tests/test_v121_protocol_daq_correctness.py` | 8 | Protocollo/framing/checksum, rollover `uint32`, scheduler `0.2..3600 s`, parità LUT |
| `tests/test_v12_buffer_storage.py` | 3 | Ring buffer `O(1)` 1M scritture, downsampling peak-preserving, wrap-break |
| `tests/test_v12_daq_concurrency.py` | 6 | Sequenze monotone Direct RS485, guardia duplicati, jitter/HWM, overflow, 100 cicli, shutdown |
| `tests/test_v12_reliability_health_campaigns.py` | 2 | Throttling log storm, stress 100 Hz con riconciliazione RAM |
| `tests/test_v12_rendering_zerowork.py` | 6 | Zero-Work plot, cache bussola, sync incrementale LUT, minimizzato/tab nascoste |
| `tests/test_v13_university_ram_only.py` | 3 | `V13-MEM-01` zero file su disco, `V13-MEM-02` FIFO 2.000 + stats cumulative, `V13.1` assenza simulazione runtime e avvio senza sensore |
| **TOTALE** | **169** | **100% PASS** |

---

## 2. Stato Gate Fisico `FA05` — Validazione Hardware Obbligatoria

**Stato attuale:** **`PENDING HARDWARE` / `NOT RUN`**

La rimozione definitiva del percorso legacy Arduino (`firmware/ft702lt_uno/*`, `serial_worker.py`, `serial_protocol.py`, selettore legacy in `ConnectionPanel`, `test_serial_protocol.py` e valutazione rimozione `DataSource`) è subordinata al superamento di tutte le seguenti prove fisiche:

1. Collegamento FT702LT (`24 V DC`) → DSD TECH USB-RS485 → porta COM Windows (nessun altro processo sulla porta).
2. Ascolto passivo (`19200` o `9600` baud) con ricezione verificata di `$WIMWV` / `$WVWVP` e checksum XOR valido.
3. Attivazione esplicita `CUE` (`0,2 s` → `~5 Hz`), verifica frequenza effettiva, assenza di `NON_ASCII`/`CHECKSUM_ERROR`.
4. Verifica flusso reale su grafico, bussola, Lookup Table e statistiche + test disconnessione USB (conservazione dati in RAM come `INTERRUPTED`) e riconnessione manuale.
