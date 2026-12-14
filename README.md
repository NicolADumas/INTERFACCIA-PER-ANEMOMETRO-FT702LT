# FT702LT Wind DAQ — V1.3.1 (Single Hardware Source — University Edition)

Applicazione desktop scientifica in Python per l'acquisizione, la validazione, l'elaborazione statistica e la visualizzazione in tempo reale delle misure reali di velocità e direzione del vento provenienti dall'anemometro ultrasonico **FT Technologies FT702LT** (*Corso di Sensors and Transducers — Politecnico di Bari*).

> **Stato corrente:** `V1.3.1 — SOFTWARE COMPLETE — HARDWARE VALIDATION PENDING`
> L'applicazione è esclusivamente uno strumento di misura reale in RAM temporanea (nessun database, nessuna esportazione, nessuna simulazione runtime). Il percorso legacy Arduino Uno R3 resta temporaneamente isolato nel repository fino al completamento della validazione fisica sul convertitore **DSD TECH USB-RS485** con il sensore reale (`FA05`).

---

## Requisiti e Installazione (Windows 10/11)

- Python **3.11+** (verificato su Python `3.14.0`)
- Dipendenze runtime: `PySide6`, `pyqtgraph`, `numpy`, `pyserial`

```powershell
# Setup iniziale ambiente virtuale (.venv) e dipendenze
.\setup_windows.bat
```

In alternativa, manualmente:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## Avvio dell'Applicazione

```powershell
.\run_windows.bat
# oppure:
.\.venv\Scripts\python.exe -m gui_python.main
```

Opzioni CLI supportate:
- `--config <percorso.json>` — file di configurazione personalizzato.
- `--log-level {DEBUG,INFO,WARNING,ERROR}` — livello dei log su console (nessun file di log viene scritto su disco).

---

## Utilizzo Rapido

1. **Avvio senza sensore:** l'applicazione si avvia in stato **`DISCONNESSO`**, con grafici vuoti (`t ≥ 0 s`), bussola senza ago attivo (`---°`), velocità `--.- m/s`, frequenza `N/D`, Lookup Table vuota, statistiche `N/D` e pulsante **Inizia misurazione** disabilitato. Nessuna porta COM viene aperta automaticamente e nessun campione artificiale viene generato.
2. **Connessione Direct USB-RS485 (DSD TECH):**
   - Alimentare l'FT702LT a `24 V DC` e collegare il convertitore DSD TECH USB-RS485 al PC (chiudendo eventuali altri software sulla stessa porta COM).
   - Selezionare la porta COM, il baud rate (`19200` predefinito o `9600`), lasciare `Attiva CU` deselezionato per ascolto passivo oppure abilitarlo impostando l'intervallo di acquisizione (`0,2 s` = `5,0 Hz` nominale).
   - Premere **Connetti**.
3. **Periodo di Misurazione (RAM temporanea):**
   - Scegliere il periodo di campionamento `Ts` (`0,2 s` – `3600 s`) e la modalità (`SNAPSHOT` o `MEDIA INTERVALLO`).
   - Premere **Inizia misurazione** per popolare la Lookup Table temporanea (buffer FIFO fino a `2.000` righe) e le statistiche cumulative (lineari, circolari e vettoriali).
   - Alla disconnessione o al termine, le misure acquisite restano consultabili in RAM fino a **Reset periodo** o alla chiusura dell'applicazione.

---

## Verifica Automatica (Software)

```powershell
# Suite completa (169 test su mock seriali confinati in tests/helpers/)
.\.venv\Scripts\python.exe -m pytest -v

# Benchmark software V1.3.1 (30 s per scenario)
.\.venv\Scripts\python.exe benchmarks\v13_benchmark_and_soak.py --mode bench --duration 30 --out benchmarks\results\v131_benchmark.json
```

---

## Documentazione Principale (Sincronizzata con V1.3.1)

- [Stato Finale Completo del Sistema (`FINAL_SYSTEM_STATE.md`)](docs/FINAL_SYSTEM_STATE.md) — **Documento principale per lo studio del progetto.**
- [Architettura Software](docs/ARCHITECTURE.md)
- [Algoritmi Scientifici e Protocollo FT702LT](docs/SCIENTIFIC_ALGORITHMS.md)
- [Guida al Cablaggio Hardware](docs/WIRING.md)
- [Guida all'Interfaccia Utente](docs/USER_GUIDE.md)
- [Report di Verifica e Test](docs/TEST_REPORT.md)
- [Cronologia delle Versioni (`CHANGELOG.md`)](docs/CHANGELOG.md)
- [Audit Stato dell'Arte (`docs/audit/`)](docs/audit/00_SYSTEM_AUDIT_SUMMARY.md)
- [Archivio Storico (`docs/archive/`)](docs/archive/HISTORICAL_RELEASES.md)
