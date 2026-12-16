# Audit Finale — Semplificazione DAQ, Validazione Bussola e Stato Architetturale (V1.4)

> **Data:** 2026-12-16  
> **Versione:** `FT702LT V1.4 — WIND MONITORING & SENSOR CONTROL`  
> **Branch Git:** `v1.4-essential-interface` (baseline V1.3.1 preservata nel tag `v1.3.1-pre-v1.4-baseline`, commit `0c7e30f`)  
> **Stato Gate 1 (Bussola):** **`COMPASS SOFTWARE VERIFIED — PHYSICAL ACCEPTANCE PENDING`** (vedi [WIND_COMPASS_VALIDATION.md](WIND_COMPASS_VALIDATION.md))  
> **Stato Gate 2 (Rimozione DAQ Statistico):** **`STATISTICAL DAQ REMOVED — NO ORPHAN DEPENDENCIES`**  
> **Stato Gate Fisico (`FA05`):** **`PRELIMINARY CU EVIDENCE ON COM4 (987/987) — FULL HARDWARE GATE PENDING`**

---

## 1. Sintesi delle Modifiche Eseguite (Fasi 1–6)

1. **Rilevamento COM & Hardening Setup Guidato (verificato su COM4 reale):**
   - `gui_python/communication/port_manager.py`: aggiunti `normalize_port_name()`, fallback su Registro di Windows (`HKLM\HARDWARE\DEVICEMAP\SERIALCOMM`) e riconoscimento convertitori USB-RS485 (`FTDI`, `DSD`, `VCP`, `CH340`, `CP210`, `Prolific`). Verificato il rilevamento diretto di `COM4` (`USB Serial Port (COM4)`, `VID:PID=0403:6001`, FTDI DSD TECH).
   - `gui_python/gui/sensor_setup_dialog.py` e `sensor_control_window.py`: combo COM editabile (inserimento manuale es. `COM4`), auto-rilevamento hot-plug USB ogni `1,5 s` a porta chiusa e diagnostica di apertura trasparente.
2. **Fase 1 — Validazione e Smorzamento Opzionale Bussola ([WIND_COMPASS_VALIDATION.md](WIND_COMPASS_VALIDATION.md)):**
   - Verificata la catena completa su frame reale `$WIMWV,266,R,000.0,M,A*3C`: decodifica, convenzione meteorologica, offset, stato `CALMA` preservato rigidamente a **`0.0 m/s`** (nessun innalzamento arbitrario).
   - Introdotto in `gui_python/gui/widgets/wind_compass.py` lo smorzamento circolare **puramente grafico, opzionale e disattivabile** (`Smorzamento grafico lancetta`) con percorso angolare minimo `delta = ((target - current + 180) % 360) - 180` e timer Zero-Work (`33 ms`) che si arresta automaticamente a convergenza, in calma, a disconnessione o quando disattivato.
3. **Fase 2 & Fase 5 — Rimozione Definitiva DAQ Statistico e Riorganizzazione Layout:**
   - Eliminati integralmente **8 moduli** (`3` GUI + `5` backend — vedi [STATISTICAL_DAQ_ARCHIVED.md](../archive/STATISTICAL_DAQ_ARCHIVED.md)) e **3 file di test esclusivi** (`test_circular_statistics.py`, `test_sampling.py`, `test_statistics.py`).
   - Rimossi da `MainWindow` `MeasurementPanel`, `LookupTableWidget`, `StatisticsPanel`, `QTabWidget` e `lower_splitter`.
   - `DiagnosticsPanel` promosso a **pannello autonomo** nella fascia inferiore; lo spazio verticale recuperato è stato riassegnato a Grafici + Bussola (`72/28` in `COMPACT`/`STANDARD`, `76/24` in `FULL_HD`/`EXTENDED`/`ULTRA`) preservando integralmente il Design System V1.1, Responsive Controller, Display Settings, Preferences, cache `QPixmap` e QSS.
   - Verificati **`0` riferimenti orfani** e **`0` cicli di importazione** su tutto `gui_python/`.

---

## 2. Confronto Quantitativo Prima / Dopo (Metriche Verificate)

