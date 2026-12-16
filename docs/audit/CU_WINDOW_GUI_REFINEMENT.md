# Audit — Rifinitura Finale GUI Finestra CU (`CU_WINDOW_GUI_REFINEMENT.md`)

> **Data:** 2026-12-16  
> **Versione:** `FT702LT V1.4 — WIND MONITORING & SENSOR CONTROL`  
> **Ambito:** Finestra principale Continuous Update (`MainWindow`, `WindSpeedPlotWidget`, `WindCompassWidget`, `ConnectionPanel`, `DiagnosticsPanel`, configurazione riferimento geografico).  
> **Stato:** **`CU WINDOW REFINED — DESIGN SYSTEM & COMMUNICATION PRESERVED`**

---

## 1. Obiettivo e Principi Applicati

Rifinire definitivamente la finestra operativa **Continuous Update (`CU`)** senza alterare il protocollo FT702LT, la comunicazione reale **FT702LT → DSD TECH USB-RS485 → PySerial**, il backend di validazione/checksum o il Design System V1.1, con l'obiettivo di:
1. Eliminare indicatori ridondanti nella fascia KPI.
2. Rendere la diagnostica seriale **nascosta di default** e richiamabile su richiesta, massimizzando lo spazio utile per i due strumenti principali (*Andamento temporale del vento* e *Bussola*).
3. Unificare velocità e direzione in un **unico grafico temporale** con doppio asse Y.
4. Adottare un **unico riferimento fisso** per la bussola (**`Nord geografico verificato`**) preservando offset matematico e smorzamento circolare puramente grafico.

---

## 2. Widget e Controlli Rimossi

| Elemento Rimosso | Modulo | Motivazione | Impatto Backend |
|---|---|---|---|
| KPI **“Stato sensore / Qualità”** (`kpi_status`) | `gui_python/gui/main_window.py` | Ridondante rispetto al badge stato nella barra connessione, al badge sulla bussola e ai contatori in diagnostica | **Zero impatto:** validazione fisica e `QualityCode` restano attivi in `data_validation.py` e `DiagnosticsPanel` |
| KPI **“Integrità Checksum”** (`kpi_checksum`) | `gui_python/gui/main_window.py` | Informazione di trasporto già monitorata dal contatore `Errori checksum` in diagnostica e `Errori` nella barra superiore | **Zero impatto:** verifica XOR obbligatoria resta attiva in `ft702lt_direct_protocol.py` |
| Secondo `PlotWidget` direzione (`dir_plot`) e checkbox `Dir.` (`show_dir_cb`) | `gui_python/gui/widgets/wind_speed_plot.py` | Sostituiti dalla curva arancione sovrapposta sul grafico unificato a doppio asse Y | **Zero impatto:** `AcquisitionBuffer` e `break_direction_wraps()` invariati |
| Selettore riferimenti bussola (`ref_combo`) e segnale `reference_changed` | `gui_python/gui/widgets/wind_compass.py`, `main_window.py` | Eliminata l'ambiguità tra riferimento relativo e geografico a favore di un solo riferimento fisso | **Zero impatto:** `apply_direction_offset()` e `DirectionReference.TRUE_NORTH_VERIFIED` preservati |

---

## 3. Nuova Organizzazione del Layout e Logica del Toggle Diagnostica

### 3.1 Stato Predefinito (Diagnostica Nascosta)
All'avvio della finestra CU (`_diagnostics_visible = False`), il contenitore inferiore `_lower_widget` (`DiagnosticsPanel` + log eventi RAM `150` righe) è **nascosto** (`setVisible(False)`). Lo splitter verticale assegna **il 100% dell'altezza utile** all'area di misura principale:

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ ConnectionPanel: COM | Baud | CU | Connetti | Disconnetti |                │
│                  [Mostra diagnostica] | [⚙ Display]  + Stato / Freq / Err  │
├──────────────────────────────────────────────┬─────────────────────────────┤
│                                              │   WindCompassWidget         │
│   Grafico Unificato Vento                    │   (4 aree verticali)        │
│   • Curva primaria ciano: Velocità [m/s] (L) │   • Quadrante QPixmap       │
│   • Curva arancione: Direzione 0–360° (R)    │   • Valore numerico         │
│   • Asse X condiviso t ≥ 0 s                 │   • Offset Nord [°]         │
│                                              │   • Rif: Nord geografico    │
│                                              │   • Smorzamento lancetta    │
├──────────────────────────────────────────────┴─────────────────────────────┤
│ KPI Essenziali: [ Velocità istantanea ]  |  [ Direzione geografica ]       │
└────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Logica del Pulsante Toggle Diagnostica
- Posizionato sul lato destro della riga di stato di `ConnectionPanel` (`diagnostics_toggle_btn`, checkable, accanto al contatore `Errori`), evitando qualsiasi sovraffollamento della riga superiore dei controlli COM/Connetti anche a `1280×720` e garantendo accessibilità in tutti i 5 profili responsive (`COMPACT`..`ULTRA`).
- Etichetta dinamica: **`Mostra diagnostica`** ↔ **`Nascondi diagnostica`**.
- **Espansione:** `MainWindow.set_diagnostics_visible(True)` mostra `_lower_widget` nello stesso `QSplitter` verticale (nessuna finestra secondaria), ripristina le proporzioni responsive del profilo attivo (`72/28` o `76/24`) e forza l'aggiornamento immediato di tutti i 12 indicatori seriali.
- **Collasso:** `MainWindow.set_diagnostics_visible(False)` salva prima il rapporto espanso corrente, nasconde `_lower_widget` e riassegna `[viewport_h, 0]` a `v_splitter`, recuperando integralmente lo spazio verticale senza corrompere le preferenze degli splitter.
- **Zero-Work a diagnostica nascosta:** mentre il pannello è chiuso, il log eventi RAM continua a raccogliere i messaggi ma vengono saltati gli aggiornamenti UI non visibili del pannello diagnostico.

