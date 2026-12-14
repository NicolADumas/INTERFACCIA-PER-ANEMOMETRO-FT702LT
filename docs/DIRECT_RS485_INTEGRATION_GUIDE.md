# FT702LT Wind DAQ — Guida Operativa Direct USB-RS485 (DSD TECH)

**Versione:** V1.2.1 + Direct RS485 Integration  
**Sorgente:** `Hardware — Direct USB-RS485 (DSD TECH)` (`DataSourceType.DIRECT_RS485`)

---

## 1. Architettura Hardware

```text
FT702LT (alimentato 24 V DC) ──► Bus RS485 (A / B / Data GND) ──► DSD TECH USB-RS485 ──► Porta COM Windows ──► PySerial ──► DAQ Core V1.2.1 (SQLite + GUI)
```

In questa modalità:
- **Arduino Uno R3 non è utilizzato** (rimane completamente disponibile nella modalità *Hardware — Arduino (USB/RS485)*).
- **LabVIEW non è richiesto** a runtime e **non deve tenere aperta la stessa porta COM** durante l'uso di FT702LT Wind DAQ (in caso contrario verrà segnalato l'errore esplicito `PORT_BUSY` senza alcun fallback a simulazione).
- Nessun bridge TCP/IP, Python Node o file condiviso intermedio.

---

## 2. Cablaggio e precauzioni elettriche

| FT702LT (connettore digitale 5 pin) | Collegamento | Note di sicurezza |
|---|---|---|
| Pin 1 (`+24 V DC`) | Alimentatore esterno 24 V DC (+) | **MAI collegare 24 V al convertitore USB-RS485 o al PC** |
| Pin 2 (`0 V`) | Alimentatore esterno 24 V DC (-) | Dimensionare l'alimentatore considerando il riscaldatore interno |
| Pin 3 (`Data Ground`) | `GND` del convertitore DSD TECH USB-RS485 | Massa di riferimento comune per il bus differenziale |
| Pin 4 (`Data A`) | Morsetto `A / D+` (verificare polarità reale) | Se non si ricevono dati validi o compaiono errori di framing, verificare l'inversione A/B |
| Pin 5 (`Data B`) | Morsetto `B / D-` (verificare polarità reale) | Utilizzare doppino intrecciato; terminazione 120 Ω ove richiesta |

---

## 3. Procedura di utilizzo da GUI

1. **Avvio applicazione**: avviare normalmente con `run_windows.bat` (o `python -m gui_python.main`). L'applicazione parte sempre in **Hardware disconnesso** (`DISCONNECTED`, nessun dato simulato).
2. **Chiudere LabVIEW / altri terminali seriali** che possano occupare la porta COM del convertitore DSD TECH.
3. Nel pannello superiore **Connessione e Sorgente Dati**:
   - Selezionare in **Modalità**: `Hardware — Direct USB-RS485 (DSD TECH)`.
   - Premere **Aggiorna porte** e selezionare la porta COM del convertitore DSD TECH (es. `COM4`).
   - Verificare **Baud RS485**: predefinito **`19200`** (selezionabile anche `9600` o `38400` in base alla configurazione corrente del sensore; il software non modifica mai il baud rate interno dell'FT702LT).
   - **Modalità Continuous Update**:
     - Lasciare **Attiva CU** *deselezionato* per **ascolto passivo** se il sensore trasmette già in continuo (nessun byte inviato al sensore).
     - Selezionare **Attiva CU** e scegliere **Intervallo acquisizione [s]** (predefinito `0,2 s` = `5,00 Hz`, passo `0,2 s`, anteprima comando `CUE00001`) se si desidera inviare esplicitamente `$01,CUEsssss*XX\r\n` alla connessione.
4. Premere **Connetti Direct RS485**:
   - Lo stato passa a `IN ATTESA SENSORE` e diventa **`LIVE`** (verde) alla ricezione del primo frame NMEA `$WIMWV` (o Polar `$WI,WVP`) valido con checksum corretto.
   - Nella barra di stato inferiore compare `Sorgente: DIRECT RS485 (LIVE)` e nella riga di connessione vengono visualizzate frequenza reale e nominale.
5. **Registrazione ed Esportazione**:
   - Configurare `Ts` della Lookup Table (`SNAPSHOT` o `MEDIA INTERVALLO`) e premere **Inizia misurazione**.
   - Tutti i dati sono salvati direttamente in `recordings/<session_id>/session.sqlite3` con `source = "DIRECT_RS485"` e `arduino_ms = NULL` (nessun CSV parallelo creato durante l'acquisizione).
   - Al termine esportare tramite la scheda **Statistiche ed Esportazione** (`CSV Standard`, `Excel IT` o `Pacchetto Completo`).
6. **Disconnessione**: premere **Stop**. La porta COM viene chiusa in sicurezza e l'eventuale registrazione attiva viene finalizzata senza perdita di dati.

---

## 4. Ritorno alla modalità Polling (Arduino Uno R3)

Premere **Stop** chiude la porta COM sul PC ma **non disattiva CU sul sensore FT702LT**.  
Se il sensore è stato impostato in Continuous Update e si desidera collegarlo nuovamente ad Arduino Uno R3 (che usa polling `$01,WV?`):
1. Spegnere l'alimentazione 24 V DC del sensore.
2. Riaccendere l'alimentazione 24 V DC.
3. Entro **4 secondi dall'accensione**, inviare `$01,CUD*//\r\n` (o con checksum XOR `$01,CUD*XX\r\n`) tramite tool seriale o utility FT Technologies.

---

## 5. Diagnostica e risoluzione problemi comuni

| Sintomo | Causa probabile | Azione correttiva |
|---|---|---|
| `PORT_BUSY` / errore apertura porta | LabVIEW o un altro software tiene aperta la COM | Chiudere LabVIEW/terminali seriali e riprovare |
| Stato bloccato su `IN ATTESA SENSORE` + `TIMEOUT` | Polarità A/B invertita, baud rate errato (`9600` vs `19200`), oppure sensore in polling senza `Attiva CU` | Verificare cablaggio A/B e 24 V; provare `9600` baud o attivare `Attiva CU` |
| Errori `NON_ASCII` / `FRAME_ERROR` continui | Baud rate non coincidente o disturbi/massa dati mancante | Verificare `19200`/`9600` baud e collegamento `Data Ground` (Pin 3) |
| Errori `FORMAT_ERROR` con checksum OK | Unità NMEA diverse da `M` (m/s) o formato non-MWV/WVP | Verificare configurazione formato uscita FT702LT (`M` = m/s) |
| Errori `SENSOR_ERROR` (`status=V`) | Il sensore sta segnalando misura non valida (es. ostruzione/ghiaccio/riscaldamento) | Controllare lo stato fisico del sensore e l'alimentazione 24 V |
