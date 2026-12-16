# FT702LT V1.4 — A01 Scientific & Metrological Baseline Audit

> **Fase:** `A01 — SCIENTIFIC & METROLOGICAL BASELINE AUDIT` (esclusivamente conoscitiva)  
> **Data:** 2026-12-16  
> **Baseline software auditata:** **FT702LT V1.4 CU-Only** (`branch: v1.4-essential-interface`, `32` file in `gui_python/`, `25` moduli operativi, `9.577` LOC, `55` classi, `384` funzioni/metodi, `0` cicli di importazione, Graphify `1.274` nodi / `3.443` archi / `88` community).  
> **Vincolo rispettato:** **nessuna modifica al codice sorgente, agli algoritmi, ai parametri o all'architettura.**  
> **Scopo:** costituire la base informativa rigorosa, tracciabile e autosufficiente per la successiva fase di ricerca scientifica, metrologica e modellazione teorica dedicata esclusivamente al trasduttore **FT Technologies FT702LT**.

---

## Legenda Classificazione delle Evidenze

Ogni affermazione nel presente documento è etichettata in modo esplicito secondo sette categorie mutuamente distinte:

- **`[PRODUTTORE]`** — Specifica dichiarata dal costruttore FT Technologies (Manuale *FT702LT Flat Front Wind Sensor — Digital RS485*, **A4206-4-EN**, Luglio 2017).
- **`[CODICE]`** — Comportamento, equazione o costante verificata direttamente nei sorgenti della baseline V1.4.
- **`[TEST SINTETICI]`** — Esito ottenuto con mock seriali, generatori deterministici o soak test software (`pytest`, `benchmarks/`). **Non costituisce validazione metrologica.**
- **`[MISURA FISICA]`** — Evidenza raccolta sul trasduttore reale FT702LT collegato via DSD TECH USB-RS485 su `COM4`.
- **`[IPOTESI PROGETTUALE]`** — Scelta ingegneristica, euristica o assunzione adottata nello sviluppo software senza dimostrazione metrologica formale.
- **`[NON DISPONIBILE]`** — Dato o documentazione assente dal repository e non ancora rilevata in laboratorio.
- **`[RICERCA SCIENTIFICA]`** — Aspetto che richiede studio bibliografico, analisi metrologica (es. GUM / VIM / WMO) e modellazione teorica.

---

## 1. Architettura e Catena di Misura

### 1.1 Architettura Software Completa (Mappata con Graphify) `[CODICE]`

L'applicazione è un monitor desktop **CU-Only** (nessun ambiente QUERY, nessun Arduino, nessun database SQLite, nessuna esportazione su disco, nessun simulatore runtime, nessun sottosistema statistico/Lookup Table). I `25` moduli operativi sono ripartiti in `5` package più l'entry point:

| Package (`gui_python/`) | Moduli | LOC | Ruolo nella Catena |
|---|---:|---:|---|
| `core/` | 6 | 727 | Modelli immutabili (`models.py`), configurazione tipizzata (`config.py`), orologio monotono/UTC (`clock.py`), eventi tipizzati (`events.py`), stato thread-safe (`application_state.py`), preferenze UI (`preferences.py`). |
| `communication/` | 5 | 2.183 | Protocollo NMEA `$WIMWV` / Polar `$WI,WVP=` / `CUE`/`CUD` + framing limitato (`ft702lt_direct_protocol.py`), verifica avvio CU (`cu_setup_verifier.py`), acquisizione continua PySerial (`direct_rs485_source.py`), scoperta COM (`port_manager.py`), interfaccia `DataSource` (`data_source.py`). |
| `analysis/` | 1 | 219 | Validazione fisica, classificazione qualità, soglia di calma e offset direzionale (`data_validation.py`). |
| `acquisition/` | 2 | 787 | Ring Buffer circolare NumPy `O(1)` (`acquisition_buffer.py`) e orchestratore concorrente + diagnostica live (`acquisition_controller.py`). |
| `gui/` | 10 | 5.551 | Setup guidato (`sensor_setup_dialog.py`), finestra CU (`main_window.py`), Design System/Responsive/Theme (`design_system.py`, `responsive_controller.py`, `theme.py`) e `5` widget (`connection_panel.py`, `wind_speed_plot.py`, `wind_compass.py`, `diagnostics_panel.py`, `display_settings_dialog.py`). |
| `main.py` | 1 | 110 | Avvio diretto: `main.py` → `GuidedSensorSetupDialog` (verifica CU obbligatoria) → rilascio COM setup → `MainWindow`. |

### 1.2 Catena di Misura End-to-End e Separazione dei Livelli Dati `[CODICE]` `[PRODUTTORE]`

```mermaid
flowchart TB
    ENV["Grandezza fisica (Misurando)\nVettore vento orizzontale v(t), theta(t)"]
    SENS["FT702LT (24 V DC, Acu-Res®)\nTrasduzione fase acustica -> DSP interno\nCalibrazione fabbrica/UC -> Filtro FL -> Polari"]
    BUS["Bus RS485 half-duplex -> DSD TECH USB-RS485\nASCII 8N1, 19200 baud (alt 9600/38400), no flow ctrl"]
    L0["LIVELLO 0 — DATI ORIGINALI (GREZZI)\nDirectRS485DataSource + FT702LTStreamFramingBuffer (512 B)\nparse_nmea_mwv_frame / parse_ft702lt_wvp_frame\n(raw_line, wind_speed_mps, wind_dir_raw_deg, sensor_status, checksum_ok)"]
    L1["LIVELLO 1 — DATI VALIDATI & TRASFORMATI\nbuild_validated_sample() + apply_direction_offset()\nWindSample immutabile: quality_code, is_valid, wind_dir_corrected_deg,\nreceived_monotonic_ns, received_timestamp_utc"]
    L2["LIVELLO 2 — CONSERVAZIONE RAM & DIAGNOSTICA\nAcquisitionController -> ApplicationState (ultimo campione)\nAcquisitionBuffer (Ring NumPy 12.000 / 600 s, float64/int64)\nDiagnosticsSnapshot (rate, jitter, contatori errore)"]
    L3A["LIVELLO 3A — RAPPRESENTAZIONE FEDELE (NO FILTRI VISIVI)\nKPI numerici (MainWindow) | numeric_dir_label (WindCompassWidget)\nWindSpeedPlotWidget (Velocità ciano + Direzione arancione, NaN su calma/wrap)"]
    L3B["LIVELLO 3B — DATI FILTRATI (SOLO VISIVO BUSSOLA)\nCircularDirectionFilter (tau_signal = 800 ms, coerenza R)\nSolo nuovi campioni validi non-CALMA"]
    L3C["LIVELLO 3C — RAPPRESENTAZIONE GRAFICA LANCETTA\nCompassDialCanvas: P4 isteresi ricomparsa -> Smorzamento 60 FPS\n(tau_graphical = 250 ms, cap 240°/s, Qt.PreciseTimer 16 ms) -> QPainter"]

    ENV --> SENS --> BUS --> L0 --> L1 --> L2
    L2 --> L3A
    L2 --> L3B --> L3C
```

### 1.3 Modello di Concorrenza e Ownership `[CODICE]`
- **Thread 1 — `Qt MainThread`:** UI, `MainWindow._refresh_ui` (`QTimer` `66 ms` ≈ `15 Hz`, Zero-Work su `RevisionSnapshot`), `CircularDirectionFilter` (aggiornato solo su nuovi campioni), `CompassDialCanvas._anim_timer` (`16 ms`, `Qt.PreciseTimer`, attivo solo in transitorio).
- **Thread 2 — `DirectRS485DataSource._run()`:** unico proprietario dell'handle `serial.Serial`, framing `512 B`, parsing, validazione e `timestamping` (`time.monotonic_ns()` + `utc_now()`), invio `SampleEvent` su `queue.Queue(maxsize=2048)`.
- **Thread 3 — `AcquisitionController._dispatch_loop()`:** unico consumatore di `_event_queue`, guardia duplicati `(connection_id, sequence_id)`, scrittura in `ApplicationState`, `AcquisitionBuffer` e contatori diagnostici.

