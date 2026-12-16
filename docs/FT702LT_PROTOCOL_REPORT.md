# FT702LT — Rapporto Tecnico sul Protocollo Digitale RS485 (V1.4 CU-Only)

> **Documento di riferimento:** FT Technologies FT702LT Flat Front Wind Sensor Manual — Digital RS485 (**A4206-4-EN**, Luglio 2017)  
> **Ambito applicativo V1.4:** Strato di trasporto seriale RS485, framing ASCII limitato, checksum XOR, formati di misura **Continuous Update (`CU`)** (`$WIMWV`, `$WI,WVP=`) e primitivi strettamente necessari al setup iniziale (`CUD`, `CUE`, handshake tecnico `SV?`).  
> *(Nota didattica: il trasduttore FT702LT implementa nativamente un insieme più ampio di comandi di configurazione/interrogazione descritti in A4206-4-EN; l'applicazione V1.4 utilizza esclusivamente il sottoinsieme strettamente necessario alla modalità Continuous Update.)*

---

## 1. Parametri Seriali di Collegamento

| Parametro | Specifica FT702LT (A4206-4-EN) | Implementazione V1.4 |
|---|---|---|
| Interfaccia elettrica | RS485 half-duplex (2 fili + GND) | Convertitore **DSD TECH USB-RS485** (verificato su `COM4`) |
| Codifica caratteri | ASCII puro (`0x20..0x7E` + `\r\n`) | Byte non-ASCII (`>= 0x80`) esplicitamente rigettati (`NON_ASCII`), mai eliminati con `errors="ignore"` |
| Framing seriale | `8N1`, nessun flow control | `bytesize=8`, `parity=N`, `stopbits=1`, `xonxoff=False`, `rtscts=False`, `dsrdtr=False` |
| Baud rate | Tipicamente `19200` o `9600` bps (`38400` supportato) | Default `19200` bps selezionabile; il software **non** altera mai il baud interno del sensore |
| Terminazione frame | `<CR><LF>` (`\r\n`) | Obbligatoria in TX; in RX il framer accetta `\r\n` o `\n` e risincronizza su `$` |

---

## 2. Formati di Misura Supportati in Continuous Update (`RX`)

Modulo: `gui_python/communication/ft702lt_direct_protocol.py`.

1. **NMEA 0183 `MWV` (formato primario — verificato su `COM4` reale):**
   ```text
   $WIMWV,045,R,020.0,M,A*3D\r\n
   $WIMWV,266,R,000.0,M,A*3C\r\n   (frame reale osservato su COM4 in stato CALMA)
   ```
   - Nessuna virgola tra Talker ID (`WI`) e `MWV`.
   - Campi validati: direzione intera `[0, 359]`, riferimento (`R`/`T`), velocità finita `[0.0, 50.0]`, unità **esclusivamente `M`**, stato `A` (valido) / `V` (invalido sensore), checksum XOR obbligatorio.
2. **Polar FT702LT `WVP` (supporto secondario conforme ad A4206-4-EN):**
   ```text
   $WI,WVP=020.0,045,0*73\r\n
   ```
   - Virgola obbligatoria dopo `<TalkerID>` (`WI`); stato valido `"0"`; checksum XOR obbligatorio.

---

## 3. Comandi Strettamente Utilizzati nel Setup CU (`TX`)

Modulo: `gui_python/communication/cu_setup_verifier.py` (appoggiato a `ft702lt_direct_protocol.py`).

| Comando | Formato TX | Funzione nel Setup CU |
|---|---|---|
| **Ascolto passivo** *(prioritario)* | *(nessun byte trasmesso)* | Se il sensore è già in Continuous Update, il setup verifica almeno 2 frame validi senza trasmettere alcun comando sul bus |
| **`SV?`** *(handshake tecnico)* | `$01,SV?*<CS>\r\n` | Usato solo se la linea è silenziosa (o dopo `CUD`) per confermare che il sensore risponde con checksum valido prima di inviare `CUE` |
| **`CUD`** *(finestra `< 4 s`)* | `$01,CUD*<CS>\r\n` | Inviato solo se il sensore non trasmette né risponde, sincronizzato con l'accensione manuale `24 V DC` entro i primi `4 s` |
| **`CUEsssss`** *(attivazione CU)* | `$01,CUE00001*<CS>\r\n` | Configura l'intervallo CU in multipli di `0,2 s` (`00001` = `0,2 s` = `5,0 Hz`) seguito da verifica obbligatoria dei frame ricevuti |

- **Politica di sicurezza:** wildcard Listener ID `//` e checksum `*//` sono disabilitati nell'uso ordinario; nessun comando di modifica permanente (`BR`, `FL`, `CF`, `HT`, `ID`, `UC`, `RSU`) viene mai trasmesso dall'applicazione.

---

## 4. Checksum XOR e Framing Limitato

$$\text{CS} = \bigoplus_{i=1}^{N} \operatorname{ord}(c_i) \in [0, 255]$$

- Calcolato byte-per-byte su tutto il payload strettamente compreso tra `$` e `*` (`0x3D` per `$WIMWV,045,R,020.0,M,A*3D`, `0x73` per `$WI,WVP=020.0,045,0*73`).
- `FT702LTStreamFramingBuffer` (`MAX_DIRECT_FRAME_BYTES = 128`, `MAX_DIRECT_RX_BUFFER_BYTES = 512`) garantisce memoria limitata, ricomposizione di frame frammentati/concatenati, rigetto esplicito `NON_ASCII` e risincronizzazione su `$`.
