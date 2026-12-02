# Specifica dei Protocolli Seriali (RS485 FT702LT e USB Arduino-PC)

## 1. Protocollo FT702LT RS485 (Lato Sensore ↔ Arduino)

Riferimento: **FT Technologies FT702LT Flat Front Wind Sensor Manual — Documento `A4206-4-EN` (Luglio 2017)**.

### Parametri Seriali
- Interfaccia: RS485 Half-Duplex (tramite `AltSoftSerial` su D8/D9 + D4 DE/RE).
- Formato byte: **8N1**, nessun flow control.
- Baud rate operativo target: **19200 baud** (baud rate di fabbrica del sensore: spesso **9600 baud**; usare il comando diagnostico `#PROBE_BAUD` senza alterare la memoria del sensore).

### Comando di Interrogazione (Modalità Polar, Polling Ciclico)
- Listener ID operativo: `01` (non usare mai l'indirizzo wildcard `//` durante il normale polling).
- Talker ID atteso: `WI`.
- Comando con checksum XOR reale (impostazione predefinita):
  ```
  $01,WV?*13\r\n
  ```
  Calcolo XOR di `01,WV?`: `0x30 ^ 0x31 ^ 0x2C ^ 0x57 ^ 0x56 ^ 0x3F = 0x13`.
- Comando con checksum wildcard (opzionale via `USE_REAL_CHECKSUM = false`):
  ```
  $01,WV?*//\r\n
  ```

### Risposta Attesa (Formato Polar `WVP`)
Esempio documentato di riferimento positivo:
```
$WI,WVP=020.0,045,0*73\r\n
```
- `WI`: Talker ID.
- `WVP`: Wind Velocity Polar.
- `020.0`: velocità del vento in m/s (intervallo valido `0.0` – `50.0` m/s, risoluzione `0.1` m/s).
- `045`: direzione di provenienza del vento in gradi interi (`0` – `359`°, risoluzione `1`°).
- `0`: stato del sensore (`0` = misura valida; qualsiasi altro carattere viene conservato come anomalia sensore `SENSOR_ERROR`).
- `73`: checksum XOR esadecimale (2 cifre) calcolato su tutti i caratteri tra `$` e `*` esclusi (`WI,WVP=020.0,045,0` → `0x73`).

### Validazioni Applicati dal Firmware
Una risposta viene rifiutata se manca `$` o `*`, se il checksum non è esadecimale a 2 cifre o non corrisponde, se il Talker ID differisce da `WI` (`TALKER_ID_ERROR`), se il formato non è `WVP=` con esattamente 3 campi (es. NMEA `$WIMWV,...` → `FORMAT_ERROR`), o se velocità/direzione escono da `[0.0, 50.0]` / `[0, 359]` (`RANGE_ERROR`).

### Configurazione Manuale del Sensore (Non Eseguita Automaticamente dal Firmware)
Il firmware **non invia mai comandi SET** per non alterare la configurazione permanente del sensore. Se il sensore si trova in fabbrica a 9600 baud, in formato NMEA o in modalità *Continuous Update*, configurarlo manualmente tramite il software ufficiale **FT Acu-Vis** o un terminale RS485 diretto seguendo il manuale `A4206-4-EN`:
- Verificare/impostare formato Polar (`DF`), modalità interrogata (disabilitare continuous update), Listener ID `01`, Talker ID `WI`, ritardo risposta `DL` (es. 50 ms) e baud rate `BR` (19200).
- Comandi query in sola lettura documentati per future estensioni diagnostiche: `MM` (min/max), `ER` (error report), `CF` (offset datum), `FL` (filtro), `HT` (riscaldatore), `DF` (formato dati), `DL` (ritardo), `BR` (baud rate).

---

## 2. Protocollo USB Seriale Arduino ↔ PC

### Parametri Seriali
- UART hardware Arduino: **115200 baud, 8N1, nessun flow control**.
- Codifica: ASCII stampabile puro (`0x20`–`0x7E`), terminazione riga `\r\n` (parser Python accetta `\n` o `\r\n`).

### Righe di Controllo (Prefisso `#`)
Separate dal flusso dati CSV:
```text
#BOOT,protocol=1,fw=1.0.0
#CONFIG,rs485_baud=19200,poll_ms=200,effective_poll_ms=200,dl_ms=50,timeout_ms=300,listener=01,talker=WI,use_checksum=1
#READY
```
Comandi diagnostici PC → Arduino (sola lettura, consentiti solo fuori registrazione):
- `#PING` → risponde `#PONG,ms=<millis>`
- `#INFO` → ristampa `#BOOT` e `#CONFIG`
- `#PROBE_BAUD` → interroga `WV?` prima a 19200 poi a 9600 baud senza modificare il sensore, emettendo `#DIAG,baud=19200,frame=...,valid=...`.

### Flusso Dati CSV ASCII a 5 Colonne
Schema:
```text
arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok
```
Esempi validi:
```text
200,4.2,45,0,1
400,4.5,47,0,1
```
Esempio anomalia segnalata dal sensore (checksum valido, status != 0):
```text
800,4.8,52,1,1
```
Esempi diagnostici firmware (campi numerici vuoti, mai `0`):
```text
1000,,,TIMEOUT,
1200,,,CHECKSUM_ERROR,0
1400,,,FRAME_ERROR,
1600,,,RANGE_ERROR,1
1800,,,TALKER_ID_ERROR,1
2000,,,FORMAT_ERROR,1
```
Regole:
- `checksum_ok`: `1` = valido, `0` = errato, vuoto = non verificabile.
- Un dato mancante non è mai rappresentato con `0`.
- `arduino_ms` è il contatore `millis()` al completamento della ricezione/errore (soggetto a rollover a 32 bit dopo 49,71 giorni).

---

## 3. Schema Esteso Lookup Table CSV (24 Colonne)

| # | Colonna | Unità | Descrizione |
|---|---|---|---|
| 1 | `session_id` | — | Identificativo univoco sessione (`YYYYMMDD_HHMMSS_xxxx`) |
| 2 | `sample_index` | — | Indice progressivo 1-based dell'intervallo $(t_{n-1}, t_n]$ |
| 3 | `t_s` | s | Tempo relativo programmato $t_n = n \cdot T_s$ |
| 4 | `timestamp_utc` | ISO 8601 | Timestamp UTC programmato di fine intervallo |
| 5 | `window_start_s` | s | Inizio intervallo $t_{n-1}$ |
| 6 | `window_end_s` | s | Fine intervallo $t_n$ |
| 7 | `arduino_ms` | ms | Timestamp Arduino (solo `SNAPSHOT`; vuoto in `INTERVAL_MEAN`) |
| 8 | `received_timestamp_utc` | ISO 8601 | Timestamp UTC ricezione effettiva (solo `SNAPSHOT`) |
| 9 | `sample_age_ms` | ms | Differenza tra fine finestra $t_n$ e ricezione campione (solo `SNAPSHOT`) |
| 10 | `wind_speed_mps` | m/s | Velocità snapshot o media intervallo (vuoto se invalido/mancante) |
| 11 | `wind_dir_raw_deg` | ° | Direzione grezza (snapshot o media circolare grezza) |
| 12 | `wind_dir_corrected_deg` | ° | Direzione corretta con offset software $(raw + offset) \bmod 360$ |
| 13 | `sensor_status` | — | Status sensore/diagnostica (solo `SNAPSHOT`; vuoto in `INTERVAL_MEAN`) |
| 14 | `checksum_ok` | 0/1 | Integrità checksum (solo `SNAPSHOT`; vuoto in `INTERVAL_MEAN`) |
| 15 | `is_valid` | 0/1 | Validità complessiva della riga LUT |
| 16 | `quality_code` | — | `VALID`, `CALM`, `PARTIAL_VALID`, `MISSING`, `TIMEOUT`, `CHECKSUM_ERROR`, `SENSOR_ERROR`, ecc. |
| 17 | `n_received` | — | Campioni ricevuti nell'intervallo |
| 18 | `n_valid` | — | Campioni validi nell'intervallo |
| 19 | `n_invalid` | — | Campioni invalidi nell'intervallo |
| 20 | `speed_min_mps` | m/s | Velocità minima nell'intervallo (solo `INTERVAL_MEAN`) |
| 21 | `speed_max_mps` | m/s | Velocità massima nell'intervallo (solo `INTERVAL_MEAN`) |
| 22 | `speed_std_mps` | m/s | Deviazione standard campionaria velocità (solo `INTERVAL_MEAN`, `n_valid >= 2`) |
| 23 | `direction_resultant` | 0–1 | Lunghezza risultante circolare $R$ (solo `INTERVAL_MEAN`) |
| 24 | `source` | — | `HARDWARE` oppure `SIMULATION` |
