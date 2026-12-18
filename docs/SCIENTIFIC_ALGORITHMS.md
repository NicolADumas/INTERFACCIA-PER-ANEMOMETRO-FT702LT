# Algoritmi Scientifici, Protocollo e Cinematica Bussola — FT702LT (V1.4)

Riferimento matematico-implementativo verificato direttamente sul codice sorgente della versione `1.4.0` con **Rifinitura Scientifica e Metrologica V1.5** (*Real-Time Wind Monitoring*, architettura CU-only).  
Per il modello formale a 10 stadi, la separazione delle 4 dimensioni di qualità (`Q1..Q4`), il confronto A/B/C/D e il protocollo sperimentale `E01–E07` si veda [audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md](audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md).  
Per lo studio fisico del trasduttore e il protocollo RS485 si vedano [FT702LT_SENSOR_STUDY.md](FT702LT_SENSOR_STUDY.md), [FT702LT_PROTOCOL_REPORT.md](FT702LT_PROTOCOL_REPORT.md) e [FT702LT_PROTOCOL_COMPLIANCE.md](FT702LT_PROTOCOL_COMPLIANCE.md).  
*(Le formule del sottosistema statistico/Lookup Table rimosso in V1.4 sono archiviate in [archive/STATISTICAL_DAQ_ARCHIVED.md](archive/STATISTICAL_DAQ_ARCHIVED.md).)*

---

## 1. Protocollo FT702LT (Direct USB-RS485 — CU-Only)

Moduli: `gui_python/communication/ft702lt_direct_protocol.py` e `gui_python/communication/cu_setup_verifier.py`.

### 1.1 Frase NMEA 0183 `$WIMWV` (Formato Primario — Osservato su `COM4`)

```text
$WIMWV,045,R,020.0,M,A*3D\r\n
$WIMWV,266,R,000.0,M,A*3C\r\n   (esempio reale osservato su COM4 in condizione di calma)
```

| Campo | Esempio | Significato | Regola di validazione nel codice |
|---|---|---|---|
| Talker + Formatter | `WIMWV` | Weather Instrument — Wind Speed and Angle | Talker atteso configurabile (default `WI`) |
| Direzione | `045` / `266` | Angolo del vento in gradi | Valore intero in `[0, 359]` (rigetta `< 0` o `>= 360`) |
| Riferimento | `R` | Relativo (`R`) o Reale (`T`) | Obbligatorio |
| Velocità | `020.0` / `000.0` | Velocità del vento | Numero finito in `[0.0, 50.0]` m/s |
| Unità | `M` | Metri al secondo | **Esclusivamente `M`** (`N` o `K` rigettati come `FORMAT_ERROR`) |
| Stato sensore | `A` | `A` = valido, `V` = invalido | `V` marcato `QualityCode.SENSOR_ERROR`; campi mancanti restano `None` |
| Checksum | `*3D` / `*3C` | XOR esadecimale (2 cifre) | Obbligatorio e verificato byte-per-byte |

È inoltre supportato in lettura il formato Polar FT702LT **`$WI,WVP=020.0,045,0*73\r\n`** (`$<talker>,WVP=<speed>,<dir>,<status>*<CS>\r\n`, stato valido `"0"`), conforme al manuale **A4206-4-EN** (vedi [FT702LT_PROTOCOL_COMPLIANCE.md](FT702LT_PROTOCOL_COMPLIANCE.md)).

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

`FT702LTStreamFramingBuffer` (`MAX_DIRECT_FRAME_BYTES = 128`, `MAX_DIRECT_RX_BUFFER_BYTES = 512`) gestisce letture parziali, frame concatenati e rumore di linea sia nel setup iniziale CU sia durante il monitoraggio continuo. I byte non ASCII (`>= 0x80`) generano un errore esplicito `NON_ASCII` (nessun `errors="ignore"`) con risincronizzazione al successivo `$`.

---

## 2. Validazione Fisica, Offset Direzionale e Soglia di Calma

