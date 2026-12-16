# Guida al Cablaggio Hardware — FT702LT V1.4 (*Real-Time Wind Monitoring*)

## 1. Architettura Hardware Unica (Direct USB-RS485)

```text
Alimentatore 24 V DC (controllo manuale ON/OFF)
        │
        ▼
FT702LT (Digitale RS485, CU) ──► DSD TECH USB-RS485 ──► Porta COM Windows (es. COM4) ──► PySerial (Python V1.4)
```

- **Unica sorgente hardware supportata:** convertitore **DSD TECH USB-RS485** gestito direttamente da Python tramite `PySerial`.
- **Nessuna dipendenza da Arduino, MAX485 esterno o LabVIEW** (assicurarsi che nessun altro programma occupi la porta COM).

---

## 2. Pinout Connettore Digitale FT702LT (5 Pin)

> Verificare sempre la corrispondenza dei pin sulla specifica revisione del sensore FT702LT in dotazione (manuale FT Technologies *A4206-4-EN*).

| Pin FT702LT | Funzione | Collegamento |
|---|---|---|
| 1 | Alimentazione `+24 V DC` | Positivo alimentatore esterno `24 V DC` (dimensionato considerando il riscaldatore interno) |
| 2 | Alimentazione `0 V` | Negativo alimentatore esterno `24 V DC` |
| 3 | Data Ground (`GND`) | Morsetto `GND` del convertitore DSD TECH USB-RS485 |
| 4 | Data `A` (RS485 differenziale) | Doppino intrecciato RS485 (verificare polarità) |
| 5 | Data `B` (RS485 differenziale) | Doppino intrecciato RS485 (verificare polarità) |

---

## 3. Regole di Sicurezza e Cablaggio RS485

1. **Mai collegare i `24 V DC` al convertitore USB-RS485 o al PC.**
2. **Polarità linee differenziali `A`/`B`:** la convenzione `A`/`B` (`D+`/`D-`) può differire fra costruttori. Se in ascolto passivo non compaiono frasi `$WIMWV` leggibili o si osservano errori `NON_ASCII`, verificare/invertire `A` e `B` a circuito spento.
3. **Doppino intrecciato e massa dati:** collegare sempre il `Data Ground` (Pin 3) al riferimento `GND` del convertitore DSD TECH; mantenere separata la schermatura dal ritorno di potenza.
4. **Terminazione `120 Ω`:** necessaria su bus lunghi alle estremità; verificare prima se il convertitore DSD TECH integra già una resistenza di terminazione.
5. **Prima prova sicura e configurazione CU:** il PC **non** controlla né rileva elettricamente l'alimentazione `24 V DC` (nessun relè aggiuntivo). Se il sensore trasmette già in Continuous Update, il *Setup Sensore* (`GuidedSensorSetupDialog`) completa la verifica in ascolto passivo (`0` byte trasmessi). Se invece il sensore necessita di configurazione `CUD`/`CUE` all'accensione (finestra `< 4 s` A4206-4-EN), seguire le istruzioni dinamiche del setup: spegnere manualmente il `24 V DC`, aprire la porta COM (`19200` o `9600` baud, `8N1`, flow control `None`), avviare la verifica e riaccendere i `24 V DC` (vedi [FT702LT_OPERATING_MODES.md](FT702LT_OPERATING_MODES.md)).

---

## 4. Riferimento Storico

Il precedente percorso sperimentale basato su Arduino Uno R3 + MAX485 è stato **rimosso definitivamente** nel cleanup finale della V1.4 ([audit/FINAL_REPOSITORY_CLEANUP.md](audit/FINAL_REPOSITORY_CLEANUP.md)) e rimane consultabile nello storico Git (tag `v1.3.1-pre-v1.4-baseline`, commit `0c7e30f`).