### 1.4 Configurazione Hardware FT702LT e Protocollo RS485 `[PRODUTTORE]` `[CODICE]`
- **Trasduttore:** FT Technologies FT702LT, versione digitale RS485 (`[PRODUTTORE]`: risonanza acustica *Acu-Res®* in cavità aperta, alimentazione `20–30 V DC`, nominale `24 V DC`, riscaldatore fino a `99 W`).
- **Configurazione seriale applicata dal software `[CODICE]`:** `19200` baud default (selezionabili `9600`, `19200`, `38400`), `8N1`, flow control `None`, ASCII stampabile `0x20..0x7E` + `\r\n`, `read_chunk_bytes = 64`.
- **Protocolli supportati in lettura `[CODICE]`:**
  1. Primario NMEA 0183 MWV: `$WIMWV,<dir>,<ref>,<spd>,<unit>,<status>*<CS>\r\n` (unità **strettamente `M`**, stato valido `"A"`, invalido `"V"`).
  2. Secondario Polar FT702LT: `$WI,WVP=<spd>,<dir>,<status>*<CS>\r\n` (stato valido `"0"`).
- **Comandi trasmessi dal software `[CODICE]`:** nessun comando in ascolto passivo (`enable_cu = False`); nel setup guidato automatico `FT702LTCUSetupVerifier`: eventuale handshake `SV?`, finestra `< 4 s` all'accensione `CUD` (`$01,CUD*<CS>\r\n`), attivazione `CUE` (`$01,CUEsssss*<CS>\r\n`). Nessun comando persistente (`BR`, `FL`, `HT`, `UC`, `CF`, `RSU`) viene mai inviato.
- **Parametri interni effettivi del sensore in laboratorio (`FL`, `DL`, `CF`, `UC`, `HT`, build firmware `SV`, fondo scala):** **`[NON DISPONIBILE]`** (non ancora interrogati/registrati sull'unità fisica).

---

## 2. Inventario Matematico e Algoritmico

Ogni algoritmo è classificato per livello di trasformazione del dato: **Livello 0 (Originale/Protocollo)**, **Livello 1 (Validazione/Trasformazione)**, **Livello 2 (Buffer/Diagnostica)**, **Livello 3 (Visualizzazione/Filtraggio Grafico)**.

### ALG-01 — Checksum XOR NMEA / FT702LT *(Livello 0 — Protocollo)*
- **Posizione:** `gui_python/communication/ft702lt_direct_protocol.py` — `compute_xor_checksum()` (`L33-L38`), `format_xor_checksum()` (`L41-L42`).
- **Equazione `[CODICE]`:** $\text{CS} = \bigoplus_{i=1}^{k} (\operatorname{ord}(c_i) \mathbin{\&} \text{0xFF}) \in [0, 255]$, formattato `02X`.
- **Grandezze / I/O:** stringa ASCII tra `$` e `*` → intero 8 bit / hex 2 cifre.
- **Parametri:** nessuno (wildcard `*//` disabilitato di default).
- **Motivazione `[PRODUTTORE]`:** integrità frame RS485 secondo A4206-4-EN e NMEA 0183.
- **Ipotesi:** codifica ASCII pura (`0x20..0x7E`); byte $\ge \text{0x80}$ rigettati come `NON_ASCII` in `FT702LTStreamFramingBuffer` (`L820-L852`).
- **Condizioni di validità:** singolo errore di bit e burst dispari sempre rilevati; errori di parità multipla pari possono collidere (proprietà intrinseca XOR-8).
- **Test `[TEST SINTETICI]`:** `tests/test_checksum.py`, `tests/test_direct_rs485_integration.py`.
- **Limiti / Fondamenti mancanti:** nessuno lato protocollo (standard fissato dal costruttore).

### ALG-02 — Quantizzazione Intervallo Continuous Update (`CUE`) *(Livello 0 — Protocollo)*
- **Posizione:** `gui_python/communication/ft702lt_direct_protocol.py` — `interval_seconds_to_cu_steps()` (`L171-L187`), `effective_cu_interval_seconds()` (`L190-L192`).
- **Equazione `[CODICE]`:**
  $$N_{\text{steps}} = \operatorname{clip}\!\left(\operatorname{round}\!\left(\frac{\Delta t_{\text{req}}}{0.2}\right),\; 1,\; 59999\right), \qquad \Delta t_{\text{eff}} = 0.2 \cdot N_{\text{steps}}\;[\text{s}]$$
- **Grandezze / I/O:** intervallo richiesto $\Delta t_{\text{req}} \in [0.2, 11999.8]\text{ s}$ → intero `sssss` (`00001..59999`) e $\Delta t_{\text{eff}}$ [s].
- **Motivazione `[PRODUTTORE]`:** passo nativo `0.2 s` (`f_max = 5.0 Hz`) del comando `CUEsssss` (A4206-4-EN).
- **Test `[TEST SINTETICI]`:** `tests/test_direct_rs485_integration.py` (`test_rs485_07_cu_interval_conversion_and_commands`).
- **Limiti:** il software non verifica la deriva del clock interno del sensore rispetto al clock monotono PC.

### ALG-03 — Correzione Offset Direzionale *(Livello 1 — Dato Trasformato)*
- **Posizione:** `gui_python/analysis/data_validation.py` — `apply_direction_offset()` (`L28-L36`).
- **Equazione `[CODICE]`:**
  $$\theta_{\text{corr}} = \begin{cases} 0.0 & \text{se } |((\theta_{\text{raw}} + \theta_{\text{off}}) \bmod 360.0) - 360.0| \le 10^{-9} \\ \operatorname{round}\!\big((\theta_{\text{raw}} + \theta_{\text{off}}) \bmod 360.0,\; 4\big) & \text{altrimenti} \end{cases}$$
- **Grandezze / I/O:** $\theta_{\text{raw}} \in \{0, 1, \dots, 359\}^\circ$, $\theta_{\text{off}} \in [0.0, 359.9]^\circ$ → $\theta_{\text{corr}} \in [0.0, 360.0)^\circ$.
- **Motivazione `[IPOTESI PROGETTUALE]`:** allineamento software al *Nord geografico verificato* senza alterare il registro interno `CF` del trasduttore.
- **Ipotesi implicite:** asse verticale del sensore perfettamente a piombo (nessuna correzione di tilt/pitch/roll); convenzione oraria meteorologica; offset assunto privo di incertezza nel software.
- **Condizioni di validità:** valida se e solo se l'utente ha allineato fisicamente il datum del sensore o misurato $\theta_{\text{off}}$ con riferimento geografico noto.
- **Test `[TEST SINTETICI]`:** `tests/test_data_validation.py`, `tests/test_v14_cu_window_refinement.py`.
- **Fondamenti mancanti `[RICERCA SCIENTIFICA]`:** propagazione dell'incertezza di allineamento meccanico/bussola magnetica/declinazione magnetica nella stima dell'incertezza direzionale composta.

### ALG-04 — Validazione Fisica e Classificazione di Qualità / Calma *(Livello 1 — Dato Validato)*
- **Posizione:** `gui_python/analysis/data_validation.py` — `validate_wind_speed()` (`L39-L46`), `validate_wind_direction()` (`L49-L60`), `build_validated_sample()` (`L63-L219`).
- **Regole `[CODICE]`:**
  1. $v \in [0.0, 50.0]\text{ m/s}$ (finito, non `NaN`/`Inf`); $\theta_{\text{raw}} \in [0, 359] \cap \mathbb{Z}$.
  2. Gerarchia di qualità: errori diagnostici trasporto (`TIMEOUT`, `FRAME_ERROR`, …) → `CHECKSUM_ERROR` → `RANGE_ERROR` → `SENSOR_ERROR` (status $\notin \{\text{"0"}, \text{"A"}\}$) → `FRAME_ERROR` (campi mancanti) → se valido:
     $$\text{quality} = \begin{cases} \text{CALM} & \text{se } v \le v_{\text{calm}} \quad (v_{\text{calm}} = 0.0\text{ m/s}) \\ \text{VALID} & \text{se } v > v_{\text{calm}} \end{cases}$$
- **Grandezze / I/O:** campi parsati → `WindSample` immutabile (`is_valid`, `quality_code`, `wind_speed_mps`, `wind_dir_raw_deg`, `wind_dir_corrected_deg`). Nessun dato mancante viene mai convertito in `0.0`.
- **Motivazione `[PRODUTTORE]` `[IPOTESI PROGETTUALE]`:** fondo scala nominale FT702LT standard `0–50 m/s`; soglia calma `0.0 m/s` mantenuta conservativamente al minimo assoluto per non scartare arbitrariamente misure deboli senza giustificazione sperimentale.
- **Ipotesi implicite:** la direzione è trattata come fisicamente significativa per qualsiasi $v \ge 0.1\text{ m/s}$ (prima cifra risolta), mentre in realtà l'incertezza angolare diverge come $\sigma_\theta \approx \sigma_v / v$ per $v \to 0$ `[RICERCA SCIENTIFICA]`.
- **Test `[TEST SINTETICI]`:** `tests/test_data_validation.py`, `tests/test_direct_rs485_integration.py`, `tests/test_v14_compass_validation.py`.
- **Limiti:** il campo `0–50 m/s` è hardcoded (`WIND_SPEED_MAX_MPS = 50.0`, non verificato contro l'etichetta fisica dell'esemplare in laboratorio); nessuna soglia fisica di validità direzionale basata su SNR o accuratezza dichiarata (`±0.5 m/s`).

### ALG-05 — Base Temporale Monotona, Frequenza Effettiva e Jitter *(Livello 2 — Diagnostica)*
- **Posizione:** `gui_python/core/clock.py` (`L21-L69`), `gui_python/acquisition/acquisition_controller.py` (`L82-L84`, `L243-L246`, `L258-L263`, `L344-L351`, `L468-L474`).
- **Equazioni `[CODICE]`:**
  - Timestamp campione: $t_i = \text{time.monotonic\_ns()}$ al momento della ricezione/parsing nel worker seriale (NON al momento della trasduzione fisica sul sensore!).
  - Frequenza effettiva (su deque degli ultimi $M \le 100$ campioni):
    $$f_{\text{eff}} = \frac{M - 1}{(t_{M-1} - t_0)\cdot 10^{-9}}\;[\text{Hz}]$$
  - Jitter assoluto rispetto al periodo nominale $T_{\text{nom}}$ (su deque degli ultimi $\le 200$ intervalli con $0 \le \Delta t_i < 10\,T_{\text{nom}}$):
    $$J_i = |\Delta t_i - T_{\text{nom}}|\;[\text{ms}], \qquad \bar{J} = \frac{1}{K}\sum_{i=1}^K J_i, \qquad J_{\max} = \max_i J_i$$
  - Stale detection: $\text{is\_stale} \iff (t_{\text{now}} - t_{\text{last\_valid}})\cdot 10^{-9} > 2.0\text{ s}$.
- **Ipotesi implicite `[IPOTESI PROGETTUALE]`:** la latenza di trasmissione USB-RS485 (buffer driver FTDI Windows, latenza USB 1–16 ms, scheduling OS) è assunta trascurabile rispetto a $T_{\text{nom}} = 200\text{ ms}$.
- **Limiti `[RICERCA SCIENTIFICA]`:** il timestamp è di *arrivo PC*, non di *campionamento sensore*; $f_{\text{eff}}$ e $\bar{J}$ non distinguono jitter di campionamento del trasduttore da jitter USB/FTDI/OS; manca analisi spettrale/autocorrelazione dei tempi di inter-arrivo.

### ALG-06 — Ring Buffer Circolare `O(1)`, Decimazione Peak-Preserving e Wrap Break *(Livello 2/3 — Conservazione & Grafico)*
- **Posizione:** `gui_python/acquisition/acquisition_buffer.py` — `AcquisitionBuffer` (`L25-L277`).
- **Strutture e trasformazioni `[CODICE]`:**
  - Array preallocati fissi (`capacity = 12.000`, `max_seconds = 600.0 s`): `_rx_ns` (`int64`), `_speed` (`float64`), `_direction` (`float64`), `_valid` (`bool`).
  - **Perdita/trasformazione informazione in `append()` (`L77-L93`):** in `CALMA`, `_speed = 0.0` ma **`_direction = np.nan`** (la direzione grezza non è conservata nel Ring Buffer, solo in `last_sample` e `last_raw_message`); campioni invalidi diventano `(_speed = np.nan, _direction = np.nan)`; campioni più vecchi di `600 s` o oltre `12.000` vengono sovrascritti (FIFO, nessuna persistenza).
  - **Asse tempo relativo (`L185`):** $t_i^{\text{rel}} = (t_i - t_{\text{origin}})\cdot 10^{-9}\;[\text{s}] \ge 0$.
  - **Decimazione grafica `downsample_peak_preserving()` (`L195-L252`):** attiva solo per rendering quando $N > \text{max\_points}$ (`2.000` default); suddivide in $B = \max(4, \lfloor \text{max\_points}/3 \rfloor)$ bucket e mantiene $\arg\min(v)$, $\arg\max(v)$ e il primo eventuale `NaN` per bucket. **Attenzione `[CODICE]`:** gli indici di decimazione sono scelti **esclusivamente sui min/max della velocità** (`seg = speed_mps[lo:hi]`, `L222`) e riutilizzati tali e quali per `direction_deg[idx_arr]` (`L250`)! Quindi su finestre $> 2.000$ punti (es. $600\text{ s}$ a $5\text{ Hz} = 3.000$ punti), la curva direzione viene sottocampionata sugli istanti estremali della velocità, non della direzione.
  - **Interruzione wrap `break_direction_wraps()` (`L255-L277`):** inserisce `(t_mid, NaN)` ovunque $|\theta_i - \theta_{i-1}| > 180^\circ$ per evitare segmenti verticali artefatti sul grafico `0–360°`.
- **Test `[TEST SINTETICI]`:** `tests/test_v12_buffer_storage.py`, `tests/test_v121_gui_memory_lifecycle.py`, `tests/test_v14_cu_window_refinement.py`.

### ALG-07 — Finestra Scorrevole e Autoscaling Y con Isteresi *(Livello 3 — Grafico Unificato)*
- **Posizione:** `gui_python/gui/widgets/wind_speed_plot.py` — `_apply_live_x_range()` (`L519-L539`), `_compute_auto_target_ymax()` (`L555-L558`), `_update_autoscale_with_hysteresis()` (`L560-L578`).
- **Equazioni `[CODICE]`:**
  - Asse X: per $t_{\text{now}} \le W$: $[0, W]$; per $t_{\text{now}} > W$: $x_{\max} = \lceil (t_{\text{now}} - 10^{-6})/\delta \rceil \delta$ ($\delta = 1.0\text{ s}$ se $W \ge 30\text{ s}$), $x_{\min} = \max(0, x_{\max} - W)$.
  - Autoscaling Y velocità (opzionale, default OFF): $y_{\text{target}} = \max(5.0,\; 1.10 \cdot v_{\max,\text{vis}})$; espande subito se $v_{\max,\text{vis}} > 0.96\,y_{\text{curr}}$ o $y_{\text{target}} > y_{\text{curr}}$; restringe solo se $y_{\text{target}} < 0.78\,y_{\text{curr}}$ per `15` tick consecutivi (`~1 s` a `15 Hz`).
  - Asse Y destro direzione: fisso `[0, 360]°` su `ViewBox` sincronizzata (`L517`).
- **Test `[TEST SINTETICI]`:** `tests/test_gui_refinement.py`, `tests/test_v14_cu_window_refinement.py`.

### ALG-08 — Filtro Esponenziale Vettoriale Circolare e Coerenza Direzionale `R` *(Livello 3B — Dato Filtrato Solo Bussola)*
- **Posizione:** `gui_python/gui/widgets/wind_compass.py` — `CircularDirectionFilter` (`L53-L232`).
- **Equazioni `[CODICE]`:** su arrivo di un nuovo campione valido non-`CALMA` con $\theta = \theta_{\text{corr}}$ e $\Delta t = (t_i - t_{i-1})\cdot 10^{-9}\text{ s}$:
  $$x_i = \cos\theta_i, \qquad y_i = \sin\theta_i, \qquad \beta(\Delta t) = 1 - e^{-\Delta t / \tau_{\text{signal}}} \quad (\tau_{\text{signal}} = 0.800\text{ s})$$
  $$x_f \leftarrow (1 - \beta)x_f + \beta x_i, \qquad y_f \leftarrow (1 - \beta)y_f + \beta y_i \quad (\text{non rinormalizzato})$$
  $$R = \sqrt{x_f^2 + y_f^2} \in [0, 1], \qquad \theta_f = \operatorname{atan2}(y_f, x_f) \bmod 360^\circ$$
- **Isteresi coerenza `[CODICE]`:** `is_coherent` passa a `False` se $R < 0.25$ (o $R < 10^{-6}$), torna `True` se $R \ge 0.35$. Quando `False`, $\theta_f$ viene congelato (hold). Reset su disconnessione, errore, gap $\ge 5.0\text{ s}$ o calma prolungata $\ge 3.0\text{ s}$. Bypassato se `Smorzamento grafico lancetta` è OFF.
- **Motivazione `[IPOTESI PROGETTUALE]`:** attenuare oscillazioni direzionali rapide e impedire rotazioni complete spurie su direzioni opposte o turbolenza dispersa senza alterare i dati scientifici.
- **Ipotesi implicite:** peso unitario (non pesato per la velocità $v_i$, ossia direzione media **unit-vector** e non **velocità-pesata** $\sum v_i \mathbf{u}_i$!); tempo di risposta $f_c = 1/(2\pi\tau_{\text{signal}}) \approx 0.20\text{ Hz}$ scelto empiricamente su test sintetici `[TEST SINTETICI]`.
- **Limiti / Fondamenti mancanti `[RICERCA SCIENTIFICA]`:**
  1. Distorsione di fase/ampiezza su rotazioni continue: su rotazione costante a velocità $\omega$, il vettore filtrato subisce ritardo di fase $\phi = \arctan(\omega\tau_{\text{signal}})$ e attenuazione $R = (1 + \omega^2\tau_{\text{signal}}^2)^{-1/2}$ (quindi una rotazione reale molto rapida con $\omega > \sqrt{R_{\text{low}}^{-2}-1}/\tau_{\text{signal}}$ potrebbe ridurre $R < 0.25$).
  2. Confronto formale mancante tra media circolare unitaria (Mardia-Jupp) e media vettoriale pesata per velocità (raccomandazione WMO/Yamartino in regime di bassa velocità).
  3. Le soglie `0.25 / 0.35` e `tau_signal = 800 ms` sono scelte ingegneristiche non ancora derivate dalla varianza circolare reale misurata sul FT702LT.
- **Test `[TEST SINTETICI]`:** `tests/test_v14_compass_validation.py` (`test_circular_signal_filter_coherence_opposite_scatter_real_rotation_and_bypass`).

### ALG-09 — Percorso Angolare Minimo, Smorzamento Grafico 60 FPS, Cap Velocità e Isteresi Calma *(Livello 3C — Solo Rendering Lancetta)*
- **Posizione:** `gui_python/gui/widgets/wind_compass.py` — `shortest_angular_delta()` (`L47-L49`), `direction_to_cardinal_it()` (`L39-L44`), `CompassDialCanvas.step_damping()` (`L403-L460`), `set_reading()` (`L465-L599`), `paintEvent()` (`L720-L782`).
- **Equazioni `[CODICE]`:**
  $$\Delta\theta = \big((\theta_{\text{target}} - \theta_{\text{display}} + 180^\circ) \bmod 360^\circ\big) - 180^\circ \in [-180^\circ, 180^\circ)$$
  $$\alpha(\Delta t) = 1 - e^{-\Delta t / \tau_{\text{graphical}}}, \quad \Delta t \in [0.005, 0.250]\text{ s}, \quad \tau_{\text{graphical}} = 0.250\text{ s}$$
  $$\text{step} = \operatorname{clip}\!\big(\alpha(\Delta t)\cdot\Delta\theta,\; -240^\circ\cdot\Delta t,\; +240^\circ\cdot\Delta t\big)$$
  $$\theta_{\text{display}} \leftarrow (\theta_{\text{display}} + \text{step}) \bmod 360^\circ \quad (\text{stop se } |\Delta\theta - \text{step}| \le 0.25^\circ)$$
  - **Settore cardinale 16 punti (`L43`):** $\text{idx} = \lfloor((\theta \bmod 360) + 11.25) / 22.5\rfloor \bmod 16$.
  - **Isteresi grafica ricomparsa post-calma (P4, `L552-L563`):** richiede `2` campioni validi consecutivi prima di rendere visibile la lancetta dopo `CALMA` (solo con smorzamento ON; `numeric_dir_label` e badge `LIVE` sono immediati).
- **Test `[TEST SINTETICI]`:** `tests/test_v14_compass_validation.py`, `tests/test_v14_cu_window_refinement.py`, `tests/test_v12_rendering_zerowork.py`.
- **Limiti:** la cascata di due filtri del 1° ordine ($\tau_{\text{signal}} = 800\text{ ms}$ + $\tau_{\text{graphical}} = 250\text{ ms}$) forma un sistema sovrasmorzato del 2° ordine con ritardo $t_{90\%} \approx 1.8\text{ s}$ su uno step `90°`, che non altera i dati ma introduce sfasamento intenzionale tra numero istantaneo e lancetta.

---

## 3. Inventario Completo dei Parametri e Costanti `[CODICE]`

| Categoria | Parametro / Costante | Valore | Unità | Posizione | Natura |
|---|---|---:|---|---|---|
| **Seriale / FT702LT** | `rs485_baud` / `rs485_alt_baud` | `19200` / `9600` | bps | `config/default_config.json:L5-L6` | `[PRODUTTORE]` / `[CODICE]` |
| | `listener_id` / `talker_id` | `"01"` / `"WI"` | ASCII (2 B) | `config/default_config.json:L7-L8` | `[PRODUTTORE]` / `[CODICE]` |
| | `CU_STEP_SECONDS` / `CU_MIN..MAX_STEPS` | `0.2` / `1..59999` | s / step | `ft702lt_direct_protocol.py:L156-L160` | `[PRODUTTORE]` |
| | `MAX_DIRECT_FRAME_BYTES` / `RX_BUFFER` | `128` / `512` | byte | `ft702lt_direct_protocol.py:L162-L163` | `[IPOTESI PROGETTUALE]` |
| | `read_chunk_bytes` | `64` | byte | `direct_rs485_source.py:L78` | `[IPOTESI PROGETTUALE]` |
| | `read_timeout_s` / `sensor_timeout_s` | `min(0.1, max(0.02, T/4))` / `max(2.0, 3T)` | s | `direct_rs485_source.py:L96-L105` | `[IPOTESI PROGETTUALE]` |
| | Finestra `CUD` accensione | `3.5` (`< 4.0` A4206-4-EN) | s | `cu_setup_verifier.py:L318-L383` | `[PRODUTTORE]` / `[CODICE]` |
| **Validazione** | `WIND_SPEED_MIN..MAX_MPS` | `0.0 .. 50.0` | m/s | `data_validation.py:L11-L12` | `[PRODUTTORE]` (variante std) |
| | `WIND_DIR_MIN..MAX_DEG` | `0 .. 359` | ° | `data_validation.py:L13-L14` | `[PRODUTTORE]` |
| | `calm_speed_threshold_mps` | `0.0` | m/s | `config/default_config.json:L15` | `[IPOTESI PROGETTUALE]` |
| | `direction_offset_deg` | `0.0` (range `0.0..359.9`) | ° | `config/default_config.json:L13` | `[IPOTESI PROGETTUALE]` |
| | `direction_reference` | `"TRUE_NORTH_VERIFIED"` | enum | `config/default_config.json:L14` | `[IPOTESI PROGETTUALE]` |
| **Acquisizione / RAM** | `stale_timeout_s` | `2.0` | s | `config/default_config.json:L16` | `[IPOTESI PROGETTUALE]` |
| | `degraded_error_threshold` | `3` | campioni | `config/default_config.json:L17` | `[IPOTESI PROGETTUALE]` |
| | `sample_queue_maxsize` | `2048` | eventi | `config/default_config.json:L18` | `[IPOTESI PROGETTUALE]` |
| | `live_buffer_max_samples` / `max_seconds` | `12000` / `600.0` | camp. / s | `config/default_config.json:L19-L20` | `[IPOTESI PROGETTUALE]` |
| | Finestra rate / jitter | `100` / `200` | campioni | `acquisition_controller.py:L82-L83` | `[IPOTESI PROGETTUALE]` |
| **Grafico Unificato** | `refresh_rate_hz` | `15` (`66 ms`) | Hz | `config/default_config.json:L23` | `[IPOTESI PROGETTUALE]` |
| | `default_plot_window_s` / presets | `60` (`30,60,120,300,600`) | s | `config/default_config.json:L24` | `[IPOTESI PROGETTUALE]` |
| | `default_max_speed_mps` / autoscale | `20.0` / `False` | m/s / bool | `config/default_config.json:L25-L26` | `[IPOTESI PROGETTUALE]` |
| | `AUTO_SCALE_MIN / HEADROOM / SHRINK / HOLD` | `5.0` / `1.10` / `0.78` / `15` | m/s / ratio / tick | `wind_speed_plot.py:L51-L54` | `[IPOTESI PROGETTUALE]` |
| | `max_points` decimazione plot | `2000` | punti | `wind_speed_plot.py:L91` | `[IPOTESI PROGETTUALE]` |
| **Bussola (Visivo)** | `tau_signal_s` | `0.800` | s | `wind_compass.py:L796` | `[IPOTESI PROGETTUALE]` / `[TEST SINTETICI]` |
| | `coherence_low` / `coherence_high` | `0.25` / `0.35` | adim. `[0,1]` | `wind_compass.py:L73-L74` | `[IPOTESI PROGETTUALE]` |
| | `prolonged_gap_reset_s` / `calm_reset_s` | `5.0` / `3.0` | s | `wind_compass.py:L75-L76` | `[IPOTESI PROGETTUALE]` |
| | `damping_tau_s` (`tau_graphical`) | `0.250` | s | `wind_compass.py:L268` | `[IPOTESI PROGETTUALE]` / `[TEST SINTETICI]` |
| | `damping_epsilon_deg` | `0.25` | ° | `wind_compass.py:L269` | `[IPOTESI PROGETTUALE]` |
| | `max_angular_speed_deg_s` | `240.0` | °/s | `wind_compass.py:L270` | `[IPOTESI PROGETTUALE]` / `[TEST SINTETICI]` |
| | `_anim_timer` | `16` (`Qt.PreciseTimer`) | ms | `wind_compass.py:L273-L274` | `[CODICE]` |
| | `_calm_reappear_min_valid_samples` | `2` | campioni | `wind_compass.py:L261` | `[IPOTESI PROGETTUALE]` |

---

## 4. Inventario delle Fonti Disponibili

| Tipo | Fonte | Stato / Copertura | Classificazione |
|---|---|---|---|
| **Manuale costruttore** | FT Technologies *FT702LT Flat Front Wind Sensor Manual — Digital RS485*, doc. **A4206-4-EN** (Luglio 2017) | Riassunto in `docs/FT702LT_SENSOR_STUDY.md`, `FT702LT_PROTOCOL_REPORT.md`, `FT702LT_PROTOCOL_COMPLIANCE.md`, `FT702LT_OPERATING_MODES.md`. **PDF originale non archiviato nel repo**; revisione firmware/hardware dell'unità fisica non ancora verificata. | `[PRODUTTORE]` / `[NON DISPONIBILE]` (certificato taratura specifico) |
| **Documentazione interna corrente** | `docs/FINAL_SYSTEM_STATE.md`, `ARCHITECTURE.md`, `SCIENTIFIC_ALGORITHMS.md`, `WIRING.md`, `USER_GUIDE.md`, `TEST_REPORT.md`, `V14_PROGRESS.md`, `CHANGELOG.md` | Sincronizzati con baseline V1.4 CU-Only (`152/152` test). | `[CODICE]` |
| **Audit tecnici correnti (`docs/audit/`)** | `WIND_COMPASS_VALIDATION.md`, `COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md`, `COMPASS_RENDERING_OPTIMIZATION.md`, `FINAL_REPOSITORY_CLEANUP.md`, `FINAL_CU_ONLY_SIMPLIFICATION.md`, `CU_WINDOW_GUI_REFINEMENT.md`, `FINAL_DAQ_SIMPLIFICATION.md`, `BUFFER_ARCHITECTURE_AUDIT.md`, `GUI_TECHNOLOGY_AUDIT.md`, `MULTITHREADING_EVALUATION.md`, `RENDERING_EVALUATION.md` | Copertura completa ingegneria software, GUI, concorrenza e rendering bussola. | `[CODICE]` / `[TEST SINTETICI]` |
| **Test automatici & Benchmark** | `tests/` (`20` file, `152/152 PASS`, mock in `tests/helpers/mock_rs485.py`); `benchmarks/v14_benchmark_and_soak.py` + `benchmarks/results/v14_monitoring_soak_600s.json` | Verificano correttezza software, integrità protocollo, stabilità RAM/CPU (`600 s` @ `5 Hz`, `0,92%` CPU tot, `0` drop). | `[TEST SINTETICI]` |
| **Evidenze fisiche reali** | 1) Prima sessione CU su `COM4` (DSD TECH FTDI, `19200 8N1`): `987/987` frame validi, `0` errori, ultimo frame `$WIMWV,266,R,000.0,M,A*3C`. 2) Osservazione qualitativa utente a 60 FPS di oscillazioni e occasionali rotazioni complete su variazioni repentine. | **Nessun dataset grezzo registrato su file**, nessuna prova con flusso calibrato/noto o anemometro di riferimento. | `[MISURA FISICA]` (parziale/qualitativa) |
| **Storico Git preservato** | Tag `v1.2.1-pre-v1.3-baseline` (`eacc2c9`) e `v1.3.1-pre-v1.4-baseline` (`0c7e30f`) | Contengono gli algoritmi statistici lineari/circolari/Welford e la Lookup Table rimossi in V1.4 (non più presenti nel runtime). | `[CODICE]` (archiviato) |
| **Letteratura metrologica / scientifica** | JCGM 100:2008 (GUM), JCGM 200:2012 (VIM), WMO-No. 8 (CIMO Guide), Mardia & Jupp (*Directional Statistics*), Yamartino (1984), articoli *Acu-Res®* | **Non ancora formalmente integrati o citati con derivazioni analitiche nel progetto.** | `[RICERCA SCIENTIFICA]` |

