# V1.3 Phase A — Temporary RAM Memory & Buffer Audit

**Data:** 2026-12-14  
**Principio V1.3:** **Tutti i dati delle misure sono strettamente temporanei in RAM, limitati in memoria (`O(1)` a regime) e persi alla chiusura dell'applicazione. Nessun nuovo meccanismo di persistenza sostitutivo verrà introdotto.**

---

## 1. Inventario di Tutte le Strutture Dati in RAM Attuali

| Struttura | Modulo | Tipo / Capacità | Crescita nel tempo | Footprint stimato a regime | Stato V1.3 |
|---|---|---|---|---:|---|
| **Ring Buffer Live Plot** | `AcquisitionBuffer` (`acquisition_buffer.py`) | 4 array NumPy preallocati (`int64`, `float64`, `float64`, `bool`), default `12.000` campioni (`600 s` @ `20 Hz` o `40 min` @ `5 Hz`) | **Costante O(1)** (verificato su `10M` inserimenti: `<= 1.0 MB` delta!) | `~300 KB` | **KEEP** |
| **Coda Eventi Inter-Thread** | `AcquisitionController._event_queue` | `queue.Queue(maxsize=2048)` | **Costante O(1)** (overflow controllato & contato) | `< 1 MB` | **KEEP** |
| **Coda Storage SQLite** | `SessionStorage._queue` | `queue.Queue(maxsize=4096)` | Limitata | `~2 MB` | **REMOVE** (FA04) |
| **Framing Buffer RX RS485** | `FT702LTStreamFramingBuffer._buf` | `bytearray`, hard cap **`512 byte`** (`128 B/frame`) | **Costante O(1)** (verificato su `100 KB` rumore) | `512 B` | **KEEP** |
| **SamplingScheduler Buckets** | `SamplingScheduler._buckets` | `dict[int, list[WindSample]]` (solo intervalli ancora aperti) | Limitato all'intervallo corrente `Ts` (`5 Hz × Ts`, svuotato ad ogni `advance_to()`) | `< 10 KB` (a `Ts=1 s`) – `~1.8 MB` (a `Ts=3600 s`) | **KEEP** |
| **Lookup Table Preview RAM** | `SessionManager._preview_rows` + `LookupTableModel._rows` | `deque(maxlen=2000)` + copia `list` in Qt model (`2000` `LookupRow`) | **Costante O(1)** oltre `maxlen` | `~1.6 MB` (entrambe le viste) | **KEEP / CONFIGURE** (vedi §2) |
| **Accumulatori Statistiche** | `RawLogger` + `_OnlineLutStats` | `13` scalari `float`/`int` (Welford + `sum_sin/cos/u/v`) | **Strettamente O(1)** (`~200 B` anche dopo mesi!) | `< 1 KB` | **MERGE** in unico `OnlineWindStatistics` |
| **Finestre Diagnostica** | `_rate_timestamps_ns` (`deque(maxlen=100)`), `_jitter_ms_window` (`deque(maxlen=200)`), `_fault_events` (`deque(maxlen=200)`), `ReconnectManager._history` (`<= 200`), `DiagnosticsPanel.log_view` (`maxBlockCount=500`) | Tutti `deque` / Qt block cap limitati | **Costante O(1)** | `< 200 KB` | **KEEP / SIMPLIFY** |

### Verifica Allocazioni, Copie e Downsampling
- `AcquisitionBuffer.get_window_data(window_s, max_points)`: restituisce slice NumPy della sola finestra richiesta (`10–600 s`) con **downsampling min-max peak-preserving** oltre `2000` punti, preservando `NaN` (gap errori/mancanti) e picchi reali senza mai mutare i dati grezzi del buffer.
- `AcquisitionBuffer.revision` + `RevisionSnapshot`: garantiscono **Zero-Work** quando nessun nuovo campione è arrivato.
- **Unica attenzione su copie evitabili:** `SessionManager.get_preview_rows()` crea una `list(self._preview_rows)` (2000 riferimenti, ~16 KB) ad ogni nuova riga LUT; in `FA07` il costo resta trascurabile (`< 0.05 ms` a `1 Hz`), ma può essere ulteriormente alleggerito passando solo un indice/revisione o evitando la copia se `lut_rev` è invariata (già protetto dal `lut_rev` check in `MainWindow._refresh_ui`!).

---

## 2. Alternative per la Retention Limitata della Lookup Table Temporanea in RAM

Senza SQLite, le righe più vecchie oltre la capacità massima della Lookup Table in RAM vengono scartate in modalità FIFO (ring buffer). Ecco le **3 opzioni** da sottoporre all'utente:

| Opzione | Capacità | Copertura @ `Ts = 1 s` | Copertura @ `Ts = 10 s` | RAM Stimata (`deque` + Qt model) | Pro / Contro |
|---|---|---|---|---:|---|
| **Opzione A (Consigliata)** — Ring Buffer fisso `2.000` righe | `2.000` `LookupRow` | `33 min` | `5 h 33 min` | `~1.6 MB` | Già collaudata in V1.2.1; zero overhead UI; rapidissimo `sync_live_rows` |
| **Opzione B** — Ring Buffer fisso `5.000` righe | `5.000` `LookupRow` | `1 h 23 min` | `13 h 53 min` | `~4.0 MB` | Maggiore storico consultabile in tabella con RAM ancora irrisoria |
| **Opzione C** — Capacità configurabile in `default_config.json` (`1.000`–`10.000`, default `2.000`) | `1.000`–`10.000` | `16 min`–`2 h 46 min` | `2 h 46 min`–`27 h 46 min` | `0.8–8.0 MB` | Massima flessibilità con tetto rigido di sicurezza |

---

## 3. Semantica Critica: Statistiche Cumulative del Periodo vs Finestra Visibile

> [!IMPORTANT]
> **Distinzione scientifica fondamentale da preservare in V1.3:**
> - **Grafico Live (`AcquisitionBuffer`)**: mostra una **finestra scorrevole limitata** (`10–600 s`, max `12.000` campioni). I campioni più vecchi escono dal grafico.
> - **Lookup Table Temporanea (`deque(maxlen=N)`)**: conserva le **ultime `N` righe** (es. `2.000`).
> - **Statistiche del Periodo (`OnlineWindStatistics`, algoritmi Welford + somme trigonometriche)**: sono **cumulative dall'avvio del periodo corrente (o dall'ultimo Reset)** con memoria **costante O(1)** (`< 1 KB`), **NON** limitate alle sole righe rimaste nel ring buffer del grafico o della LUT!

### Implicazioni operative da mostrare chiaramente in GUI (`FA07`/`FA10`)
- Se un periodo supera le `2.000` righe LUT, l'etichetta della tabella deve indicare esplicitamente: *"Visualizzate le ultime 2000 righe in RAM su N generate nel periodo (statistiche cumulative sull'intero periodo)"*.
- Premere **Reset periodo** azzera simultaneamente: ring buffer LUT, contatori del periodo e accumulatori `OnlineWindStatistics` (riportando `t = 0`), così da evitare qualsiasi ambiguità tra dati nuovi e precedenti.
