# V1.3 Phase A — Scientific Algorithms & Direct RS485 Audit

**Data:** 2026-12-14  
**Vincolo:** Nessuna modifica alla semantica scientifica o ai protocolli durante l'audit.

---

## 1. Audit Integrale Direct USB-RS485 (`direct_rs485_source.py` & `ft702lt_direct_protocol.py`)

### 1.1 Verifica dei Componenti
| Aspetto | Implementazione Attuale | Conformità FT702LT / Requisiti | Opportunità di Semplificazione V1.3 |
|---|---|---|---|
| **Trasporto PySerial** | `19200` baud default (`9600`/`19200`/`38400`), `8N1`, `xonxoff=False`, `rtscts=False`, `dsrdtr=False`, chunk `<= 64 B`, timeout lettura `<= 0.1 s` | **CONFORME** | Nessuna modifica strutturale necessaria |
| **Framing & Buffer RX** | `FT702LTStreamFramingBuffer`: max `128 B/frame`, max `512 B` RX, gestisce chunk frammentati, frame concatenati (`\r\n` e `$...$...`), rifiuta non-ASCII senza `errors="ignore"`, risincronizza a `$` | **CONFORME** (`RS485-13, 14, 20` PASS) | Già pulito e autocontenuto |
| **Parser NMEA `MWV`** | `$WIMWV,045,R,020.0,M,A*3D`: verifica XOR checksum, talker `WI`, 6 campi, `ref in (R,T)`, `units == M`, `status in (A,V)`, range velocità `[0, 50]` m/s e direzione `[0, 360)` | **CONFORME** (`RS485-09..12` PASS) | CC=`43` in `parse_nmea_mwv_frame` riducibile estraendo 2 helper (`_parse_mwv_angle`, `_parse_mwv_speed`) per leggibilità |
| **Parser Polar `WVP`** | Supporto opzionale via `parse_ft702lt_wvp_frame` importato da `serial_protocol.py` | **CONFORME** | Spostare `compute_xor_checksum` + `parse_ft702lt_wvp_frame` dentro `ft702lt_direct_protocol.py` in FA03 |
| **Continuous Update (`CUE`/`CUD`)** | Ascolto passivo predefinito (`enable_cu=False`, `0` byte scritti); se `enable_cu=True` invia una volta `$01,CUEsssss*XX\r\n` (`steps = round(interval_s / 0.2)`, `1..59999`), zero `WV?`; `build_ft702lt_cud_command()` documentato e mai inviato automaticamente | **CONFORME** a FT702LT Manual A4206-4-EN (`RS485-06, 07, 08` PASS) | Verificare su sensore fisico reale la variante (NMEA vs Polar, `19200` vs `9600`, regola 4 s per `CUD`) |
| **Timeout, Busy, Disconnessione** | `PORT_NOT_FOUND`, `PORT_BUSY`, `PORT_OPEN_ERROR`, `DISCONNECTED` (trigger `ReconnectManager`), timeout silenzio -> `QualityCode.TIMEOUT` con campi `None`, zero fallback simulazione | **CONFORME** (`RS485-05, 15, 19` PASS) | Nessuna rimozione di protezioni |
| **Timestamp & Frequenza** | `arduino_ms = None`, `received_monotonic_ns`, `received_timestamp_utc`, `sequence_id` locale PC, `effective_rate_hz` sui timestamp reali ricevuti | **CONFORME** (`RS485-16, 17, 18` PASS) | Rimuovere i campi `arduino_ms=None` una volta eliminati da `WindSample` in FA03 |

---

## 2. Audit degli Algoritmi Scientifici e Metrologici

