# FT702LT WIND DAQ — V1.1.C Display Settings & Manual Resolution Control Report

> **Stato implementazione V1.1.C**: Completata e verificata con **132 / 132 test automatici PASS** (113 preesistenti + 19 nuovi test V1.1.C), benchmark a 100 cambi consecutivi (`30.83 ms` avg, `0` leak `QWidget`), 11 screenshot nativi reali Windows e Knowledge Graph aggiornato (`1250 nodi · 3608 archi · 53 community · 0 cicli`).
> **Accettazione grafica ed estetica finale**: **PENDING** valutazione diretta dell'utente.
> **Stato Git**: Nessun `git commit` e nessun `git push` eseguiti; nessun intervento V1.2 anticipato.

---

## 1. Architettura Implementata

L'intervento riutilizza integralmente l'infrastruttura V1.1.B (`ScreenMetrics`, `DesignTokens`, `ResponsiveLayoutController`, `_QSS_CACHE` in `theme.py` e `GuiPreferences`) senza creare sistemi paralleli e senza modificare alcun modulo del DAQ Core o del firmware:

1. **Pulsante Impostazioni & Uscita Schermo Intero (`DISPLAY-01`, `DISPLAY-03`)** — `gui_python/gui/widgets/connection_panel.py` + `gui_python/gui/theme.py`:
   - Pulsante `settings_btn` (`#SettingsGearBtn`) nell'angolo superiore destro della barra di connessione con **icona vettoriale a ingranaggio disegnata via `QPainter`** (`build_gear_icon`, immune a glifi mancanti) e tooltip `"Impostazioni visualizzazione e applicazione"`.
   - Sempre visibile, abilitato e privo di sovrapposizioni in tutti e 5 i profili responsive (`COMPACT`..`ULTRA`) e in modalità Schermo intero.
   - Pulsante grafico dedicato `fullscreen_exit_btn` (`"Esci Schermo Intero (ESC)"`, visibile esclusivamente in modalità Schermo intero) affiancato alla scorciatoia `QShortcut(Key_Escape)` su `MainWindow`.

2. **Finestra Impostazioni Estendibile & Conferma Temporizzata (`DISPLAY-01..06`)** — `gui_python/gui/widgets/display_settings_dialog.py`:
   - `DisplaySettingsDialog`: struttura modulare con barra laterale categorie (`QListWidget`, attualmente `"Visualizzazione"`, predisposta per sezioni future) + `QStackedWidget` con `QScrollArea` frameless.
   - Selettori dedicati:
     - **Risoluzione finestra** (`resolution_combo`): 9 opzioni (`Automatica — Adatta allo schermo`, `1280 × 720`, `1366 × 768`, `1440 × 900`, `1600 × 900`, `1920 × 1080`, `1920 × 1200`, `2560 × 1440`, `3840 × 2160`). Disabilitata automaticamente quando la modalità è Massimizzata/Schermo intero per chiarezza operativa.
     - **Modalità finestra** (`window_mode_combo`): `Finestra`, `Massimizzata`, `Schermo intero`.
     - **Profilo layout** (`profile_combo`): `Automatico (consigliato)`, `Compact`, `Standard`, `Full HD`, `Extended`, `Ultra`.
   - **Informazioni sul Monitor (Live via `ScreenMetrics`)**: monitor corrente, risoluzione fisica stimata, risoluzione logica e area disponibile, scaling DPI, dimensione interna finestra, profilo attualmente applicato (`Automatico` / `Manuale` / `Fallback sicuro`), modalità finestra corrente. Aggiornate esclusivamente tramite i segnali `metrics_updated` e `profile_changed` (zero polling).
   - **Pulsantiera**: `Ripristina impostazioni predefinite`, `Applica`, `OK`, `Annulla` (ripristina lo snapshot iniziale se in sessione sono già state applicate modifiche).
   - **Conferma temporizzata 15 secondi (`DisplayConfirmDialog`)**: attivata per cambi potenzialmente critici per l'accessibilità (ingresso Schermo intero, clamping risoluzione, fallback profilo, forte espansione finestra); ripristina automaticamente lo snapshot precedente allo scadere del timer senza interrompere l'acquisizione.

3. **Motore Risoluzione, Modalità Finestra e Profili Manuali Sicuri (`DISPLAY-02..08`)** — `gui_python/gui/design_system.py`, `gui_python/gui/responsive_controller.py`, `gui_python/gui/main_window.py`:
   - `clamp_window_size_to_available()`: limita ogni risoluzione richiesta entro l'area disponibile (`availableGeometry()`) del monitor corrente evitando doppie divisioni DPI e garantendo tramite `_ensure_on_screen()` che barra del titolo e pulsante di chiusura non escano mai dallo schermo.
   - `resolve_effective_profile()`: in modalità `AUTO` usa `select_layout_profile()`; in modalità `MANUAL` verifica i vincoli geometrici minimi (`PROFILE_MIN_SAFE_VIEWPORT_DIP`) e applica un fallback sicuro documentato via banner se il viewport non supporta il profilo richiesto senza sovrapposizioni.
   - `changeEvent(WindowStateChange)`: mantiene sincronizzati `_window_mode`, `_pre_fullscreen_mode` e `fullscreen_exit_btn` anche in caso di massimizzazione/ripristino tramite barra del titolo nativa di Windows.

