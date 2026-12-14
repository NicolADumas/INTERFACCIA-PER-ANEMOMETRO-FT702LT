# FT702LT Direct USB-RS485 — Specifica del Protocollo

**Versione applicazione:** V1.2.1 + Direct RS485 Integration  
**Riferimento costruttore:** FT Technologies FT702LT Digital RS485 Manual (`A4206-4-EN`, luglio 2017)  
**Moduli implementativi:**
- [ft702lt_direct_protocol.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/ft702lt_direct_protocol.py)
- [direct_rs485_source.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/direct_rs485_source.py)

---

## 1. Separazione architetturale dei protocolli

Il sistema mantiene rigorosamente separati:
1. **Protocollo Arduino-PC CSV a 5 colonne** ([serial_protocol.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/serial_protocol.py)): utilizzato da `SerialDataSource` (`DataSourceType.HARDWARE`) e `SimulatedDataSource` (`DataSourceType.SIMULATION`).
2. **Protocollo nativo FT702LT su bus RS485 diretto** ([ft702lt_direct_protocol.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/communication/ft702lt_direct_protocol.py)): utilizzato da `DirectRS485DataSource` (`DataSourceType.DIRECT_RS485`) tramite convertitore USB-RS485 (es. DSD TECH), senza Arduino, senza LabVIEW e senza TCP/IP.

I due moduli condividono esclusivamente le primitive pure di checksum XOR (`compute_xor_checksum`, `format_xor_checksum`), il parser Polar WVP (`parse_ft702lt_wvp_frame`) e i limiti fisici di validazione (`data_validation.py`).

---

## 2. Parametri seriali RS485

| Parametro | Valore predefinito | Opzioni supportate | Note |
|---|---|---|---|
| Baud rate | **`19200`** | `9600`, `19200`, `38400` | Il baud rate interno del sensore NON viene mai modificato automaticamente |
| Data bits | `8` | `8` | `serial.EIGHTBITS` |
| Parità | `None` | `None` | `serial.PARITY_NONE` |
| Stop bits | `1` | `1` | `serial.STOPBITS_ONE` |
| Flow control | `None` | `None` | `xonxoff=False`, `rtscts=False`, `dsrdtr=False` |
| Codifica | ASCII stretto (`0x20..0x7E` + `\r\n`) | ASCII stretto | Vietato `errors="ignore"`; byte non-ASCII generano errore `NON_ASCII` |
| Terminazione | `CR/LF` (`\r\n`) | `\r\n` o `\n` | Risincronizzazione automatica anche su frame concatenati `$...$...` |
| Timeout di lettura PySerial | Derivato da `interval_s` (`<= 0.1 s`) | Configurabile | Mantiene reattiva la chiusura `stop()` senza bloccare il thread GUI |
| Timeout silenzio sensore | `max(2.0 s, 3 × interval_s)` | Configurabile | Genera campione diagnostico `QualityCode.TIMEOUT` con campi numerici `None` |

---

## 3. Continuous Update (CU) — Comandi `CUE` e `CUD`

Secondo il manuale FT702LT (`A4206-4-EN`) e il comportamento funzionale del Block Diagram LabVIEW di riferimento:

### 3.1 Attivazione Continuous Update (`CUE`)
```text
$<listener_id>,CUE<sssss>*<cs>\r\n
```
- `listener_id`: 2 caratteri ASCII (predefinito `"01"`; wildcard `"//"` vietato in acquisizione ordinaria).
- `sssss`: intero a 5 cifre con zero-padding, espresso in **multipli di `0,2 s`** (`00001` .. `59999`):
  - `steps = round(interval_s / 0.2)`
  - Minimo: `00001` = `0,2 s` (`5,0 Hz` nominale).
  - Esempio `1,0 s`: `00005` (`1,0 Hz`).
  - Esempio `10,0 s`: `00050` (`0,1 Hz`, come esempio manuale `$01,CUE00050*//\r\n`).
  - Massimo: `59999` = `11.999,8 s`.
- `cs`: checksum XOR esadecimale a 2 cifre calcolato su tutti i caratteri tra `$` e `*` (impostazione predefinita di `build_ft702lt_cue_command`), oppure wildcard `//` se richiesto esplicitamente.

### 3.2 Modalità operative supportate
1. **Ascolto passivo (`Attiva CU` deselezionato — predefinito)**:
   - L'applicazione apre la porta COM e **non invia alcun byte** al sensore.
   - Indicato quando l'FT702LT è già in modalità Continuous Update.
2. **Attivazione esplicita (`Attiva CU` selezionato)**:
   - Alla connessione viene trasmesso **una sola volta** il comando `$01,CUEsssss*XX\r\n`.
   - Non vengono mai inviate richieste `WV?` periodiche durante lo streaming CU.
   - Non viene mai inviato alcun comando di modifica baud rate o configurazione permanente.

### 3.3 Disattivazione CU (`CUD`) e ritorno alla modalità Polling

> [!IMPORTANT]
> **Chiudere la porta COM o premere Stop NON disattiva la modalità Continuous Update sul sensore FT702LT.**

Come documentato nel manuale FT702LT (`A4206-4-EN`):
- In modalità Continuous Update il sensore opera come **talker-only** sul bus RS485 half-duplex e ignora i comandi ordinari ricevuti durante la trasmissione continua.
- Per disattivare CU e tornare alla modalità polling (necessaria ad esempio per tornare ad usare Arduino Uno R3 con query `$01,WV?`):
  1. Togliere alimentazione 24 V DC al sensore FT702LT.
  2. Ridare alimentazione 24 V DC.
  3. **Entro i primi 4 secondi dall'accensione**, trasmettere il comando:
     ```text
     $01,CUD*XX\r\n
     ```
     (oppure `$01,CUD*//\r\n`; generabile tramite `build_ft702lt_cud_command("01")`).
