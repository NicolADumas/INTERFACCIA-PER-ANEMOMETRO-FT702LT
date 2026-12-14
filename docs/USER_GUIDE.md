# Guida all'Interfaccia Utente — FT702LT Wind DAQ (V1.3.1)

## 1. Avvio Senza Sensore

L'applicazione si avvia regolarmente anche senza alcun anemometro o porta COM collegata:
- Stato: **`DISCONNESSO`**.
- Velocità istantanea: `--.- m/s`; Direzione istantanea: `---°`; Frequenza reale: `N/D`.
- Grafici vuoti con asse temporale `0–60 s` (mai tempi negativi).
- Bussola senza ago attivo; Lookup Table vuota; Statistiche `N/D`.
- Pulsante **Inizia misurazione** disabilitato finché la connessione non diventa operativa.

---

## 2. Barra di Connessione Hardware

1. **Interfaccia:** selezionata di default su **`Direct USB-RS485 (DSD TECH)`** (è presente temporaneamente anche l'opzione `Arduino Uno R3 (legacy)` fino al completamento della validazione fisica `FA05`).
2. **Porta COM e Aggiorna porte:** elenca le porte seriali disponibili sul PC.
3. **Parametri Direct RS485:**
   - **Baud RS485:** `19200` (predefinito) oppure `9600`.
   - **Attiva CU:** deselezionato = ascolto passivo (nessun comando inviato); selezionato = invia `$01,CUE...` alla connessione.
   - **Intervallo acquisizione [s]:** periodo di trasmissione del sensore in multipli di `0,2 s` (`0,2 s` = `5,0 Hz` nominali), distinto dal periodo `Ts` della Lookup Table.
4. **Connetti / Disconnetti:** apre o chiude in sicurezza la porta COM. In caso di disconnessione accidentale è possibile ricollegare manualmente dopo aver ripristinato il cavo.
5. **Pulsante Impostazioni (`⚙`):** apre la finestra *Impostazioni Visualizzazione* per scegliere risoluzione finestra, modalità (`Finestra`, `Massimizzata`, `Schermo intero` con uscita `ESC`) e profilo responsive (`Automatico` o manuale).

---

## 3. Grafici in Tempo Reale

- **Origine temporale `t = 0 s`:** durante i primi `W` secondi il grafico riempie `[0, W]`, poi scorre mantenendo una finestra di larghezza `W` (configurabile: `30 s`, `60 s`, `120 s`, `300 s`, `600 s`).
- **Scala verticale velocità (`Scala massima [m/s]`):** preset rapidi (`5`..`50 m/s`), valore personalizzato (`0,1–50 m/s`) o **Scala automatica** con margine e isteresi. Il cambio scala è puramente visivo e non altera mai le misure né le statistiche; se il vento supera la scala manuale compare un indicatore non invasivo.
- **Navigazione manuale e `Torna LIVE`:** pan/zoom non consentono mai tempi negativi; il pulsante `Torna LIVE` ripristina lo scorrimento in tempo reale.

---

## 4. Bussola Direzionale

Organizzata in 4 aree verticali prive di sovrapposizioni:
1. **Intestazione:** titolo e badge stato misura (`LIVE`, `CALMA`, `STALE`, `TIMEOUT`, `DISCONNESSO`).
2. **Quadrante circolare:** punti cardinali `N, E, S, O`, tacche graduate e ago direzionale (nascosto in stato disconnesso, errore o calma).
3. **Lettura numerica:** direzione corretta in gradi, settore cardinale e direzione grezza.
4. **Configurazione:** **Offset [°]** (`0–359,9°`) e **Riferimento** (`Relativo al sensore` / `Nord reale`).

---

## 5. Controllo Periodo di Misurazione, Lookup Table e Statistiche

- **Periodo di campionamento `Ts`:** selezionabile da `0,2 s` a `3600 s`.
- **Modalità:** `SNAPSHOT (ultimo campione)` oppure `MEDIA INTERVALLO`.
- **Inizia misurazione / Termina misurazione / Reset periodo:** avvia, conclude o azzera il periodo temporaneo in RAM. Se la connessione cade durante una misura, il periodo passa a **`INTERROTTO`** ma le righe già acquisite restano consultabili in RAM.
- **Lookup Table:** visualizza fino alle ultime **2.000 righe** FIFO (con indicatore delle righe totali generate e di quelle eventualmente sostituite).
- **Statistiche:** mostra velocità media/min/max/dev. std, direzione media circolare, risultante `R`, deviazione circolare e media vettoriale; il selettore in alto consente di scegliere la base di calcolo (`Campioni grezzi validi` vs `Righe Lookup Table`).

---

## 6. Diagnostica Essenziale

Mostra i 12 indicatori essenziali di comunicazione seriale (`Stato connessione`, `Porta COM`, `Baud rate`, `Frequenza reale / nominale`, `Campioni ricevuti`, `Validi`, `Invalidi`, `Errori checksum`, `Timeout`, `Campioni persi`, `Ultimo frame ricevuto`, `Ultimo errore`) e una traccia compatta in RAM degli ultimi `150` eventi seriali con pulsante `Pulisci eventi`.
