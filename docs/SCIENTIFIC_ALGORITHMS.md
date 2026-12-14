# Algoritmi Scientifici e Protocollo FT702LT (V1.3.1)

Riferimento matematico-implementativo verificato direttamente sul codice sorgente della versione `1.3.1`.

---

## 1. Protocollo FT702LT (Direct USB-RS485)

Modulo: `gui_python/communication/ft702lt_direct_protocol.py`.

### 1.1 Frase NMEA 0183 `$WIMWV` (Formato Primario)

```text
$WIMWV,045,R,020.0,M,A*3D\r\n
```

| Campo | Esempio | Significato | Regola di validazione nel codice |
|---|---|---|---|
| Talker + Formatter | `WIMWV` | Weather Instrument — Wind Speed and Angle | Talker atteso configurabile (default `WI`) |
| Direzione | `045` | Angolo del vento in gradi | Valore intero in `[0, 359]` (rigetta `< 0` o `>= 360`) |
| Riferimento | `R` | Relativo (`R`) o Reale (`T`) | Obbligatorio |
| Velocità | `020.0` | Velocità del vento | Numero finito in `[0.0, 50.0]` m/s |
| Unità | `M` | Metri al secondo | **Esclusivamente `M`** (`N` o `K` rigettati come `FORMAT_ERROR`) |
| Stato sensore | `A` | `A` = valido, `V` = invalido | `V` marcato `QualityCode.SENSOR_ERROR`; campi mancanti restano `None` |
| Checksum | `*3D` | XOR esadecimale (2 cifre) | Obbligatorio e verificato byte-per-byte |

È inoltre supportato in lettura il formato Polar `$WVWVP,<speed>,<dir>,<status>*<CS>\r\n` (stato valido `"0"`).

### 1.2 Checksum XOR

Dato il payload ASCII $p = c_1 c_2 \dots c_k$ compreso strettamente tra `$` (escluso) e `*` (escluso):

$$\text{CS} = \bigoplus_{i=1}^{k} \operatorname{ord}(c_i) \in [0, 255]$$

Codificato in esadecimale a due cifre (`00`–`FF`, case-insensitive in ricezione). Un checksum errato produce `QualityCode.CHECKSUM_ERROR` e imposta velocità e direzione a `None`.

### 1.3 Continuous Update (`CUE` / `CUD`)

- **Ascolto passivo (default):** nessun byte viene scritto sulla porta seriale all'avvio della connessione.
- **Attivazione esplicita (`Attiva CU`):** l'intervallo $\Delta t \in [0.2, 11999.8]\text{ s}$ viene quantizzato in multipli di $0.2\text{ s}$:

$$N_{\text{steps}} = \operatorname{round}\!\left(\frac{\Delta t}{0.2}\right) \in [1, 59999]$$

e trasmesso come `$01,CUE{N:05d}*{CS}\r\n` (es. `0.2 s` → `CUE00001` = `5,0 Hz` nominali). Non vengono mai inviati `WV?` periodici durante CU né comandi di configurazione permanente.

### 1.4 Framing Seriale Limitato

`FT702LTStreamFramingBuffer` (`max_frame_bytes = 256`, `max_buffer_bytes = 4096`) gestisce letture parziali, frame concatenati e rumore di linea. I byte non ASCII (`>= 0x80`) generano un errore esplicito `NON_ASCII` (nessun `errors="ignore"`) con risincronizzazione al successivo `$`.

---

## 2. Validazione Fisica, Offset Direzionale e Soglia di Calma

Modulo: `gui_python/analysis/data_validation.py`.

1. **Integrità dei dati:** nessun valore mancante o invalido viene mai sostituito con `0.0`.
2. **Correzione offset direzionale:** dato l'angolo grezzo $\theta_{\text{raw}} \in [0, 359]$ e l'offset configurato $\theta_{\text{off}}$:

$$\theta_{\text{corr}} = (\theta_{\text{raw}} + \theta_{\text{off}}) \bmod 360^{\circ} \in [0^{\circ}, 360^{\circ})$$

con guardia floating-point che normalizza valori prossimi a $360.0^\circ$ a $0.0^\circ$.
3. **Condizione di calma (`calm_speed_threshold_mps`):** un campione valido è classificato `QualityCode.CALM` quando:

$$v \le v_{\text{calm}}$$

dove il parametro `calm_speed_threshold_mps` in `config/default_config.json` e `build_validated_sample()` ha valore predefinito **`0.0 m/s`** (configurabile):
- `CALM` è **incluso** nelle statistiche di velocità (`is_valid = True`).
- `CALM` è **escluso** dalle statistiche angolari (direzione fisicamente non significativa a vento nullo).

---

## 3. Gestione Temporale e `SamplingScheduler` Senza Deriva

Moduli: `gui_python/core/clock.py`, `gui_python/acquisition/sampling_scheduler.py`.

- Ogni campione conserva sia il timestamp monotono `received_monotonic_ns` (`time.monotonic_ns()`, immune a salti NTP/DST) sia il timestamp leggibile `received_timestamp_utc` (UTC ISO-8601).
- Gli intervalli di campionamento sono **semiaperte a sinistra e chiusi a destra**:

