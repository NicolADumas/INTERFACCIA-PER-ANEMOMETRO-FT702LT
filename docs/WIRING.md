# Guida al Cablaggio Hardware — FT702LT + MAX485 + Arduino Uno R3

> [!CAUTION]
> **NON COLLEGARE MAI I 24 V DC AD ARDUINO UNO O AL MODULO MAX485!**
> L'alimentazione a 24 V DC è destinata **esclusivamente** ai pin 1 e 2 dell'anemometro FT702LT. Un collegamento errato distrugge istantaneamente il microcontrollore ATmega328P e il transceiver MAX485.

## 1. Componenti Hardware

- Anemometro ultrasonico digitale **FT Technologies FT702LT (versione RS485)** — non confondere con la variante analogica 4–20 mA.
- **Arduino Uno R3** (ATmega328P, 5 V).
- Modulo transceiver half-duplex **MAX485** (alimentazione 5 V).
- Alimentatore esterno **24 V DC** (20–30 V DC ammessi dal manuale A4206-4-EN).
- Cavo USB Arduino–PC.

## 2. Dimensionamento Alimentazione 24 V DC (Riscaldatore Interno)

Secondo il manuale FT702LT (`A4206-4-EN`):
- Consumo con riscaldatore spento: ~25–31 mA a 24 V DC.
- Consumo con riscaldatore interno attivo (sistema termostatico "all-body"): limite di corrente di fabbrica fino a **4 A** (configurabile fino a 6 A, potenza massima ~99 W).
- **Raccomandazione**: utilizzare un alimentatore 24 V DC stabilizzato dimensionato per almeno **5 A** (120 W) se il riscaldatore è abilitato, oppure verificare via software del produttore che il riscaldatore sia disabilitato per prove da banco con alimentatori da laboratorio di corrente inferiore. Proteggere la linea +24 V con fusibile adeguato.

## 3. Cablaggio Arduino Uno R3 ↔ MAX485

| Pin Arduino Uno R3 | Pin MAX485 | Funzione | Note |
|---|---|---|---|
| **D8** (AltSoftSerial RX) | **RO** | Ricezione UART | Fisso su Timer1 ICP1 |
| **D9** (AltSoftSerial TX) | **DI** | Trasmissione UART | Fisso su Timer1 OC1A |
| **D4** | **DE** e **/RE** (ponticellati) | Controllo direzione RS485 | LOW = RX, HIGH = TX |
| **5V** | **VCC** | Alimentazione logica 5 V | — |
| **GND** | **GND** | Massa logica e riferimento | — |

### Note Critiche su Arduino/MAX485
- **Stato all'avvio e pull-down su DE**: durante il reset hardware di Arduino i pin GPIO sono in alta impedenza. Collegare una resistenza di **pull-down da 10 kΩ** tra **D4 (DE / /RE)** e **GND** per mantenere il MAX485 forzatamente in ricezione durante boot/reset ed evitare trasmissioni spurie sul bus RS485.
- **Vincolo Timer1**: `AltSoftSerial` occupa interamente Timer1 sull'Arduino Uno R3 e disabilita il PWM hardware sul pin **D10**. Non aggiungere librerie basate su Timer1 (es. `Servo`, `TimerOne`).

## 4. Cablaggio FT702LT (Connettore Digitale 5 Pin) ↔ MAX485

Configurazione standard del connettore multipolare a 5 pin alla base del sensore (verificare sempre sulla targhetta/manuale della specifica revisione hardware in possesso prima di dare tensione):

| Pin FT702LT | Colore cavo standard FT | Segnale | Connessione |
|---|---|---|---|
| **1** | Bianco | Alimentazione +24 V DC (20–30 V) | Positivo alimentatore 24 V DC (+Ve) |
| **2** | Marrone | Alimentazione 0 V | Negativo alimentatore 24 V DC (0 V) |
| **3** | Grigio | Data Ground (massa dati) | GND del modulo MAX485 / Arduino |
| **4** | Giallo | Data A (linea differenziale -) | Linea RS485 differenziale (verificare polarità!) |
| **5** | Verde | Data B (linea differenziale +) | Linea RS485 differenziale (verificare polarità!) |
| *Corpo/Schermo* | Calza schermata | Chassis / Shield Ground | Terra di protezione su un solo lato |

