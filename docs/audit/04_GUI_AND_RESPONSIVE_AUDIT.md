# 04 — Audit Interfaccia Grafica e Responsive Desktop (V1.3.1)

## 1. Stato dei Pannelli GUI in V1.3.1 (Zero Simulazione, Zero Storage)

| Pannello | Configurazione Effettiva V1.3.1 | Semplificazioni Applicate |
|---|---|---|
| **ConnectionPanel** | Interfaccia predefinita **`Direct USB-RS485 (DSD TECH)`** (+ voce temporanea `Arduino Uno R3 (legacy)` fino a `FA05`), Porta COM, `Aggiorna porte`, Baud RS485 (`19200`/`9600`), `Attiva CU`, Intervallo sensore, `Connetti` / `Disconnetti`, LED RX, `Frequenza reale: N/D` (se disconnesso), Errori, `⚙`. | Rimossi integralmente `sim_banner`, `sim_container`, `scenario_combo`, `sim_rate_spin`, `sim_seed_spin`, `set_simulation_mode()`, segnale `connect_simulation_requested`. |
| **WindSpeedPlotWidget** | Asse temporale `t ≥ 0 s`, finestra configurabile, scala Y manuale (`0,1–50 m/s`) e automatica con isteresi, indicatore fuori scala, navigazione manuale + `Torna LIVE`. | Preservato integralmente. |
| **WindCompassWidget** | 4 aree verticali separate (Intestazione, Bussola circolare con `QPixmap` in cache, Lettura numerica `---°` da disconnesso, Controlli Offset e Riferimento). | Preservato integralmente. |
| **MeasurementPanel** | Due righe bilanciate (`Ts`, `SNAPSHOT`/`MEDIA INTERVALLO`, `Inizia`/`Termina`/`Reset`, badge stato, durata e contatori live); **`Inizia misurazione` disabilitato quando disconnesso**. | Zero controlli storage/metadata; zero sovrapposizioni a `1280×720` e `1366×768`. |
| **LookupTableWidget** | `QAbstractTableModel` RAM-only (FIFO `2.000` righe) con sync incrementale (zero `modelReset`) e contatore righe generate/in RAM/sostituite. | Zero SQLite/paginazione. |
| **StatisticsPanel** | Statistiche lineari, circolari e vettoriali (`N/D` da disconnesso) con selettore `Campioni grezzi validi` vs `Righe Lookup Table`. | Zero pulsanti di esportazione. |
| **DiagnosticsPanel** | **12 indicatori essenziali** (`Stato connessione`, `Porta COM`, `Baud rate`, `Freq. reale/nom.` (`N/D` se disconnesso), `Campioni ricevuti`, `Validi`, `Invalidi`, `Errori checksum`, `Timeout`, `Campioni persi`, `Ultimo frame ricevuto`, `Ultimo errore`) + traccia compatta eventi RAM (`150` righe). | Snellita eliminando metriche interne ridondanti (jitter, coda HWM, errori frame/range separati) e log esteso da 500 righe. |

---

## 2. Comportamento Senza Sensore e Verifiche Geometriche

- **Avvio senza sensore e con 0 porte COM (Fase 3):** verificato automaticamente in `test_app_startup_hardware_disconnected_and_no_fallback` e `test_v131_no_runtime_simulation_and_startup_without_sensor` (`DISCONNECTED`, grafici vuoti, `---°`, `--.- m/s`, `Frequenza reale: N/D`, LUT vuota, statistiche `N/D`, `Inizia misurazione` disabilitato, nessun campione artificiale, nessuna apertura automatica COM).
- **Layout responsive e High-DPI:** 5 profili automatici (`Compact`..`Ultra`), `DisplaySettingsDialog` (`⚙`) funzionante, **zero sovrapposizioni e zero pulsanti tagliati** su `1280×720`..`3840×2160` e matrice `32` configurazioni risoluzione × DPI emulato, `0` widget leak su `25` aperture/chiusure dialog e `100` cambi consecutivi.