$$I_n = \bigl(t_{n-1},\; t_n\bigr], \qquad t_n = t_0 + \operatorname{round}\!\bigl(n \cdot T_s \cdot 10^9\bigr) \quad (n = 1, 2, \dots)$$

  - Campioni con `received_monotonic_ns <= t0` sono pre-start e non vengono duplicati nell'intervallo 1.
  - Un campione esattamente sul bordo $t_n$ appartiene all'intervallo $I_n$.
  - Campioni tardivi riferiti a un intervallo già chiuso vengono conteggiati (`late_samples_count`) senza alterare gli intervalli successivi.
  - L'ancoraggio moltiplicativo a $t_0$ garantisce **deriva cumulativa nulla** anche su 8.640 intervalli (equivalenza 24 h verificata).

---

## 4. Modalità Lookup Table (`SNAPSHOT` vs `INTERVAL_MEAN`)

Modulo: `gui_python/acquisition/period_lookup_recorder.py`.

Per ogni intervallo concluso $I_n = (t_{n-1}, t_n]$:

- **`SNAPSHOT`:**
  - Utilizza **esclusivamente l'ultimo campione ricevuto strettamente dentro $I_n$**.
  - Se tale campione è invalido (es. `TIMEOUT`, `CHECKSUM_ERROR`, `SENSOR_ERROR`), registra quell'errore e **non** lo sostituisce con un campione valido precedente.
  - Se nessun campione è arrivato dentro $I_n$, genera una riga `QualityCode.MISSING` con campi numerici `None`.
- **`INTERVAL_MEAN`:**
  - Aggrega tutti i campioni validi ricevuti dentro $I_n$: velocità media, minima, massima, deviazione standard campionaria (`ddof=1`, `None` se $n_{\text{valid}} < 2$), direzione media circolare (escludendo `CALM`) e risultante $R$.
  - Se $0 < n_{\text{valid}} < n_{\text{received}}$ marca `QualityCode.PARTIAL_VALID`; se $n_{\text{received}} = 0$ marca `QualityCode.MISSING`; se $n_{\text{valid}} = 0$ registra l'errore dominante.
  - Non attribuisce mai un singolo `sensor_status` o `checksum_ok` arbitrario a una riga aggregata (`None`).

---

## 5. Statistiche Lineari, Circolari e Vettoriali (Batch e Online `O(1)`)

Moduli: `gui_python/analysis/circular_statistics.py`, `gui_python/analysis/wind_statistics.py`.

### 5.1 Velocità — Algoritmo Online di Welford

Su $N$ velocità valide $v_1, \dots, v_N$:

$$\mu_k = \mu_{k-1} + \frac{v_k - \mu_{k-1}}{k}, \qquad M_{2,k} = M_{2,k-1} + (v_k - \mu_{k-1})(v_k - \mu_k)$$

$$s = \sqrt{\frac{M_{2,N}}{N - 1}} \quad (N \ge 2,\; \text{altrimenti } \text{None})$$

### 5.2 Direzione — Media Circolare Unit-Vector

Su $M$ direzioni valide non-calma $\theta_1, \dots, \theta_M$ (in radianti):

$$\bar{S} = \frac{1}{M}\sum_{i=1}^{M} \sin(\theta_i), \qquad \bar{C} = \frac{1}{M}\sum_{i=1}^{M} \cos(\theta_i), \qquad R = \sqrt{\bar{S}^2 + \bar{C}^2} \in [0, 1]$$

- Se $R \le \varepsilon$ ($\varepsilon = 10^{-6}$, es. $0^\circ$ e $180^\circ$ bilanciati), direzione media e deviazione circolare sono **indeterminate** (`None`).
- Altrimenti:

$$\bar{\theta} = \operatorname{atan2}(\bar{S}, \bar{C}) \bmod 360^{\circ}, \qquad \sigma_{\text{circ}} = \sqrt{\max\bigl(0, -2 \ln(R)\bigr)} \cdot \frac{180^{\circ}}{\pi}$$

### 5.3 Media Vettoriale Pesata per la Velocità

$$\bar{u} = \frac{1}{M}\sum_{i=1}^{M} v_i \sin(\theta_i), \qquad \bar{v} = \frac{1}{M}\sum_{i=1}^{M} v_i \cos(\theta_i)$$

$$v_{\text{vec}} = \sqrt{\bar{u}^2 + \bar{v}^2}, \qquad \theta_{\text{vec}} = \operatorname{atan2}(\bar{u}, \bar{v}) \bmod 360^{\circ} \quad (v_{\text{vec}} > \varepsilon)$$

### 5.4 Indipendenza `RAW_VALID` vs `LOOKUP_TABLE`

`MeasurementPeriodManager` mantiene due accumulatori `OnlineWindStatistics` indipendenti in memoria costante `O(1)`: entrambi riflettono **l'intero periodo attivo** anche dopo l'eviction FIFO oltre `2.000` righe nella Lookup Table.