Modulo: `gui_python/analysis/data_validation.py`.

1. **Integrità dei dati:** nessun valore mancante o invalido viene mai sostituito con `0.0`.
2. **Correzione offset direzionale:** dato l'angolo grezzo $\theta_{\text{raw}} \in [0, 359]$ e l'offset configurato $\theta_{\text{off}}$:

$$\theta_{\text{corr}} = (\theta_{\text{raw}} + \theta_{\text{off}}) \bmod 360^{\circ} \in [0^{\circ}, 360^{\circ})$$

con guardia floating-point che normalizza valori prossimi a $360.0^\circ$ a $0.0^\circ$.
3. **Condizione di calma (`calm_speed_threshold_mps`):** un campione valido è classificato `QualityCode.CALM` quando:

$$v \le v_{\text{calm}}$$

dove il parametro `calm_speed_threshold_mps` in `config/default_config.json` e `build_validated_sample()` è mantenuto rigorosamente pari a **`0.0 m/s`** (non innalzato arbitrariamente):
- Quando $v = 0.0\text{ m/s}$, la direzione del vento è fisicamente indeterminata: la bussola visualizza lo stato **`CALMA`** e nasconde la lancetta per non mostrare un angolo spurio come misura attendibile.
- Il frame grezzo originale (es. `$WIMWV,266,R,000.0,M,A*3C`) e tutti i campi ricevuti restano integralmente preservati nel campione e nella diagnostica.

---

## 3. Bussola Direzionale e Smorzamento Circolare Opzionale

Modulo: `gui_python/gui/widgets/wind_compass.py` (validazione completa in [audit/WIND_COMPASS_VALIDATION.md](audit/WIND_COMPASS_VALIDATION.md)).

- **Convenzione meteorologica:** $0^\circ = \text{N}$, $90^\circ = \text{E}$, $180^\circ = \text{S}$, $270^\circ = \text{O}$ (senso orario); la punta esterna sul bordo del quadrante indica la direzione di **provenienza** del vento, il fusto si estende attraverso il centro.
- **Percorso angolare minimo (`shortest_angular_delta`):** per evitare rotazioni spurie attraverso l'intero quadrante nella transizione $359^\circ \leftrightarrow 0^\circ$ (es. $350^\circ \to 10^\circ \Rightarrow +20^\circ$; $10^\circ \to 350^\circ \Rightarrow -20^\circ$):

$$\Delta\theta = \bigl((\theta_{\text{target}} - \theta_{\text{current}} + 180^{\circ}) \bmod 360^{\circ}\bigr) - 180^{\circ} \in [-180^{\circ}, +180^{\circ})$$

