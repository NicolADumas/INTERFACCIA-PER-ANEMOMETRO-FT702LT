# FT702LT V1.5 — Scientific & Metrological Refinement Report (`SCIENTIFIC_METROLOGICAL_REFINEMENT_REPORT.md`)

> **Data:** 2026-12-16  
> **Baseline preservata:** `v1.4-pre-v1.5-baseline` (commit locale `f71c892`, branch `v1.4-essential-interface`, `152/152 PASS`, `9.577` LOC, `25` moduli operativi).  
> **Revisione V1.5:** `33` file Python in `gui_python/` (`26` moduli operativi, `10.182` LOC, `65` classi, `403` funzioni) + `tools/experimental_capture.py` (`241` LOC, strumento offline separato).  
> **Vincoli rispettati:** CU-Only, unico trasduttore FT702LT, zero Arduino/QUERY/database/simulatore runtime, zero nuove dipendenze, zero nuovi thread, P1–P4 / 60 FPS / Zero-Work preservati.  
> **Avvertenza metrologica:** il superamento della regressione software (`158/158 PASS`) e delle verifiche analitiche **non equivale** alla validazione fisica o metrologica assoluta sul trasduttore reale, che rimane **`PENDING`** fino all'esecuzione delle prove `E01–E07`.

---

## 1. Valutazione della Baseline A01

L'audit preliminare [`SCIENTIFIC_METROLOGICAL_BASELINE_AUDIT.md`](SCIENTIFIC_METROLOGICAL_BASELINE_AUDIT.md) aveva identificato cinque criticità scientifiche e metrologiche nella baseline V1.4:
1. **Riferimento direzionale predefinito non giustificato (`R05`):** `TRUE_NORTH_VERIFIED` era impostato di default senza alcuna verifica fisica di allineamento.
2. **Qualità compressa in un solo booleano (`R03`):** `is_valid` e `QualityCode` non separavano esplicitamente integrità digitale (`Q1`), validità strumentale (`Q2`), significatività fisica (`Q3`) e attendibilità metrologica (`Q4`).
3. **Perdita della direzione originale in `CALMA` nel Ring Buffer (`R06`):** `AcquisitionBuffer.append()` sovrascriveva con `NaN` la direzione grezza nei campioni `CALM`.
4. **Decimazione asimmetrica nel grafico (`R11`):** oltre `2.000` punti (`< 3.000` campioni di una finestra `600 s @ 5 Hz`), `downsample_peak_preserving()` selezionava gli indici solo sugli estremi della velocità riutilizzandoli per la direzione.
5. **Assenza di strumenti verificabili per statistica offline, incertezza GUM/VIM e raccolta dataset sperimentali (`R07`, `R08`, `R12`).**

Tutte e cinque le criticità software/matematiche sono state risolte nella presente revisione V1.5.

---

## 2. Fondamenti Scientifici e Classificazione delle Fonti

Ogni affermazione del progetto è classificata rigorosamente in sette categorie: **`[PRODUTTORE]`** (**manuale primario: FT Technologies FT702LT Turbine Control Wind Sensor — User Handbook, A4781, Issue 4, August 2005**; fonte complementare solo per le caratteristiche compatibili: A4206-4-EN, Luglio 2017), **`[CODICE]`**, **`[ANALITICO]`**, **`[TEST SINTETICI]`**, **`[MISURA FISICA]`**, **`[IPOTESI PROGETTUALE]`** e **`[NON DISPONIBILE]`**. Le teorie metrologiche di riferimento sono JCGM 200:2012 (VIM), JCGM 100:2008 / GUM-1:2023 (GUM), WMO-No. 8, Mardia & Jupp (*Directional Statistics*) e Yamartino (1984).

---

## 3. Modello Fisico della Catena di Misura (`R01`, `R02`)