---

## 5. Stato delle Strutture Metrologiche (Audit Preliminare)

*(Nota: la presenza o assenza è fotografata sullo stato attuale senza assumere che le strutture assenti debbano essere aggiunte al software operativo.)*

| # | Struttura Metrologica | Stato nel Runtime V1.4 | Evidenza Puntuale nel Codice / Docs |
|---|---|---|---|
| 1 | **Misurando e modello di misura** | **PARZIALE (solo descrittivo)** | Definito qualitativamente in `docs/FT702LT_SENSOR_STUDY.md` (vettore vento orizzontale $(v, \theta)$ in cavità risonante); **assente** un modello matematico esplicito $Y = f(X_1,\dots,X_N)$ con grandezze d'influenza (tilt, temperatura/riscaldatore, distorsione flusso, offset). |
| 2 | **Accuratezza e precisione** | **ASSENTE nel runtime** (solo citata da datasheet) | Citata da `[PRODUTTORE]` in `FT702LT_SENSOR_STUDY.md` (`±0.5 m/s` per `0–15 m/s`, `±4%` `>15 m/s`; `±2°` entro `±10°` dal datum, `±4°` altrove). Non modellata né propagata nel codice. |
| 3 | **Risoluzione e sensibilità** | **PARZIALE** | Risoluzione digitale coerente con formato ASCII (`0.1 m/s`, `1°` in `ft702lt_direct_protocol.py`); sensibilità fisica ($\partial \Delta\phi / \partial v$) non nota né modellata numericamente (`[NON DISPONIBILE]`). |
| 4 | **Ripetibilità e riproducibilità** | **ASSENTE** | Nessun protocollo sperimentale eseguito né metrica calcolata in condizioni di ripetibilità/riproducibilità. |
| 5 | **Errori sistematici e casuali** | **PARZIALE** | Solo correzione manuale di un bias costante di allineamento (`apply_direction_offset`, `data_validation.py:L28-L36`). Nessuna separazione o stima di bias velocità, isteresi aerodinamica, rumore casuale o deriva. |
| 6 | **Media, varianza e deviazione standard** | **ASSENTE nel runtime** | Rimosse con il DAQ statistico in V1.4 (archiviate in tag `v1.3.1-pre-v1.4-baseline`); presenti solo media/max del *jitter temporale* in `acquisition_controller.py:L258-L263`. |
| 7 | **Distribuzioni statistiche** | **ASSENTE** | Nessuna stima di distribuzione empirica (es. Weibull/Rayleigh per velocità, von Mises / wrapped normal per direzione, test di normalità/uniformità). |
| 8 | **Correlazione temporale dei campioni** | **ASSENTE** | Nessuna funzione di autocorrelazione (ACF), tempo integrale di turbolenza o analisi del filtro interno `FL` del sensore (campioni a `5 Hz` sono molto probabilmente autocorrelati!). |
| 9 | **Incertezza di Tipo A e Tipo B** | **ASSENTE** | Nessun calcolo di $u_A = s/\sqrt{n_{\text{eff}}}$ né di $u_B$ da accuratezza/risoluzione costruttore (`±0.5 m/s`, `±4°`, quantizzazione `0.1 m/s` / `1°`) né incertezza composta $u_c$ o estesa $U = k\,u_c$. |
| 10 | **Propagazione dell'incertezza** | **ASSENTE** | Nessuna propagazione da $(v, \theta)$ a componenti $(u, v)$ o viceversa, né propagazione dell'incertezza di velocità sulla direzione a bassi regimi ($\sigma_\theta \propto \sigma_v / v$), né propagazione dell'incertezza di $\theta_{\text{off}}$. |
| 11 | **Statistica circolare e vettoriale** | **PARZIALE (solo visivo)** | Presente `CircularDirectionFilter` (`wind_compass.py:L53-L232`) con vettore medio esponenziale unitario e lunghezza risultante $R$, ma **confinato alla sola lancetta** (non usato come stimatore metrologico; assenti deviazione circolare $\sqrt{-2\ln R}$, test di Rayleigh, media vettoriale pesata per velocità). |
| 12 | **Risposta statica e dinamica** | **ASSENTE (solo filtro GUI analizzato)** | Risposta statica/dinamica del trasduttore FT702LT (costante di distanza, tempo di salita, funzione di trasferimento del filtro interno `FL`) **`[NON DISPONIBILE]`**; caratterizzata solo la dinamica dei filtri visivi GUI (`τ_signal = 800 ms`, `τ_graphical = 250 ms`). |
| 13 | **Campionamento e aliasing** | **PARZIALE** | Cadenza nominale nota (`f_s ≤ 5 Hz`, Nyquist `2.5 Hz`) e frequenza effettiva misurata (`acquisition_controller.py:L468-L474`), ma **assente** verifica del filtro anti-aliasing interno (`FL`) rispetto a $f_s/2$ e della banda delle fluttuazioni turbolente reali. |
| 14 | **Filtraggio e distorsione** | **PARZIALE** | Quantificati ritardo $t_{90\%}$ ed escursione dei filtri visivi su segnali sintetici (`COMPASS_RENDERING_OPTIMIZATION.md`), ma **assente** l'analisi formale della distorsione di fase/ampiezza in frequenza ($H(j\omega)$) e dell'interazione in cascata tra filtro interno `FL` del sensore e `CircularDirectionFilter`. |
| 15 | **Taratura e riferibilità metrologica** | **ASSENTE** | Dichiarata taratura individuale di fabbrica in galleria del vento `[PRODUTTORE]`, ma certificato di taratura, data, scadenza, catena di riferibilità e verifica in laboratorio sono **`[NON DISPONIBILE]`**. |
| 16 | **Metodologia sperimentale** | **PARZIALE (solo bozza qualitativa)** | Presente una procedura preliminare passiva `COM4` da `30 s` (`COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md` §8), ma **assente** un piano sperimentale metrologico completo (campione minimo, stazionarietà, strumento campione di riferimento, condizioni ambientali controllate, criteri di accettazione). |

