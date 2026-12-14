# Guida al Cablaggio Hardware — FT702LT Wind DAQ (V1.3.1)

## 1. Architettura Hardware Primaria (Direct USB-RS485)

```text
Alimentatore 24 V DC ──► FT702LT (Digitale RS485) ──► DSD TECH USB-RS485 ──► Porta COM Windows (Python V1.3.1)
```

- **Sorgente hardware unica prevista:** convertitore **DSD TECH USB-RS485** gestito direttamente da Python tramite `PySerial`.
- **Nessuna dipendenza da Arduino o LabVIEW** (assicurarsi che nessun altro programma occupi la porta COM).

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
5. **Prima prova sicura:** aprire la porta a `19200` baud (oppure `9600` se di fabbrica), `8N1`, flow control `None`, con **`Attiva CU` deselezionato** (ascolto passivo).

---

## 4. Percorso Legacy Temporaneo Arduino (`FA05 PENDING HARDWARE`)

Il cablaggio legacy `FT702LT → MAX485 → Arduino Uno R3 (D8=RO, D9=DI, D4=DE/RE) → USB` e il firmware in `firmware/ft702lt_uno/` restano temporaneamente nel repository esclusivamente fino al superamento della validazione fisica Direct USB-RS485 ([05_TEST_AND_HARDWARE_GATE_AUDIT.md](audit/05_TEST_AND_HARDWARE_GATE_AUDIT.md)).