---

## 2. File Creati e Modificati

| File | Tipo | Ruolo V1.1.C |
|---|---|---|
| `gui_python/gui/widgets/display_settings_dialog.py` | **Nuovo** | `DisplaySettingsDialog`, `DisplayConfirmDialog` (15 s), `build_gear_icon()` |
| `tests/test_display_settings.py` | **Nuovo** | 19 test automatici per tutti gli ID `SETTINGS`, `RES`, `WINDOW`, `PROFILE`, `PREF`, `PERF` |
| `DISPLAY_SETTINGS_REPORT.md` | **Nuovo** | Report tecnico completo V1.1.C |
| `gui_python/core/preferences.py` | Modificato | Estensione `GuiPreferences` (`preferred_resolution`, `window_mode`, `profile_selection_mode`, `manual_profile`, `parse_resolution_preset`) + retrocompatibilità |
| `gui_python/gui/design_system.py` | Modificato | `WindowMode`, `ProfileSelectionMode`, `RESOLUTION_PRESETS`, `PROFILE_MIN_SAFE_VIEWPORT_DIP`, `DisplaySettingsSnapshot`, `DisplayApplyResult`, `resolve_effective_profile()`, `clamp_window_size_to_available()` |
| `gui_python/gui/responsive_controller.py` | Modificato | Supporto `set_profile_selection(AUTO / MANUAL)` e stato `fallback_active`/`fallback_message` nello stesso controller event-driven |
| `gui_python/gui/widgets/connection_panel.py` | Modificato | Pulsante ingranaggio top-right (`settings_btn`) + pulsante uscita Schermo intero (`fullscreen_exit_btn`) |
| `gui_python/gui/theme.py` | Modificato | Stile `#SettingsGearBtn` e sidebar `QListWidget` |
| `gui_python/gui/main_window.py` | Modificato | `apply_display_settings()`, `set_window_mode()`, `exit_fullscreen()`, `restore_default_display_settings()`, `open_display_settings_dialog()`, `QShortcut(ESC)`, `changeEvent()`, `_ensure_on_screen()` |
| `docs/TEST_REPORT.md`, `docs/ARCHITECTURE.md` | Modificati | Aggiornamento documentazione test e architettura |

> **Vincoli architetturali verificati**: nessuna modifica a `firmware/`, `acquisition/`, `communication/`, `protocol/`, `simulation/`, `statistics/`, `storage/`.

---

## 3. Risoluzioni Supportate, High-DPI, Profili Manuali e Modalità Finestra

### Risoluzioni e comportamento High-DPI
- Opzioni `QComboBox`: `Automatica — Adatta allo schermo`, `1280 × 720`, `1366 × 768`, `1440 × 900`, `1600 × 900`, `1920 × 1080`, `1920 × 1200`, `2560 × 1440`, `3840 × 2160`.
- Nessuna modifica alla risoluzione del sistema operativo Windows; nessuna doppia conversione DPI (le dimensioni finestra sono gestite in DIP logici Qt rispetto ad `availableGeometry()`).
- Su monitor fisico host `1920×1080 @ 125%` DPI (`1536×864` DIP logici, `1536×816` DIP disponibili), una richiesta `3840×2160` viene automaticamente limitata a **`1520×776` DIP** con avviso esplicito all'utente e conferma temporizzata.

### Soglie di sicurezza per Profili Manuali (`PROFILE_MIN_SAFE_VIEWPORT_DIP`)
| Profilo Manuale | Viewport Minimo Sicuro (DIP) | Comportamento se Viewport Inferiore |
|---|---|---|
| `Compact` | `640 × 480` | Sempre applicabile |
| `Standard` | `1180 × 660` | Fallback automatico a `Compact` + avviso |
| `Full HD` | `1440 × 760` | Fallback automatico al profilo compatibile più alto + avviso |
| `Extended` (`LUT_AND_TABS`) | `1920 × 900` | Fallback automatico al profilo compatibile più alto + avviso |
| `Ultra` (`THREE_PANE`) | `2560 × 1100` | Fallback automatico al profilo compatibile più alto + avviso |

