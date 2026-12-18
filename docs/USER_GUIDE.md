# Guida all'Interfaccia Utente — FT702LT V1.4 (*Real-Time Wind Monitoring*)

## 0. Avvio Diretto: Setup Sensore FT702LT (Continuous Update)

All'avvio (`.\run_windows.bat` oppure `python -m gui_python.main`) l'applicazione apre **direttamente** la finestra compatta **Setup Sensore FT702LT — Continuous Update** (`GuidedSensorSetupDialog`), senza alcun selettore intermedio:

- **Configurazione seriale:**
  - **Porta COM** con rilevamento automatico (PySerial + Registro Windows `SERIALCOMM`), aggiornamento automatico **hot-plug USB** ogni `1,5 s` e **inserimento manuale** (es. `COM4`).
  - Pulsante **`Aggiorna porte`**.
  - **Baud rate** (`19200` predefinito, `9600`, `38400`, `8N1`).
  - **Listener ID** (`01` predefinito).
  - **Intervallo CU** (`0,2 s` = `5,0 Hz` nominali).
- **Connessione sensore:**
  - **`Apri porta COM`** / **`Chiudi porta COM`**.
  - **`Avvia verifica`**: esegue automaticamente la verifica CU nel backend:
    1. **Ascolto passivo prioritario** (`0` byte trasmessi se il sensore trasmette già in CU);
    2. se la linea è silenziosa, verifica tecnica `SV?` e attivazione `CUE`;
    3. se nessuna risposta, indica nello **stato dinamico** di accendere/riavviare i `24 V DC` per eseguire la sequenza documentata `CUD` (entro `4 s`) → `SV?` → `CUE` → verifica frame.
  - **Stato dinamico** e **Log diagnostico** compatto.
- **Controlli finali:**
  - **`Annulla`**: interrompe in sicurezza qualsiasi verifica in corso, arresta il worker e rilascia la porta COM.
  - **`Continua`**: **abilitato esclusivamente** dopo verifica positiva della comunicazione CU; chiude l'handle temporaneo del setup e apre la finestra principale di monitoraggio live.

---

## 1. Finestra Principale — Monitoraggio Vento in Tempo Reale (`MainWindow`)

### 1.1 Barra di Connessione Hardware

1. **Interfaccia:** sorgente hardware unica **`Direct USB-RS485 (DSD TECH)`**.
2. **Porta COM e Aggiorna porte:** elenca le porte seriali disponibili.
3. **Parametri Direct RS485:** `Baud RS485` (`19200` / `9600` / `38400`), `Attiva CU` (ascolto passivo se deselezionato; invio `CUE` se selezionato) e `Intervallo acquisizione [s]`.
4. **Connetti / Disconnetti:** gestisce la connessione seriale; in caso di disconnessione i valori mostrano `--.- m/s`, `---°`, `N/D` senza generare dati artificiali.
5. **Mostra diagnostica / Nascondi diagnostica:** pulsante toggle nella riga stato che espande o richiude nella stessa finestra il pannello di diagnostica seriale (nascosto di default per dare massimo spazio a grafico e bussola).
6. **Impostazioni (`⚙`):** apre *Impostazioni Visualizzazione* (risoluzione finestra, modalità `Finestra`/`Massimizzata`/`Schermo intero` con uscita `ESC`, profilo responsive `Automatico` o manuale).

### 1.2 Grafico Unificato in Tempo Reale (Velocità + Direzione)

Velocità e direzione sono sovrapposte in un **unico grafico temporale** con doppio asse Y e asse X condiviso (`t ≥ 0 s`):
- **Curva principale (ciano, asse Y sinistro):** velocità del vento in `m/s` con `Scala massima [m/s]` configurabile (`5–50 m/s`, personalizzato `0,1–50 m/s` o **Scala automatica** con margine e isteresi).
- **Curva sovrapposta (arancione, asse Y destro `0–360°`):** direzione geografica del vento con interruzione automatica (`NaN`) al passaggio `359° ↔ 0°`.
- **Finestra temporale e `Torna a Live`:** `30 s`, `60 s`, `120 s`, `300 s`, `600 s`; pan/zoom non consentono mai tempi negativi.

### 1.3 Bussola Direzionale (Riferimento Relativo al Sensore)

Organizzata in 4 aree verticali prive di sovrapposizioni:
1. **Intestazione:** titolo e badge stato misura (`LIVE`, `CALMA`, `STALE`, `TIMEOUT`, `DISCONNESSO`).
2. **Quadrante circolare (`QPixmap` cache):** punti cardinali `N, E, S, O`, tacche graduate e lancetta (nascosta in `CALMA` a `0,0 m/s`, errore o disconnessione).
3. **Lettura numerica:** direzione corretta, settore cardinale e direzione grezza (sempre in tempo reale, mai filtrata).
4. **Configurazione:**
   - **Offset [°]** (`0–359,9°`): correzione software `(grezza + offset) mod 360°`, coerente tra bussola, KPI numerico e curva arancione.
   - **Riferimento (R05):** di default **`Relativo al sensore (non verificato)`** (oppure **`Relativo + offset (non verificato)`** con offset non nullo), per non dichiarare un Nord geografico vero senza procedura di allineamento documentata.
   - **Smorzamento grafico lancetta** (opzionale, configurazione `PROVISIONAL`): filtro circolare + smorzamento puramente visivo sulla sola lancetta lungo il percorso angolare minimo (`359°↔0°`, `350°↔10°`).

### 1.4 KPI Essenziali, Diagnostica Collassabile e Acquisizione Sperimentale Offline

- **KPI sempre visibili:** **Velocità istantanea** e **Direzione (corretta / grezza)**.
- **Diagnostica collassabile (nascosta di default, richiamabile via `Mostra diagnostica`):** mostra i 12 indicatori essenziali di comunicazione (`Stato connessione`, `Porta COM`, `Baud rate`, `Frequenza reale / nominale`, `Campioni ricevuti`, `Validi`, `Invalidi`, `Errori checksum`, `Timeout`, `Campioni persi`, `Ultimo frame ricevuto`, `Ultimo errore`) e la traccia compatta in RAM degli ultimi `150` eventi seriali con `Pulisci eventi`.
- **Acquisizione sperimentale offline (opzionale, CLI separato):** per le campagne di prova in laboratorio (`E01–E07`) è disponibile lo script autonomo `tools/experimental_capture.py` (es. `.\.venv\Scripts\python.exe tools\experimental_capture.py --port COM4 --duration 60 --trial-id E01_STILL_AIR --out data_exp\e01.csv`, **chiudendo prima la GUI** per evitare accessi concorrenti a `COM4`), che registra CSV + `.meta.json` su richiesta esplicita senza introdurre alcuna persistenza automatica nella GUI.