---

## 6. Matrice delle Evidenze

| Ambito | `[PRODUTTORE]` | `[CODICE]` | `[TEST SINTETICI]` | `[MISURA FISICA]` | `[IPOTESI PROGETTUALE]` | `[NON DISPONIBILE]` / `[RICERCA SCIENTIFICA]` |
|---|---|---|---|---|---|---|
| **Trasduttore Acu-Res®** | Cavità risonante, `0–50 m/s` (`±0.5 m/s`/`±4%`), `0–359°` (`±2°`/`±4°`), `24 V DC`, riscaldatore `99 W` | Validazione `[0, 50] m/s`, `[0, 359]°` | Range check in `test_data_validation.py` | Unità reale alimentata e attiva su `COM4` | Fondo scala assunto `50 m/s` | Modello fisico esatto, certificato taratura, build `SV`, stato `FL`/`UC`/`HT`/`CF` |
| **Protocollo RS485 / NMEA** | `8N1`, `9600/19200` baud, `$WIMWV`/`$WI,WVP=`, XOR-8, `CUE` passo `0.2 s`, `CUD < 4 s` | Parser rigorosi, framing `512 B`, rigetto `NON_ASCII` | `152/152` PASS, `test_direct_rs485_integration.py`, `test_v14_cu_setup_and_startup.py` | `987/987` frame `$WIMWV` validi su `COM4`, `0` errori XOR/timeout (`$WIMWV,266,R,000.0,M,A*3C`) | Timeout seriale `max(2 s, 3T)`, chunk `64 B` | Verifica fisica `CUD < 4 s` / `CUE` su power-cycle reale `24 V DC`, latenza USB-FTDI |
| **Timestamp & Acquisizione** | Passo nominale CU `0.2 s` (`5 Hz`) | `time.monotonic_ns()` PC, `queue(2048)`, `RingBuffer(12000 / 600 s)` | Soak `600 s` @ `5 Hz`: `3000/3000` campioni, `0` drop, `0,92%` CPU tot | Cadenza reale non ancora loggata su serie lunga | Latenza USB-OS trascurabile rispetto a `200 ms` | Deriva clock sensore vs PC, distribuzione statistica jitter reale su `COM4` |
| **Calma & Validità Direzionale** | Nessuna inerzia meccanica (stato solido); direzione indeterminata a `v = 0` | `calm_speed_threshold_mps = 0.0 m/s`; `direction = NaN` in Ring Buffer durante `CALMA` | Verificato su `$WIMWV,266,R,000.0,M,A*3C` e scenari `S6`/`S7` | Osservato `0.0 m/s` con `266°` su `COM4`; oscillazioni/rotazioni qualitative a vento debole | Soglia `0.0 m/s` conservativa; isteresi grafica `2` campioni solo su lancetta | Soglia fisica/metrologica di significatività direzionale in funzione di $\sigma_v / v$ e WMO |
| **Filtro Circolare & Coerenza `R`** | Non presente nel manuale (elaborazione GUI) | `CircularDirectionFilter` (`τ=800 ms`, `R_low=0.25`, `R_high=0.35`, no renorm, `O(1)`) | Opposte `-100%` (`0°`), disperse `-96%`, `±5..45°` `-84..87%`, `360°` preservata (`R_min=0.76`) | **Non ancora validato visivamente/quantitativamente sul sensore reale** | Media unitaria (non speed-weighted), soglie `0.25/0.35`, `τ=800 ms`, cap `240°/s` | Funzione di trasferimento circolare, confronto media unitaria vs speed-weighted, taratura `τ` su dati reali |
| **Rendering GUI & 60 FPS** | N/A | `WindSpeedPlotWidget` (`15 Hz`, `NaN` wrap), `CompassDialCanvas` (`16 ms` `PreciseTimer`, `QPixmap`, P1–P4) | `~62,5 FPS`, `pacing 16.0 ± 1.2 ms`, `0` resize, `0` rebuild `QPixmap`, `0` repaint calma | Miglioramento qualitativo osservato a 60 FPS; accettazione finale `PENDING` | Decimazione plot basata su min/max velocità (`> 2000` punti) | Verifica accettazione visiva fisica su `COM4` con vento reale |
| **Incertezza & Statistica Metrologica** | Accuratezza dichiarata in galleria del vento | **Assente dal runtime** | Non applicabile (nessun modulo nel runtime) | **Nessuna misura di riferimento / ripetibilità disponibile** | Scelta V1.4: monitoraggio live senza DAQ statistico | Modello GUM completo (Tipo A/B, $n_{\text{eff}}$ con autocorrelazione, incertezza circolare) |

