# Manuale Utente — FT702LT Wind Acquisition & Analysis System

## 1. Installazione su Windows 10/11

### Metodo Rapido (Script Automatico)
Fare doppio clic (o eseguire da Prompt dei Comandi nella cartella del progetto) su:
```bat
setup_windows.bat
```
Lo script gestisce correttamente percorsi con spazi e apostrofi, crea l'ambiente virtuale `.venv` e installa tutte le dipendenze senza richiedere privilegi di amministratore.

### Metodo Manuale (PowerShell / CMD)
```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```
*(Il progetto è compatibile anche con Python 3.14 nel caso Python 3.12 non sia installato).*

## 2. Installazione Libreria AltSoftSerial e Caricamento Firmware Arduino

1. Aprire **Arduino IDE** (v2.x).
2. Aprire il **Library Manager** (`Strumenti → Gestione librerie...`), cercare **`AltSoftSerial`** (di Paul Stoffregen) e cliccare **Installa**.
3. Aprire lo sketch `firmware/ft702lt_uno/ft702lt_uno.ino`.
4. Verificare i parametri in `firmware/ft702lt_uno/config.h` (`RS485_BAUD = 19200`, `LISTENER_ID = "01"`, `TALKER_ID = "WI"`, `POLL_INTERVAL_MS = 200`).
5. Selezionare scheda **Arduino Uno** e la porta COM corretta, quindi cliccare **Carica**.

## 3. Avvio dell'Applicazione Desktop

### Modalità Normale (Hardware o scelta da GUI)
```bat
run_windows.bat
```
oppure:
```bat
python -m gui_python.main
```

### Modalità Simulazione Immediata (Senza Hardware)
```bat
run_windows.bat --simulate
```
oppure con scenario e seed personalizzati:
```bat
python -m gui_python.main --simulate --scenario NORTH_CROSSING --seed 42
```

### Simulatore Seriale Indipendente (CLI / Porte COM Virtuali)
```bat
python tools/serial_simulator.py --scenario SINUSOIDAL --rate 5 --seed 42
```
Per trasmettere su una porta seriale virtuale Windows (richiede una coppia di porte virtuali configurata, es. **com0com** `COM10 ↔ COM11`):
```bat
python tools/serial_simulator.py --port COM10 --baud 115200 --scenario FULL_ROTATION
```
e connettere la GUI in modalità Hardware alla porta `COM11`. Il **simulatore integrato nella GUI** non richiede alcuna porta COM virtuale o software esterno.

## 4. Procedura per Eseguire una Misurazione Sperimentale

1. **Connessione**: nel pannello superiore scegliere una delle tre sorgenti mutuamente esclusive:
   - *Hardware — Arduino (USB/RS485)* (predefinita all'avvio, disconnessa): premere **Aggiorna porte**, scegliere la porta COM di Arduino Uno R3 e premere **Connetti FT702LT**.
   - *Hardware — Direct USB-RS485 (DSD TECH)* (senza Arduino né LabVIEW): scegliere la porta COM del convertitore DSD TECH, impostare **Baud RS485** (`19200` default, oppure `9600`/`38400`), lasciare *Attiva CU* deselezionato per ascolto passivo oppure attivarlo scegliendo l'*Intervallo acquisizione [s]* (multipli di `0,2 s`), quindi premere **Connetti Direct RS485**. Per cablaggio, protocollo NMEA `$WIMWV` e procedura di disattivazione CU (`$01,CUD`) consultare `docs/DIRECT_RS485_INTEGRATION_GUIDE.md` e `docs/DIRECT_RS485_PROTOCOL.md`.
   - *Simulazione (senza hardware)*: scegliere uno dei 16 scenari, frequenza e seed, quindi premere **Avvia Simulatore**.
2. **Verifica stato LIVE**: attendere che il badge passi a **LIVE** (verde). L'apertura della porta COM non equivale a sensore operativo: `LIVE` appare solo dopo una risposta valida del FT702LT.
3. **Impostazione Offset Direzionale**: se il sensore non è allineato fisicamente al Nord geografico, impostare l'offset software nel pannello Bussola e scegliere il tipo di riferimento (*Relativo al sensore* o *Nord geografico verificato*). Il controllo viene bloccato durante la registrazione.
4. **Configurazione Periodo di Misurazione**:
   - Scegliere il tempo di campionamento `Ts` (preset `0.2 s` – `60 s` oppure personalizzato fino a `3600 s`, default `1.0 s`).
   - Scegliere la modalità LUT: **SNAPSHOT** (ultimo campione nell'intervallo) o **MEDIA INTERVALLO** (statistiche dell'intervallo con media circolare).
   - Verificare *Salva dati grezzi* (attivo di default).
   - Facoltativamente compilare **Metadati...** (nome esperimento, luogo, altezza sensore, condizioni ambientali, orientamento, note).
5. **Avvio**: premere **Inizia misurazione**. Verrà creata una nuova cartella indipendente in `recordings/YYYYMMDD_HHMMSS_xxxx/` con database autorevole `session.sqlite3` e `metadata.json`.
6. **Monitoraggio**: osservare il grafico live (finestre 10–600 s, zoom/pan, *Torna a Live*), la bussola meteorologica (provenienza vento), la *Lookup Table*, le *Statistiche* e la *Diagnostica*.
7. **Termine**: premere **Termina misurazione**. Gli intervalli completi vengono finalizzati, i grezzi dell'eventuale ultimo intervallo incompleto restano salvati in `raw_samples` senza creare righe LUT parziali. La connessione live resta attiva.
8. **Esportazione**: nella scheda *Statistiche ed Esportazione* scegliere **Esporta LUT CSV (UTF-8)**, **Esporta CSV Excel IT (; ,)** oppure **Esporta Pacchetto Completo** (LUT + Raw + Metadati + Statistiche).
9. **Disconnessione**: il pulsante **Stop** nella barra superiore finalizza l'eventuale misurazione, chiude la porta COM e conserva la Lookup Table acquisita per l'esportazione.
10. **Reset Periodo**: azzera anteprima e indicatori per preparare una nuova misura, **senza mai cancellare i file delle sessioni già salvati su disco**.