---

## 4. Logica del Grafico Unificato (Velocità + Direzione)

Implementato in `gui_python/gui/widgets/wind_speed_plot.py` mediante un singolo `pg.PlotWidget`:
- **Asse X condiviso:** `Tempo acquisizione live [s]` con origine rigorosa $t \ge 0.0\text{ s}$ (`xMin = 0.0`), finestra scorrevole configurabile (`30–600 s`), `Torna a Live` e protezione pan/zoom manuale.
- **Asse Y sinistro (Velocità — curva primaria):**
  - Curva principale in ciano (`#38BDF8`, spessore `2,2 px`, `z = 10`).
  - Controlli preservati: preset `5–50 m/s`, spinbox personalizzato `0,1–50,0 m/s`, `Scala automatica` (+10% headroom e isteresi) e banner non invasivo di fuori scala.
- **Asse Y destro (Direzione — curva sovrapposta arancione):**
  - Asse destro attivato (`plot_item.showAxis("right")`) con tacche cardinali `0°, 90°, 180°, 270°, 360°` in arancione (`#FB923C`).
  - `pg.ViewBox` secondaria dedicata (`dir_view_box`) aggiunta alla scena, collegata all'asse destro (`right_axis.linkToView`), sincronizzata sull'asse X (`setXLink(plot_item)`) e allineata geometricamente su `vb.sigResized`.
  - Range verticale fisso **`[0.0, 360.0]°`** con interazione mouse indipendente disabilitata così che pan/zoom sull'asse X restino perfettamente sincroni.
  - Curva `pg.PlotDataItem` arancione (`#FB923C`, spessore `1,8 px`, `z = 5`) alimentata tramite `AcquisitionBuffer.break_direction_wraps()` (inserimento `NaN` su salti `> 180°` per evitare linee verticali spurie tra `359°` e `0°`).
- **Legenda cromatica integrata nel titolo del grafico:** `━ Velocità [m/s] (sx)` (ciano) e `━ Direzione geografica [°] (dx)` (arancione), mantenendo la toolbar compatta e priva di clipping su `1280×720`.

---

## 5. Bussola: Riferimento Geografico Unico e Smorzamento Grafico

- **Scelta adottata:** **`Nord geografico verificato`** (`DirectionReference.TRUE_NORTH_VERIFIED`) come unico riferimento fisso in tutta l'applicazione (`ApplicationState`, `AcquisitionConfig`, `config/default_config.json`, `WindCompassWidget`).
- **Motivazione didattica e metrologica:** il riferimento geografico (`0° = Nord, 90° = Est, 180° = Sud, 270° = Ovest`) è immediatamente interpretabile in sede di presentazione universitaria ed elimina l'ambiguità operativa di due sistemi di riferimento selezionabili.
- **Coerenza matematica preservata:** `Offset Nord [°]` applica $\theta_{\text{corr}} = (\theta_{\text{raw}} + \theta_{\text{off}}) \bmod 360^{\circ}$ a monte della pubblicazione del `WindSample`, garantendo identità esatta tra bussola, KPI numerico e curva arancione sul grafico unificato.
- **Smorzamento grafico preservato:** `Smorzamento grafico lancetta` resta opzionale, puramente visivo, con percorso circolare minimo $\Delta\theta = ((\theta_{\text{target}} - \theta_{\text{current}} + 180) \bmod 360) - 180$ (`359°↔0°`, `350°↔10°`) e arresto Zero-Work del timer; soglia di calma invariata a `0,0 m/s`.

---

## 6. Verifiche Eseguite e Limiti Residui

- **Nuova suite dedicata:** `tests/test_v14_cu_window_refinement.py` (`5/5 PASS`) verifica rimozione KPI, integrità backend, toggle diagnostica + recupero spazio, grafico unificato doppio asse + curva arancione + break `NaN`, riferimento geografico unico + coerenza offset + smorzamento circolare, e assenza di sovrapposizioni in stato collassato ed espanso (`1280×720` e `1920×1080`).
- **Regressione completa:** eseguita l'intera suite Pytest su tutti i `21` file di test (dettagli aggiornati in [TEST_REPORT.md](../TEST_REPORT.md)).
- **Limiti residui:** resta aperta la validazione visiva/fisica finale sul sensore reale FT702LT con vento `> 0 m/s` (Gate 1 bussola e chiusura integrale `FA05`).