---

## 7. Lacune Teoriche e Sperimentali

### 7.1 Lacune Teoriche `[RICERCA SCIENTIFICA]`
1. **Assenza del modello di misura formale (VIM/GUM):** non sono definiti equazione del misurando, grandezze d'influenza (inclinazione/tilt, interferenza aerodinamica del supporto, gradiente termico del riscaldatore, allineamento datum) e budget d'incertezza (Tipo A + Tipo B).
2. **Validità direzionale a bassa velocità ($v \to 0$):** il sistema separa `CALMA` solo a $v = 0.0\text{ m/s}$, mentre l'accuratezza dichiarata in velocità è `±0.5 m/s`. Per $0 < v \lesssim 0.5\text{ m/s}$, il rapporto segnale/rumore direzionale è intrinsecamente basso e la varianza angolare diverge ($\sigma_\theta \approx \sigma_v / v$).
3. **Analisi analitica del filtro circolare in cascata:** manca la caratterizzazione formale della risposta in frequenza della cascata `Filtro interno FL (FT702LT)` → `CircularDirectionFilter (τ_signal = 800 ms)` → `Smorzamento grafico (τ_graphical = 250 ms, cap 240°/s)` e del criterio di coerenza $R$ rispetto alla statistica direzionale (distribuzione di von Mises, test di Rayleigh, media vettoriale pesata per velocità vs unitaria).
4. **Campionamento, autocorrelazione e gradi di libertà effettivi:** manca l'analisi della banda di Nyquist (`2.5 Hz` a `5 Hz`), del rischio di aliasing di turbolenza ad alta frequenza e dell'autocorrelazione seriale tra campioni consecutivi (essenziale per qualsiasi stima di incertezza di Tipo A: $n_{\text{eff}} < n$).
5. **Distorsione da decimazione asimmetrica sul grafico direzione:** oltre `2.000` punti visibili (`> 400 s` a `5 Hz`), `downsample_peak_preserving()` seleziona i campioni esclusivamente sui min/max della velocità, potendo omettere picchi angolari locali sul grafico direzione.