### Modalità Finestra (`WindowMode`)
- **`Finestra`** (`showNormal()`): applica la risoluzione selezionata (clamped all'area disponibile) e mantiene la posizione dentro lo schermo.
- **`Massimizzata`** (`showMaximized()`): occupa l'intera area disponibile del monitor corrente preservando `_saved_windowed_size`.
- **`Schermo intero`** (`showFullScreen()`): occupa l'intera superficie del monitor, attiva `fullscreen_exit_btn` e consente l'uscita tramite **ESC** o pulsante grafico tornando esattamente alla modalità precedente (`_pre_fullscreen_mode`), senza interrompere l'acquisizione.

---

## 4. Tabella Completa delle Verifiche (`PASS / FAIL / NOT RUN / BLOCKED`)

| Gruppo / ID | Descrizione | Stato | Categoria / Evidenza |
|---|---|---|---|
| `SETTINGS-01` | Apertura finestra Impostazioni (sidebar estendibile + `ScreenMetrics` live) | **PASS** | Headless + Real Windows (`03_...png`) |
| `SETTINGS-02` | Accessibilità pulsante ingranaggio in tutti i 5 profili e Fullscreen | **PASS** | `test_settings_dialog_...` + `02_...png`, `10_...png` |
| `SETTINGS-03` | Applicazione modifiche (`Applica` / `OK`) senza riavvio | **PASS** | `test_settings_dialog_...` |
| `SETTINGS-04` | Annullamento modifiche (`Annulla`) con ripristino snapshot iniziale | **PASS** | `test_settings_dialog_...` |
| `SETTINGS-05` | Ripristino impostazioni predefinite (`AUTO / WINDOWED / AUTO`) | **PASS** | `test_settings_dialog_...` |
| `RES-01..09` | Tutte le 9 selezioni risoluzione (`AUTO`, `1280×720` .. `3840×2160`) | **PASS** | `test_resolution_presets_on_compatible_monitor` (mock 5K) + Real Windows `1280×720` (`09_...png`) |
| `RES-10` | Richiesta superiore all'area disponibile → clamp sicuro + avviso utente | **PASS** | Headless (`1366×768`) + Real Windows (`1536×816` → `1520×776`, `07_...png`) |
| `RES-11` | Compatibilità DPI `100%`, `125%`, `150%`, `200%` | **PASS (emulato Qt & host 125%)** / **NOT RUN (OS fisico 100/150/200%)** | 4 sottoprocessi `QT_SCALE_FACTOR` + host nativo 125%; DPI OS fisici non commutabili su host |
| `RES-12` | Conferma temporizzata 15 s e ripristino automatico senza fermare DAQ | **PASS** | `DisplayConfirmDialog` real timer expiry + dialog revert live + `08_...png` |
| `WINDOW-01..03` | Modalità `Finestra`, `Massimizzata`, `Schermo intero` | **PASS** | Headless + Real Windows (`01_`, `09_`, `10_...png`) |
| `WINDOW-04` | Uscita da Schermo intero via `ESC` e pulsante grafico dedicato | **PASS** | `test_window_modes_...` + `10_...png` |
| `WINDOW-05..06` | Transizioni ripetute tra modalità e conservazione geometria precedente | **PASS** | `test_window_modes_...` |
| `PROFILE-01..06` | Modalità `Automatico` e selezione manuale `Compact..Ultra` | **PASS** | `test_manual_and_auto_layout_profiles_...` |
| `PROFILE-07` | Fallback sicuro per profili incompatibili (zero sovrapposizioni) | **PASS** | Headless (`ULTRA` su `1280×720`) + Real Windows (`07_...png`) |
| `PROFILE-08..09` | Ritorno ad `Automatico` e conservazione singole istanze dei 7 widget | **PASS** | `id(...)` dei 7 widget e `controller` invariati |
| `PREF-01..02` | Salvataggio e ripristino preferenze display dopo riavvio | **PASS** | `test_display_preferences_...` |
| `PREF-03..04` | Retrocompatibilità JSON V1.1.A/B (`window_maximized`) e JSON corrotti | **PASS** | `test_display_preferences_...` |
| `PREF-05` | Monitor rimosso/più piccolo → clamp sicuro all'avvio | **PASS** | `test_display_preferences_...` |
| `PREF-06` | Avvio ordinario sempre in modalità Hardware disconnesso (no auto-sim) | **PASS** | Verificato in roundtrip e tutti i test |
| `PERF-01..04` | Cambio risoluzione/profilo/modalità durante 5 Hz live + registrazione senza perdita campioni | **PASS** | Indici `lookup_rows.sample_index` contigui, `offset` e `max_speed` preservati |
| `PERF-05..06` | Zero duplicazione `QWidget` e zero duplicazione segnali Qt dopo 100 cambi | **PASS** | `widgets_before == widgets_after` (`388 → 388`), `len(offset_calls) == 1` |
| `PERF-07..08` | Stabilità memoria (`tracemalloc`) e latenza su 100 cambi consecutivi | **PASS** | Vedi Sezione 5 (benchmark reale Windows) |
| **REGRESSION** | Intera suite preesistente (113 test V1.0 + V1.1.A + V1.1.B) | **PASS** | **`132 / 132 PASS`** (`0` adeguamenti indebolenti) |

---

## 5. Benchmark Prestazionale (100 Cambi Consecutivi su Windows Nativo)

Misurato con `scratch/capture_v11c_screenshots.py` in rendering reale nativo Windows (`1920×1080 @ 125%` DPI, Python `3.14.0`, PySide6 `6.12.1`):

| Metrica (100 cambi consecutivi risoluzione / profilo / modalità) | Risultato Misurato | Valutazione |
|---|---:|---|
| **Latenza media applicazione (`apply_latency_ms`)** | **`30.83 ms`** | Reattivo senza blocchi percepibili |
| **Latenza p95** | **`77.80 ms`** | Sotto soglia 100 ms |
| **Latenza massima** | **`95.45 ms`** | Sotto soglia 100 ms |
| **Conteggio `QWidget` (prima → dopo 100 cambi)** | **`388 → 388`** | **0 widget duplicati / 0 leak** |
| **Delta memoria Python (`tracemalloc`)** | **`+62.74 KB`** (`87.07 KB` picco) | Stabile (< 0.1 MB su 100 cambi) |

---

## 6. Inventario Screenshot Acquisiti (`screenshots_v11c_display/` — Rendering Reale Windows Nativo)

Directory: `C:\Users\mashbull\.gemini\antigravity\brain\156ddf99-932f-4035-b248-38966d3c7baf\screenshots_v11c_display\`

| # | File | Immagine (px) | Contenuto Verificato |
|---|---|---|---|
| 01 | `01_REAL_WIN_settings_gear_button_topbar.png` | `1920×991` | Finestra massimizzata @125% con pulsante ingranaggio in alto a destra |
| 02 | `02_REAL_WIN_settings_gear_closeup.png` | `1890×113` | Dettaglio `ConnectionPanel` con icona vettoriale ingranaggio nitida |
| 03 | `03_REAL_WIN_display_settings_dialog_overview.png` | `875×725` | Finestra `Impostazioni` completa (`Visualizzazione`, `ScreenMetrics` live, 4 pulsanti) |
| 04 | `04_REAL_WIN_display_settings_resolution_dropdown.png` | Popup | Menu a discesa risoluzione con tutte le 9 opzioni |
| 05 | `05_REAL_WIN_display_settings_window_mode_dropdown.png` | Popup | Menu a discesa modalità finestra (`Finestra`, `Massimizzata`, `Schermo intero`) |
| 06 | `06_REAL_WIN_display_settings_profile_dropdown.png` | Popup | Menu a discesa profilo layout (`Automatico`, `Compact`..`Ultra`) |
| 07 | `07_REAL_WIN_incompatible_resolution_fallback_notice.png` | `875×725` | Richiesta incompatibile `3840×2160` + `Ultra` su host `1536×816` DIP → clamping sicuro + fallback `Full HD` |
| 08 | `08_REAL_WIN_timed_confirmation_dialog_15s.png` | `525×215` | Finestra di conferma temporizzata 15 s con conto alla rovescia |
| 09 | `09_REAL_WIN_resolution_1280x720_applied.png` | `1600×900` | Risoluzione `1280×720` DIP applicata in modalità Finestra (`COMPACT`) |
| 10 | `10_REAL_WIN_fullscreen_mode_with_exit_btn.png` | `1920×1080` | Modalità `Schermo intero` con pulsante `Esci Schermo Intero (ESC)` e ingranaggio visibili |
| 11 | `11_REAL_WIN_live_acquisition_after_display_change.png` | `1920×991` | Acquisizione simulata 5 Hz e registrazione attiva preservate dopo cambi di configurazione |

---

## 7. Stato Graphify e Verifica Dipendenze

- **Comando eseguito**: `graphify update .` + `graphify export html`
- **Grafo aggiornato (`graphify-out/`)**: **`1250 nodi · 3608 archi · 53 community`** (precedente V1.1.B: `1117 nodi · 3200 archi · 59 community`).
- **Audit AST (`gui_python/`)**: **`47 moduli · 0 cicli di importazione · 0 import DAQ Core → GUI`**.

---

## 8. Limitazioni Residue

1. **Test fisici DPI OS Windows `100%`, `150%`, `200%`** e **Multi-Monitor fisico**: classificati **`NOT RUN`** per vincolo hardware dell'host (singolo display fisico a `125%`); la logica DPR è comunque verificata tramite sottoprocessi `QT_SCALE_FACTOR` emulati e mock `QScreen`.
2. **Accettazione estetica finale**: **PENDING** valutazione visiva diretta dell'utente tramite `run_windows.bat` prima di autorizzare il commit definitivo V1.1.
