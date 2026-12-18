# Studio Scientifico del Sensore FT Technologies FT702LT

> **Versione sistema:** FT702LT V1.4 — *Real-Time Wind Monitoring* (architettura CU-only)  
> **Documento di riferimento primario:** *FT702LT Turbine Control Wind Sensor — User Handbook*, codice **A4781, Issue 4** (Agosto 2005)  
> **Documento complementare (solo caratteristiche compatibili):** *FT702LT Flat Front Wind Sensor Manual — Digital RS485*, codice **A4206-4-EN** (Luglio 2017)  
> **Stato verifiche sperimentali fisiche:** Evidenza preliminare positiva in CU su `COM4` (DSD TECH FTDI, `19200 8N1`, `987/987` campioni validi, ultimo frame `$WIMWV,266,R,000.0,M,A*3C`); accettazione fisica bussola con vento `> 0 m/s` e verifica fisica `CUD`/`CUE` su power-cycle reale ancora **`PENDING`**.

---

## 1. Convenzione di Tracciabilità delle Fonti

Per rigore metrologico e didattico (*Sensors and Transducers*), ogni affermazione in questo documento è esplicitamente distinta in tre categorie:

- **[SPEC — A4206-4-EN]**: specifica dichiarata dal costruttore FT Technologies nella documentazione tecnica del sensore FT702LT digitale RS485.
- **[TEORIA]**: principio fisico-ingegneristico o modello analitico di riferimento per la trasduzione e l'elaborazione dei segnali.
- **[VERIFICA SPERIMENTALE — PENDING]**: grandezza o comportamento da confermare sul trasduttore fisico disponibile in laboratorio (revisione hardware/firmware effettiva e risposta dinamica con flusso d'aria reale).

---

## 2. Principio Fisico: Risonanza Acustica (*Acu-Res®*) vs Tempo di Volo (ToF)

### 2.1 Distinzione fondamentale

**[SPEC — A4206-4-EN]** L'FT702LT **non è** un anemometro ultrasonico convenzionale a *tempo di volo* (*Time-of-Flight*, ToF). Esso impiega la tecnologia brevettata **Acu-Res® (Acoustic Resonance)** sviluppata da FT Technologies.

| Caratteristica | Anemometro a Tempo di Volo (ToF) **[TEORIA]** | FT702LT — Risonanza Acustica (*Acu-Res®*) **[SPEC + TEORIA]** |
|---|---|---|
| Grandezza fisica primaria | Differenza di tempo di transito $\Delta t$ di impulsi acustici tra coppie di trasduttori opposti | Variazione di **fase** di un'onda acustica stazionaria risonante confinata in una cavità aperta |
| Sensibilità alla velocità del suono $c$ | Dipendenza quadratica ($1/c^2$) che richiede misura/stima esplicita di $T$, $p$, $RH$ | Il circuito di controllo mantiene la cavità in risonanza adattando automaticamente la frequenza $f_r \propto c$; la stima del vento risulta intrinsecamente compensata rispetto a temperatura, pressione e umidità |
| Rapporto segnale/rumore (SNR) | Sensibile ad attenuazione da pioggia, ghiaccio, turbolenza e rumore acustico esterno | Gain di cavità elevato (**> 40 dB** di SNR superiore rispetto al ToF convenzionale **[SPEC]**) |
| Geometria | Bracci esposti con percorso acustico aperto | Corpo cilindrico compatto *flat-front* in lega di alluminio anodizzato con cavità risonante a basso profilo |

### 2.2 Modello fisico della trasduzione a risonanza acustica **[TEORIA]**

All'interno della cavità cilindrica compresa tra i due dischi paralleli del sensore (separati da un'altezza $h$):

1. Una schiera di trasduttori piezoelettrici ultrasonici eccita un'onda acustica stazionaria in cavità.
2. In assenza di vento ($\mathbf{v} = 0$), la condizione di risonanza seleziona una frequenza $f_0$ legata alla geometria della cavità e alla velocità locale del suono $c(T, p, RH)$:
   $$f_0 \propto \frac{c(T, p, RH)}{L_{\text{eff}}}$$
3. Un anello di controllo elettronico (*phase-locked / resonance-tracking loop*) aggancia continuamente la frequenza di eccitazione al picco di risonanza della cavità. Al variare di temperatura $T$, pressione atmosferica $p$ e umidità relativa $RH$, varia $c$, e il sistema ri-aggancia automaticamente $f_0$ senza richiedere un termometro esterno per correggere la misura anemometrica.
4. In presenza di un flusso d'aria orizzontale $\mathbf{v} = (v_x, v_y)$, il mezzo fluido trasporta il fronte d'onda acustico (*effetto di convezione acustica*): lungo la direzione del flusso la velocità effettiva di propagazione diviene $c + v_\parallel$, mentre in senso opposto diviene $c - v_\parallel$.
5. Ciò induce uno **sfasamento differenziale** $\Delta\phi$ tra i trasduttori ricevitori disposti ortogonalmente attorno alla cavità. In prima approssimazione per $v \ll c$:
   $$\Delta \phi_x \propto \frac{v_x}{c}, \qquad \Delta \phi_y \propto \frac{v_y}{c}$$
