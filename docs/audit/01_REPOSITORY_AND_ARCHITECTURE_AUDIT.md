# 01 — Audit Repository, Architettura e Dipendenze (V1.3.1)

## 1. Inventario Esatto dei Moduli Applicativi (`gui_python/`)

Totale `gui_python/`: **40 file Python** (`33` moduli operativi + `7` `__init__.py`), **11.175 LOC**, `72` classi, `427` funzioni/metodi, **`0` cicli di importazione**, **`0` dipendenze da `simulation`, `sqlite3`, `csv`**.

| Modulo | LOC | Responsabilità | Stato V1.3.1 |
|---|---:|---|---|
| `gui_python/main.py` | 69 | Entry point CLI (`--config`, `--log-level`), logging console-only | Attivo |
| `gui_python/core/models.py` | 191 | Dataclass immutabili (`WindSample`, `LookupRow`, `DiagnosticsSnapshot`, enum hardware-only) | Attivo |
| `gui_python/core/config.py` | 90 | `AppConfig` (`app_version = "1.3.1"`, `lookup_max_rows = 2000`, `diagnostics_log_max_lines = 150`) | Attivo |
| `gui_python/core/events.py` | 39 | 4 eventi tipizzati di coda (`Sample`, `Control`, `ConnectionState`, `SourceError`) | Attivo |
| `gui_python/core/clock.py` | 141 | Astrazione `Clock` (`SystemClock` + `ManualClock` monotono/UTC) | Attivo |
| `gui_python/core/application_state.py` | 176 | Stato condiviso thread-safe (default `DIRECT_RS485`, `DISCONNECTED`) | Attivo |
| `gui_python/core/preferences.py` | 281 | Preferenze puramente grafiche JSON (geometria, scala, splitter, risoluzione) | Attivo |
| `gui_python/communication/data_source.py` | 50 | Contratto astratto `DataSource` (mantenuto per isolamento test e legacy Arduino) | Attivo |
| `gui_python/communication/ft702lt_direct_protocol.py` | 884 | Protocollo autonomo `$WIMWV`, `$WVWVP`, XOR checksum, `CUE`/`CUD`, framing limitato | Attivo (primario) |
| `gui_python/communication/direct_rs485_source.py` | 523 | Worker PySerial diretto DSD TECH USB-RS485 (passivo / `CUE`, timeout, disconnect) | Attivo (primario) |
| `gui_python/communication/port_manager.py` | 57 | Enumerazione porte COM Windows/Linux | Attivo |
| `gui_python/communication/serial_protocol.py` | 288 | Parser legacy CSV Arduino-PC (riusa i primitivi da `ft702lt_direct_protocol`) | Legacy (`FA05 PENDING`) |
| `gui_python/communication/serial_worker.py` | 437 | Worker seriale legacy Arduino | Legacy (`FA05 PENDING`) |
| `gui_python/analysis/data_validation.py` | 235 | Validazione fisica, offset direzionale, gestione calma (`<= 0.0 m/s`), unwrap millis | Attivo |
| `gui_python/analysis/circular_statistics.py` | 155 | Media circolare, risultante `R`, deviazione circolare, media vettoriale | Attivo |
| `gui_python/analysis/wind_statistics.py` | 354 | Statistiche batch e `OnlineWindStatistics` `O(1)` (Welford + circolare + vettoriale) | Attivo |
| `gui_python/acquisition/acquisition_buffer.py` | 277 | Ring buffer NumPy `O(1)` (`12.000` campioni) + downsampling peak-preserving | Attivo |
| `gui_python/acquisition/sampling_scheduler.py` | 161 | Griglia temporale monotona senza deriva `(t_(n-1), t_n]` | Attivo |
| `gui_python/acquisition/period_lookup_recorder.py` | 245 | Aggregatore `SNAPSHOT` e `INTERVAL_MEAN` + righe `MISSING` esplicite | Attivo |
| `gui_python/acquisition/measurement_period.py` | 353 | Gestore periodo RAM-only (`deque(maxlen=2000)` + 2 `OnlineWindStatistics`) | Attivo |
| `gui_python/acquisition/acquisition_controller.py` | 699 | Dispatcher eventi thread-safe, diagnostica, revisioni Zero-Work | Attivo |
| `gui_python/gui/design_system.py` | 530 | `ScreenMetrics`, `LayoutProfile`, `DesignTokens`, clamp risoluzioni | Attivo |
| `gui_python/gui/theme.py` | 301 | Palette scientifica e generatore QSS con cache per profilo | Attivo |
| `gui_python/gui/responsive_controller.py` | 178 | Breakpoint orizzontali/verticali con isteresi | Attivo |
| `gui_python/gui/main_window.py` | 1257 | Finestra principale a singola istanza di widget + Zero-Work rendering | Attivo |
| `gui_python/gui/widgets/connection_panel.py` | 397 | Barra connessione hardware-only (Direct RS485 default + legacy Arduino), `⚙` | Attivo |
| `gui_python/gui/widgets/wind_speed_plot.py` | 655 | Grafici velocità/direzione (`t ≥ 0`), scala Y manuale/auto, indicatore fuori scala | Attivo |
| `gui_python/gui/widgets/wind_compass.py` | 620 | Bussola a 4 aree con cache `QPixmap` statica + controlli Offset/Riferimento | Attivo |
| `gui_python/gui/widgets/measurement_panel.py` | 265 | Controllo `Ts`, modalità, Inizia/Termina/Reset e contatori live | Attivo |
| `gui_python/gui/widgets/lookup_table.py` | 307 | `QAbstractTableModel` RAM-only (FIFO `2.000` righe) con sync incrementale | Attivo |
| `gui_python/gui/widgets/statistics_panel.py` | 201 | Scheda statistiche lineari, circolari e vettoriali (`RAW_VALID` vs `LOOKUP_TABLE`) | Attivo |
| `gui_python/gui/widgets/diagnostics_panel.py` | 215 | Diagnostica essenziale a 12 indicatori + traccia eventi RAM (`150` righe) | Attivo |
| `gui_python/gui/widgets/display_settings_dialog.py` | 534 | Finestra Impostazioni Visualizzazione (risoluzioni, modalità finestra, profili, conferma 15 s) | Attivo |

---

## 2. Thread, Coda e Grafo Graphify

- **Thread attivi (3):** `MainThread` (Qt GUI), `DirectRS485Source-*` (PySerial worker), `AcquisitionControllerLoop` (dispatcher).
- **Coda unica:** `queue.Queue(maxsize=2048)` tra Sorgente e Controller; l'overflow arresta il periodo attivo (`INTERRUPTED`).
- **Dipendenze runtime:** `PySide6`, `pyqtgraph`, `numpy`, `pyserial`.
- **Graphify (`graphify-out/`):** **`1.370` nodi, `3.913` archi, `76` community**, **`0` cicli di importazione**.
