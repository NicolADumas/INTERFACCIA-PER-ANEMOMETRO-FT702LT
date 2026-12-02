# Procedura di Validazione Hardware e Metrologica — FT702LT

> [!IMPORTANT]
> La verifica funzionale del software (unit test, integrazione e simulazione) **NON** equivale alla validazione sperimentale o metrologica del sistema fisico di misura. Il sistema **non può essere dichiarato calibrato o metrologicamente certificato** sulla sola base dei test software.

## 1. Specifiche Dichiarate dal Produttore (FT702LT — Manuale A4206-4-EN)

| Parametro | Specifica dichiarata |
|---|---|
| Campo di misura velocità | `0.0 – 50.0 m/s` (variante standard Polar) |
| Risoluzione velocità | `0.1 m/s` |
| Accuratezza velocità | `±0.5 m/s` (0–15 m/s); `±4%` (>15–50 m/s) |
| Campo di misura direzione | `0 – 359°` |
| Risoluzione direzione | `1°` |
| Accuratezza direzione | `±2°` entro ±10° dal datum 0°; `±4°` oltre ±10° |
| Alimentazione | `20 – 30 V DC` (nominale 24 V DC) |
| Consumo (riscaldatore OFF / ON) | ~25–31 mA / fino a 4 A default (max 6 A / 99 W) |

## 2. Fonti di Incertezza e Limitazioni del Sistema DAQ

1. **Effetti del filtro interno FT702LT (`FL`)**: il sensore può avere un filtro digitale interno attivo che smorza le fluttuazioni rapide; verificare la configurazione `FL` prima di campagne ad alta frequenza.
2. **Latenza seriale e di elaborazione**: ogni ciclo di interrogazione include trasmissione `WV?` (~6 ms a 19200 baud), elaborazione interna QUERY (fino a 50 ms), ritardo configurato `DL` (es. 50 ms) e ricezione risposta (~12 ms a 19200 baud), più latenza USB-seriale verso PC.
3. **Jitter di acquisizione e asincronia dei clock**: Arduino Uno R3 e PC non condividono un clock hardware sincronizzato; `arduino_ms` marca il completamento lato MCU, mentre `received_monotonic_ns` marca la ricezione lato PC.
4. **Incertezza di orientamento fisico**: errori di allineamento del riferimento 0° del sensore rispetto al Nord geografico si propagano direttamente come bias sistematico sulla direzione (compensabile solo se misurato con bussola/riferimento noto e inserito come offset software).
5. **Condizioni di montaggio**: ostacoli vicini, scie del palo, turbolenza da tetto e inclinazione del supporto influenzano sia il modulo che la direzione del vento.
6. **Velocità massima vs raffica meteorologica**: il parametro `speed_max_mps` rappresenta il massimo istantaneo/campionato nel periodo e non una raffica standardizzata WMO (che richiede finestra mobile dedicata, tipicamente 3 s).

## 3. Checklist di Validazione Hardware Reale (PHASE 08)

Eseguire i passi in ordine rigoroso annotando l'esito reale:

| Passo | Verifica | Criterio di Accettazione | Stato |
|---|---|---|---|
| 1 | Controllo cablaggio senza alimentazione | Nessun corto tra 24 V, 5 V, GND e linee RS485; pull-down 10 kΩ presente su D4 | `NOT_STARTED` |
| 2 | Controllo tensione alimentazione | Alimentatore a vuoto `24.0 V ± 1.0 V`, corrente limite adeguata | `NOT_STARTED` |
| 3 | Boot Arduino via USB (115200 8N1) | Ricezione `#BOOT`, `#CONFIG`, `#READY` in GUI | `NOT_STARTED` |
| 4 | Verifica linee RS485 e polarità A/B | Nessuna contesa sul bus; in assenza di risposta provare inversione A/B | `NOT_STARTED` |
| 5 | Verifica baud rate sensore | Uso `#PROBE_BAUD` (19200 e 9600 baud) senza modificare EEPROM sensore | `NOT_STARTED` |
| 6 | Prima interrogazione `WV?` | Risposta `$WI,WVP=...,...,0*XX` con stato GUI `LIVE` | `NOT_STARTED` |
| 7 | Controllo checksum | 0 errori checksum su almeno 100 campioni consecutivi | `NOT_STARTED` |
| 8 | Misurazione frequenza reale | Frequenza stabile ~5.0 Hz (o compatibile con `DL` configurato) | `NOT_STARTED` |
| 9 | Verifica lettura velocità | Risposta coerente in aria ferma (~0.0 m/s → `CALMA`) e flusso d'aria controllato | `NOT_STARTED` |
| 10 | Verifica convenzione direzionale | Flusso da Nord → 0°, da Est → 90°, da Sud → 180°, da Ovest → 270° | `NOT_STARTED` |
| 11 | Orientamento rispetto a riferimento noto | Allineamento datum sensore a riferimento noto e misura angolo di montaggio | `NOT_STARTED` |
| 12 | Verifica offset software | Applicazione offset e verifica conservazione `wind_dir_raw_deg` e `wind_dir_corrected_deg` | `NOT_STARTED` |
| 13 | Registrazione sessione reale | Sessione ≥ 5 min in `SNAPSHOT` e `INTERVAL_MEAN` con `session.sqlite3` integro | `NOT_STARTED` |
| 14 | Confronto grezzi vs Lookup Table | Coerenza matematica tra `raw_samples` e `lookup_rows` per ciascuna finestra | `NOT_STARTED` |
| 15 | Verifica esportazione CSV | Apertura corretta file Standard UTF-8 e profilo Excel IT (`;` e `,`) | `NOT_STARTED` |
| 16 | Confronto con strumento di riferimento | Confronto affiancato con anemometro calibrato (se disponibile) e stima scostamenti | `NOT_STARTED` |