| Metrica | V1.4 Pre-Rimozione DAQ | V1.4 Post-Semplificazione (Attuale) | Variazione |
|---|---:|---:|---:|
| File Python in `gui_python/` | `45` (`38` operativi) | **`37` (`30` operativi)** | **`-8` moduli (`-21,1%`)** |
| Righe di codice (`LOC`, `gui_python/`) | `14.701` | **`12.660`** | **`-2.041` LOC (`-13,9%`)** |
| Classi Python (`gui_python/`) | `90` | **`73`** | **`-17` classi (`-18,9%`)** |
| Funzioni / Metodi (`gui_python/`) | `510` | **`433`** | **`-77` funzioni (`-15,1%`)** |
| Nodi / Archi / Community Graphify | `1.749` / `4.917` / `90` | **`1.570` / `4.153` / `86`** | `-179` nodi, `-764` archi |
| Cicli di importazione | `0` | **`0`** | Invariato |
| Thread CU (`MainWindow` live) | `3` | **`3`** *(valutazione Fase 4 sotto)* | Invariato (in attesa approvazione) |
| Thread QUERY (`SensorControlWindow` idle) | `1` (+ `1` effimero on-demand) | **`1`** (+ `1` effimero on-demand) | Invariato |
| Timer Qt in `MainWindow` | `1` (`66 ms` Zero-Work) | **`1` (`66 ms` Zero-Work)** + `1` opzionale bussola (`33 ms`, fermo a riposo) | +1 solo se animazione attiva |
| Buffer RAM in CU | `5` (Framing `512 B`, Queue `2048`, Ring `12.000`, LUT FIFO `2.000`, Diag `150`) | **`4`** (Framing `512 B`, Queue `2048`, Ring `12.000`, Diag `150`) | **`-1` buffer (LUT rimossa)** |
| Contatori `RevisionSnapshot` | `7` | **`4`** | **`-3` revisioni** |
| Test automatici Pytest | `180 / 180 PASS` (`22` file, `153,90 s`) | **`158 / 158 PASS`** (`20` file, `72,15 s`) | `-22` netti (rimossi obsoleti + nuovi test bussola & setup) |
| CPU CU Live `5 Hz` (`15 s`) | `9,26%` 1-core (`1,16%` tot) | **`6,66%` 1-core (`0,83%` tot)** | **`-28,1%` CPU** |
| CPU Soak `600 s` @ `5 Hz` | `10,97%` 1-core (`1,37%` tot) | **`7,38%` 1-core (`0,92%` tot)** | **`-32,7%` CPU** |
| Working Set picco Soak `600 s` | `135,58 MB` | **`131,99 MB`** | **`-3,59 MB`** |
| Delta Private Memory Soak `600 s` | `+2,76 MB` (`324,26 → 327,02 MB`) | **`+1,87 MB`** (`320,48 → 322,35 MB`) | **`-0,89 MB` delta** |
| Campioni Soak `600 s` / Errori / Drop | `3.000 / 3.000` RAW, `600` LUT, `0` err, `0` drop | **`3.000 / 3.000`** validi in Ring Buffer, **`0` err, `0` drop** | Integrità 100% preservata |

*Fonte benchmark e soak test: `benchmarks/results/v14_monitoring_soak_600s.json` (Windows 11, Python `3.14.0`, 8 CPU logiche, Qt `offscreen`, mock seriale confinato in `tests/helpers/mock_rs485.py`).*

---

## 3. Valutazione Architetturale Fase 4 (In Attesa di Approvazione Utente)

In conformità al vincolo di Fase 4, **nessun meccanismo funzionante di concorrenza, Zero-Work o Ring Buffer è stato alterato senza approvazione esplicita dell'utente**. L'analisi post-rimozione evidenzia tuttavia nuove opportunità documentate nei relativi audit:

