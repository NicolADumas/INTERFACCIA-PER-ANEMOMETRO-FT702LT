# 02 — Audit Scientifico e Protocollo FT702LT (V1.3.1)

## 1. Canale Direct USB-RS485 e Protocollo

- **Modulo autonomo:** `gui_python/communication/ft702lt_direct_protocol.py` + `direct_rs485_source.py` (`0` dipendenze da `serial_protocol.py` e `0` simulatori runtime).
- **Configurazione seriale:** `8N1`, flow control `None`, baud `19200` predefinito (`9600` supportato), terminazione `CR/LF`.
- **Formati supportati:** NMEA 0183 `$WIMWV` (primario, unità solo `M`, stato `A`/`V`) e Polar `$WVWVP` (stato `"0"`).
- **Checksum XOR:** obbligatorio e verificato byte-per-byte tra `$` e `*`; ogni mismatch emette `CHECKSUM_ERROR` con valori `None`.
- **Continuous Update (`CUE`/`CUD`):** default sicuro **ascolto passivo** (zero byte trasmessi); attivazione esplicita `CUE` quantizzata in multipli di `0,2 s` (`steps ∈ [1, 59999]`).
- **Framing limitato:** `FT702LTStreamFramingBuffer` (`max_frame_bytes = 256`, `max_buffer_bytes = 4096`), gestione frammentazione/concatenazione, rigetto esplicito `NON_ASCII` (nessun `errors="ignore"`).

---

## 2. Coerenza Verificata Codice ↔ Test ↔ Documentazione (Fase 6)

| Elemento Scientifico | Implementazione Effettiva Verificata | Modulo |
|---|---|---|
| **Soglia di calma** | `speed <= calm_threshold_mps`, default **`0.0 m/s`** in `default_config.json` e `build_validated_sample()`; incluso in velocità, escluso dalla direzione. | `analysis/data_validation.py`, `config/default_config.json` |
| **Estremi intervalli `Ts`** | Finestre semiaperte **`(t_(n-1), t_n]`** con `t_n = t_0 + round(n * Ts * 1e9)` (zero deriva cumulativa); `rx_ns <= t_0` esclusi come pre-start; `rx_ns == t_n` appartiene a `I_n`. | `acquisition/sampling_scheduler.py` |
| **Semantica `SNAPSHOT`** | Usa **esclusivamente l'ultimo campione arrivato dentro `(t_(n-1), t_n]`**; non sostituisce un errore finale con un campione valido precedente; emette `MISSING` (`None`) se l'intervallo è vuoto. | `acquisition/period_lookup_recorder.py` |
| **Semantica `INTERVAL_MEAN`** | Media/min/max/std campionaria (`ddof=1`) velocità + media circolare e risultante `R` (escludendo `CALM`); `PARTIAL_VALID` se presenti errori misti; `MISSING` se vuoto. | `acquisition/period_lookup_recorder.py` |
| **Offset e riferimento** | `(raw_deg + offset_deg) % 360.0` normalizzato in `[0, 360)`; `SENSOR_RELATIVE` / `TRUE_NORTH`. | `analysis/data_validation.py` |
| **Campioni identici consecutivi** | Guardia duplicati su `(connection_id, sequence_id, arduino_unwrapped_ms)`: valori fisici identici consecutivi con `sequence_id` distinto sempre accettati. | `acquisition/acquisition_controller.py` |
| **Statistiche online `O(1)`** | Algoritmo di Welford (velocità), media circolare unit-vector con indeterminazione per `R <= 1e-6`, media vettoriale pesata; accumulatori indipendenti `RAW_VALID` e `LOOKUP_TABLE`. | `analysis/wind_statistics.py`, `acquisition/measurement_period.py` |