6. Combinando le componenti ortogonali $(v_x, v_y)$ tramite il microcontrollore interno (DSP/MCU), il sensore ricostruisce il vettore velocità in coordinate polari:
   $$v = \sqrt{v_x^2 + v_y^2}, \qquad \theta = \operatorname{atan2}(v_y, v_x) \bmod 360^\circ$$
   applicando poi eventuali mappe di calibrazione di fabbrica, tabella utente (`UC`), offset di riferimento (`CF`) e filtraggio digitale (`FL`).

---

## 3. Catena di Misura Completa

```text
Flusso d'aria v(t), theta(t)
   │
   ▼  [Trasduzione elettroacustica in cavità risonante Acu-Res®]
Sfasamento onda stazionaria (Δφ_x, Δφ_y)
   │
   ▼  [Condizionamento analogico + ADC + DSP interno FT702LT]
Componenti ortogonali → Calibrazione fabbrica / UC → Filtraggio (FL) → Polari (v, θ)
   │
   ▼  [Interfaccia RS485 half-duplex, ASCII 8N1, XOR checksum]
FT702LT (24 V DC) ──(D+/D− RS485)──► Convertitore DSD TECH USB-RS485
   │
   ▼  [Driver USB-Serial Windows → Porta COM → PySerial]
FT702LT V1.4 — Real-Time Wind Monitoring (Python, CU-Only)
   ├── Setup CU:    FT702LTCUSetupVerifier (ascolto passivo → SV? → CUD 4 s / CUE)
   └── Monitoraggio: DirectRS485DataSource → Framing → Parser MWV/WVP → Validazione → Ring Buffer → Grafico Unificato + Bussola + Diagnostica Collassabile
```

---

## 4. Specifiche Metrologiche e Prestazionali

### 4.1 Campo di misura, risoluzione e accuratezza **[SPEC — A4206-4-EN]**