- **Stabilizzazione del segnale circolare (`CircularDirectionFilter`, configurazione `PROVISIONAL`) e smorzamento grafico 60 FPS (`Smorzamento grafico lancetta`, vedi [audit/COMPASS_RENDERING_OPTIMIZATION.md](audit/COMPASS_RENDERING_OPTIMIZATION.md) e [audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md](audit/SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md)):**
  - Pipeline esclusivamente visiva della bussola (non modifica mai dati grezzi, valori numerici istantanei, grafico temporale, Ring Buffer, validazione o filtri interni del sensore): `Direzione reale → Direzione corretta → CircularDirectionFilter → Target lancetta → Smorzamento grafico 60 FPS`.
  - **Filtro esponenziale vettoriale circolare ($O(1)$ tempo/memoria, aggiornato solo su nuovi campioni validi non-`CALMA` mediante `received_monotonic_ns`, senza rinormalizzazione):**

  $$x = \cos\theta,\quad y = \sin\theta,\quad \beta(\Delta t) = 1 - e^{-\Delta t / \tau_{\text{signal}}} \quad (\tau_{\text{signal}} = 800\text{ ms})$$
  $$x_f \leftarrow (1 - \beta)x_f + \beta x,\qquad y_f \leftarrow (1 - \beta)y_f + \beta y$$
  $$R = \sqrt{x_f^2 + y_f^2} \in [0, 1],\qquad \theta_f = \operatorname{atan2}(y_f, x_f) \bmod 360^{\circ}$$

  - **Coerenza direzionale $R$:** con isteresi Schmitt (`R < 0.25` instabile, `R >= 0.35` coerente, guardia vettore nullo `R < 1e-6`), in caso di direzioni opposte o fortemente disperse l'angolo filtrato resta fermo evitando rotazioni arbitrarie di `360°`, mentre il quadrante segnala l'instabilità visiva (`Dir. instabile (R=...)`) lasciando intatta la validità scientifica `LIVE`. Reset automatico su disconnessione, errore o calma prolungata (`> 3,0 s`).
  - **Smorzamento grafico 60 FPS:** aggiornamento esponenziale circolare indipendente dal frame rate su intervallo monotono $\Delta t \in [0.005,\; 0.250]\text{ s}$ (timer dedicato `16 ms` con `Qt.PreciseTimer`, `~60 FPS` effettivi attivo **solo** durante il transitorio, $\tau_{\text{graphical}} = 250\text{ ms}$, limite velocità angolare grafica `240°/s` che non ostacola rotazioni reali persistenti):

  $$\alpha(\Delta t) = 1 - e^{-\Delta t / \tau_{\text{graphical}}}, \qquad \theta_{\text{display}}^{(k+1)} = \bigl(\theta_{\text{display}}^{(k)} + \operatorname{clip}(\alpha(\Delta t) \cdot \Delta\theta,\; \pm 240^\circ\cdot\Delta t)\bigr) \bmod 360^{\circ}$$

  - **Bypass completo:** disattivando `Smorzamento grafico lancetta`, **entrambi i filtri visivi** (`CircularDirectionFilter` e smorzamento 60 FPS + isteresi ricomparsa) vengono bypassati istantaneamente.

  - **Continuità stato grafico e isteresi di ricomparsa (P4):** lo stato scientifico (`QualityCode.CALM` a $v \le 0.0\text{ m/s}$), la visibilità della lancetta (`needle_visible`) e l'ultimo angolo visualizzato (`_last_display_direction_deg`) sono separati. In `CALMA`, `INVALID` o `DISCONNECTED` la lancetta è immediatamente nascosta (`display_direction_deg = None`); con smorzamento attivo, la ricomparsa della lancetta dopo `CALMA` richiede `2` campioni validi consecutivi (evitando lampeggiamenti su singoli impulsi isolati `0.1 m/s`, mentre i valori numerici si aggiornano immediatamente) e riprende in modo fluido dall'ultimo angolo preservato.
  - **Arresto Zero-Work (P2/P3):** appena $|\Delta\theta - \alpha\Delta\theta| \le 0.25^\circ$, $\theta_{\text{display}}$ aggancia esattamente $\theta_{\text{target}}$ e il timer si ferma (`0` CPU a regime). Durante la calma continua, le variazioni della direzione grezza non generano alcun `paintEvent` ridondante sul quadrante. Il timer si arresta immediatamente anche su campione invalido, alla disconnessione o disattivando la casella.

---

## 4. Riferimento Temporale Monotono, Frequenza Effettiva e Grafici

Moduli: `gui_python/core/clock.py`, `gui_python/acquisition/acquisition_buffer.py`, `gui_python/gui/widgets/wind_speed_plot.py`.

- **Doppio timestamp per campione:** `received_monotonic_ns` (`time.monotonic_ns()`, immune a salti NTP/DST) per l'asse temporale relativo $t \ge 0\text{ s}$ e la frequenza effettiva; `received_timestamp_utc` (UTC ISO-8601) per la tracciabilità.
- **Finestra scorrevole non negativa:** dato il tempo relativo $t_{\text{now}}$ dall'inizio della connessione live e la larghezza finestra $W \in \{30, 60, 120, 300, 600\}\text{ s}$:

