# FT702LT WIND DAQ — C05 REPORT
## MEMORY, RESOURCE & LIFECYCLE HARDENING (`MEMORY_RESOURCE_HARDENING_REPORT.md`)

**Data**: 2026-12-04  
**Suite dedicata**: [tests/test_v121_gui_memory_lifecycle.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/tests/test_v121_gui_memory_lifecycle.py)  
**Stato Gate C05**: **VALIDATED**

---

## 1. Audit delle Risorse & Bug Reale Individuato e Corretto (`MEM-10`, `MEM-15`)

L'audit del lifecycle sui dialoghi Qt ha rilevato un **leak reale di `QWidget`**:
- **Problema**: `MainWindow.open_display_settings_dialog()` e `MeasurementPanel._open_metadata_dialog()` istanziavano `QDialog(..., parent=self)` e chiamavano `dlg.exec()` senza `dlg.deleteLater()`. In Qt un dialogo figlio del parent NON viene deallocato alla chiusura, accumulando **`+71 QWidget` ad ogni apertura** di *Impostazioni Visualizzazione* (`422 → 2197` widget su 25 aperture consecutive!).
- **Fix minimale applicato**: aggiunto `try: dlg.exec() finally: dlg.deleteLater()` in [main_window.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/main_window.py) (`open_display_settings_dialog`) e [measurement_panel.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/measurement_panel.py) (`_open_metadata_dialog`).
- **Verifica**: dopo il fix, 25 aperture/chiusure di `DisplaySettingsDialog` + 10 cicli `showMinimized()/showNormal()` lasciano il conteggio `QWidget` esattamente invariato (**0 leak**).

---

## 2. Resource Budget Documentato (C05.5)

| Sottosistema | Struttura / Limite | Budget Nominale RAM | Protezione |
|---|---|---:|---|
| **Ring Buffer Live** (`AcquisitionBuffer`) | 4 array NumPy (`int64`, 2×`float64`, `bool`) × `12.000` | `~0.30 MB` fissi | Capacità preallocata O(1), sovrascrittura circolare |
| **Preview Lookup Table** (`SessionManager`) | `deque(maxlen=lookup_preview_limit)` (default `1.000`) | `< 0.5 MB` | Dataset completo su SQLite, preview paginata |
| **Cache Grafiche** (`CompassDialCanvas`, `theme.py`) | 1 `QPixmap` DPR-aware + cache QSS 5 profili | `< 1.0 MB` | Invalidazione su resize/DPR/profilo |
| **Coda Acquisizione** (`event_queue`) | `queue.Queue(maxsize=2048)` | `< 2.0 MB` | Overflow tracciato (`dropped_samples`, `CRITICAL`) |
| **Coda Storage** (`SessionStorage`) | `queue.Queue(maxsize=4096)` | `< 4.0 MB` | Overflow tracciato + arresto sicuro sessione |
| **Diagnostica & Log** | `_fault_events` (`maxlen=500`), `QPlainTextEdit` (`maxBlockCount=500`), `_rate_timestamps_ns`/`_jitter_ms_window` (`maxlen=64`) | `< 0.5 MB` | Tutte le collezioni limitate |
| **Export Streaming** (`exporter.py`) | Batch SQLite `250` righe + `RawLogger` Welford O(1) | `< 2.0 MB` picco | Zero materializzazione `list()` |
| **SQLite WAL** | `PRAGMA wal_checkpoint(PASSIVE)` ogni 20 commit + `TRUNCATE` alla chiusura | Tipicamente `< 1–4 MB` | Crescita controllata (verificato anche con lettori lunghi in C08) |

---

## 3. Verifiche Automatiche Eseguite (`MEM-01` .. `MEM-16`)

| Test | Copertura | Esito |
|---|---|---|
| `test_c05_ring_buffer_empty_full_wrap_concurrent_and_10m_bounded` | `MEM-01..06`: vuoto, pieno, 5 wrap via `append()`, lettore/scrittore concorrenti, **10.000.000** inserimenti su array preallocati con crescita `tracemalloc <= 1.0 MB` | **PASS** |
| `test_c05_100_recording_start_stop_cycles_and_native_resource_stability` | `MEM-07..09`, `MEM-14`: 100 cicli `start_measurement`/`stop_measurement` con monitoraggio Win32 Working Set, Private Memory, Handle e Thread | **PASS** |
| `test_p02_100_rapid_start_stop_cycles_no_thread_leak` | `MEM-09`, `MEM-13`: 100 cicli rapidi connect/disconnect, delta thread ≤ +2 | **PASS** |
| `test_display_changes_during_live_acquisition_and_100_change_memory_stress` | `MEM-10`, `MEM-12`: 100 cambi profilo/risoluzione, 0 widget leak, 0 duplicazioni segnali | **PASS** |
| `test_c05_repeated_dialog_open_close_and_minimize_restore_no_widget_leak` | `MEM-10..15`: 25 aperture/chiusure `DisplaySettingsDialog` + 10 minimize/restore, **0 `QWidget` leak** | **PASS** |

## 4. Limitazioni & Rischi Residui

- I test lifecycle brevi (minuti) non dimostrano da soli l'assenza assoluta di micro-leak multi-giorno lato allocator C/Qt nativo: per l'andamento temporale prolungato si rimanda ai report **C09** (grandi volumi) e **C10** (endurance reale 10 min + comandi 1h–7d).

**Esito Gate C05**: **VALIDATED** — Si procede al **Gate C06 (Arduino Firmware Verification)**.
