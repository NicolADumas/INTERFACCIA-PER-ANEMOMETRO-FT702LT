# FT702LT WIND DAQ — V1.2 P11 REPORT
## HARDWARE & METROLOGICAL VALIDATION (`HARDWARE_METROLOGICAL_VALIDATION_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P11**: `BLOCKED` (Hardware fisico non collegato durante questa sessione software)

---

## 1. Dichiarazione Esplicita di Onestà Sperimentale

Durante l'esecuzione della fase V1.2 sul PC di sviluppo:
- **Nessun anemometro ultrasonico FT Technologies FT702LT** è collegato fisicamente via RS485.
- **Nessun Arduino Uno R3 + MAX485** è collegato su porta COM USB.
- **Nessuna galleria del vento né strumento campione certificato** è stato azionato.

Di conseguenza, **nessun test fisico P11 viene dichiarato passato**: ogni prova hardware e metrologica è classificata rigorosamente `BLOCKED` (in attesa di banco fisico) oppure `NOT RUN`, con procedure eseguibili pronte per il collaudo in laboratorio.

---

## 2. Stato di Tracciabilità dei Test P11

| ID | Prova | Stato | Motivazione |
|---|---|---|---|
| **HW-01** | Handshake reale `#BOOT/#CONFIG/#READY` su COM USB + Arduino Uno R3 | `BLOCKED` | Scheda Arduino Uno R3 non collegata |
| **HW-02** | Lettura continua RS485 half-duplex MAX485 con FT702LT alimentato 24 V DC | `BLOCKED` | Sensore FT702LT + alimentatore 24 V non collegati |
| **HW-03** | Verifica baud rate reale (`#PROBE_BAUD` 19200 / 9600 sola lettura) | `BLOCKED` | Sensore fisico non collegato |
| **HW-04** | Scollegamento fisico USB e reinserimento con `ReconnectManager` opt-in | `BLOCKED` | Hardware COM reale non collegato (logica software validata in P07) |
| **HW-05** | Scollegamento/ripristino bus RS485 A/B o alimentazione 24 V durante misura | `BLOCKED` | Sensore fisico non collegato |
| **HW-06** | Reset hardware Arduino Uno R3 durante registrazione attiva (`INTERRUPTED`) | `BLOCKED` | Hardware fisico non collegato (simulato e validato in software) |
| **HW-07** | Verifica integrità checksum XOR NMEA su ≥ 10.000 frame reali FT702LT | `BLOCKED` | Sensore fisico non collegato |
| **MET-01** | Verifica zero/calma reale in ambiente chiuso (0.0 m/s → stato `CALM`) | `BLOCKED` | Sensore fisico non collegato |
| **MET-02** | Allineamento datum direzionale (0° fisico vs `Offset [°]` + `Nord geografico verificato`) | `BLOCKED` | Sensore fisico / goniometro non collegato |
| **MET-03** | Verifica attraversamento reale `359° ↔ 0°` su bussola e grafico direzione | `BLOCKED` | Sensore fisico non collegato (validato via simulatore `NORTH_CROSSING`) |
| **MET-04** | Confronto velocità rispetto a riferimento calibrato / galleria del vento | `NOT RUN` | Strumento campione / galleria del vento non presenti |
| **MET-05** | Budget incertezza sperimentale (sensore FT702LT + quantizzazione + campionamento $T_s$) | `NOT RUN` | Richiede dati sperimentali da banco reale |

---

## 3. Procedura Operativa di Collaudo Fisico (Quando l'Hardware è Collegato)

1. **Pre-check elettrico**: verificare alimentazione 24 V DC FT702LT, massa comune GND dove richiesta, polarità RS485 `A/B`, terminazione 120 Ω se linea lunga, pin DE/RE MAX485 su Arduino Uno R3 (vedi `docs/HARDWARE_WIRING.md`).
2. **Flash firmware**: caricare `firmware/ft702lt_uno/ft702lt_uno.ino` su Arduino Uno R3 via Arduino IDE / `arduino-cli` (`arduino:avr:uno`, ultima compilazione verificata: Flash 8512 B / 26%, SRAM 731 B / 35%).
3. **Avvio applicazione**: eseguire `.venv\Scripts\python.exe -m gui_python.main` — verificare avvio in modalità **Hardware Disconnesso**.
4. **Connessione & Probe**: selezionare la porta COM reale, premere **Connetti**, verificare stato `LIVE` e frequenza ~5 Hz nel pannello Diagnostica; eseguire in sola lettura `#PING`, `#INFO` e `#PROBE_BAUD`.
5. **Prova guasti controllati**: durante una registrazione di prova con $T_s = 1\text{ s}$, scollegare temporaneamente il bus RS485 per 10 s (verificare righe `MISSING` e badge `STALE`), quindi ricollegare e verificare ripresa `HEALTHY`; esportare il report diagnostico JSON e il bundle CSV+SQLite per la documentazione di laboratorio.