$$x_{\min} = \max(0.0,\; t_{\text{now}} - W), \qquad x_{\max} = \max(W,\; t_{\text{now}})$$

- **Frequenza effettiva:** calcolata sugli intervalli monotoni dei campioni realmente ricevuti in finestra scorrevole (mai assunta pari a `5,0 Hz` nominali); mostrata come `N/D` quando disconnesso.
- **Discontinuità e wrap angolari:**
  - `break_direction_wraps()` inserisce `NaN` tra campioni adiacenti con $|\Delta\theta| > 180^\circ$ per evitare linee verticali artefatte sul grafico direzione.
  - `downsample_peak_preserving()` preserva separatamente gli estremi di velocità e direzione per bucket **solo** quando la finestra supera `3.600` punti; per tutte le finestre standard fino a `600 s @ 5 Hz` (`3.000` campioni) il grafico è reso in modo **completamente lossless** (`0,43 ms` medi).

---

## 5. Rifinitura Metrologica V1.5 (`Q1..Q4`, Vettore Vento e Analisi Offline)

Moduli: `gui_python/core/models.py`, `gui_python/analysis/data_validation.py`, `gui_python/acquisition/acquisition_buffer.py`, `gui_python/analysis/scientific_analysis.py`, `tools/experimental_capture.py`.

- **Separazione delle 4 dimensioni di qualità (`MetrologicalQuality`):** `Q1` Integrità digitale (`OK`, `CHECKSUM_ERROR`, `FORMAT_ERROR`, `NON_ASCII`, `TIMEOUT`), `Q2` Validità strumentale (`VALID`, `SENSOR_ERROR`, `OUT_OF_RANGE`), `Q3` Significatività fisica (`SIGNIFICANT`, `CALM_DIRECTION_UNDEFINED`), `Q4` Attendibilità metrologica (`UNVERIFIED_CALIBRATION`, `VERIFIED_CALIBRATION` — mai promossa automaticamente dal solo checksum).
- **Riferimento direzionale onesto (R05):** default `DirectionReference.SENSOR_RELATIVE` (`UNVERIFIED_OFFSET` se `offset != 0`), senza dichiarare `TRUE_NORTH_VERIFIED` in assenza di allineamento fisico documentato.
- **Separazione livelli dati (`D0/D1/D3`):** `AcquisitionBuffer.get_raw_snapshot()` preserva le indicazioni originali `D0` (inclusa la direzione grezza in `CALMA`, es. `266°` in `$WIMWV,266,R,000.0,M,A*3C`) e le direzioni trasformate `D1`, separandole dalle maschere `NaN` grafiche (`D3`).
- **Analisi offline (`scientific_analysis.py`):**
  - Statistica scalare, statistica circolare unitaria ($C, S, \bar{R}, \bar{\theta}_{\text{circ}}, s_{\text{circ}} = \sqrt{-2\ln\bar{R}}$) e statistica vettoriale meteorologica ($u_E = -v\sin\theta$, $u_N = -v\cos\theta$, $|\bar{\mathbf{u}}|$, $\theta_{\text{vec}} = \operatorname{atan2}(-\bar{u}_E, -\bar{u}_N)\bmod 360^\circ$).
  - Autocorrelazione lag-1 $\hat{\rho}_1$ e numerosità effettiva $N_{\text{eff}} = N \frac{1-\hat{\rho}_1}{1+\hat{\rho}_1}$ per serie campionate a `5 Hz`.
  - Primitive GUM/VIM: incertezza di tipo A ($u_A = s/\sqrt{N_{\text{eff}}}$), tipo B rettangolare ($u_B = a/\sqrt{3}$), risoluzione ($u_{\text{res}} = \Delta/\sqrt{12}$), propagazione quadratica $u_c$, incertezza estesa $U = k\,u_c$ e approssimazione lineare direzionale a basso vento $u(\theta) \approx \sigma/v$ (nel solo dominio lineare $v \gg \sigma$).