| Parametro | Specifica FT702LT | Note e verifica |
|---|---|---|
| Campo velocità vento | `0 – 50 m/s` (varianti estese fino a `75` o `90 m/s` a seconda dell'ordine) | Il software DAQ valida `[0.0, 50.0] m/s` come configurazione nominale FT702LT standard; verificare il fondo scala dell'unità fisica **[VERIFICA SPERIMENTALE — PENDING]** |
| Risoluzione velocità | `0.1 m/s` | Coerente con il formato ASCII `xxx.x` sia in NMEA `MWV` sia in Polar `WVP` |
| Accuratezza velocità | `±0.5 m/s` (`0 – 15 m/s`); `±4%` (`> 15 m/s`) | In condizioni stazionarie di galleria del vento secondo procedura FT Technologies |
| Campo direzione vento | `0° – 360°` (`0..359°` discreti) | Riferita al segno di *datum* meccanico sul corpo sensore (ruotabile via `CF` o offset software GUI) |
| Risoluzione direzione | `1°` | Formato intero `000..359` |
| Accuratezza direzione | `±2°` entro `±10°` dal datum `0°`; `±4°` nel resto del campo | **[SPEC — A4206-4-EN]** |
| Soglia di avvio | Nessuna inerzia meccanica (stato solido) | A velocità prossime a zero la direzione è fisicamente indeterminata; il DAQ gestisce esplicitamente la soglia di calma (`calm_speed_threshold_mps`, default `0.0 m/s`) |

### 4.2 Calibrazione

- **[SPEC — A4206-4-EN]** Ogni unità FT702LT viene calibrata individualmente in galleria del vento presso FT Technologies prima della consegna e non richiede ricalibrazione periodica sul campo in condizioni nominali.
- È presente un meccanismo di *User Calibration Table* (famiglia comandi `UC`) che consente correzioni percentuali personalizzate per specifiche installazioni (es. distorsione aerodinamica su navicella eolica).
- **Politica applicativa V1.4 (CU-Only):** l'applicazione è dedicata esclusivamente al monitoraggio continuo e **non modifica mai** la calibrazione di fabbrica né la tabella utente (`UC`) del trasduttore.

### 4.3 Frequenza di aggiornamento, risposta temporale e filtraggio

- **[SPEC — A4206-4-EN]** La cadenza massima nominale in modalità *Continuous Update* (`CUE00001`) corrisponde a un intervallo di **0,2 s** (`5 Hz`), essendo il parametro `sssss` espresso in multipli di `0,2 s` (`00001`..`59999`, da `0,2 s` a `11999,8 s`). *(Nota: il trasduttore supporta nativamente anche una modalità polled/interrogazione descritta nel manuale A4206-4-EN, non esposta come ambiente operativo nell'applicazione V1.4 CU-only.)*
- **Filtraggio interno (`FL`)**: **[SPEC — A4781 Issue 4, §3.8.9, p. 24]** il sensore integra un filtro digitale interno **abilitato di fabbrica** (media mobile di **8 letture**, tempo di risposta **≈ 1 s**); lo stato effettivo sull'esemplare fisico rimane `UNKNOWN / NOT VERIFIED` e l'applicazione **non altera mai** i parametri del filtro interno del sensore.

---

## 5. Alimentazione Elettrica e Sistema di Riscaldamento

- **[SPEC — A4206-4-EN] Alimentazione:** `20 – 30 V DC` (**24 V DC nominale**).
- **[SPEC — A4206-4-EN] Riscaldatore integrato (*LT = Low Temperature*):**
  - 3 elementi riscaldanti termostatati distribuiti sul corpo (*all-body heating*: 1 superiore, 2 inferiori) per prevenire formazione di ghiaccio e condensa nella cavità acustica.
  - Set-point programmabile via `HT` nell'intervallo `0 °C – 55 °C`, con limite di corrente e soglia di sottotensione configurabili.
  - Assorbimento fino a **99 W** (~`4,1 A` a `24 V DC`) al massimo regime di riscaldamento; in assenza di riscaldamento attivo l'assorbimento è trascurabile (decine di mA).
- **Avvertenza di laboratorio [TEORIA + SICUREZZA]:** in laboratorio universitario dimensionare l'alimentatore 24 V DC in modo adeguato al possibile assorbimento del riscaldatore integrato. L'applicazione V1.4 CU-only **non invia mai** comandi di scrittura sul riscaldatore (`HT`).

---

## 6. Strato Fisico RS485 e Conversione USB-RS485 (DSD TECH)

- **[SPEC — A4206-4-EN] Bus:** RS485 half-duplex differenziale (coppia `D+`/`D−`, o `A`/`B` a seconda della convenzione del convertitore, più riferimento `GND`).
- **[TEORIA] Vantaggi del differenziale RS485:** elevata reiezione al rumore di modo comune (CMRR), cablaggi lunghi in ambienti industriali o su torri anemometriche, resistenza di terminazione nominale `120 Ω` su tratte lunghe.
- **Conversione verso PC:**
  - Architettura V1.4: `FT702LT → DSD TECH USB-RS485 → Porta COM Windows → PySerial`.
  - Il convertitore DSD TECH gestisce automaticamente la direzione half-duplex (abilitazione driver TX / ricevitore RX) a livello hardware.
  - Il parametro `DL` (*Command Delay*, passo `50 ms`) del sensore garantisce che l'FT702LT attenda il completamento della commutazione TX→RX del transceiver RS485 prima di iniziare a rispondere.
- **Formato seriale [SPEC — A4206-4-EN]:** ASCII, `8` bit dati, nessuna parità (`N`), `1` bit di stop (`8N1`), nessun controllo di flusso hardware/software; baud rate tipici `9600` o `19200` bps (configurabile via `BR`, effettivo dopo riavvio o `RSU`).

---

## 7. Revisione Hardware/Firmware e Verifiche Aperte

| Elemento | Stato | Azione richiesta in laboratorio |
|---|---|---|
| Modello esatto e fondo scala | `PENDING` | Leggere etichetta fisica dell'unità FT702LT in laboratorio |
| Revisione firmware / Build | `PENDING` | Osservare risposta tecnica `SV?` durante la fase di verifica setup |
| Baud rate e formato attivo (`MWV` / `WVP`) | `PRELIMINARY OK (COM4)` | Verificato `19200 8N1` NMEA `$WIMWV,266,R,000.0,M,A*3C`; confermare stabilità con vento reale `> 0 m/s` |
| Verifica `CUD`/`CUE` su power-cycle `24 V DC` | `PENDING` | Confermare in laboratorio la sequenza di accensione nella finestra `< 4 s` |
| Accettazione fisica bussola (Gate 1) | `PENDING` | Verificare risposta direzionale con flusso d'aria reale `> 0 m/s` e smorzamento circolare |

---

## 8. Riferimenti Incrociati

- Sintassi e meccanica del protocollo: [FT702LT_PROTOCOL_REPORT.md](FT702LT_PROTOCOL_REPORT.md)
- Audit di conformità del parser software: [FT702LT_PROTOCOL_COMPLIANCE.md](FT702LT_PROTOCOL_COMPLIANCE.md)
- Funzionamento Continuous Update e procedura 4 secondi: [FT702LT_OPERATING_MODES.md](FT702LT_OPERATING_MODES.md)
- Cablaggio DSD TECH e alimentazione 24 V DC: [WIRING.md](WIRING.md)