| Sottosistema | Stato Attuale (Funzionante & Verificato) | Opportunità di Semplificazione Post-Rimozione DAQ | Raccomandazione Tecnica | Decisione Richiesta |
|---|---|---|---|---|
| **Concorrenza CU (`3` vs `2` thread)** | `3` thread (`Qt MainThread`, `DirectRS485Worker`, `AcquisitionControllerLoop`) + `queue.Queue(2048)` | Eliminato `MeasurementPeriodManager`, `_dispatch_loop` non esegue più `tick()` periodici ma inoltra soltanto gli eventi a `ApplicationState` e `AcquisitionBuffer`. Il passaggio a **2 thread** (`Qt MainThread` + `DirectRS485Worker`, con drenaggio bounded nel thread GUI oppure aggiornamento diretto thread-safe dal worker seriale) eliminerebbe 1 thread, `AcquisitionControllerLoop` e ~120 LOC di sincronizzazione. | **Opzione A (Consigliata se si privilegia massima stabilità):** mantenere i `3` thread attuali (`0,92%` CPU tot, `0` drop su `600 s`).<br>**Opzione B (Consigliata se si privilegia massima semplicità didattica):** unificare a `2` thread eliminando `_dispatch_loop` in un passo mirato con piena regressione. | **In attesa di approvazione utente** *(dettagli in [MULTITHREADING_EVALUATION.md](MULTITHREADING_EVALUATION.md))* |
| **Zero-Work & `RevisionSnapshot`** | `4` contatori (`acquisition_rev`, `buffer_rev`, `connection_rev`, `diagnostics_rev`) + `QTimer` `66 ms` | Già ridotto del `43%` (da `7` a `4` campi); mantiene l'idle CU a `0,07%` CPU totale e impedisce ridisegni superflui di PyQtGraph/bussola. | **MANTENERE:** complessità ormai minima (~40 LOC) e beneficio misurato elevatissimo. | **Conferma mantenimento** *(dettagli in [RENDERING_EVALUATION.md](RENDERING_EVALUATION.md))* |
| **Ring Buffer NumPy (`12.000` campioni) & Downsampling** | Unico buffer circolare `O(1)` (`~384 KB` RAM) per grafici `30–600 s` fino a `5–20 Hz` | Già unico buffer di misura rimasto dopo la rimozione della LUT FIFO. | **MANTENERE:** semplice, deterministico, memoria fissa `O(1)` e zero allocazioni a regime. | **Conferma mantenimento** *(dettagli in [BUFFER_ARCHITECTURE_AUDIT.md](BUFFER_ARCHITECTURE_AUDIT.md))* |

---

## 4. Evidenza Hardware Preliminare vs Gate Fisico Residuo (`FA05`)

È fondamentale distinguere nettamente la validazione software con mock dalla validazione fisica sul trasduttore reale:

- **Evidenza preliminare positiva su hardware reale (CU su `COM4`):**
  - Adattatore: **DSD TECH USB-RS485 (FTDI)** rilevato su **`COM4`**, `19200` baud, `8N1`.
  - Sessione live osservata: **`987` campioni ricevuti**, **`987` validi**, **`0` invalidi**, **`0` errori checksum**, **`0` timeout**, **`0` campioni persi**.
  - Ultimo frame reale osservato: **`$WIMWV,266,R,000.0,M,A*3C`** (velocità `0,0 m/s` → stato `CALMA` legittimo).
- **Verifiche fisiche ancora APERTE prima della chiusura definitiva del gate hardware (`FA05`):**
  1. Accettazione visiva e fisica in campo della bussola (`WIND_COMPASS_VALIDATION.md` — Gate 1): risposta con vento reale `> 0 m/s`, transizione calma ↔ vento e gradimento dello smorzamento grafico opzionale.
  2. Prova completa modalità **QUERY (`SensorControlWindow`)**: procedura `CUD` entro `4 s` dall'accensione `24 V DC`, verifica `SV?`, `SN?`, `ID?`, `DL?`, `ER?`, `WV?` singola e comandi abilitati.
  3. Attivazione controllata `CUE`, verifica frequenza reale, disconnessione/riconnessione manuale e cambio modalità tramite spegnimento manuale `24 V DC` + riavvio applicazione.
  4. Decisione esplicita dell'utente sulla rimozione definitiva dei residui legacy Arduino (`firmware/ft702lt_uno/`, `serial_worker.py`, `serial_protocol.py`) al termine di `FA05`.
