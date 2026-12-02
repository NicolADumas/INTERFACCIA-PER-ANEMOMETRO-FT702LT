# FT702LT — Wind Acquisition & Analysis System

Sistema completo modulare DAQ (Data Acquisition) per l'acquisizione, visualizzazione in tempo reale, registrazione SQLite e analisi statistica sperimentale di velocità e direzione del vento tramite anemometro ultrasonico digitale **FT Technologies FT702LT (RS485)**, **MAX485** e **Arduino Uno R3**.

```text
FT702LT (RS485, 24V DC) ──► MAX485 ──► Arduino Uno R3 (AltSoftSerial) ──► USB 115200 ──► Python DAQ GUI (PySide6)
```

## Caratteristiche Principali

- **Firmware Embedded Arduino Uno R3** (`firmware/ft702lt_uno/`): polling non bloccante (macchina a stati basata su `millis()` overflow-safe, max 5 Hz), half-duplex RS485 tramite `AltSoftSerial` (D8 RX, D9 TX, D4 DE/RE), verifica rigorosa checksum XOR e formato Polar `$WI,WVP=...`, zero allocazioni dinamiche / zero `String`, diagnostica baud rate in sola lettura (`#PROBE_BAUD`), output CSV ASCII 5 colonne + righe di controllo `#`.
- **Applicazione Desktop Italiana** (`gui_python/`): interfaccia scientifica PySide6 + PyQtGraph con grafico velocità in tempo reale (interruzione curva su errori/timeout, finestre 10–600 s, zoom/pan, secondo grafico direzione wrap-safe), bussola meteorologica custom `QPainter` (provenienza vento, offset software bloccabile in sessione, gestione `CALMA` e dati obsoleti `STALE`).
- **Acquisizione Temporale Senza Drift**: scheduling monotono assoluto $t_n = t_0 + n \cdot T_s$ su finestre $(t_{n-1}, t_n]$, modalità **SNAPSHOT** e **MEDIA INTERVALLO**, `Ts` configurabile `0.2 – 3600 s` (default `1.0 s`).
- **Statistiche Sperimentali**: statistiche velocità (media, min, max, dev. std campionaria) e statistiche direzionali **circolari** (media circolare, risultante $R$ con rilevazione direzione indeterminata, dev. std circolare) e **vettoriali ponderate**, escludendo invalidi e calma.
- **Persistenza SQLite & Export Atomico**: storage autorevole `session.sqlite3` (WAL mode, writer dedicato), crash recovery automatico all'avvio (`INTERRUPTED`), export atomico CSV Standard UTF-8 e profilo **Excel Italiano** (`;` e `,`), metadati JSON e riepilogo statistico.
- **Simulazione Senza Hardware**: simulatore integrato nella GUI (16 scenari riproducibili con seed, inclusi fault injection, disconnessione, reset Arduino e rollover `millis()`) + simulatore seriale CLI (`tools/serial_simulator.py`).

## Avvio Rapido (Windows 10/11)

```bat
REM 1. Setup automatico ambiente virtuale .venv e dipendenze
setup_windows.bat

REM 2. Avvio GUI (modalità Hardware o Simulazione da interfaccia)
run_windows.bat

REM 3. Avvio immediato in modalità Simulazione (senza hardware)
run_windows.bat --simulate

REM 4. Esecuzione suite test automatici
.venv\Scripts\python.exe -m pytest -v
```

Comandi manuali equivalenti:
```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m gui_python.main --simulate
```

## Documentazione Tecnica

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Architettura hardware/software, threading, clock e SQLite.
- [docs/WIRING.md](docs/WIRING.md) — Schema cablaggio Arduino–MAX485–FT702LT, sicurezza 24 V e bus RS485.
- [docs/SERIAL_PROTOCOL.md](docs/SERIAL_PROTOCOL.md) — Protocollo FT702LT Polar RS485, flusso USB CSV e schema LUT 24 colonne.
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — Installazione, caricamento Arduino IDE, uso GUI e simulatori.
- [docs/VALIDATION.md](docs/VALIDATION.md) — Procedura di validazione hardware reale e note metrologiche.
- [docs/TEST_REPORT.md](docs/TEST_REPORT.md) — Risultati reali di compilazione Arduino Uno R3 e suite `pytest`.
