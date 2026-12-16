# Valutazione della Pipeline di Rendering — FT702LT V1.4 (*Real-Time Wind Monitoring*)

> **Aggiornamento:** 2026-12-16 (Architettura finale **CU-Only** con grafico unificato e diagnostica collassabile)  
> **Vincoli preservati:** Design System V1.1, Responsive Controller, Display Settings, Preferences, Theme/QSS, cache `QPixmap` bussola e Zero-Work.

---

## 1. Inventario dei Meccanismi di Rendering Effettivi

| Meccanismo | File / Classe | Funzione | Impatto Misurato |
|---|---|---|---|
| **Zero-Work & `RevisionSnapshot` (`4` contatori)** | `models.py`, `acquisition_controller.py`, `main_window.py` | Confronta `(acquisition_rev, buffer_rev, connection_rev, diagnostics_rev)`; salta tick identici, sospende refresh a finestra minimizzata e non aggiorna `DiagnosticsPanel` mentre è collassato | Idle CU `0,07%` CPU tot; CU Live `5 Hz` `0,83%` CPU tot; Soak `600 s` `0,92%` CPU tot |
| **Grafico Unificato Doppio Asse Y** | `WindSpeedPlotWidget` (`wind_speed_plot.py`) | Singolo `PlotWidget` (velocità ciano asse Y sx + `ViewBox` sincronizzata direzione arancione `0–360°` asse Y dx, asse X condiviso `t ≥ 0 s`, break `NaN` su `359°↔0°`, downsampling peak-preserving) | Un solo canvas PyQtGraph da renderizzare, massima area utile |
| **Cache `QPixmap` + Smorzamento Circolare Opzionale** | `CompassDialCanvas` (`wind_compass.py`) | Quadrante statico DPR-aware su `QPixmap`; `QTimer` `33 ms` opzionale sulla sola lancetta che si arresta automaticamente a convergenza (`|Δθ| ≤ 0,25°`), in `CALMA`, a disconnessione o se disattivato | `0%` CPU extra a regime o se disattivato |

**Raccomandazione finale:** **`KEEP`** su tutti i meccanismi attuali (massima efficienza e minima complessità residua).
