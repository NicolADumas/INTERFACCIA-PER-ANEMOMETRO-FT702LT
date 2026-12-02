# FT702LT WIND DAQ — V1.1 Responsive Desktop Architecture & Design System Report

> **Stato di avanzamento V1.1**: Implementazione tecnica, test automatici (113/113 PASS), benchmark comparativo BEFORE/AFTER, ispezione screenshot e aggiornamento Knowledge Graph completati.
> **Accettazione grafica ed estetica finale**: **PENDING** (in attesa della valutazione diretta da parte dell'utente su monitor reale).
> **Stato Git**: Nessun `git commit` e nessun `git push` eseguiti; nessun intervento V1.2 DAQ Core/Firmware anticipato.

---

## 1. Sintesi Esecutiva

La fase finale di consolidamento GUI della versione **V1.1** introduce un'architettura **Responsive Desktop** e un **Design System centralizzato** progettati per l'uso scientifico su desktop Windows (10/11) senza modificare alcun algoritmo del DAQ Core, del firmware Arduino Uno R3, del protocollo RS485/FT702LT, dello storage SQLite, dell'esportatore CSV o del simulatore.

### Risultati principali verificati
- **Suite automatica completa**: **113 / 113 test PASS** (`35.35 s` su Python 3.14.0 + PySide6-Essentials 6.12.1 + pytest 9.2.0):
  - `41 / 41` test preesistenti (protocollo, checksum, validazione, scheduler, statistiche circolari, storage, recovery, esportazione, integrazione, performance 24h/50Hz) preservati senza regressioni.
  - `11 / 11` test V1.1 GUI Refinement preservati.
  - `61 / 61` nuovi test V1.1 Responsive Desktop Architecture (`tests/test_responsive_architecture.py`), inclusi tutti i gruppi A–F, la matrice geometrica completa da **32 configurazioni (8 risoluzioni × 4 DPI)** e **4 sottoprocessi `QT_SCALE_FACTOR` emulati**.
- **Benchmark comparativo BEFORE vs AFTER (`benchmark_gui.py`)**:
  - Avvio finestra: **`505.77 ms` → `272.48 ms`** (**-46.1%**).
  - CPU idle disconnesso (1.5 s): **`17.69%` → `14.49%`** (**-18.1%**).
  - CPU acquisizione simulata 5 Hz (2.0 s): **`25.56%` → `22.65%`** (**-11.4%**).
  - Resize intra-profilo (zero QSS/layout churn): **`19.44 ms` medio / `22.50 ms` max**.
  - Transizione cross-profilo (`_apply_responsive_profile`): **`46.74 ms` medio / `59.68 ms` max**.
- **Bug critico intercettato via ispezione visiva degli screenshot e corretto**: durante la prima cattura degli screenshot è emersa una sovrapposizione delle pagine inattive di `QTabWidget` (dovuta a `setVisible(True)` invocato dopo `addTab`) e il distacco di `self.tabs` da `_lower_layout` nel ritorno da `EXTENDED`/`ULTRA` a `FULL_HD`. Entrambi i difetti sono stati risolti in `_arrange_lower_panels()`, verificati con nuove asserzioni automatiche e confermati puliti sugli screenshot finali.
- **Knowledge Graph (Graphify)**: aggiornato a **`1117 nodi · 3200 archi · 59 community`**, **`0` cicli di importazione** su 46 moduli Python e **zero import dal DAQ Core verso la GUI**.

---

## 2. Ambiente di Esecuzione e Classificazione Rigorosa delle Verifiche

Per garantire piena trasparenza metrologica e non confondere mai test emulati/headless con verifiche hardware o OS fisiche, tutte le prove di questo report sono classificate in cinque categorie distinte:

| Categoria di Verifica | Ambiente Reale Eseguito | Copertura nel Report |
|---|---|---|
| **1. Geometrica Headless (`QT_QPA_PLATFORM=offscreen`)** | Windows 11 (`10.0.26300-SP0`), Python `3.14.0`, PySide6 `6.12.1`, 8 CPU | Completa: 113/113 test, tutte le 32 configurazioni Risoluzione × DPI (viewport logici DIP e mock `QScreen`) + 16 screenshot strutturali |
| **2. Scaling Qt Emulato (`QT_SCALE_FACTOR`)** | Sottoprocessi isolati con `QT_QPA_PLATFORM=offscreen` e `QT_SCALE_FACTOR=1.0 / 1.25 / 1.5 / 2.0` | Verificato su 4 livelli DPI emulati (verifica DPR Qt e assenza doppia divisione DIP) |
| **3. Rendering Nativo Reale Windows (`windows` QPA)** | Display fisico host: **`1920 × 1080` fisico @ `125%` DPI OS Windows nativo** (`dpr = 1.25`, `1536 × 864` DIP logici) | Verificato con 3 screenshot nativi reali DirectWrite (finestra ripristinata `COMPACT`, massimizzata Hardware `STANDARD`, massimizzata Live+Registrazione `STANDARD`) |
| **4. DPI OS Fisici Windows `100%`, `150%`, `200%`** | Non modificabili programmaticamente in sessione su display singolo host bloccato al 125% | **NOT RUN** (richiede cambio manuale Impostazioni Schermo Windows dell'utente) |
| **5. Multi-Monitor Fisico (trascinamento finestra tra schermi)** | Host a monitor singolo; segnale `QWindow.screenChanged` verificato con test double `_MockQScreen` | **NOT RUN** su hardware fisico (**PASS** su mock software `SCREEN-05`) |

> **Nota sul rendering font `offscreen`**: su Windows il plugin `QT_QPA_PLATFORM=offscreen` non dispone del backend font nativo DirectWrite, per cui negli screenshot headless i glifi testo appaiono come rettangoli segnaposto mentre la geometria dei layout e dei widget è esatta; negli screenshot nativi `windows` (`17`, `18`, `19`) il rendering tipografico Segoe UI è reale e completo.

---

## 3. Audit Preliminare con Graphify e Controllo Dipendenze

Prima dell'implementazione e al termine delle modifiche sono state eseguite le interrogazioni tramite Graphify CLI (`graphify-out/graph.json`, conforme a `.agents/rules/graphify.md`):
- `graphify query "MainWindow layout widgets theme preferences"`
- `graphify explain "GuiPreferences"`
- `graphify path "MainWindow" "SessionManager"`
- Verifica post-implementazione: `graphify update .`, `graphify export html`, `graphify explain "ResponsiveLayoutController"`, `graphify query "DesignTokens MainWindow"`.

### Verifica AST dell'architettura (46 moduli `gui_python/`)
- **Cicli di importazione rilevati**: **`0`**
- **Import DAQ Core → GUI**: **`0`** (gli unici import verso `gui_python.gui.*` provengono dall'entrypoint `gui_python.main` verso `MainWindow` e `theme`, come atteso).
- **Moduli DAQ Core / Firmware modificati**: **Nessuno** (`firmware/`, `acquisition/`, `communication/`, `protocol/`, `simulation/`, `statistics/`, `storage/` completamente intatti).

---

## 4. RDA-01 — `ScreenMetrics` (Metriche Schermo e Viewport)

Implementato in `gui_python/gui/design_system.py` (`ScreenMetrics.from_widget(widget, screen_override=None)`):
- Distingue esplicitamente:
  - `logical_width_dip`, `logical_height_dip` (`QScreen.geometry()`, già in DIP Qt).
  - `physical_width_px`, `physical_height_px` (derivati tramite `round(logical * device_pixel_ratio)` — **nessuna doppia divisione** delle coordinate logiche per il DPR).
  - `available_width_dip`, `available_height_dip` (`QScreen.availableGeometry()`, esclude barra delle applicazioni Windows).
  - `device_pixel_ratio`, `logical_dpi`, `scaling_percent`.
  - `viewport_width_dip`, `viewport_height_dip` (`widget.contentsRect()`), `aspect_ratio`, `is_below_minimum` (`< 1100 × 620 DIP`).
- Esposto nella `QStatusBar` in tempo reale (`Profilo: ... | Viewport: W×H DIP | Scaling: X% (Y DPI)`).

---

## 5. RDA-02 & RDA-03 — Profili Responsive, Breakpoint, Isteresi e Debounce

### Soglie indipendenti Larghezza & Altezza (`design_system.py`)

La classificazione seleziona sempre `min(classificazione_larghezza, classificazione_altezza)` affinché finestre larghe ma basse (es. `2560 × 700` o `3840 × 820`) non vengano promosse impropriamente a profili `EXTENDED`/`ULTRA`:

| Profilo | Soglia Larghezza (DIP) | Soglia Altezza (DIP) | Layout Inferiore (`lower_layout_mode`) | Statistiche (`statistics_side_by_side`) | Risoluzioni di Riferimento (@100% / HiDPI) |
|---|---|---|---|---|---|
| **`COMPACT`** | `< 1400` | `< 780` | `TABS` (3 schede) | Affiancate (`LeftToRight`) | `1280×720`, `1366×768`, `1920×1080 @150%`, `< 1100×620` (`[RIDOTTO]`) |
| **`STANDARD`** | `1400 – 1799` | `780 – 919` | `TABS` (3 schede) | Affiancate (`LeftToRight`) | `1440×900`, `1600×900`, `1920×1080 @125%` (host reale) |
| **`FULL_HD`** | `1800 – 2399` | `920 – 1199` | `TABS` (3 schede) | Affiancate (`LeftToRight`) | `1920×1080`, `1920×1200`, `3840×2160 @200%` |
| **`EXTENDED`** | `2400 – 3199` | `1200 – 1649` | `LUT_AND_TABS` (LUT 55% + Tab Stat/Diag 45%) | Impilate (`TopToBottom`) | `2560×1440` |
| **`ULTRA`** | `>= 3200` | `>= 1650` | `THREE_PANE` (LUT 44% \| Stat 30% \| Diag 26%) | Impilate (`TopToBottom`) | `3840×2160` |

### Protezione anti-flicker (`ResponsiveLayoutController`)
- **Event-driven puro**: nessun polling periodico della risoluzione; risponde esclusivamente a `resizeEvent` e `QWindow.screenChanged`.
- **Debounce**: `QTimer` single-shot da **`60 ms`** durante il trascinamento continuo della finestra.
- **Isteresi**: banda di **`32 DIP`** attorno a ciascun breakpoint (promozione a `bp + 32`, declassamento a `bp - 32`).
- **Zero-work guard**: se `next_profile == current_profile`, ritorna `False` senza toccare QSS, splitter o widget.
- **Fallback degradato**: sotto `1100 × 620 DIP`, resta in `COMPACT`, mostra il tag `[RIDOTTO]` nella status bar e preserva la fruibilità completa tramite `QScrollArea` (bussola, statistiche) e barre di scorrimento native (LUT, log diagnostico).

---

## 6. RDA-04 — Design System Centralizzato (`DesignTokens` & `theme.py`)

Tutti i parametri visivi sono definiti una sola volta in `DESIGN_TOKENS_BY_PROFILE` (`design_system.py`) e tradotti in fogli di stile **cachati per profilo** (`_QSS_CACHE` in `theme.py`). Tutti i font nel QSS centralizzato usano esclusivamente **`pt`** (mai `px`) per scalare nativamente con il DPI di Windows.

| Token (DIP / pt) | `COMPACT` | `STANDARD` | `FULL_HD` | `EXTENDED` | `ULTRA` |
|---|---:|---:|---:|---:|---:|
| `outer_margin` | 8 | 12 | 16 | 20 | 24 |
| `widget_spacing` | 6 | 8 | 10 | 12 | 16 |
| `panel_padding` | 8 | 10 | 12 | 16 | 20 |
| `group_top_padding` | 12 | 14 | 16 | 18 | 20 |
| `control_min_height` / `button_min_height` | 24 | 28 | 30 | 32 | 36 |
| `table_row_height` | 24 | 26 | 28 | 30 | 32 |
| `base_font_pt` / `heading_font_pt` / `kpi_value_font_pt` | 9 / 10 / 12 | 10 / 11 / 13 | 10 / 12 / 14 | 11 / 13 / 16 | 12 / 14 / 18 |
| `plot_min_height` / `dir_plot_min_height` | 115 / 85 | 155 / 110 | 200 / 135 | 260 / 170 | 340 / 220 |
| `compass_min_diameter` / `preferred` | 110 / 160 | 145 / 200 | 180 / 240 | 220 / 300 | 260 / 360 |
| `compass_panel_min_width` | 255 | 285 | 325 | 385 | 450 |
| `h_splitter_ratios` (Plot / Bussola) | 73% / 27% | 72% / 28% | 73% / 27% | 74% / 26% | 76% / 24% |
| `v_splitter_ratios` (Superiore / Inferiore) | 60% / 40% | 58% / 42% | 56% / 44% | 55% / 45% | 54% / 46% |

---

## 7. RDA-05 & RDA-06 — `MainWindow` a Singola Istanza e Adattamento dei 7 Widget

- **Zero duplicazione di istanze**: `lookup_widget`, `statistics_panel` e `diagnostics_panel` vengono creati **una sola volta** in `_build_ui()` e semplicemente riparentati in `_arrange_lower_panels()` tra `self.tabs` (`TABS`), `self.lower_splitter` + `self.tabs` (`LUT_AND_TABS`) e `self.lower_splitter` a 3 pannelli (`THREE_PANE`). L'identità Python `id(...)` di tutti e 7 i widget e del controller resta invariata e ogni segnale Qt continua a emettere una sola volta anche dopo 14 cambi profilo consecutivi.
- **Metodo `apply_tokens(tokens: DesignTokens)` implementato su tutti e 7 i widget**:
  1. `ConnectionPanel`: margini, spaziature, altezze minime pulsanti/combo.
  2. `MeasurementPanel`: margini, spaziature 3 righe, altezze minime pulsanti/controlli `Ts` e modalità.
  3. `WindSpeedPlotWidget`: toolbar spacing, `live_btn` min height, altezze minime grafici velocità/direzione, preservazione `xMin >= 0` e `yMin >= 0`.
  4. `WindCompassWidget` + `CompassDialCanvas`: preservazione rigorosa delle 4 aree verticali (Header, Quadrante circolare, Readout, Offset+Riferimento sotto), aggiornamento dinamico diametro min/preferito (`set_diameter_bounds()`), protezione via `QScrollArea`.
  5. `LookupTableWidget`: altezza righe `verticalHeader().setDefaultSectionSize(tokens.table_row_height)`, pulsanti paginazione.
  6. `StatisticsPanel`: commutazione dinamica `QBoxLayout.LeftToRight` (profili a piena larghezza `COMPACT`/`STANDARD`/`FULL_HD`) vs `TopToBottom` (pannello laterale in `EXTENDED`/`ULTRA`).
  7. `DiagnosticsPanel`: margini, spaziature, pulsanti diagnostici e log scrollabile.
- **Status bar scientifica (`QStatusBar`)**: mostra Profilo attivo (+ `[RIDOTTO]` se sotto minimo), Viewport DIP, Scaling/DPI, Sorgente e Stato Sessione con guardia zero-work (`_set_label_if_changed`).

---

## 8. RDA-07 & RDA-08 — High-DPI, Multi-Monitor, Preferenze per Profilo e Avvio Hardware

- **High-DPI & `screenChanged`**: in `showEvent()` il segnale `windowHandle().screenChanged` viene collegato a `_on_screen_changed()`, che rivaluta `ScreenMetrics` e aggiorna profilo/status bar senza isteresi.
- **Preferenze per profilo (`GuiPreferences`)**:
  - Salva `profile_splitter_ratios` per profilo (`"COMPACT"`, `"STANDARD"`, `"FULL_HD"`, `"EXTENDED"`, `"ULTRA"`) come rapporti normalizzati (es. `[0.73, 0.27]`), **clamped** nell'intervallo sicuro `[0.15, 0.85]` per impedire pannelli collassati al cambio monitor.
  - Piena retrocompatibilità con file JSON pre-RDA (mancanza chiave `profile_splitter_ratios` → fallback sicuro) e recupero automatico da JSON corrotti.
  - **Non persiste mai** un profilo fisso né l'avvio automatico in simulazione.
  - **Avvio ordinario garantito**: sempre `Sorgente = HARDWARE`, `Connessione = DISCONNESSO`, `Sessione = INATTIVA`.

---

## 9. RDA-09 — Benchmark Comparativo BEFORE vs AFTER

Eseguito con lo stesso script riproducibile (`scratch/benchmark_gui.py`) sulla medesima macchina Windows 11 (`10.0.26300-SP0`, Python `3.14.0`, 8 CPU, `QT_QPA_PLATFORM=offscreen`):

| Metrica | BEFORE RDA (`bench_before.json`) | AFTER RDA (`bench_after.json`) | Delta / Valutazione |
|---|---:|---:|---|
| **Tempo avvio `MainWindow`** | `505.77 ms` | **`272.48 ms`** | **-46.1%** (caching QSS immediato) |
| **CPU Idle disconnesso (1.5 s)** | `17.69%` | **`14.49%`** | **-18.1%** (guardia zero-work KPI & status bar) |
| **CPU Simulazione 5 Hz live (2.0 s)** | `25.56%` | **`22.65%`** | **-11.4%** (zero QSS churn per-tick) |
| **RAM Python (`tracemalloc` cur / peak)** | `0.51 / 0.68 MB` | `0.58 / 0.76 MB` | `+0.07 / +0.08 MB` (trascurabile: tokens + QSS cache + status bar) |
| **Numero `QWidget` (iniziale → dopo 24 resize)** | `321 → 321` | `334 → 337` | `+13` fissi (`QStatusBar` + `lower_splitter`); `+3` `QSplitterHandle` creati lazy da Qt al primo popola-splitter; **0 leak** su cicli successivi |
| **Resize stress 24 salti su 8 risoluzioni (avg / max)** | `40.33 / 97.58 ms` | `100.70 / 209.43 ms` | Include 15 transizioni complete di profilo con `flush_responsive_layout()` forzato e repolish QSS su 337 widget |
| **↳ Breakdown: Resize intra-profilo (zero rebuild)** | — | **`19.44 / 22.50 ms`** | Zero QSS apply, zero reparenting (`qss_apply_count` invariato) |
| **↳ Breakdown: Transizione cross-profilo (`last_apply_ms`)** | — | **`46.74 / 59.68 ms`** | Fluido e debounced (`60 ms`) su drag interattivo |

---

## 10. Tabella Completa delle Verifiche (`SCREEN`, `PROFILE`, `DESIGN`, `WIDGET`, `PREF`, `PERF`, `REG`)

| ID Verifica | Descrizione | Stato | Evidenza / Note |
|---|---|---|---|
| `SCREEN-01` | Rilevamento schermo attivo e metriche base | **PASS** | `test_screen_metrics_...` |
| `SCREEN-02` | Distinzione pixel fisici vs DIP logici (mai doppia divisione) | **PASS** | `test_screen_metrics_...` (100/125/150/200%) |
| `SCREEN-03` | Area disponibile `availableGeometry()` al netto taskbar | **PASS** | `test_screen_metrics_...` |
| `SCREEN-04` | Aggiornamento metriche viewport su resize finestra | **PASS** | `test_screen_metrics_...` |
| `SCREEN-05` | Gestione cambio schermo (`_on_screen_changed`) | **PASS (mock)** / **NOT RUN (fisico)** | Verificato via `_MockQScreen`; multi-monitor fisico non presente |
| `SCREEN-06` | Lettura corretta DPR e DPI logici su 1.0/1.25/1.5/2.0 | **PASS** | Mock `QScreen` + 4 sottoprocessi `QT_SCALE_FACTOR` + host reale `1.25` |
| `PROFILE-01..05` | Selezione esatta dei 5 profili (`COMPACT`..`ULTRA`) | **PASS** | `test_profile_selection_breakpoints_and_vertical_constraints` |
| `PROFILE-06` | Coerenza su tutte le 8 risoluzioni di riferimento @100% | **PASS** | RES-01..RES-08 tutti verificati |
| `PROFILE-07` | Vincolo verticale indipendente (es. `2560×700 → COMPACT`) | **PASS** | 6 casi asimmetrici verificati |
| `PROFILE-08` | Transizione continua attraverso tutti e 5 i profili | **PASS** | `test_profile_hysteresis_...` |
| `PROFILE-09` | Isteresi anti-flicker su tutti i breakpoint (`±32 DIP`) | **PASS** | Verificata su ogni confine di profilo |
| `PROFILE-10` | Fallback degradato sotto minimo (`960×600`, `[RIDOTTO]`, scroll) | **PASS** | Test + screenshot `16_BELOW_MIN_960x600...png` |
| `DESIGN-01..03` | Token monotonicamente scalati, margini/spaziature, font solo `pt` | **PASS** | `test_design_tokens_qss_cache_pt_fonts_...` (0 `font-size: *px` nel QSS) |
| `DESIGN-04` | Caching QSS per profilo (`build_stylesheet` identico per profilo) | **PASS** | Identità oggetto `qss1 is qss2` verificata |
| `DESIGN-05..06` | Zero testo/pulsanti troncati e altezze minime coerenti ai token | **PASS** | Verificato su tutti e 5 i profili |
| `DESIGN-07` | Zero duplicazione widget/controller sui cambi profilo | **PASS** | `id(...)` dei 7 widget + controller e conteggio `QWidget` invariati |
| `WIDGET-01..07` | Adattamento di tutti i 7 pannelli ai token dei 5 profili | **PASS** | `test_all_widgets_responsive_adaptation_across_five_profiles` |
| `WIDGET-08..09` | Bussola: 4 aree ordinate, Offset & Riferimento sotto, circolarità | **PASS** | Verificato su 5 profili + tutte le 32 configurazioni matrice |
| `WIDGET-10` | Grafico velocità: `xMin >= 0`, `yMin >= 0`, assi leggibili | **PASS** | Verificato su 5 profili + 32 configurazioni matrice |
| `WIDGET-11` | Scroll area accessibili e zero sovrapposizione pagine `QTabWidget` | **PASS** | Asserzioni esplicite pagine inattive `not isVisible()` |
| `WIDGET-12` | `QStatusBar` con profilo, viewport DIP, scaling, sorgente, sessione | **PASS** | Verificato in test + screenshot nativi Windows |
| `PREF-01..02` | Salvataggio/ripristino geometria e splitter per profilo | **PASS** | `test_preferences_per_profile_splitters_...` |
| `PREF-03..04` | Retrocompatibilità JSON legacy e recovery JSON corrotto | **PASS** | Testati entrambi esplicitamente |
| `PREF-05` | Sicurezza cambio monitor (clamping rapporti `[0.15, 0.85]`) | **PASS** | Ratio estremo `[99999, 1]` riportato in range sicuro |
| `PREF-06..07` | Persistenza scala velocità; avvio Hardware disconnesso; no profilo/sim fisso | **PASS** | Verificato in `roundtrip_prefs.json` |
| `PERF-01..04` | Stress resize 8 risoluzioni × 3 cicli + benchmark BEFORE/AFTER | **PASS** | `bench_before.json` vs `bench_after.json` |
| `PERF-05..06` | Zero leak `QWidget` e zero duplicazione segnali Qt dopo 14 switch | **PASS** | `offset_events == [15.0]` (1 singola emissione) |
| `PERF-07..08` | Zero perdita campioni/righe LUT durante registrazione + switch 5 profili | **PASS** | Indici `lookup_rows.sample_index` contigui senza buchi |
| `PERF-09..10` | Misura `last_apply_ms` e zero QSS/layout churn in resize intra-profilo | **PASS** | `qss_apply_count` e `apply_count` strettamente invariati |
| `REG-01..12` | Regressione completa V1.0 + V1.1 GUI Refinement (52 test preesistenti) | **PASS** | `52 / 52` PASS senza modifiche al DAQ Core |

---

## 11. Matrice 32 Configurazioni Risoluzione × DPI (`RES-01..RES-08 × 100/125/150/200%`)

Legenda modalità di esecuzione:
- **H-GEO**: Verifica geometrica headless (`test_matrix_32_resolution_dpi_headless_geometry`, viewport logico `round(W/DPR) × round(H/DPR)` + `_MockQScreen`, zero sovrapposizioni, bussola 4 aree, `t >= 0`, avvio Hardware disconnesso).
- **Q-EMU**: Sottoprocesso `QT_SCALE_FACTOR` emulato (`test_emulated_qt_scale_factor_subprocess`).
- **W-REAL**: Rendering reale nativo Windows su display fisico host (`1920×1080 @ 125%`, screenshot `17/18/19`).
- **OS-PHYS**: DPI OS fisico Windows (non eseguibile per 100%/150%/200% su host bloccato al 125%).

| ID | Risoluzione Fisica | 100% (DPR 1.0) | 125% (DPR 1.25) | 150% (DPR 1.5) | 200% (DPR 2.0) |
|---|---|---|---|---|---|
| **RES-01** | `1280 × 720` | `1280×720` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1024×576` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `853×480` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `640×360` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-02** | `1366 × 768` | `1366×768` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1093×614` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `911×512` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `683×384` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-03** | `1440 × 900` | `1440×900` → `STANDARD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1152×720` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) | `960×600` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `720×450` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-04** | `1600 × 900` | `1600×900` → `STANDARD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1280×720` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1067×600` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) | `800×450` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-05** | `1920 × 1080` | `1920×1080` → `FULL_HD` (**H-GEO + Q-EMU PASS**, OS-PHYS NOT RUN) | `1536×864` → `STANDARD` (**H-GEO + Q-EMU + W-REAL PASS**) | `1280×720` → `COMPACT` (**H-GEO + Q-EMU PASS**, OS-PHYS NOT RUN) | `960×540` → `COMPACT [RIDOTTO]` (**H-GEO + Q-EMU PASS**, OS-PHYS NOT RUN) |
| **RES-06** | `1920 × 1200` | `1920×1200` → `FULL_HD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1536×960` → `STANDARD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1280×800` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) | `960×600` → `COMPACT [RIDOTTO]` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-07** | `2560 × 1440` | `2560×1440` → `EXTENDED` (**H-GEO PASS**, OS-PHYS NOT RUN) | `2048×1152` → `FULL_HD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1707×960` → `STANDARD` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1280×720` → `COMPACT` (**H-GEO PASS**, OS-PHYS NOT RUN) |
| **RES-08** | `3840 × 2160` | `3840×2160` → `ULTRA` (**H-GEO PASS**, OS-PHYS NOT RUN) | `3072×1728` → `EXTENDED` (**H-GEO PASS**, OS-PHYS NOT RUN) | `2560×1440` → `EXTENDED` (**H-GEO PASS**, OS-PHYS NOT RUN) | `1920×1080` → `FULL_HD` (**H-GEO PASS**, OS-PHYS NOT RUN) |

---

## 12. Inventario Screenshot Acquisiti (`screenshots_v11_rda/`)

Directory locale di lavoro: `C:\Users\mashbull\.gemini\antigravity\brain\156ddf99-932f-4035-b248-38966d3c7baf\screenshots_v11_rda\`

| # | File | Modalità Rendering | Viewport / Immagine | Profilo | Stato Documentato |
|---|---|---|---|---|---|
| 01 | `01_RES01_1280x720_COMPACT_hardware_disconnected.png` | `offscreen` | `1280×720` DIP | `COMPACT` | Avvio Hardware disconnesso (RES-01) |
| 02 | `02_RES02_1366x768_COMPACT_hardware_disconnected.png` | `offscreen` | `1366×768` DIP | `COMPACT` | Avvio Hardware disconnesso (RES-02) |
| 03 | `03_RES03_1440x900_STANDARD_hardware_disconnected.png` | `offscreen` | `1440×900` DIP | `STANDARD` | Avvio Hardware disconnesso (RES-03) |
| 04 | `04_RES05_1920x1080_FULLHD_hardware_disconnected.png` | `offscreen` | `1920×1080` DIP | `FULL_HD` | Avvio Hardware disconnesso (RES-05) |
| 05 | `05_RES07_2560x1440_EXTENDED_hardware_disconnected.png` | `offscreen` | `2560×1440` DIP | `EXTENDED` | Avvio Hardware disconnesso (RES-07) |
| 06 | `06_RES08_3840x2160_ULTRA_hardware_disconnected.png` | `offscreen` | `3840×2160` DIP | `ULTRA` | Avvio Hardware disconnesso (RES-08) |
| 07 | `07_RES04_1600x900_STANDARD_sim_live.png` | `offscreen` | `1600×900` DIP | `STANDARD` | Acquisizione simulata attiva (RES-04) |
| 08 | `08_RES05_1920x1080_FULLHD_sim_live_compass_offset.png` | `offscreen` | `1920×1080` DIP | `FULL_HD` | Acquisizione live + Offset bussola 25° |
| 09 | `09_RES05_1920x1080_FULLHD_recording_lut.png` | `offscreen` | `1920×1080` DIP | `FULL_HD` | Registrazione attiva + Lookup Table (verificato zero overlap post-fix) |
| 10 | `10_RES07_2560x1440_EXTENDED_recording_lut_tabs.png` | `offscreen` | `2560×1440` DIP | `EXTENDED` | Layout `LUT_AND_TABS` affiancato con registrazione attiva |
| 11 | `11_RES08_3840x2160_ULTRA_three_pane_live_recording.png` | `offscreen` | `3840×2160` DIP | `ULTRA` | Layout `THREE_PANE` simultaneo (LUT \| Statistiche \| Diagnostica) |
| 12 | `12_RES06_1920x1200_FULLHD_scale_8mps_dir_plot.png` | `offscreen` | `1920×1200` DIP | `FULL_HD` | Scala velocità 8 m/s + banner fuori scala + grafico direzione |
| 13 | `13_COMPASS_4areas_offset_reference_1920x1080.png` | `offscreen` | `509×431` widget | `FULL_HD` | Dettaglio bussola 4 aree con Offset e Riferimento sotto il quadrante |
| 14 | `14_RES05_1920x1080_FULLHD_tab_statistics.png` | `offscreen` | `1920×1080` DIP | `FULL_HD` | Scheda Statistiche ed Esportazione (card affiancate) |
| 15 | `15_RES05_1920x1080_FULLHD_tab_diagnostics.png` | `offscreen` | `1920×1080` DIP | `FULL_HD` | Scheda Diagnostica con log e stato code |
| 16 | `16_BELOW_MIN_960x600_COMPACT_degraded_scroll.png` | `offscreen` | `960×640` DIP | `COMPACT [RIDOTTO]` | Fallback degradato sotto minimo con scroll attivo |
| 17 | `17_REAL_WIN_host125pct_restored_hardware.png` | **`windows` nativo** | `1180×660` DIP (`1475×825` px) | `COMPACT` | Rendering reale Windows @125% DPI, finestra ripristinata |
| 18 | `18_REAL_WIN_host125pct_maximized_hardware.png` | **`windows` nativo** | `1536×793` DIP (`1920×991` px) | `STANDARD` | Rendering reale Windows @125% DPI, finestra massimizzata Hardware |
| 19 | `19_REAL_WIN_host125pct_maximized_sim_recording.png` | **`windows` nativo** | `1536×793` DIP (`1920×991` px) | `STANDARD` | Rendering reale Windows @125% DPI, Live + Registrazione + LUT |

---

## 13. Stato Finale Graphify e File Creati / Modificati

### Stato Knowledge Graph (`graphify-out/`)
- **Nodi**: `1117` (precedente: `1003`, `+114` nodi dei nuovi moduli responsive e della suite di test)
- **Archi**: `3200` (precedente: `2875`, `+325`)
- **Community**: `59`
- **Artefatti aggiornati**: `graphify-out/graph.json`, `graphify-out/graph.html`, `graphify-out/GRAPH_REPORT.md`

### Elenco file creati/modificati in questa fase
- **Nuovi file**:
  - `gui_python/gui/design_system.py`
  - `gui_python/gui/responsive_controller.py`
  - `tests/test_responsive_architecture.py`
  - `RESPONSIVE_DESKTOP_ARCHITECTURE_REPORT.md`
- **File modificati (esclusivamente layer GUI, preferenze visuali, test e documentazione)**:
  - `gui_python/gui/theme.py`
  - `gui_python/gui/main_window.py`
  - `gui_python/core/preferences.py`
  - `gui_python/gui/widgets/connection_panel.py`
  - `gui_python/gui/widgets/measurement_panel.py`
  - `gui_python/gui/widgets/wind_speed_plot.py`
  - `gui_python/gui/widgets/wind_compass.py`
  - `gui_python/gui/widgets/lookup_table.py`
  - `gui_python/gui/widgets/statistics_panel.py`
  - `gui_python/gui/widgets/diagnostics_panel.py`
  - `tests/test_gui_refinement.py`
  - `docs/TEST_REPORT.md`
  - `docs/ARCHITECTURE.md`

---

## 14. Limitazioni Residue e Prossimi Passi Prima del Commit V1.1

1. **Valutazione estetica finale utente (PENDING)**: verificare visivamente l'applicazione tramite `run_windows.bat` sul proprio monitor reale (proporzioni, leggibilità font, transizioni finestra ripristinata/massimizzata).
2. **Test fisici OS DPI 100% / 150% / 200% e Multi-Monitor (NOT RUN)**: qualora disponibili più monitor o configurazioni DPI di sistema Windows, verificare manualmente il trascinamento tra schermi con DPR differenti.
3. **Commit V1.1**: da eseguire solo dopo esplicita autorizzazione dell'utente al termine della valutazione visiva; gli interventi di **V1.2 DAQ Core & Performance Hardening** restano rigorosamente fuori ambito fino a fase successiva dedicata.
