# FT702LT — Funzionamento in Modalità Continuous Update (CU)

> **Riferimento:** Manuale FT Technologies FT702LT Digital RS485 (**A4206-4-EN**, Luglio 2017)  
> **Architettura applicativa V1.4:** Applicazione dedicata esclusivamente al **monitoraggio continuo in tempo reale (`Continuous Update — CU`)**.

---

## 1. Modalità Native del Trasduttore vs Modalità Applicativa

- **Capacità native del trasduttore FT702LT [SPEC — A4206-4-EN]:** il sensore dispone nativamente sia di una modalità *Continuous Update* (`CU`, trasmissione autonoma periodica) sia di una modalità polled (*Query*, risposta su richiesta).
- **Scelta progettuale V1.4 (*Real-Time Wind Monitoring*):** l'applicazione desktop utilizza **esclusivamente la modalità Continuous Update (`CU`)**, aprendo direttamente il *Setup Sensore* all'avvio senza alcun selettore di modalità o finestra di interrogazione manuale.

---

## 2. Flusso Operativo di Avvio e Verifica CU

```text
AVVIO APPLICAZIONE (gui_python/main.py)
   │
   ▼
GuidedSensorSetupDialog (Setup Sensore FT702LT — Continuous Update)
   1. Selezione / rilevamento automatico / inserimento manuale porta COM (es. COM4),
      Baud rate (default 19200, 8N1), Listener ID (default 01), Intervallo CU (default 0,2 s = 5 Hz).
   2. Apertura porta COM (handle seriale temporaneo gestito da FT702LTCUSetupVerifier).
   3. Avvia verifica (pipeline automatica nel backend):
      ├─ Fase 1 — Ascolto passivo (0 byte TX): se il sensore trasmette già >= 2 frame validi
      │           NMEA $WIMWV o Polar $WI,WVP=, verifica superata immediatamente senza inviare comandi.
      ├─ Fase 2 — Linea silenziosa: handshake tecnico SV?; se il sensore risponde con checksum valido,
      │           invia $01,CUEsssss*<CS>\r\n e verifica la ricezione di >= 2 frame periodici validi.
      └─ Fase 3 — Nessuna risposta: lo stato dinamico guida l'accensione manuale dei 24 V DC;
                  esegue la finestra documentata CUD (< 4 s) → conferma SV? → CUEsssss → verifica frame.
   4. Continua (abilitato SOLO a verifica positiva):
      - Chiude l'handle seriale temporaneo del setup (garantendo 1 solo handle COM aperto).
      - Apre MainWindow e avvia DirectRS485DataSource in ascolto continuo passivo.
   (Annulla o chiusura finestra: arresta il worker in sicurezza, pulisce gli eventi Qt e rilascia la COM.)
```

---

## 3. Vincolo Fisico dei 4 Secondi per `CUD`

**[SPEC — A4206-4-EN]** Quando il trasduttore è già in modalità `CU`, ignora i comandi ordinari sul bus RS485 half-duplex; accetta il comando `$01,CUD*<CS>\r\n` soltanto nei **primi 4 secondi dall'applicazione dell'alimentazione 24 V DC**.

Poiché il PC non dispone di un relè sull'alimentatore 24 V DC né di un segnale elettrico di power-good:
- Nella normale operatività in cui il sensore trasmette già in `CU`, la **Fase 1 (ascolto passivo)** completa la verifica in ~`0,5 s` senza inviare alcun comando né richiedere riavvii elettrici.
- Solo se il sensore risulta spento o non trasmette, la **Fase 3** informa l'operatore nello stato dinamico di accendere (o riavviare) manualmente i `24 V DC` durante la finestra `CUD` (`3,5 s < 4 s`) e **non considera mai** il solo invio di `CUD` o `CUE` come prova di successo finché non arrivano frame reali con checksum XOR valido.

---

## 4. Tempistiche e Timeout

| Fase | Parametro temporale | Politica V1.4 |
|---|---|---|
| Ascolto passivo CU (Fase 1) | `max(1,5 s, min(3,0 s, intervallo × 4))` | Zero byte trasmessi; conferma con `>= 2` frame validi |
| Handshake tecnico `SV?` (Fase 2) | Timeout `1,0 s` | Conferma checksum XOR valido su `$<talker>,SV=...*<CS>` |
| Finestra `CUD` all'accensione (Fase 3) | `3,5 s` (`< 4,0 s` A4206-4-EN) | Impulsi controllati ogni `0,35 s` + conferma obbligatoria `SV?` |
| Verifica post-`CUE` | `max(2,0 s, intervallo × 4)` | Conferma effettiva di `>= 2` frame di misura validi prima di abilitare `Continua` |