### 7.2 Lacune Sperimentali `[NON DISPONIBILE]`
1. **Identità e stato interno dell'unità fisica FT702LT:** non sono ancora stati rilevati modello esatto/fondo scala (`50` vs `75`/`90 m/s`), seriale (`SN`), firmware/build (`SV`), baud/formato nativo, stato del filtro interno (`FL`), command delay (`DL`), offset interno (`CF`), tabella utente (`UC`) e set-point riscaldatore (`HT`).
2. **Assenza di dataset fisici registrati in condizioni controllate:** nessuna acquisizione quantitativa reale su `COM4` nei tre regimi base (aria ferma, flusso stazionario controllato $v \ge 1\text{ m/s}$, transitorio/rotazione direzionale) con calcolo di $R$, $\Delta\theta$, percentuale `0.0 ↔ 0.1 m/s` e distribuzione del jitter temporale reale.
3. **Assenza di verifica fisica `CUD < 4 s` / `CUE` su power-cycle `24 V DC` e di accettazione visiva fisica** della bussola post-`CircularDirectionFilter`.
4. **Assenza di confronto con strumento di riferimento / galleria del vento** per caratterizzazione sperimentale di accuratezza, ripetibilità e risposta dinamica.

---

## 8. Questioni Scientifiche da Approfondire nella Ricerca Successiva `[RICERCA SCIENTIFICA]`

