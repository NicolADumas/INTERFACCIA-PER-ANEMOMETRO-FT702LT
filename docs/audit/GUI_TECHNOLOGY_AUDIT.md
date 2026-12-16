# Audit Tecnologico GUI — FT702LT V1.4 (*Real-Time Wind Monitoring*)

> **Aggiornamento:** 2026-12-16 (Architettura finale **CU-Only** — vedi [FINAL_CU_ONLY_SIMPLIFICATION.md](FINAL_CU_ONLY_SIMPLIFICATION.md))

---

## 1. Stack Tecnologico GUI Effettivo (CU-Only)

| Tecnologia / Componente | Ruolo nel Sistema FT702LT V1.4 | Moduli Principali |
|---|---|---|
| **Qt 6 / PySide6** | Framework applicativo desktop nativo Windows High-DPI: dialog setup compatto, finestra principale, event loop, Signal/Slot thread-safe | `main.py`, `sensor_setup_dialog.py`, `main_window.py` |
| **PyQtGraph** | Grafico scientifico unificato a doppio asse Y: velocità [m/s] ciano (sx) + direzione [0–360°] arancione (dx, `ViewBox` sincronizzata) su asse X condiviso `t ≥ 0 s` | `wind_speed_plot.py` |
| **`QPainter` & `QPixmap`** | Disegno vettoriale 2D + cache offscreen DPR-aware per la bussola (`Nord geografico verificato`, geometria anti-thrashing P1, Zero-Work calma P2, continuità/isteresi grafica P4, smorzamento circolare monotono $\tau = 250\text{ ms}$ P3 — vedi [COMPASS_RENDERING_OPTIMIZATION.md](COMPASS_RENDERING_OPTIMIZATION.md)) | `wind_compass.py` (`CompassDialCanvas`) |
| **QSS (Qt Style Sheets)** | Tema scuro scientifico ad alto contrasto con cache per profilo | `theme.py` |
| **Layout Qt nativi** | `QVBoxLayout`, `QHBoxLayout`, `QGridLayout`, `QFormLayout`, `QSplitter`, `QSizePolicy` (diagnostica collassabile nello stesso splitter) | Tutti i widget in `gui_python/gui/` |
| **`QTimer`** | Refresh Zero-Work `66 ms` in `MainWindow`, timer opzionale `33 ms` bussola (fermo a convergenza), hot-plug USB `1,5 s` in `GuidedSensorSetupDialog` (solo se visibile), debounce `60 ms` in `ResponsiveLayoutController`, countdown `15 s` in `DisplayConfirmDialog` | `main_window.py`, `wind_compass.py`, `sensor_setup_dialog.py`, `responsive_controller.py`, `display_settings_dialog.py` |
| **Design System, Responsive & Display Settings** | `ScreenMetrics`, `DesignTokens`, 5 profili (`COMPACT`..`ULTRA`), `DisplaySettingsDialog` e persistenza UI `config/gui_preferences.json` | `design_system.py`, `responsive_controller.py`, `display_settings_dialog.py`, `preferences.py` |

### Flusso Applicativo Effettivo (CU-Only)

```text
               ┌────────────────────────────────────┐
               │         gui_python/main.py         │
               │ (QApplication + High-DPI + Theme)  │
               └─────────────────┬──────────────────┘
                                 │  avvio diretto (zero Mode Selector)
                                 ▼
               ┌────────────────────────────────────┐
               │   GuidedSensorSetupDialog (CU)     │
               │  COM (auto/hot-plug/manuale), Baud │
               │  FT702LTCUSetupVerifier (auto CU)  │
               │  Continua solo dopo verifica reale │
               └─────────────────┬──────────────────┘
                                 │  chiude COM setup
                                 ▼
               ┌────────────────────────────────────┐
               │ MainWindow (CU — Real-Time Wind)   │
               │ - DirectRS485DataSource (PySerial) │
               │ - Grafico Unificato (Vel + Dir)    │
               │ - Bussola (Nord geografico ver.)   │
               │ - KPI Essenziali (Vel | Dir)       │
               │ - Diagnostica collassabile (toggle)│
               │ - Design System + Display Settings │
               └────────────────────────────────────┘
```

---

## 2. Stato Rimozione Legacy Arduino (`COMPLETATA`)

Tutti i moduli legacy Arduino precedentemente inventariati (`firmware/ft702lt_uno/` — `1.277` LOC C++, `serial_worker.py` — `437` LOC, `serial_protocol.py` — `288` LOC, `ArduinoMillisUnwrapper`, `DataSourceType.HARDWARE`, controlli diagnostici Arduino e `tests/test_firmware_protocol.cpp`) sono stati **rimossi definitivamente** nel cleanup finale V1.4 (vedi [FINAL_REPOSITORY_CLEANUP.md](FINAL_REPOSITORY_CLEANUP.md)). Lo storico completo resta recuperabile tramite tag Git `v1.3.1-pre-v1.4-baseline` (`0c7e30f`).