> [!WARNING]
> **Verifica obbligatoria della polarità A/B RS485**:
> La convenzione RS485 varia tra produttori di sensori e moduli MAX485. Sul FT702LT (manuale A4206-4-EN), **Pin 4 (Data A)** è la linea invertente (`-`) e **Pin 5 (Data B)** è la linea non invertente (`+`), mentre su molti moduli MAX485 il morsetto `A` è non invertente (`+`) e `B` è invertente (`-`).
> **Non assumere che A coincida con A e B con B.** In assenza di risposta valida a 19200 e 9600 baud (dopo aver verificato l'alimentazione), invertire la coppia differenziale sul morsetto MAX485 (non comporta rischi elettrici sui pin A/B entro i limiti RS485).

## 5. Bus RS485: Doppino, Terminazione, Fail-Safe e Masse

1. **Doppino intrecciato (Twisted Pair)**: usare cavo schermato a doppino intrecciato (impedenza caratteristica ~120 Ω) per Data A e Data B.
2. **Massa di riferimento dati (Pin 3 — Data Ground)**: collegare il Pin 3 al GND del MAX485 per mantenere la tensione di modo comune entro il range del transceiver (−7 V … +12 V). Non affidarsi alla sola coppia differenziale senza riferimento dati.
3. **Distinzione tra massa alimentazione, massa dati e schermatura**:
   - **0 V Alimentazione (Pin 2)**: percorso di ritorno della corrente (incluso il riscaldatore fino a 4–6 A). Tenere separato il cablaggio di potenza dal cavo dati per evitare cadute di tensione sulla massa dati.
   - **Data Ground (Pin 3)**: riferimento di segnale verso MAX485/Arduino.
   - **Schermatura (calza)**: collegare a terra/chassis preferibilmente da un solo lato (lato quadro/alimentatore) per evitare anelli di massa (*ground loops*).
4. **Terminazione da 120 Ω**:
   - Necessaria alle due estremità fisiche del bus su linee lunghe o ad alta velocità.
   - **Attenzione ai moduli MAX485 commerciali**: molti moduli breakout montano già una resistenza `R7` da 120 Ω saldata tra A e B e resistenze di pull-up/pull-down (tipicamente 10 kΩ o 20 kΩ). Verificare con multimetro la resistenza tra A e B a circuito spento prima di aggiungere resistenze esterne.
5. **Polarizzazione Fail-Safe**:
   - Quando nessuno trasmette, il bus RS485 deve restare in stato di riposo logico (`MARK` / idle) con tensione differenziale ≥ +200 mV (tipicamente resistenze di bias pull-up verso 5 V sulla linea `+` e pull-down verso GND sulla linea `-`, dimensionate in base alla terminazione presente, es. ~560–680 Ω su bus terminato 120 Ω).
6. **Protezioni EMC / Sovratensioni**:
   - Per installazioni esterne su palo/tetto prevedere diodi TVS bidirezionali specifici per RS485 (es. SM712) e scaricatori di sovratensione (SPD) su linea 24 V e bus dati.

## 6. Procedura di Controllo Preliminare (Prima di Alimentare)

1. Verificare con multimetro in continuità che **nessun cavo 24 V** sia in corto con 5 V, GND logica o linee dati.
2. Misurare a vuoto la tensione dell'alimentatore (24,0 V ± 1 V).
3. Verificare la continuità del pull-down da 10 kΩ su D4–GND.
4. Collegare prima Arduino via USB e verificare il boot (`#BOOT`, `#CONFIG`, `#READY`) a 115200 baud.
5. Alimentare quindi il sensore FT702LT e procedere con la validazione RS485 (vedi [VALIDATION.md](VALIDATION.md)).