1. **Fisica della trasduzione *Acu-Res®*:** modellazione analitica dello sfasamento in cavità acustica risonante in presenza di flusso 2D, sensibilità residua a gradienti termici (riscaldatore interno attivo) e limiti fisici a $v \to 0$.
2. **Modello metrologico GUM per anemometria ultrasonica 2D:** formulazione completa del budget d'incertezza di Tipo A (con correzione per autocorrelazione temporale) e Tipo B (accuratezza dichiarata `±0.5 m/s` / `±4%`, `±2°`/`±4°`, risoluzione `0.1 m/s` / `1°`, incertezza di allineamento al Nord geografico).
3. **Significatività fisica della direzione in regime di vento debole:** determinazione rigorosa (via propagazione dell'incertezza e standard WMO-No. 8) dell'intervallo di velocità in cui la direzione misurata è statisticamente indistinguibile dal rumore e confronto tra soglia di calma metrologica vs soglia di validità direzionale.
4. **Statistica circolare e filtraggio direzionale ottimale:** confronto teorico tra media vettoriale unitaria (attuale `CircularDirectionFilter`), media vettoriale pesata sulla velocità ($\sum v_i e^{j\theta_i}$), stimatore di Yamartino e criterio di Rayleigh per la coerenza $R$ (derivazione teorica delle soglie $R_{\text{low}}/R_{\text{high}}$ e di $\tau_{\text{signal}}$).
5. **Dinamica di misura, filtraggio interno `FL` e aliasing:** analisi della risposta dinamica dell'FT702LT, del ruolo del filtro interno `FL` come anti-aliasing a $f_s = 5\text{ Hz}$ e del compromesso stabilità/ritardo nella visualizzazione real-time.
6. **Progettazione di un protocollo sperimentale di laboratorio universitario:** definizione di prove ripetibili e metrologicamente fondate eseguibili con l'attrezzatura disponibile (verifica rumore di fondo in camera chiusa, test con flusso controllato, prova di rotazione su piattaforma graduata per linearità/isteresi angolare e validazione offset).

---

## 9. Limiti Attuali del Sistema

1. **Nessuna persistenza delle misure (`RAM-only`, max `600 s` / `12.000` campioni):** scelta deliberata della V1.4 University Edition; rende tuttavia necessario un protocollo esterno o mirato se si vogliono salvare dataset sperimentali per analisi metrologica offline.
2. **Nessun modulo di analisi statistica o stima dell'incertezza nel runtime:** l'applicazione è uno strumento di acquisizione e monitoraggio istantaneo, non di elaborazione metrologica.
3. **Timestamp di ricezione PC (non hardware del sensore):** precisione temporale limitata dalla latenza di bufferizzazione del convertitore USB-RS485 (FTDI) e dallo scheduler Windows.
4. **Dipendenza dai parametri interni sconosciuti del sensore:** in modalità `CU-Only` l'applicazione non interroga `FL?`, `CF?`, `UC?`, `HT?`, `DL?`; eventuali configurazioni preesistenti sul trasduttore (es. filtro interno già attivo o offset `CF != 0`) si sommano in modo non visibile all'elaborazione software.
5. **Validazione fisica incompleta:** il superamento di `152/152` test Pytest e del soak test `600 s` dimostra affidabilità **software**, **non** validazione metrologica o fisica del sistema completo.

---

## 10. Riferimenti Puntuali al Codice (Baseline V1.4 Invariata)

| Componente | File | Simboli e Righe Esatte |
|---|---|---|
| Entry point & flusso avvio | `gui_python/main.py` | `parse_args` (`L41`), `main` (`L100-L110`) |
| Configurazione & parametri | `config/default_config.json`, `gui_python/core/config.py` | `SerialConfig` (`L15-L21`), `AcquisitionConfig` (`L25-L33`), `GuiConfig` (`L37-L42`), `AppConfig` (`L51-L79`) |
| Modelli & qualità | `gui_python/core/models.py` | `QualityCode`, `ConnectionState`, `WindSample`, `DiagnosticsSnapshot`, `RevisionSnapshot` |
| Orologio monotono/UTC | `gui_python/core/clock.py` | `SystemClock` (`L21-L28`), `ManualClock` (`L31-L63`), `format_utc_iso` (`L66-L69`) |
| Protocollo RS485, XOR, MWV/WVP, CUE/CUD, Framing | `gui_python/communication/ft702lt_direct_protocol.py` | `compute_xor_checksum` (`L33-L38`), `parse_ft702lt_wvp_frame` (`L81-L153`), `interval_seconds_to_cu_steps` (`L171-L187`), `build_ft702lt_cue_command` (`L195-L207`), `build_ft702lt_cud_command` (`L210-L224`), `parse_nmea_mwv_frame` (`L268-L608`), `FT702LTStreamFramingBuffer` (`L675-L891`) |
| Verifica iniziale CU | `gui_python/communication/cu_setup_verifier.py` | `FT702LTCUSetupVerifier` (`L73-L570`), `_run_cud_powerup_window` (`L318-L383`), `auto_verify_or_configure_cu` (`L436-L570`) |
| Worker seriale CU | `gui_python/communication/direct_rs485_source.py` | `DirectRS485DataSource` (`L45-L517`), `_run` (`L213-L508`) |
| Validazione fisica, calma, offset | `gui_python/analysis/data_validation.py` | `apply_direction_offset` (`L28-L36`), `validate_wind_speed` (`L39-L46`), `validate_wind_direction` (`L49-L60`), `build_validated_sample` (`L63-L219`) |
| Ring Buffer NumPy & decimazione | `gui_python/acquisition/acquisition_buffer.py` | `AcquisitionBuffer` (`L25-L277`), `append` (`L77-L117`), `get_plot_data` (`L152-L192`), `downsample_peak_preserving` (`L195-L252`), `break_direction_wraps` (`L255-L277`) |
| Controller, rate, jitter, stale | `gui_python/acquisition/acquisition_controller.py` | `get_diagnostics` (`L236-L296`), `_handle_sample_event` (`L323-L379`), `_compute_rate_locked` (`L468-L474`) |
| Stato thread-safe | `gui_python/core/application_state.py` | `ApplicationState` (`L16-L129`), `record_sample` (`L79-L83`) |
| Grafico unificato (vel + dir) | `gui_python/gui/widgets/wind_speed_plot.py` | `WindSpeedPlotWidget` (`L57-L653`), `update_from_buffer` (`L433-L504`), `_apply_live_x_range` (`L519-L539`), `_update_autoscale_with_hysteresis` (`L560-L578`) |
| Bussola, filtro circolare `R`, 60 FPS | `gui_python/gui/widgets/wind_compass.py` | `direction_to_cardinal_it` (`L39-L44`), `shortest_angular_delta` (`L47-L49`), `CircularDirectionFilter` (`L53-L232`), `CompassDialCanvas` (`L235-L782`), `step_damping` (`L403-L460`), `set_reading` (`L465-L599`), `paintEvent` (`L720-L782`), `WindCompassWidget.update_state` (`L991-L1203`) |
| Finestra principale & KPI | `gui_python/gui/main_window.py` | `_refresh_ui` (`L894-L966`), `_update_kpi_strip` (`L975-L1003`) |

---

## Gate Conclusivo

- **SOFTWARE BASELINE AUDITED**
- **MATHEMATICAL STRUCTURES INVENTORIED**
- **METROLOGICAL GAPS IDENTIFIED**
- **SCIENTIFIC EVIDENCE CLASSIFIED**
- **SOURCE CODE UNCHANGED**
- **SCIENTIFIC RESEARCH READY**
- **THEORETICAL MODELING PENDING**
- **IMPLEMENTATION REVISION NOT AUTHORIZED**