- Non collegare più talker sullo stesso bus RS485 mentre un FT702LT è in modalità CU (rischio di collisione elettrica sul bus half-duplex).

### 3.4 Distinzione fra intervallo del sensore e periodo `Ts` della Lookup Table
- **Intervallo di acquisizione sensore (CU)**: cadenza con cui il sensore trasmette i frame grezzi sul bus RS485 (es. `0,2 s` = `5 Hz`).
- **Periodo `Ts` della Lookup Table**: finestra temporale gestita dal `SamplingScheduler` del DAQ Core (es. `1,0 s`, `10 s`, `60 s`) in modalità `SNAPSHOT` o `INTERVAL_MEAN`.

---

## 4. Formato NMEA 0183 `MWV` (e supporto opzionale Polar `WVP`)

### 4.1 Frase NMEA MWV di riferimento
```text
$WIMWV,045,R,020.0,M,A*3D\r\n
```

| Campo | Esempio | Significato | Regola di validazione |
|---|---|---|---|
| Header | `WIMWV` | Talker ID (`WI`) + sentence ID (`MWV`) | Lunghezza 5, suffisso `MWV`, verifica `talker_id` (`TALKER_ID_ERROR` se difforme) |
| Campo 1 | `045` | Direzione vento [°] | Intero o decimale finito in `[0, 360)`; `>= 360` o `< 0` -> `RANGE_ERROR` |
| Campo 2 | `R` | Riferimento (`R` relativo, `T` vero) | Solo `R` o `T`; altri valori -> `FORMAT_ERROR` |
| Campo 3 | `020.0` | Velocità vento | Float finito in `[0.0, 50.0]` m/s; fuori scala / NaN / Inf -> `RANGE_ERROR` |
| Campo 4 | `M` | Unità di misura | **Solo `M` (m/s)**; `N` (nodi) o `K` (km/h) -> `FORMAT_ERROR` (mai interpretati silenziosamente come m/s) |
| Campo 5 | `A` | Stato misura | `A` = valida (`VALID`/`CALM`), `V` = invalida (`SENSOR_ERROR`); altri -> `FORMAT_ERROR` |
| Checksum | `*3D` | XOR esadecimale 8-bit tra `$` e `*` | 2 cifre hex obbligatorie; discordanza -> `CHECKSUM_ERROR` |

### 4.2 Regole di integrità del dato
- **Campi mancanti / stato `V`** (es. `$WIMWV,,R,,M,V*XX`): `wind_speed_mps = None`, `wind_dir_raw_deg = None`, `is_valid = False`, `quality_code = QualityCode.SENSOR_ERROR`. Mai convertiti in `0.0`.
- **Calma di vento (`0.0 m/s` con stato `A`)**: misura fisica valida classificata `QualityCode.CALM` (velocità `0.0` conservata, direzione grezza conservata ma non significativa per la statistica circolare).
- **Misure consecutive identiche**: mai deduplicate o scartate; ogni frame ricevuto riceve un contatore locale `sequence_id` progressivo distinto (`1, 2, 3, ...`).
- **Supporto Polar WVP**: se il sensore emette `$WI,WVP=020.0,045,0*73`, `parse_ft702lt_direct_frame()` lo riconosce automaticamente riutilizzando `parse_ft702lt_wvp_frame()` da `serial_protocol.py`.

---

## 5. Framing limitato in memoria (`FT702LTStreamFramingBuffer`)

- Limite massimo singolo frame: **`128 byte`** (`MAX_DIRECT_FRAME_BYTES`).
- Limite massimo buffer di ricezione: **`512 byte`** (`MAX_DIRECT_RX_BUFFER_BYTES`).
- **Frame incompleti**: accumulati attraverso chunk arbitrari (es. 1 byte o 64 byte) fino al terminatore `\n`.
- **Frame concatenati**: separati correttamente sia se delimitati da `\r\n` sia se accodati `$...$...` senza newline.
- **Byte non-ASCII**: decodifica stretta `raw.decode("ascii")` senza `errors="ignore"`; eventuali byte `>= 0x80` o di controllo generano `SourceErrorEvent(code="NON_ASCII")` e risincronizzazione al successivo `$`.
- **Overflow / rumore**: al superamento dei 512 byte senza terminatore il buffer viene svuotato, emesso `LINE_TOO_LONG` e il parser si risincronizza immediatamente al successivo frame `$WIMWV` valido.

---

## 6. Semantica temporale e metadati

- `arduino_ms = None` e `arduino_unwrapped_ms = None`: nella modalità Direct RS485 non esiste Arduino e non viene **mai** fabbricato un timestamp Arduino sintetico.
- Ogni campione registra:
  - `received_monotonic_ns`: istante monotono PC di ricezione del frame (non l'istante fisico interno del trasduttore).
  - `received_timestamp_utc`: timestamp UTC ISO-8601 (`...Z`).
  - `sequence_id`: contatore sequenziale **locale PC** per connessione (non un sequence ID interno del sensore).
  - `connection_id`: identificativo univoco della connessione seriale.
  - `source = DataSourceType.DIRECT_RS485` (`"DIRECT_RS485"` in SQLite, `metadata.json` e CSV esportati).
- La frequenza effettiva (`effective_rate_hz`) è calcolata dai timestamp monotoni reali di ricezione, mai assunta fissa a `200 ms`.
