# V1.3 Phase A — Performance Baseline & Optimization Audit

**Data:** 2026-12-14  
**Piattaforma di misura:** Windows 10/11, `8` CPU logiche, Python `3.14.0`, PySide6 + PyQtGraph (`QT_QPA_PLATFORM=offscreen` per i benchmark automatici).  
**Principio di onestà sperimentale:** **Tutti i benchmark riportati utilizzano sorgenti simulate o mock seriali. Nessun benchmark da 30 s o 60 s certifica il funzionamento continuativo per giorni o l'hardware fisico reale.**

---

## 1. Verifica delle Ottimizzazioni Esistenti (da Preservare in V1.3)

| Ottimizzazione | Modulo | Stato Audit |
|---|---|---|
| **Architettura event-driven & Zero-Work** (`RevisionSnapshot` + `status_key` / `diag_key` / `stats_key`) | `main_window.py`, `connection_panel.py`, `statistics_panel.py`, `diagnostics_panel.py`, `wind_compass.py` | **VALIDATED — KEEP** |
| **Sospensione rendering minimizzata e tab nascoste** (`_render_suspended_minimized`, `_is_lower_panel_active`) | `main_window.py` | **VALIDATED — KEEP** |
| **Cadenze disaccoppiate GUI** (`StatisticsPanel` max `2 Hz`, `DiagnosticsPanel` max `1 Hz`, immediato su cambi stato/tab/`CRITICAL`) | `main_window.py` | **VALIDATED — KEEP** |
| **Ring Buffer NumPy O(1) + Peak-Preserving Downsampling** | `acquisition_buffer.py` | **VALIDATED — KEEP** |
| **Plot X-scroll quantizzato + `antialias=False` + `setClipToView(True)` + guard `setYRange`/`setXRange`** | `wind_speed_plot.py` | **VALIDATED — KEEP** |
| **Cache `QPixmap` quadrante statico bussola** | `wind_compass.py` | **VALIDATED — KEEP** |
| **Sync incrementale `LookupTableModel` + brush preallocati** | `lookup_table.py` | **VALIDATED — KEEP** |
| **Cache QSS per profilo responsive** | `theme.py`, `responsive_controller.py` | **VALIDATED — KEEP** |
| **Zero leak `QWidget` su dialog** (`deleteLater()` in `finally`) | `main_window.py`, `measurement_panel.py` | **VALIDATED — KEEP** |
| **Separazione thread GUI vs acquisizione** (nessuna `read()` seriale sul thread Qt) | `direct_rs485_source.py`, `acquisition_controller.py` | **VALIDATED — KEEP** |

---

## 2. Baseline Ripetibile Verificata (Confronto Storico & Stato Attuale)

> Nota: le percentuali **CPU 1-core** sono normalizzate su singolo core (`process_cpu_s / wall_s * 100`); **CPU totale** divide per `8` processori logici.

| Scenario | Artefatto Sorgente | Durata | CPU 1-core | CPU totale (8 core) | Working Set | Private Memory | `tracemalloc` peak | Handle / Thread |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Idle Disconnesso (V1.2.1 BEFORE) | `c02_v121_before.json` | `60 s` | `2.53%` | `0.32%` | `129.95 MB` *(picco run)* | `319.42 MB` | `6.108 MB` | `255` H |
| Idle Minimizzato (V1.2.1 BEFORE) | `c02_v121_before.json` | `60 s` | `2.19%` | `0.27%` | — | — | — | — |
| Live 5 Hz (`t > 60 s`, dopo C04) | `c04_after_profile.json` (`PROF-A2`) | `10 s` | `8.28%` | `1.04%` | — | — | — | — |
| **Direct RS485 Live 5 Hz (mock)** | `rs485_direct_bench.json` | **`30 s`** | **`8.44%`** | **`1.05%`** | **`115.31 MB`** (`+0.36 MB`) | **`306.09 MB`** | — | `244` H |
| **Direct RS485 Rec Visibile 5 Hz, `Ts=1s` (mock)** | `rs485_direct_bench.json` | **`30 s`** | **`13.54%`** | **`1.69%`** | **`105.68 MB`** | **`306.96 MB`** | **`0.243 MB`** | `251` H |
| GUI Visibile Soak 5 Hz (`Ts=1s`) | `c10_gui_visible_60s.json` | `60 s` | `12.23%` | `1.53%` | `116.52 MB` (`+0.69`) | `306.65 MB` (`+0.23`) | — | `254` H / `4` T |
| GUI Minimizzata Soak 5 Hz (`Ts=1s`) | `c10_gui_minimized_60s.json` | `60 s` | `3.18%` | `0.40%` | `116.27 MB` (`+0.46`) | `306.44 MB` (`+0.31`) | — | `254` H / `4` T |
| **Soak Headless 10 min @ 5 Hz** | `c10_soak_10m_5hz.json` | **`600 s`** | **`1.02%`** | **`0.13%`** | `24.72 MB` (max `36.85`) | `250.98 MB` (`+0.61`) | — | `147` H / `4` T |

### Metriche Latenza, Jitter & Frequenza Effettiva (da `c10_soak_10m_5hz.json` e `rs485_direct_bench.json`)
- **Frequenza effettiva:** `5.00 Hz` esatti su `5.0 Hz` nominali.
- **Jitter inter-arrivo (`10 min` headless):** mediana `3.40 ms`, P95 `5.62 ms`, max `6.22 ms`.
- **Jitter GUI visibile (`60 s`):** mediana `5.67 ms`, P95 `5.95 ms`, max `5.99 ms`.
- **Latenza commit SQLite (destinata a scomparire in V1.3):** mediana `0.37 ms`, max `2.89 ms`.

---

## 3. Distinzione Memoria: Working Set vs Private Memory vs `tracemalloc`

- **Working Set (`~105–117 MB` con GUI Qt, `~25–37 MB` headless):** pagine fisiche residenti in RAM (fluttua in base al trimming di Windows).
- **Private Memory (`~306 MB` con GUI Qt, `~251 MB` headless):** memoria privata committata dal processo Windows (include runtime Python, DLL native Qt6/PySide6, buffer OpenGL/raster e NumPy); il delta su `60 s` (`+0.23 MB`) e `10 min` (`+0.61 MB`) conferma assenza di leak misurabili su tali finestre.
- **`tracemalloc` (`0.243 MB` in `rs485_direct_bench`):** traccia **esclusivamente** allocazioni heap Python; non misura memoria nativa Qt/C++.

---

## 4. Impatto Prestazionale Atteso della Riduzione V1.3 e Limiti Residui

- Rimuovendo `SessionStorage` (SQLite WAL + thread `SQLiteWriter` + `storage_queue`), si eliminano **`1` thread**, **`1` coda da 4096 elementi**, tutti i commit periodici su disco e gli `fsync` -> riduzione ulteriore di CPU, handle OS e varianza di latenza.
- **Limiti da mantenere espliciti:**
  - Qualifiche endurance reali `1h / 8h / 24h / 72h / 7d`: **`NOT RUN`** (da eseguire solo su richiesta esplicita dell'utente).
  - Benchmark su hardware fisico DSD TECH USB-RS485 + FT702LT: **`NOT RUN / BLOCKED`**.
