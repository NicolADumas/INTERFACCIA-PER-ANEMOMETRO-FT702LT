# FT702LT V1.4 — Real-Time Wind Monitoring

Applicazione desktop scientifica in Python dedicata al monitoraggio continuo in tempo reale delle misure reali dell'anemometro a risonanza acustica **FT Technologies FT702LT** in modalità **Continuous Update (`CU`)** (*Corso di Sensors and Transducers — Politecnico di Bari*).

> **Stato corrente:** `FT702LT V1.4 — REAL-TIME WIND MONITORING` (Architettura **CU-Only**)  
> - **Software:** `150/150` test Pytest PASS (`20` file, exit `0`) + soak test software `600 s` (`0,92%` CPU tot, `0` errori, `0` drop) + Graphify sincronizzato (`1.182` nodi, `3.261` archi, `0` cicli).  
> - **Hardware:** evidenza preliminare positiva in CU su `COM4` (DSD TECH FTDI `19200 8N1`, `987/987` campioni validi, frame `$WIMWV,266,R,000.0,M,A*3C`); prove fisiche residue (bussola con vento `> 0 m/s`, power-cycle `CUD`/`CUE`) ancora **`PENDING`**.
>
> Collegamento diretto **FT702LT → DSD TECH USB-RS485 → PySerial**:
> - **Avvio diretto al Setup Sensore (`GuidedSensorSetupDialog`):** rilevamento COM automatico / hot-plug USB / inserimento manuale, apertura seriale, verifica e configurazione automatica CU (`ascolto passivo → SV? → CUD 4 s / CUE`), accesso all'interfaccia principale solo a sensore verificato.
> - **Finestra Principale CU (`MainWindow`):** grafico unificato velocità (ciano, asse Y sinistro) + direzione geografica (arancione `0–360°`, asse Y destro), bussola (`Nord geografico verificato` + offset + smorzamento grafico opzionale), KPI essenziali, diagnostica seriale collassabile (`Mostra/Nascondi diagnostica`, nascosta di default) e Design System V1.1 completo.
>
> Nessun firmware/codice Arduino, nessun ambiente QUERY, nessun Mode Selector, nessun database, nessuno storage misure su disco, nessuna esportazione, nessuna simulazione runtime e nessun sottosistema statistico/Lookup Table. Lo storico pre-pulizia è integralmente preservato nei tag Git `v1.2.1-pre-v1.3-baseline` (`eacc2c9`) e `v1.3.1-pre-v1.4-baseline` (`0c7e30f`).

---

## Requisiti e Installazione (Windows 10/11)

- Python **3.11+** (verificato su Python `3.14.0`)
- Dipendenze runtime: `PySide6`, `pyqtgraph`, `numpy`, `pyserial`

```powershell
# Setup iniziale ambiente virtuale (.venv) e dipendenze
.\setup_windows.bat
```

---

## Avvio dell'Applicazione

```powershell
.\run_windows.bat
# oppure:
.\.venv\Scripts\python.exe -m gui_python.main
```

Flusso di avvio diretto:
`AVVIO → SENSOR SETUP → APERTURA COM → VERIFICA E CONFIGURAZIONE CU → INTERFACCIA PRINCIPALE`.

Opzioni CLI opzionali:
- `--config <percorso.json>` — file di configurazione personalizzato.
- `--log-level {DEBUG,INFO,WARNING,ERROR}` — livello logging console.

---

## Verifica Automatica (Software)

```powershell
# Suite completa di regressione V1.4 CU-Only (150 test, mock seriali confinati in tests/)
.\.venv\Scripts\python.exe -m pytest -q

# Benchmark CU / Idle + Soak test software da 10 minuti (600 s)
.\.venv\Scripts\python.exe benchmarks\v14_benchmark_and_soak.py --out benchmarks\results\v14_monitoring_soak_600s.json
```

---

## Documentazione Principale (Sincronizzata con V1.4 CU-Only)

- **[Stato Finale Completo del Sistema (`FINAL_SYSTEM_STATE.md`)](docs/FINAL_SYSTEM_STATE.md)** — **Riferimento principale per lo studio universitario.**
- [Report Pulizia Finale Repository & Rimozione Arduino (`audit/FINAL_REPOSITORY_CLEANUP.md`)](docs/audit/FINAL_REPOSITORY_CLEANUP.md)
- [Report Semplificazione CU-Only (`audit/FINAL_CU_ONLY_SIMPLIFICATION.md`)](docs/audit/FINAL_CU_ONLY_SIMPLIFICATION.md)
- [Rifinitura GUI Finestra CU (`audit/CU_WINDOW_GUI_REFINEMENT.md`)](docs/audit/CU_WINDOW_GUI_REFINEMENT.md)
- [Validazione Bussola (`audit/WIND_COMPASS_VALIDATION.md`)](docs/audit/WIND_COMPASS_VALIDATION.md) — **Gate 1.**
- [Studio Scientifico FT702LT (`FT702LT_SENSOR_STUDY.md`)](docs/FT702LT_SENSOR_STUDY.md)
- [Rapporto Protocollo RS485 (`FT702LT_PROTOCOL_REPORT.md`)](docs/FT702LT_PROTOCOL_REPORT.md)
- [Conformità Protocollo (`FT702LT_PROTOCOL_COMPLIANCE.md`)](docs/FT702LT_PROTOCOL_COMPLIANCE.md)
- [Funzionamento Continuous Update (`FT702LT_OPERATING_MODES.md`)](docs/FT702LT_OPERATING_MODES.md)
- [Architettura Software (`ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [Algoritmi Scientifici e Cinematica Bussola (`SCIENTIFIC_ALGORITHMS.md`)](docs/SCIENTIFIC_ALGORITHMS.md)
- [Guida al Cablaggio Hardware (`WIRING.md`)](docs/WIRING.md)
- [Guida all'Interfaccia Utente (`USER_GUIDE.md`)](docs/USER_GUIDE.md)
- [Report Test e Benchmark (`TEST_REPORT.md`)](docs/TEST_REPORT.md)
- [Cronologia Versioni (`CHANGELOG.md`)](docs/CHANGELOG.md)
- [Checkpoint V1.4 (`V14_PROGRESS.md`)](docs/V14_PROGRESS.md)
- [Archivio DAQ Statistico Rimosso (`archive/STATISTICAL_DAQ_ARCHIVED.md`)](docs/archive/STATISTICAL_DAQ_ARCHIVED.md)