La catena completa distingue esplicitamente 10 stadi:
1. **Fenomeno fisico:** campo vettoriale di velocità del vento orizzontale $\mathbf{v}(t) = (v(t), \theta(t))$ nella sezione di misura.
2. **Trasduzione acustica `[PRODUTTORE]`:** risonanza acustica (*Acu-Res®*) in cavità aperta del trasduttore FT702LT (sfasamento differenziale dell'onda stazionaria, non tempo di volo).
3. **Elaborazione interna FT702LT `[PRODUTTORE]`:** DSP interno, calibrazione di fabbrica, eventuale tabella utente `UC`, correzione interna `CF`, filtro digitale `FL`, eventuale riscaldatore `HT`.
4. **Indicazione digitale restituita dal sensore (`D0`):** valore ASCII quantizzato (`0,1 m/s`, `1°`) già elaborato internamente — **non** il segnale acustico grezzo interno.
5. **Trasmissione RS485:** bus differenziale half-duplex → convertitore DSD TECH USB-RS485 → porta COM Windows (`19200`/`9600`/`38400` bps, `8N1`).
6. **Ricezione e validazione (`Q1–Q4`):** framing limitato (`512 B`), checksum XOR-8, range `[0..50] m/s` e `[0..359]°`, classificazione multidimensionale.
7. **Trasformazione delle coordinate (`R05`):** $\theta_{\text{ref}} = (\theta_{\text{sensor}} + \theta_{\text{offset}}) \bmod 360^\circ$ (default `SENSOR_RELATIVE`, `UNVERIFIED_OFFSET` se offset manuale $\ne 0$).
8. **Conservazione dei campioni (`D0/D1`):** Ring Buffer NumPy preallocato `O(1)` (`12.000` campioni / `600 s`) con conservazione integrale della direzione grezza anche in `CALMA`.
9. **Elaborazione matematica (`D2`):** analisi statistica/incertezza offline (`scientific_analysis.py`) e filtro circolare visivo (`CircularDirectionFilter`, separato dai dati originali).
10. **Rappresentazione grafica (`D3`):** grafico unificato lossless fino a `3.600` punti (`15 Hz`), KPI numerici istantanei e bussola (`60 FPS`, `Qt.PreciseTimer`).

### Caratterizzazione dell'Unità Fisica FT702LT (`R02` — Verifica Conformità `A4781, Issue 4, August 2005`)
| Parametro | Specifica `[PRODUTTORE]` (**A4781, Issue 4, Aug 2005**) | Conformità Codice V1.5 | Stato Unità Fisica Laboratorio |
|---|---|---|---|
| Modello / Variante / Seriale / Firmware | FT702LT Turbine Control Wind Sensor (RS485) | Interfaccia RS485 (`DirectRS485DataSource`) | **`UNKNOWN / NOT VERIFIED`** |
| Campo di misura velocità | **`0–50 m/s`** | **CONFORME** (`WIND_SPEED_MIN/MAX_MPS = 0.0 / 50.0`, preset plot fino a `50 m/s`) | **`UNKNOWN / NOT VERIFIED`** *(software valida `0..50 m/s`)* |
| Accuratezza velocità | **`±0,5 m/s`** (`0–15 m/s`); **`±4%`** (`> 15 m/s`) | **CONFORME** (`compute_type_b_rectangular` parametrizzata senza costanti inventate) | `[PRODUTTORE]` — **taratura specifica `NOT VERIFIED`** |
| Risoluzione velocità / direzione | **`0,1 m/s`** / **`1°`** | **CONFORME** (parsing `float` / `int 0..359`, display `{v:.1f} m/s`, `{d:.0f}°`) | `[PRODUTTORE]` |
| Accuratezza direzione | **`±2°`** entro `±10°` dal datum; **`±4°`** altrove | **CONFORME** (modello Type B documentato) | `[PRODUTTORE]` — **taratura specifica `NOT VERIFIED`** |
| Frequenza aggiornamento / Interfaccia | **`5 Hz`** / **RS485** | **CONFORME** (`poll_interval_ms = 200` → `CUE00001` = `5,0 Hz`, `19200 8N1`) | `[MISURA FISICA]` preliminare: `COM4`, `19200 8N1`, `$WIMWV,266,R,000.0,M,A*3C` |
| Convenzione direzionale | **`0°` frontale, `90°` destra, `180°` posteriore, `270°` sinistra** (rispetto al datum) | **CONFORME** (senso orario, default `SENSOR_RELATIVE`; $(u_E, u_N)$ valido nel sistema locale e in quello geografico previa verifica allineamento) | **`SENSOR_RELATIVE`** (allineamento Nord geografico `NOT VERIFIED`) |
| Filtro digitale interno `FL` (§3.8.9, p. 24) | **Abilitato di fabbrica:** media mobile di **8 letture**, tempo di risposta **`≈ 1 s`** | **CONFORME** (nessuna modifica a `FL`; vedi rivalutazione cascata §8) | **`UNKNOWN / NOT VERIFIED`** *(mai assunto attivo sull'esemplare fisico)* |
| Altri registri (`CF`, `UC`, `HT`) | Configurabili via comandi documentati | Mai alterati dal runtime CU-Only | **`UNKNOWN / NOT VERIFIED`** |

---

## 4. Modello Metrologico e Qualità Multidimensionale (`R01`, `R03`, `R04`, `R05`, `R08`)

### Modello di Misura (`R01`)
$$Y = f(X_1, X_2, \dots, X_n)$$
$$\hat{v} = v_{\text{ind}} + c_{\text{cal}} + c_{\text{inst}} + c_{\text{amb}}, \qquad \hat{\theta} = \operatorname{wrap}\!\big(\theta_{\text{ind}} + c_{\text{all}} + c_{\text{cal,dir}} + c_{\text{inst,dir}}\big)$$
Nel software operativo viene applicata **esclusivamente** la correzione di allineamento software $c_{\text{all}} = \theta_{\text{offset}}$ quando impostata dall'utente; tutte le altre correzioni restano non determinate (`0` applicato, stato esplicito `UNVERIFIED_CALIBRATION`).

### Qualità Multidimensionale (`R03` — `models.py`, `data_validation.py`)
- **`Q1` (`DigitalIntegrity`):** `OK`, `CHECKSUM_ERROR`, `FRAME_ERROR`, `TIMEOUT`.
- **`Q2` (`InstrumentalValidity`):** `VALID`, `SENSOR_ERROR`, `OUT_OF_RANGE`, `UNAVAILABLE`.
- **`Q3` (`PhysicalSignificance`):** `DIRECTION_DEFINED`, `CALM_DIRECTION_INDETERMINATE` ($v \le 0{,}0\text{ m/s}$), `NOT_APPLICABLE`.
- **`Q4` (`MetrologicalReliability`):** `UNVERIFIED_CALIBRATION` (default; nessuna misura è marcata metrologicamente attendibile solo perché checksum e stato sono validi) o `CALIBRATION_DOCUMENTED`.

### Vento Debole, Modello Vettoriale e Incertezza GUM (`R04`, `R08`)
- **Convenzione meteorologica (vento proveniente da $\theta$):**
  $$u_E = -v \sin\theta, \qquad u_N = -v \cos\theta, \qquad \theta = \operatorname{atan2}(-u_E, -u_N) \bmod 360^\circ$$
- **Approssimazione lineare per incertezze isotrope indipendenti:** $u(\theta) \approx \sigma / v$ [rad], implementata in `compute_direction_linear_uncertainty_deg()` con rigetto esplicito (`None`) quando $v \le 0$ o $\sigma/v > 0{,}5\text{ rad}$ (nessuna soglia arbitraria a `0,5 m/s`; soglia calma mantenuta a `0,0 m/s`; indicazione `266°` di `$WIMWV,266,R,000.0,M,A*3C` integralmente preservata).
- **Framework GUM offline (`gui_python/analysis/scientific_analysis.py`):**
  - Tipo A: $u_A = s/\sqrt{N}$ (indipendenti) e $u_{A,\text{eff}} = s/\sqrt{N_{\text{eff}}}$ con $N_{\text{eff}} = N\frac{1-r_1}{1+r_1}$ per serie stazionarie AR(1) correlate (`r_1 > 0`).
  - Tipo B rettangolare: $u_B = a/\sqrt{3}$; quantizzazione uniforme: $u_{\text{res}} = q/\sqrt{12}$ (con avvertenza anti doppio conteggio).
  - Composta ed estesa: $u_c = \sqrt{\sum c_i^2 u_i^2 + 2\sum_{i<j} c_i c_j u(x_i,x_j)}$, $U = k\,u_c$ (senza assumere automaticamente $k = 2 \implies 95\%$).

---

## 5. Modello Statistico Scalare (`R07`)

Implementato in `compute_scalar_statistics()` (`gui_python/analysis/scientific_analysis.py`):
$$\mu = \frac{1}{N}\sum_{i=1}^N x_i, \qquad s^2 = \frac{1}{N-1}\sum_{i=1}^N (x_i - \mu)^2 \;(N\ge 2), \qquad s = \sqrt{s^2}, \qquad \text{RMS} = \sqrt{\frac{1}{N}\sum_{i=1}^N x_i^2}$$
Include mediana, min/max, $CV = s/\mu$ (se $\mu > 0$), percentili `p05/p25/p50/p75/p95` e conteggio esplicito di `n_total`, `n_valid`, `n_missing`, `missing_fraction`.

---

## 6. Modello Circolare e Vettoriale (`R07`)

Riutilizza e raffina i principi dello storico V1.3.1 in `compute_circular_statistics()` e `compute_vector_wind_statistics()`:
- **Statistica circolare unitaria:** $C = \frac{1}{N}\sum \cos\theta_i$, $S = \frac{1}{N}\sum \sin\theta_i$, $R = \sqrt{C^2 + S^2}$, $\bar{\theta} = \operatorname{atan2}(S, C) \bmod 360^\circ$, $V_{\text{circ}} = 1 - R$, $s_{\text{circ}} = \sqrt{-2\ln R}$. Se $R \le 10^{-6}$ (risultante nulla / angoli opposti / distribuzione uniforme): `mean_direction_deg = None`, `is_indeterminate = True`.
- **Statistica vettoriale meteorologica:** media delle componenti $(\bar{u}_E, \bar{u}_N)$, modulo vettoriale $|\bar{\mathbf{u}}|$, direzione vettoriale $\operatorname{atan2}(-\bar{u}_E, -\bar{u}_N) \bmod 360^\circ$, rapporto di costanza $|\bar{\mathbf{u}}|/\bar{v}$, esplicitamente distinti da media scalare $\bar{v}$ e media circolare unitaria $\bar{\theta}$.

---

## 7. Modello Temporale (`R09`)

- Parametri nominali CU: $f_s = 5\text{ Hz}$, $T_s = 0{,}2\text{ s}$, $f_{\text{Nyquist}} = 2{,}5\text{ Hz}$.
- Timestamp di acquisizione: `time.monotonic_ns()` (ricezione PC, distinto dall'istante di trasduzione interno al sensore) + UTC ISO-8601.
- Il jitter diagnosticato in `AcquisitionController` include USB, driver FTDI Windows e scheduling OS e non è attribuibile al solo trasduttore. L'assenza di aliasing **non è dichiarata verificata** finché `FL` e la risposta dinamica del sensore non saranno caratterizzati.
- Autocorrelazione lag-1 `compute_lag1_autocorrelation()` e `effective_sample_size_ar1()` disponibili per serie offline stazionarie.

---

## 8. Modello di Filtraggio Circolare & Confronto A / B / C / D (`R10`)

### Verifica Analitica dell'Inversione di `180°` `[ANALITICO]` `[TEST SINTETICI]`
Per un gradino ideale di `180°` su filtro esponenziale vettoriale ($\tau = 800\text{ ms}$):
$$R(t) = \left|2 e^{-t/\tau} - 1\right|$$
La verifica su `CircularDirectionFilter` (`test_v01_gum_uncertainty_autocorrelation_and_filter_analytical`) ha mostrato **scarto massimo `0,00000`** rispetto alla soluzione analitica continua ($R(0{,}6\text{ s}) = 0{,}0553$, recupero $> 0{,}35$ a $t = 1{,}0\text{ s}$). Ciò dimostra che una bassa coerenza temporanea $R$ durante una vera inversione **non** indica un campione istantaneo errato; $R$ misura la concentrazione delle direzioni filtrate, **mai** l'accuratezza del trasduttore.

### Confronto Quantitativo delle 4 Configurazioni (`5 Hz` input, `60 FPS` rendering) `[TEST SINTETICI]`

| Configurazione | Descrizione | `±15°` exc. | Opposte `20↔200°` exc. | Dispersa `0–359°` exc. | Rotaz. reale `360°` (`net`) | Step `90°` $t_{90}$ / $t_{95}$ | Step `180°` $t_{90}$ |
|---|---|---:|---:|---:|---:|---:|---:|
| **A** | Nessun filtro visivo (`damping OFF`) | `870,0°` | `5.220,0°` | `3.970,0°` | `408,0°` | `16,7 / 16,7 ms` | `16,7 ms` |
| **B** | Solo smorzamento grafico (`250 ms`, `60 FPS`) | `334,1°` | `2.004,5°` | `1.827,2°` | `398,2°` | `583 / 750 ms` | `583 ms` |
| **C** | Filtro circolare (`800 ms`) + grafico (`250 ms`), **senza** blocco `R` / cap | `45,1°` | `1.457,4°` | `862,2°` | `364,0°` | `1.817 / 2.317 ms` | `983 ms` |
| **D *(mantenuta, PROVISIONAL)*** | Filtro circolare (`800 ms`) + isteresi `R` (`0,25/0,35`) + grafico (`250 ms`) + cap `240°/s` | **`45,1°`** | **`0,0°`** | **`69,2°`** | **`364,0°`** | `1.817 / 2.317 ms` | `1.617 ms` |

- **Esito R10:** la configurazione **C** (senza blocco su $R$ basso) soffre ancora di rotazioni spurie (`1.457°` su opposte, `862°` su disperse) quando il vettore attraversa l'origine; la configurazione **D** elimina le rotazioni spurie preservando le rotazioni reali `360°` (`364,0°`), restando **classificata come `PROVISIONAL`** (parametri empirici da rivalutare sui dataset fisici `E01–E06`), con bypass completo sempre disponibile via checkbox `Smorzamento grafico lancetta`.
- **Rivalutazione dell'interazione con il filtro interno `FL` (A4781, Issue 4, Aug 2005, §3.8.9, p. 24):** il manuale originale documenta che il filtro digitale interno `FL` è **abilitato di fabbrica** come **media mobile di 8 letture** (tempo di risposta `≈ 1 s`; a `5 Hz`, finestra `1,4 s` e ritardo di gruppo `≈ 0,7 s`). Qualora `FL` risulti effettivamente attivo sull'esemplare fisico (stato ancora **`UNKNOWN / NOT VERIFIED`** — non presunto attivo):
  1. I campioni seriali `D0` a `5 Hz` risultano già filtrati e fortemente autocorrelati al lag-1 (`r_1 > 0`), confermando la necessità di `effective_sample_size_ar1()` in `scientific_analysis.py`.
  2. La lancetta della bussola con smorzamento attivo subisce **tre stadi passa-basso in cascata** (`FL` interno `≈ 1 s` → `CircularDirectionFilter` $\tau_{\text{signal}} = 800\text{ ms}$ → smorzamento grafico 60 FPS $\tau_{\text{graphical}} = 250\text{ ms}$), portando il tempo di assestamento al 90% della lancetta a **`~2,8–3,2 s`** (effetto di doppio filtraggio), mentre valori numerici istantanei e grafico unificato riflettono solo il dato `D0`/`D1` uscente dal sensore.
  3. **Decisione conservativa:** nessun parametro della bussola viene modificato in assenza di evidenze fisiche (`E02/E05/E06`); la rivalutazione di $\tau_{\text{signal}}$ (o disattivazione tramite checkbox) avverrà dopo la misura reale della risposta allo scalino e di `r_1` sui dati `D0`.

---

## 9. Conservazione dell'Informazione (`R06`, `R11`, `R12`)

- **Ring Buffer (`AcquisitionBuffer`, `R06`):** separazione netta dei livelli **`D0`** (`_seq_id`, `_rx_ns`, `_raw_speed`, `_raw_direction`, `_checksum_ok`), **`D1`** (`_corrected_direction`, `_valid`, `_calm`), e **`D3`** (`_speed`, `_direction` con `NaN` su `CALMA`/invalidi per il grafico). La direzione originale in `CALMA` (es. `266°`) è ora conservata integralmente e leggibile via `get_raw_snapshot()`, con memoria fissa preallocata e inserimento `O(1)`.
- **Grafico Unificato (`WindSpeedPlotWidget`, `R11`):** `max_points` portato a **`3.600`** → l'intera finestra `600 s × 5 Hz = 3.000` campioni viene visualizzata **senza alcuna decimazione** (`mean = 0,43 ms`, `p95 = 0,40 ms` su `3.000` punti reali!). Anche il fallback `downsample_peak_preserving()` è stato corretto per preservare separatamente gli estremi di velocità e direzione (più `NaN` sentinella).
- **Acquisizione Sperimentale Offline (`tools/experimental_capture.py`, `R12`):** strumento CLI standalone completamente separato dal runtime ordinario; esporta CSV (`21` colonne con separazione netta tra `raw_*`, `corrected_*`, `q1..q4` e `filtered_*`) + sidecar `.meta.json` con metadati prova e configurazione nota/non verificata del sensore.

---

## 10–12. Modifiche al Codice, Motivazioni Scientifiche ed Equazioni Implementate

| File | Modifica V1.5 | Motivazione |
|---|---|---|
| `gui_python/core/models.py` | Aggiunti `DigitalIntegrity` (`Q1`), `InstrumentalValidity` (`Q2`), `PhysicalSignificance` (`Q3`), `MetrologicalReliability` (`Q4`), `MetrologicalQuality`, `classify_metrological_quality()`, `DirectionReference.UNVERIFIED_OFFSET`; aggiunti `direction_reference` e `quality_dimensions` su `WindSample`. | `R03`, `R05` |
| `gui_python/analysis/data_validation.py` | Popolamento esplicito di `metrological_quality` (`Q1–Q4`) e `direction_reference` (`SENSOR_RELATIVE` / `UNVERIFIED_OFFSET`) in `build_validated_sample()`. | `R03`, `R04`, `R05` |
| `gui_python/core/config.py`, `config/default_config.json`, `gui_python/core/application_state.py`, `gui_python/gui/widgets/wind_compass.py` | Riferimento predefinito corretto da `TRUE_NORTH_VERIFIED` a **`SENSOR_RELATIVE`** (`"Relativo al sensore (non verificato)"` / `"Relativo + offset (non verificato)"`). | `R05` |
| `gui_python/acquisition/acquisition_buffer.py`, `gui_python/gui/widgets/wind_speed_plot.py` | Conservazione lossless `D0/D1` (`get_raw_snapshot()`, raw direction preservata in `CALMA`), `max_points = 3600` (zero decimazione su `600 s @ 5 Hz`) e decimazione separata speed/direction. | `R06`, `R11` |
| `gui_python/analysis/scientific_analysis.py` *(nuovo, offline)* | Funzioni pure `O(N)` per statistica scalare, circolare, vettoriale meteorologica, autocorrelazione lag-1 / $N_{\text{eff}}$ e incertezza GUM (Tipo A, Tipo B, risoluzione, composta, estesa, $u(\theta)\approx\sigma/v$). | `R07`, `R08`, `R09` |
| `tools/experimental_capture.py` *(nuovo, CLI offline)* | Raccolta esplicita CSV + `.meta.json` riutilizzando `DirectRS485DataSource`, senza toccare il runtime GUI. | `R12` |

---

## 13–15. Criteri di Validazione, Test e Benchmark (`V01`, `V02`)

- **Validazione matematica `V01` (`tests/test_v15_scientific_metrology.py`):** superati tutti i casi analitici richiesti (sequenza nota, costante, singolo campione, vuoto, `None`/`NaN`/`Inf`, `359°/1°`, `0°/180°`, uniforme `0/90/180/270°`, risultante nulla, conversione meteorologica $(u_E, u_N)$, distinzione media scalare/circolare/vettoriale, Tipo A indipendente vs AR(1) correlata, Tipo B, risoluzione, composta con covarianza, estesa, $u(\theta) \approx \sigma/v$ e curva analitica $R(t) = |2e^{-t/\tau}-1|$).
- **Regressione software `V02`:** **`158 / 158 PASS`** (`0` failed, `0` skipped, su `21` file di test; `152` test V1.4 preservati con 1 solo aggiornamento motivato da `R05` in `test_v14_cu_window_refinement.py` + `6` nuovi test V1.5).
- **Prestazioni preservate:** grafico `3.000` punti lossless in **`0,43 ms` medi (`0,40 ms` P95)**; bussola `60 FPS` (`~62,5 FPS`, `0` resize, `0` rebuild `QPixmap`, Zero-Work intatto); Ring Buffer `O(1)` a memoria costante; zero overhead runtime dalle funzioni offline `scientific_analysis.py`.

---

## 16. Limiti Scientifici Residui

1. Configurazione interna dell'unità fisica FT702LT (`FL`, `CF`, `UC`, `HT`, build `SV`, fondo scala effettivo) non ancora verificata (`UNKNOWN / NOT VERIFIED`).
2. Assenza di certificato di taratura e di uno strumento campione di riferimento per la validazione dell'accuratezza assoluta.
3. Timestamp di arrivo PC (`time.monotonic_ns()`) soggetto a latenza USB/FTDI/OS.
4. Parametri del filtro visivo (`τ_signal = 800 ms`, `R_low/high = 0,25/0,35`, `τ_graphical = 250 ms`, cap `240°/s`) tuttora **provvisori** in assenza di dataset fisici controllati.

---

## 17. Risultati Sperimentali Reali (`E01–E03` su `COM4`) e Protocollo Completo (`E01–E07`)

### 17.1 Evidenze Fisiche Reali Acquisite (`data_exp/`, `4.199` campioni @ `5,00 Hz` su `COM4`)

Sono state eseguite **7 acquisizioni fisiche reali** con il trasduttore FT702LT collegato via DSD TECH USB-RS485 su `COM4` (`19200 8N1`, `120 s` ciascuna) mediante `tools/experimental_capture.py` e analizzate offline con `gui_python/analysis/scientific_analysis.py` ($u_B = 0{,}5/\sqrt{3} = 0{,}2887\text{ m/s}$ da manuale A4781 Issue 4 per $v \le 15\text{ m/s}$):

| Prova (`data_exp/`) | Campioni / Calma / Errori | Velocità media ± $s$ [m/s] (min–max) | $r_1$ / $N_{\text{eff}}$ | $u_{A,\text{eff}}$ / $u_c$ / $U_{k=2}$ [m/s] | Direzione circolare $\bar{\theta}$ ($R$, $s_{\text{circ}}$) | Vento vettoriale ($|\bar{\mathbf{u}}|$, $\theta_{\text{vec}}$, costanza) |
|---|---|---:|---:|---:|---|---|
| **E01 R1** (`e01_still_air.csv`) | `600` / `516` (`86,0%`) / `0` | `0,032 ± 0,137` (`0,0–1,6`) | `0,183` / `414,5` | `0,007` / `0,289` / `0,58` | `5,8°` (`R=0,289`, `90,3°`) | `0,054 m/s`, `312,5°` (`0,235`) |
| **E01 R2** (`e01_still_air_r2.csv`) | `600` / `584` (`97,3%`) / `0` | `0,003 ± 0,021` (`0,0–0,2`) | `0,709` / `102,4` | `0,002` / `0,289` / `0,58` | `91,6°` (`R=0,835`, `34,4°`) | `0,106 m/s`, `87,7°` (`0,847`) |
| **E01 R3** (`e01_still_air_r3.csv`) | `600` / `577` (`96,2%`) / `0` | `0,004 ± 0,019` (`0,0–0,1`) | `0,548` / `175,3` | `0,001` / `0,289` / `0,58` | `80,0°` (`R=0,993`, `6,9°`) | `0,099 m/s`, `80,0°` (`0,993`) |
| **E02 R1** (`e02_r1.csv`, vent. fisso) | `600` / `0` / `0` | **`1,94 ± 0,65`** (`0,3–4,0`) | `0,025` / `571,0` | `0,027` / `0,290` / `0,58` | **`1,0°`** (`R=0,942`, `19,9°`) | **`1,85 m/s`**, `1,5°` (`0,954`) |
| **E02 R2** (`e02_r2.csv`, vent. fisso) | `600` / `0` / `0` | **`2,20 ± 0,74`** (`0,2–4,8`) | `0,110` / `480,7` | `0,034` / `0,291` / `0,58` | **`3,2°`** (`R=0,932`, `21,5°`) | **`2,08 m/s`**, `2,7°` (`0,945`) |
| **E03 R1** (`e03_r1.csv`, rot. lenta) | `600` / `1` / `0` | `2,11 ± 0,69` (`0,0–4,8`) | `0,171` / `424,7` | `0,033` / `0,291` / `0,58` | `319,5°` (`R=0,766`, `41,8°`) | `1,60 m/s`, `319,7°` (`0,756`) |
| **E03 R2** (`e03_r2.csv`, rot. var.) | `599` / `0` / `1` | `2,46 ± 0,90` (`0,1–6,4`) | `0,082` / `508,4` | `0,040` / `0,291` / `0,58` | `329,1°` (`R=0,792`, `39,1°`) | `1,99 m/s`, `331,0°` (`0,807`) |

- **Grafici sperimentali reali (generati da `data_exp/`):**
  - `E01` Aria ferma (3 ripetizioni): [`assets/exp_E01_still_air.png`](assets/exp_E01_still_air.png)
  - `E02` Flusso costante da ventilatore fisso (R1 & R2): [`assets/exp_E02_steady_flow.png`](assets/exp_E02_steady_flow.png)
  - `E03` Rotazione manuale lenta e variabile (R1 & R2): [`assets/exp_E03_manual_rotation.png`](assets/exp_E03_manual_rotation.png)
- **Osservazioni fisiche principali:**
  1. **Integrità del canale reale:** `4.199` campioni validi a `5,00 Hz` reali (`120,1 s` per prova), `0` errori in `6/7` acquisizioni (`1` singolo errore su `600` in `E03 R2`).
  2. **Conferma soglia di calma `0,0 m/s`:** a sensore stabilizzato (`E01 R2/R3`), il `96,2–97,3%` dei campioni ricade esattamente a `0,0 m/s` (`P95 = 0,00 m/s`).
  3. **Budget d'incertezza reale (`E02`):** $u_{A,\text{eff}} \approx 0{,}027\text{–}0{,}034\text{ m/s}$ è trascurabile rispetto al contributo di Tipo B strumentale ($u_B = 0{,}289\text{ m/s}$), che domina l'incertezza composta ($u_c \approx 0{,}290\text{ m/s}$, $U_{k=2} \approx 0{,}58\text{ m/s}$).
  4. **Coerenza direzionale e filtro circolare (`E02` vs `E03`):** in flusso fisso (`E02`) la direzione media rimane entro `1–3°` dal datum con $R = 0{,}93\text{–}0{,}94$ e `CircularDirectionFilter` attenua i picchi turbolenti; in rotazione (`E03`) il filtro segue fedelmente il movimento reale anche attraverso `359°↔0°` senza rotazioni spurie.

### 17.2 Filo Logico Ingegneristico (Perché di Ogni Fase)

1. **Architettura CU-Only su `COM4`:** eliminare Arduino, QUERY e database riduce la superficie di errore e impedisce qualsiasi alterazione accidentale dei registri interni del trasduttore.
2. **Audit forense e fix bussola (`S3–S7`, P1–P4, 60 FPS):** i grafici controllati in `assets/compass_forensic_*.png` vs `assets/compass_opt_*.png` documentano l'eliminazione del thrashing di layout e cache (`18 → 0` rebuild `QPixmap`), dello Zero-Work in calma e dello smorzamento circolare sul percorso minimo.
3. **Rifinitura scientifica e metrologica V1.5 (`A4781 Issue 4, 2005`):** separare `Q1..Q4`, `D0/D1/D3`, riferimento `SENSOR_RELATIVE`, grafico lossless `3.000` pt e analisi GUM/VIM garantisce rigore accademico da esame di *Sensors and Transducers*.
4. **Validazione sperimentale reale (`E01–E03` in `data_exp/`):** conferma sul banco reale `COM4` la bontà dell'acquisizione, della soglia di calma e del budget d'incertezza, mantenendo dichiarati con trasparenza i soli limiti non coperti (`E07` con riferimento campione tarato).

### 17.3 Protocollo Sperimentale Completo (`V03`: `E01–E07`)

> **Prerequisito comune:** chiudere la GUI prima di lanciare `tools/experimental_capture.py` su `COM4` (un solo processo può aprire la porta seriale). Attendere `≥ 30 s` di stabilizzazione termica/aerodinamica prima di ciascuna prova. Criteri di inclusione: `Q1 = OK`, `Q2 = VALID`; campioni `CALM` inclusi nelle statistiche di velocità (`Q3 = CALM_DIRECTION_INDETERMINATE`) ed esclusi dalle statistiche direzionali.

| Prova | Condizione & Variabili Controllate | Grandezze d'Influenza | Durata / Campioni (`5 Hz`) | Comando Raccolta (`R12`) | Obiettivo & Criterio di Valutazione |
|---|---|---|---:|---|---|
| **E01 — Aria ferma** | Sensore in ambiente chiuso senza ventilazione | Correnti convettive, calore riscaldatore | `120 s` (`~600`) | `python tools\experimental_capture.py --port COM4 --duration 120 --trial-id E01_STILL_AIR --conditions "Camera chiusa" --out data_exp\e01.csv` | Quantificare % `0,0 m/s`, distribuzione `0,0/0,1 m/s`, dispersione direzione grezza |
| **E02 — Flusso costante** | Ventilatore/flusso stabile a distanza fissa ($v \ge 1{,}5\text{ m/s}$), posizione fissa | Turbolenza ventilatore, vibrazioni supporto | `120 s` (`~600`) | `--trial-id E02_STEADY_FLOW --duration 120 --out data_exp\e02.csv` | Calcolare $\mu$, $s$, $r_1$, $N_{\text{eff}}$, $u_{A,\text{eff}}$, $\bar{\theta}$, $R$, $s_{\text{circ}}$ |
| **E03 — Rotazione controllata** | Supporto graduato: `0°, 45°, 90°, 135°, 180°, 225°, 270°, 315°, 360°` in senso **orario e antiorario** | Errore posizionamento goniometro, non uniformità flusso | `20 s`/angolo (`~100`/pos.) | `--trial-id E03_ROT_CW_045 --duration 20 --out data_exp\e03_cw_045.csv` | Valutare errore angolare relativo, linearità, isteresi CW/CCW, segno convenzione |
| **E04 — Ripetibilità** | Ripetere `E01` ed `E02` in `≥ 3` sessioni distinte (dopo spegnimento/riaccensione) | Temperatura ambiente, posizionamento | `3 × 120 s` | `--trial-id E04_REP_1..3` | Confrontare medie e dispersioni tra sessioni |
| **E05 — Risposta dinamica** | Variazioni riproducibili di velocità (accensione/spegnimento flusso) e direzione (rotazione rapida `90°`/`180°`) | Inerzia ventilatore, filtro interno `FL` | `60 s` (`~300`) | `--trial-id E05_DYNAMIC --duration 60 --out data_exp\e05.csv` | Separare risposta complessiva catena fisica da risposta filtri software |
| **E06 — Comparazione filtri** | Applicare offline Config `A`, `B`, `C`, `D` allo **stesso CSV** di `E01/E02/E05` | Nessuna (offline) | Dataset `E01/E02/E05` | Analisi offline con `scientific_analysis.py` | Verificare se i parametri provvisori `D` siano confermati o da ricalibrare |
| **E07 — Riferimento tarato** | Confronto in galleria del vento o con anemometro campione tarato (se disponibile) | Bloccaggio galleria, turbolenza, temperatura | `≥ 60 s`/punto | `--trial-id E07_REF` | Validazione accuratezza assoluta (**`PENDING`** in assenza di strumento campione) |

---

## 18. Bibliografia Verificata

1. **FT Technologies Ltd.** (2005). *FT702LT Turbine Control Wind Sensor — User Handbook*, Document Code **A4781, Issue 4**, August 2005 *(riferimento primario)*.
2. **FT Technologies Ltd.** (2017). *FT702LT Flat Front Wind Sensor Manual — Digital RS485*, Document Code **A4206-4-EN**, July 2017 *(fonte complementare limitatamente alle caratteristiche compatibili)*.
3. **JCGM 200:2012** (VIM). *International Vocabulary of Metrology — Basic and General Concepts and Associated Terms*, 3rd edition.
4. **JCGM 100:2008** (GUM). *Evaluation of Measurement Data — Guide to the Expression of Uncertainty in Measurement*.
5. **JCGM GUM-1:2023**. *Guide to the Expression of Uncertainty in Measurement — Part 1: Introduction*.
6. **World Meteorological Organization (WMO)**. *Guide to Instruments and Methods of Observation*, **WMO-No. 8**, Volume I (*Measurement of Meteorological Variables*).
7. **Mardia, K. V., & Jupp, P. E.** (2000). *Directional Statistics*. John Wiley & Sons.
8. **Yamartino, R. J.** (1984). *A Comparison of Several "Single-Pass" Estimators of the Standard Deviation of Wind Direction*. Journal of Climate and Applied Meteorology, 23(9), 1362–1366.

---

## 19. Matrice dei Gate Conclusivi V1.5

| # | Gate | Stato | Evidenza / Motivazione |
|---|---|---|---|
| 1 | `BASELINE PRESERVED` | **PASS** | Commit locale `f71c892`, tag `v1.4-pre-v1.5-baseline` (zero push/reset) |
| 2 | `SCIENTIFIC MODEL DEFINED` | **PASS** | Catena 10 stadi e modello $Y = f(X_1,\dots,X_n)$ formalizzati (`R01`) |
| 3 | `SENSOR SPECIFICATIONS REVIEWED` | **PASS** | Specifiche A4206-4-EN inventariate e distinte dai dati runtime (`R02`) |
| 4 | `SENSOR CONFIGURATION VERIFIED` | **PENDING** | Parametri interni unità fisica (`FL`, `CF`, `UC`, `HT`, `SV`, fondo scala) `UNKNOWN / NOT VERIFIED` |
| 5 | `DIGITAL INTEGRITY VALIDATED` | **PASS** | `Q1` (framing, XOR-8, `NON_ASCII`, timeout) verificata da test e `987/987` su `COM4` |
| 6 | `METROLOGICAL QUALITY SEPARATED` | **PASS** | `Q1..Q4` implementati in `MetrologicalQuality` (`models.py`, `data_validation.py`) |
| 7 | `DIRECTIONAL REFERENCE CORRECTED` | **PASS** | Default corretto a `SENSOR_RELATIVE` / `UNVERIFIED_OFFSET` (`R05`) |
| 8 | `ORIGINAL DATA PRESERVED` | **PASS** | Livelli `D0–D3` separati in `AcquisitionBuffer`; direzione grezza in `CALMA` preservata (`R06`) |
| 9 | `LOW WIND DIRECTION HANDLING REVIEWED` | **PASS** | Modello $(u_E, u_N)$, $u(\theta)\approx\sigma/v$ con dominio valido, soglia `0,0 m/s` invariata (`R04`) |
| 10 | `STATISTICAL ALGORITHMS VALIDATED` | **PASS** | Statistica scalare e dati mancanti validati analiticamente (`V01`, `scientific_analysis.py`) |
| 11 | `CIRCULAR STATISTICS VALIDATED` | **PASS** | Statistica circolare unitaria e vettoriale meteorologica validate (`V01`) |
| 12 | `UNCERTAINTY FRAMEWORK DEFINED` | **PASS** | Framework GUM/VIM offline (Tipo A + AR(1), Tipo B, risoluzione, composta, estesa) (`R08`) |
| 13 | `TEMPORAL MODEL VALIDATED` | **PASS** | $f_s=5\text{ Hz}$, $f_{\text{Nyq}}=2,5\text{ Hz}$, distinzione PC vs trasduzione, $r_1$/$N_{\text{eff}}$ (`R09`) |
| 14 | `SIGNAL FILTERING REASSESSED` | **PASS** | Confronto A/B/C/D + verifica esatta $R(t)=|2e^{-t/\tau}-1|$; Config D classificata `PROVISIONAL` (`R10`) |
| 15 | `GRAPH REPRESENTATION CORRECTED` | **PASS** | `3.000` punti lossless in `0,43 ms` (`max_points=3600`) + decimazione separata speed/dir (`R11`) |
| 16 | `EXPERIMENTAL DATA COLLECTION READY` | **PASS** | `tools/experimental_capture.py` (CSV + `.meta.json`) validato e separato dal runtime (`R12`) |
| 17 | `SOFTWARE REGRESSION PASSED` | **PASS** | **`158 / 158 PASS`** (`0` failed, `0` skipped, `21` file di test, exit `0`) |
| 18 | `PERFORMANCE PRESERVED` | **PASS** | Plot `3.000` pt `0,43 ms`, bussola `60 FPS`, Ring Buffer `O(1)`, Zero-Work intatto |
| 19 | `DOCUMENTATION SYNCHRONIZED` | **PASS** | Report V1.5 + aggiornamento selettivo dei documenti interessati |
| 20 | `GRAPHIFY SYNCHRONIZED` | **PASS** | `graphify update .` eseguito al termine senza cicli di importazione |
| 21 | `PHYSICAL EXPERIMENTAL VALIDATION` | **PARTIAL (E01–E03 DONE)** | `7` acquisizioni reali (`4.199` campioni @ `5,00 Hz` su `COM4`) analizzate e plottate in `assets/exp_E01..E03_*.png`; restano `E05` gradino controllato / power-cycle `CUD`/`CUE` |
| 22 | `METROLOGICAL VALIDATION` | **PENDING** | Prova `E07` con strumento di riferimento tarato non ancora disponibile |
| 23 | `USER VISUAL ACCEPTANCE` | **PENDING** | Accettazione visiva finale sul trasduttore reale a carico dell'utente |
| 24 | `ARCHITECTURE & CODE FREEZE` | **PENDING** | Non eseguito (richiede autorizzazione esplicita dell'utente) |
| 25 | `FINAL RELEASE` | **PENDING** | Non pubblicata (richiede autorizzazione esplicita dell'utente) |