| # | Algoritmo / Concetto | Principio Matematico | Input / Output | Complessità | Moduli | Test Esistenti |
|---|---|---|---|---|---|---|
| **S-01** | **Validazione fisica & qualità** | Velocità $v \in [0.0, 50.0]\text{ m/s}$ finita; direzione $\theta \in [0, 359]^\circ$; stato valido (`A` MWV / `0` WVP); calma se $v \le v_{\text{calm}}$ (default $0.0\text{ m/s}$); campi mancanti/errori mai convertiti in `0` | Campi parsati -> `WindSample` immutabile con `QualityCode` | $O(1)$ | `data_validation.py` | `test_data_validation.py`, `test_direct_rs485_integration.py` |
| **S-02** | **Correzione Offset Direzionale** | $\theta_{\text{corr}} = (\theta_{\text{raw}} + \Delta\theta) \bmod 360^\circ$ (con guard anti-$360.0^\circ \to 0.0^\circ$); bloccato durante periodo attivo; riferimento `SENSOR_RELATIVE` o `TRUE_NORTH_VERIFIED` | $\theta_{\text{raw}}, \Delta\theta \to \theta_{\text{corr}} \in [0, 360)$ | $O(1)$ | `data_validation.py`, `application_state.py`, `wind_compass.py` | `test_data_validation.py`, `test_gui_refinement.py` |
| **S-03** | **Velocità Media, Min, Max e Std Campionaria** | Batch: `np.mean`, `np.min`, `np.max`, `np.std(..., ddof=1)` ($s = \sqrt{\frac{1}{N-1}\sum (v_i - \bar{v})^2}$, `None` se $N < 2$). Online: algoritmo di **Welford** ($\delta = v - \mu$, $\mu \leftarrow \mu + \delta/N$, $M_2 \leftarrow M_2 + \delta(v - \mu)$, $s = \sqrt{M_2/(N-1)}$) su tutti i campioni validi inclusa calma (`0.0 m/s`) | Campioni validi -> `WindStatistics` | Batch $O(N)$, Online $O(1)$ spazio/tempo | `wind_statistics.py`, `raw_logger.py`, `session_manager.py` | `test_statistics.py`, `test_v121_protocol_daq_correctness.py` |
| **S-04** | **Media Circolare Unitaria, Risultante `R` e Std Circolare** | Su soli campioni validi **non-calma**: $S = \frac{1}{N}\sum \sin\theta_i$, $C = \frac{1}{N}\sum \cos\theta_i$, $R = \sqrt{S^2+C^2} \in [0,1]$, $\bar{\theta} = \operatorname{atan2}(S, C) \bmod 360^\circ$; indeterminata (`None`) se $R \le 10^{-6}$; deviazione standard circolare (Mardia): $\sigma_c = \sqrt{-2\ln R}$ (in gradi) | Angoli validi non-calma -> `CircularStats` | Batch $O(N)$, Online $O(1)$ | `circular_statistics.py`, `raw_logger.py`, `session_manager.py` | `test_circular_statistics.py`, `test_v121_protocol_daq_correctness.py` |
| **S-05** | **Vento Medio Vettoriale (Ponderato per Velocità)** | Su soli campioni validi non-calma: $u = \frac{1}{N}\sum v_i \sin\theta_i$, $v = \frac{1}{N}\sum v_i \cos\theta_i$, $|\vec{V}| = \sqrt{u^2+v^2}$, $\theta_{\vec{V}} = \operatorname{atan2}(u, v) \bmod 360^\circ$ (indeterminata se $|\vec{V}| \le 10^{-6}$). Distinto dalla media circolare unitaria | Velocità + angoli -> `VectorWindStats` | Batch $O(N)$, Online $O(1)$ | `circular_statistics.py`, `wind_statistics.py` | `test_circular_statistics.py` |
| **S-06** | **Sampling Scheduler Monotono Drift-Free** | Intervalli semiaperti $(t_{n-1}, t_n]$ ancorati a $t_0$: $t_n = t_0 + \operatorname{round}(n \cdot T_s \cdot 10^9)\text{ ns}$ (aritmetica intera nanosecondi, $T_s \in [0.2, 3600]\text{ s}$). Campioni $\le t_0$ esclusi; campioni in ritardo su intervalli già chiusi rifiutati e contati (`late_samples_count`) | `WindSample` + `now_monotonic_ns` -> `CompletedInterval` | $O(1)$ ammortizzato | `sampling_scheduler.py` | `test_sampling.py`, `test_v121_protocol_daq_correctness.py` (drift `0 ns` su 7 giorni) |
| **S-07** | **Lookup Table (`SNAPSHOT` e `INTERVAL_MEAN`)** | **SNAPSHOT**: solo ultimo campione in $(t_{n-1}, t_n]$ (mai sostituito con uno precedente se invalido); vuoto -> `MISSING`. **INTERVAL_MEAN**: media/min/max/std velocità + media circolare + `R` su tutti i validi dell'intervallo; misti validi/invalidi -> `PARTIAL_VALID`; tutti invalidi -> codice errore ultimo invalido; vuoto -> `MISSING` | `CompletedInterval` -> `LookupRow` | $O(k)$ per intervallo ($k$ campioni nell'intervallo) | `period_lookup_recorder.py` | `test_sampling.py`, `test_v121_protocol_daq_correctness.py` (verificato contro riferimento indipendente) |
| **S-08** | **Peak-Preserving Downsampling Grafico** | Solo per rendering quando $N_{\text{vis}} > 2000$: suddivide in bucket e conserva min, max e posizioni `NaN` in ordine temporale senza alterare i dati sottostanti | Array NumPy finestra -> `LivePlotData` | $O(N_{\text{vis}})$ | `acquisition_buffer.py` | `test_v12_buffer_storage.py`, `test_v121_gui_memory_lifecycle.py` |

### Osservazione Metrologica Confermata
- `speed_max_mps` è documentato esplicitamente in codice e UI come **velocità massima istantanea registrata nel periodo** e **non** come raffica WMO standardizzata (che richiederebbe media mobile 3 s).
- La duplicazione dell'algoritmo Welford + circolare/vettoriale tra `RawLogger` e `_OnlineLutStats` è numericamente coerente ma ridondante: consolidare in `OnlineWindStatistics` in `FA08` riduce il rischio di divergenza futura.
