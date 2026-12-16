# FT702LT V1.4 — Forensic Audit: Bussola Data vs Rendering (`COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md`)

> **Data:** 2026-12-16  
> **Baseline analizzata:** **V1.4 CU-Only post-cleanup** (`32` file in `gui_python/`, `25` moduli operativi, `9.105` LOC, `0` riferimenti Arduino/QUERY, `150/150` Pytest PASS).  
> **Ambito:** **FASE ESCLUSIVAMENTE DI AUDIT E DIAGNOSI** — nessuna modifica applicata agli algoritmi produttivi, alla soglia di calma (`0,0 m/s`), allo smorzamento, ai timer o all'architettura.  
> **Strumentazione diagnostica:** confinata esclusivamente in uno script temporaneo esterno al repository (directory scratch), a **zero impatto sul codice sorgente** (`git diff gui_python/` vuoto).  
> **Esito:** **`ROOT CAUSE IDENTIFIED`** (cause software/rendering e transizioni `CALMA/VALID` provate sperimentalmente; procedura fisica pronta per quantificare il rumore angolare reale sul trasduttore `COM4`).

---

## 1. Pipeline Completa Identificata con Graphify

Interrogazione Graphify eseguita su `graphify-out/graph.json` (`1.194` nodi, `3.274` archi, `77` community) tramite `graphify query "WindCompassWidget CompassDialWidget paintEvent update_sample damping calm"` e ispezione diretta dei soli moduli coinvolti:

```mermaid
flowchart LR
    S["FT702LT RS485\n$WIMWV @ 5 Hz (200 ms)"] --> PY["DirectRS485DataSource\n(PySerial read 64 B,\nFraming 512 B)"]
    PY --> PAR["ft702lt_direct_protocol\nparse_nmea_mwv_frame()\nXOR checksum"]
    PAR --> VAL["data_validation\nbuild_validated_sample()\ncalm <= 0.0 m/s, offset"]
    VAL --> Q["queue.Queue(2048)\nSampleEvent"]
    Q --> CTRL["AcquisitionController\n_handle_sample_event()\n(Thread 3)"]
    CTRL --> ST["ApplicationState\nlast_sample, last_valid\nrevs (RLock)"]
    ST --> UI["MainWindow._refresh_ui()\nQTimer 66 ms (~15 Hz)\nZero-Work rev guard"]
    UI --> WC["WindCompassWidget\nupdate_state()\nArea A/C/D + state_key"]
    WC --> DIAL["CompassDialCanvas\nset_reading()\nstep_damping() QTimer 33 ms"]
    DIAL --> QP["CompassDialCanvas.paintEvent()\nQPixmap cache + QPainter.rotate()"]
```

| Stadio | Modulo (`gui_python/`) | Classe / Funzione | Riferimento temporale |
|---|---|---|---|
| Seriale & Framing | `communication/direct_rs485_source.py` | `DirectRS485DataSource._run()` | `time.monotonic_ns()` |
| Parser NMEA / Polar | `communication/ft702lt_direct_protocol.py` | `parse_nmea_mwv_frame()`, `parse_ft702lt_wvp_frame()` | Sincrono nel worker |
| Validazione & Calma | `analysis/data_validation.py` | `build_validated_sample()`, `apply_direction_offset()` | Sincrono nel worker |
| Stato & Revisioni | `acquisition/acquisition_controller.py`, `core/application_state.py` | `_handle_sample_event()`, `record_sample()` | `received_monotonic_ns` |
| Polling GUI | `gui/main_window.py` | `_refresh_ui()` (`QTimer` `66 ms`) | `time.monotonic()` |
| Pannello Bussola | `gui/widgets/wind_compass.py` | `WindCompassWidget.update_state()` | Event loop Qt |
| Interpolazione & Disegno | `gui/widgets/wind_compass.py` | `CompassDialCanvas.set_reading()`, `step_damping()` (`QTimer` `33 ms`), `paintEvent()` | Event loop Qt |

---

## 2. Metodologia Sperimentale e Overhead della Strumentazione

### 2.1 Distinzione rigorosa tra test controllati software ed evidenze fisiche
- **Disponibilità sensore reale al momento dell'audit:** `PortManager.list_available_ports()` ha rilevato `COM4` (`USB Serial Port (COM4)`), ma l'apertura passiva read-only è stata bloccata da `PermissionError(13, 'Accesso negato.')` (porta isolata dal sandbox o occupata). **Nessun dato fisico nuovo è stato fabbricato o assunto.**
- **Evidenza fisica reale preesistente (da prova COM4):** `987/987` campioni validi a `19200 8N1`, ultimo frame `$WIMWV,266,R,000.0,M,A*3C` (velocità `0,0 m/s`, direzione grezza `266°`, stato `A`), che conferma il funzionamento del sensore in aria di laboratorio con velocità nulla / prossima a zero.
- **Test controllati software:** sono stati eseguiti **9 scenari deterministici × 2 modalità (Damping ON vs Damping OFF) = 18 esecuzioni** a `1280×720` più **verifica multi-risoluzione con font reali Windows 11 `Segoe UI`** (`1280×720`, `1366×768`, `1920×1080`) attraverso l'intera pipeline produttiva reale non modificata, alimentata da un mock seriale deterministico `ScriptedNMEASerial` a `5,00 Hz` (`200 ms`) confinato nello script forense temporaneo.

### 2.2 Telemetria registrata su base temporale monotona comune (`time.monotonic_ns()`)
Per ogni esecuzione sono stati correlati tutti i 25 segnali richiesti: timestamp ricezione, frame NMEA, `sequence_id`, velocità grezza, direzione grezza, checksum, qualità, intervallo tra campioni, direzione decodificata, offset, direzione corretta, stato `CALMA`/`VALID`/`INVALID`, angolo target, timestamp aggiornamento target, angolo interpolato (`_display_direction_deg`), angolo passato a `QPainter.rotate()`, errore angolare circolare `shortest_angular_delta(qpainter_deg, target_deg)`, intervallo effettivo `_anim_timer` e `_ui_timer`, chiamate `update()`, chiamate `repaint()`, `paintEvent`, durata rendering, rigenerazioni/hit `QPixmap`, aggiornamenti testo/stylesheet delle 3 label (`status_badge`, `numeric_dir_label`, `detail_label`), `LayoutRequest` su `WindCompassWidget` e `Resize` su `CompassDialCanvas` (inclusi `width`, `height`, `cy`, `radius`).

### 2.3 Misura dell'overhead della strumentazione forense (Scenario `S4`, Damping ON)

| Metrica (`S4_abrupt_steps`, `1280×720`) | Senza strumentazione | Con strumentazione forense | Delta Overhead |
|---|---:|---:|---:|
| `paintEvent` totali | `50` | `50` | **`0` (`0,0%`)** |
| Durata media `paintEvent` | `0,519 ms` | `0,663 ms` | **`+0,144 ms`** |
| Durata P95 `paintEvent` | `0,784 ms` | `0,823 ms` | **`+0,039 ms`** |

L'overhead (`+0,144 ms` per paint, `0` paint alterati) è ordini di grandezza inferiore al periodo del timer (`33 ms`) e del sensore (`200 ms`) e non altera alcuna dinamica del rendering.

---

## 3. Risultati Comparativi sui 9 Scenari Controllati (Damping ON vs OFF)

Tutti gli scenari emettono esattamente `18` frame `$WIMWV` a `5,00 Hz` (`dt` medio misurato `200,0–200,3 ms`, durata finestra `3,95 s`, `0` errori di checksum/parsing, `0` chiamate `repaint()`).

| Scenario | Modo | Acq [Hz] | `Paint` (Hz) | `paint` media / P95 [ms] | Err. circ. media / max [°] | `anim_ticks` | `QPixmap` Rebuild | `dial` Resize | `Bypass` Snap | `Calm` Redund. |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **S1. Direzione costante** (`120°+15°`) | ON | 5,00 | `1` (0,25) | 0,38 / 0,38 | 0,00 / 0,00 | `0` | `0` | `0` | 1 *(init)* | `0` |
| | OFF | 5,00 | `1` (0,25) | 0,32 / 0,32 | 0,00 / 0,00 | `0` | `0` | `0` | 0 | `0` |
| **S2. Velocità costante** (`5,0 m/s`, sin) | ON | 5,00 | `75` (18,99) | 0,49 / 0,72 | 3,19 / 8,33 | `74` | `0` | `0` | 1 *(init)* | `0` |
| | OFF | 5,00 | `16` (4,05) | 0,56 / 0,65 | 0,00 / 0,00 | `0` | `0` | `0` | 0 | `0` |
| **S3. Piccole oscillazioni** (`±6° @ 5 Hz`) | ON | 5,00 | **`77` (19,49)** | 0,45 / 0,66 | 3,17 / 7,19 | **`76`** | `0` | `0` | 1 *(init)* | `0` |
| | OFF | 5,00 | `18` (4,56) | 0,58 / 0,74 | 0,00 / 0,00 | `0` | `0` | `0` | 0 | `0` |
| **S4. Variazioni improvvise** (`30→150→290→30°`) | ON | 5,00 | `50` (12,66) | 0,66 / 0,82 | 18,39 / 100,80 | `49` | `0` | `0` | 1 *(init)* | `0` |
| | OFF | 4,99 | `4` (1,01) | 0,53 / 0,60 | 0,00 / 0,00 | `0` | `0` | `0` | 0 | `0` |
| **S5. Attraversamento `359°/0°`** | ON | 4,99 | `66` (16,71) | 0,39 / 0,76 | 1,26 / 3,02 | `65` | `0` | `0` | 1 *(init)* | `0` |
| | OFF | 5,00 | `18` (4,56) | 0,38 / 0,66 | 0,00 / 0,00 | `0` | `0` | `0` | 0 | `0` |
| **S6. Alternanza `0,0 / 0,1 m/s`** (`1280×720`) | ON | 4,99 | **`36` (9,11)** | **1,25 / 3,26** | **0,00 / 0,00** | **`0`** | **`18`** | **`18`** | **`9 / 9`** | `0` |
| | OFF | 4,99 | **`36` (9,11)** | **1,45 / 2,97** | 0,00 / 0,00 | `0` | **`18`** | **`18`** | 0 | `0` |
| **S6. Alternanza `0,0 / 0,1 m/s`** (`1920×1080`, `Segoe UI`) | ON | 4,99 | **`36` (9,11)** | **1,98 / 4,20** | **0,00 / 0,00** | **`0`** | **`18`** | **`18`** | **`9 / 9`** | `0` |
| **S7. Ingresso/uscita calma** (`7` camp. `0,0 m/s`) | ON | 4,99 | `44` (11,14) | 0,51 / 0,78 | 1,80 / 4,57 | `33` | **`2`** | **`2`** | `2` | **`6 / 7`** |
| | OFF | 5,00 | `19` (4,81) | 0,51 / 1,01 | 0,00 / 0,00 | `0` | **`2`** | **`2`** | 0 | **`6 / 7`** |
| **S8. Apertura/chiusura diagnostica** (3 toggle) | ON | 5,00 | `80` (20,25) | 0,61 / 1,23 | 5,55 / 13,04 | `76` | `3` | `6` | 1 *(init)* | `0` |
| | OFF | 4,99 | `20` (5,06) | 0,58 / 1,54 | 0,00 / 0,00 | `0` | `3` | `6` | 0 | `0` |
| **S9. Ridimensionamento finestra** (3 resize) | ON | 4,99 | `79` (20,00) | 0,60 / 1,11 | 7,01 / 17,38 | `75` | `5` | `8` | 1 *(init)* | `0` |
| | OFF | 5,00 | `22` (5,57) | 0,76 / 1,23 | 0,00 / 0,00 | `0` | `5` | `8` | 0 | `0` |

### Verifica dedicata `S6` (`0,0 ↔ 0,1 m/s`) con veri font Windows 11 `Segoe UI`

| Risoluzione | `paintEvent` | `QPixmap` Rebuild | `dial` Resize | Altezze `CompassDialCanvas` [px] | Raggi quadrante [px] | `bypass_snaps` | `anim_ticks` | P95 `paint` [ms] |
|---|---:|---:|---:|---|---|---:|---:|---:|
| `1280 × 720` (`COMPACT`) | `36` | **`18`** | **`18`** | **`[322, 323]`** (`±1 px`) | **`[128.0, 128.5]`** | **`9 / 9`** | **`0`** | `2,938` |
| `1366 × 768` (`COMPACT`) | `36` | **`18`** | **`18`** | **`[370, 371]`** (`±1 px`) | `[141.5]` | **`9 / 9`** | **`0`** | `3,589` |
| `1920 × 1080` (`FULL_HD`) | `36` | **`18`** | **`18`** | **`[588, 589]`** (`±1 px`) | `[210.5]` | **`9 / 9`** | **`0`** | **`4,199`** |

*(In condizioni di wrapping di `detail_label` su 2 righe il salto verticale sale fino a `11 px`, come osservato nella prova con metriche più larghe: `[592, 603]`.)*

---

## 4. Grafici Comparativi Sincronizzati

Ogni figura mostra su asse temporale monotono condiviso i 10 segnali richiesti (velocità reale, transizioni `CALMA/VALID`, direzione grezza, corretta, target, renderizzata `QPainter` ON vs OFF con gestione della periodicità `0–360°`, errore angolare circolare, frequenza `PaintEvent` e spike rossi di rigenerazione cache `QPixmap`):

### 4.1 Scenario `S6` — Alternanza `0,0 / 0,1 m/s` (`1920×1080`, `Segoe UI` reale)
![Audit Forense S6 Alternanza 0.0 / 0.1 m/s](assets/compass_forensic_S6_alternating_00_01.png)

*Evidenza visiva immediata nel grafico:* nel pannello 3 le tracce blu (ON) e arancione (OFF) coincidono punto per punto (**damping 100% bypassato**, doppi punti per ogni campione valido) e nel pannello 5 compaiono **18 spike verticali rossi di rigenerazione completa della cache `QPixmap`** — esattamente uno su ogni transizione `CALMA ↔ VALID`.

### 4.2 Scenario `S4` — Variazioni improvvise (Step `30° → 150° → 290° → 30°`)
![Audit Forense S4 Step Improvvisi](assets/compass_forensic_S4_abrupt_steps.png)

*Evidenza visiva:* a vento continuo (`4,0 m/s`), `QPixmap rebuild = 0`, `dial_resize = 0`, la curva verde converge esponenzialmente lungo il percorso minimo (attraversando correttamente `359° → 0°` nell'ultimo step `290° → 30°`), l'errore circolare (ritardo intenzionale) decade a `0°` e `PaintEvent` torna a `0 Hz` a convergenza.

### 4.3 Scenario `S5` — Attraversamento `359° / 0°`
![Audit Forense S5 Attraversamento 359/0](assets/compass_forensic_S5_north_crossing.png)

*Evidenza visiva:* nessuna anomalia sulla discontinuità Nord (`max_err = 3,02°`, `0` salti di `360°`, `0` rebuild cache).

### 4.4 Scenario `S7` — Ingresso e uscita dalla calma
![Audit Forense S7 Ingresso/Uscita Calma](assets/compass_forensic_S7_calm_entry_exit.png)

*Evidenza visiva:* 2 spike rossi di rebuild `QPixmap` esattamente all'ingresso e all'uscita dalla calma, più `6` `paintEvent` ridondanti durante la fascia di calma continua dovuti alla variazione della direzione grezza ignorata in `CALMA`.

---

## 5. Analisi Matematica: Ritardo Intenzionale vs Errore Grafico vs Instabilità Fisica

### 5.1 Risposta in frequenza dello smorzamento circolare attuale
In `CompassDialCanvas.step_damping()` (`wind_compass.py` L76–79, L152–182), ad ogni tick del timer (`Δt_nom = 33 ms`, `α = 0,28`):

$$\theta_{k+1} = \Big(\theta_k + \alpha \cdot \operatorname{wrap}_{[-180,180)}(\theta_{\text{target}} - \theta_k)\Big) \bmod 360^\circ$$

La costante di tempo esponenziale equivalente $\tau$ e la frequenza di taglio a $-3\text{ dB}$ risultano:

$$\tau = \frac{-\Delta t_{\text{nom}}}{\ln(1 - \alpha)} = \frac{-0{,}033}{\ln(0{,}72)} \approx \mathbf{0{,}1004\text{ s}} \ (100\text{ ms}), \qquad f_c = \frac{1}{2\pi \tau} \approx \mathbf{1{,}59\text{ Hz}}$$

Nel singolo periodo di acquisizione FT702LT ($T_s = 0{,}200\text{ s} \approx 6$ tick da `33 ms`), la frazione di salto coperta dalla lancetta è:

$$1 - (1 - 0{,}28)^6 = 1 - 0{,}72^6 = \mathbf{86{,}1\%}$$

Conseguenze analitiche:
1. **Ritardo intenzionale (non è un bug):** su uno step puro (`S4`, salto `+120°`), l'errore circolare parte da `~100,8°` al primo frame e decade esponenzialmente sotto `0,25°` in `~18` tick (`~0,6 s`). Con `Damping OFF`, l'errore circolare è sempre `0,00°` (`QPainter` riceve esattamente `corrected_dir_deg`).
2. **Inefficacia contro il jitter a `5 Hz` (`S3`):** poiché $\tau \approx 100\text{ ms} < T_s = 200\text{ ms}$, quando la direzione oscilla ogni `200 ms`, la lancetta compie l'**86% del salto in avanti**, poi inverte istantaneamente direzione al campione successivo compiendo l'86% all'indietro, animando continuamente a `~20–30 Hz` (`77` `paintEvent` in `3,95 s` in `S3`). Questo non è un errore grafico, ma un **sottosmorzamento del filtro visivo rispetto alla cadenza `5 Hz`**.
3. **Differenza tra errore grafico e instabilità fisica:** l'errore grafico puro (discrepanza tra stato interno e angolo disegnato da `QPainter`) è **`0,00°`** in tutti i 9 scenari. Tuttavia, nelle transizioni `CALMA ↔ VALID` (`S6`), la catena di layout e reset genera un **artefatto grafico reale** (sparizione/riapparizione + bypass smorzamento + resize/rebuild `QPixmap`).

---

## 6. Verifica Sistematica di Ogni Componente della Pipeline

| Componente | Stato Audit | Evidenza Quantitative |
|---|---|---|
| **Parsing NMEA/Polar & Checksum** | **ASSOLTO** | `0` errori su tutti gli scenari; `5,00 Hz` esatti; frame reale `$WIMWV,266,R,000.0,M,A*3C` decodificato correttamente. |
| **Validazione & Offset** | **ASSOLTO** | `apply_direction_offset` esatto in `S1`/`S2` (`+15°`), calma `0,0 m/s` deterministica. |
| **`ApplicationState` & `AcquisitionController`** | **ASSOLTO** | `0` sample drop, `0` duplicati, `sample_dt` `200,0–200,3 ms`. |
| **Transizioni `CALMA / VALID`** | **CAUSA CRITICA #1** | In `S6` (`0,0 ↔ 0,1 m/s`): **`17` transizioni** provocano lampeggio ON/OFF della lancetta + **bypass 100% dello smorzamento** (`9/9` snap, `anim_ticks = 0`) + **18/18 rebuild `QPixmap`**! |
| **Aggiornamenti Label & Stylesheet (`WindCompassWidget`)** | **CAUSA CRITICA #2** | `numeric_dir_label` cambia **`font-size: 15px`** (`CALMA`, L700) ↔ **`16px`** (`LIVE`, L720) + `setStyleSheet()` ripetuto (`19` volte in `3,6 s` in `S6`) + `detail_label.setWordWrap(True)` (L487). Con `Segoe UI` reale questo cambia l'altezza di `readout_area` di `1–11 px` a ogni transizione! |
| **Layout & Cache `QPixmap` (`CompassDialCanvas`)** | **CAUSA CRITICA #2 (EFFETTO DOMINO)** | Ogni cambio di altezza di `1–11 px` genera `dial.resizeEvent()` → `invalidate_static_cache()` (L95) → **`18` rebuild completi del `QPixmap` su `18` campioni** in `S6` (`1280×720`, `1366×768` e `1920×1080`), raddoppiando i `paintEvent` (`18 → 36`) e quadruplicando il P95 fino a **`4,20 ms`**, con micro-salto del quadrante (`128,0 ↔ 128,5 px` a HD). |
| **Guardia Zero-Work in `CALMA` continua** | **ANOMALIA MINORE #3** | In `S7`, `update_state()` passa `direction_deg=last_sample.wind_dir_corrected_deg` anche in `CALMA`; `set_reading()` vede `same_dir == False` e invoca **`6` `update()` / `paintEvent()` inutili** su `7` campioni di calma senza lancetta. |
| **Interpolazione & Timer (`step_damping`, `33 ms`)** | **CONCAUSA #4 (SOTTOSMORZAMENTO)** | `α = 0,28` @ `33 ms` → $\tau \approx 100\text{ ms}$ ($f_c \approx 1,59\text{ Hz}$): troppo rapido per attenuare il jitter a `5 Hz` (`86,1%` di inseguimento in `200 ms`), generando vibrazione continua a `20–30 Hz` in `S3`. Nessun bug su `359°↔0°` (`S5`). |
| **`QPainter`, `PaintEvent`, `repaint()`, Event Loop Qt** | **ASSOLTI** | `0` chiamate `repaint()`, `0` errori di rotazione, `0` rebuild `QPixmap` in `S1–S5`, `paint` `0,38–0,66 ms` quando non c'è thrashing di layout. |
| **Misura fisica reale FT702LT (`COM4`)** | **CONCAUSA PROBABILE — EVIDENZA FISICA RESIDUA** | Il frame reale già osservato (`0,0 m/s`, `266°`) indica regime di aria di laboratorio prossimo alla soglia di calma; l'ampiezza reale delle oscillazioni angolari e la frequenza effettiva di `0,0 ↔ 0,1 m/s` vanno quantificate sul sensore fisico con la procedura §8. |

---

## 7. Cause Identificate (Sintesi Forense)

Lo sfarfallio eccessivo osservato dall'utente **anche con lo smorzamento grafico attivo** non deriva da un errore di parsing, né da `QPainter`, né dal passaggio `359°↔0°`, bensì dalla **combinazione diretta di tre meccanismi software verificati** innescati dal comportamento fisico del sensore in aria calma / turbolenta:

1. **Causa Primaria 1 — Thrashing di layout e cache `QPixmap` sulle transizioni `CALMA ↔ VALID` (`wind_compass.py` L93–95, L487, L686–731):**
   Il cambio di `font-size: 15px ↔ 16px` su `numeric_dir_label` (e il `wordWrap` su `detail_label`) altera l'altezza del box testuale ad ogni passaggio `0,0 ↔ 0,1 m/s` su **tutte le risoluzioni Windows (`1280×720`, `1366×768`, `1920×1080` con `Segoe UI`)**, causando un `resizeEvent` continuo su `CompassDialCanvas`, la distruzione/ricostruzione del `QPixmap` statico su **100% delle transizioni (`18/18`)**, il raddoppio dei `paintEvent` (`36` anziché `18`) e un rimbalzo verticale del quadrante.
2. **Causa Primaria 2 — Bypass totale dello smorzamento in regime `0,0 ↔ 0,1 m/s` (`wind_compass.py` L212–223):**
   L'azzeramento immediato di `_display_direction_deg = None` ad ogni singolo campione `0,0 m/s` fa sparire la lancetta e disattiva completamente l'interpolazione al campione `0,1 m/s` successivo (`damping_bypass_snaps = 9/9`, `anim_ticks = 0`), trasformando ogni micro-raffica in un lampeggio ON/OFF con teletrasporto ad angoli casuali.
3. **Concausa 3 — Costante di tempo di smorzamento troppo breve ($\tau \approx 100\text{ ms}$) + repaint ridondanti in calma (`S3`, `S7`):**
   Anche quando la velocità resta `> 0,0 m/s`, $\alpha = 0,28$ a `33 ms` insegue l'86% di ogni salto in `200 ms`, producendo oscillazioni rapide avanti/indietro a `20–30 Hz` invece di un movimento fluido; in calma continua, la direzione grezza variabile causa inoltre `6/7` `paintEvent` inutili.

---

## 8. Procedura di Raccolta Evidenze Fisiche sul Sensore Reale (`COM4`)

Per quantificare separatamente l'ampiezza del rumore fisico del FT702LT in laboratorio (senza modificare l'applicazione né introdurre storage permanente), eseguire le **3 prove passive da 30 secondi ciascuna** con il sensore alimentato a `24 V DC` già in `CU` e l'applicazione GUI chiusa (così `COM4` è libera):

1. **Prova Fisica P1 — Aria quasi ferma (laboratorio chiuso, nessun ventilatore):**
   Avviare l'acquisizione passiva read-only su `COM4` (`19200 8N1`, `0` byte TX) per `30 s` (`~150` frame `$WIMWV`):
   ```powershell
   .\.venv\Scripts\python.exe -c "import time, serial, statistics; from gui_python.communication.ft702lt_direct_protocol import parse_nmea_mwv_frame; from gui_python.gui.widgets.wind_compass import shortest_angular_delta
   s=serial.Serial('COM4',19200,8,'N',1,timeout=0.3); t0=time.monotonic(); buf=b''; rows=[]
   while time.monotonic()-t0<30.0:
       buf+=s.read(64)
       while b'\n' in buf:
           line,buf=buf.split(b'\n',1); p=parse_nmea_mwv_frame(line.decode('ascii','ignore'))
           if p.ok: rows.append((p.wind_speed_mps,p.wind_dir_deg,p.sensor_status))
   s.close(); calms=sum(1 for v,_,_ in rows if v<=0.0); trans=sum(1 for i in range(1,len(rows)) if (rows[i][0]<=0.0)!=(rows[i-1][0]<=0.0))
   deltas=[abs(shortest_angular_delta(rows[i-1][1],rows[i][1])) for i in range(1,len(rows))]
   print(f'N={len(rows)} calm={calms} ({100*calms/max(1,len(rows)):.1f}%) calm_valid_trans={trans} speed_min_max=({min(v for v,_,_ in rows):.1f},{max(v for v,_,_ in rows):.1f}) dtheta_med={statistics.median(deltas):.1f}deg dtheta_max={max(deltas):.1f}deg')"
   ```
2. **Prova Fisica P2 — Flusso d'aria a direzione controllata e stabile (ventilatore/phon freddo a distanza costante, `v ≥ 1,0 m/s`):**
   Ripetere lo stesso comando da `30 s` mantenendo il flusso fisso su una direzione nota. Registrare `N`, `calm`, `speed_min_max`, `dtheta_med` e `dtheta_max` (verifica del rumore angolare reale a regime).
3. **Prova Fisica P3 — Variazione controllata della direzione (rotazione lenta o cambio angolo del flusso di `~90°` e attraversamento Nord `359°↔0°`):**
   Ripetere lo stesso comando da `30 s` ruotando il flusso e osservando contemporaneamente la bussola nell'applicazione (prima con smorzamento OFF, poi ON).

---

## 9. Interventi Proposti (NON Ancora Applicati — In Attesa di Approvazione)

| ID | Intervento Proposto | Causa Risolta | Benefici Attesi | Rischi / Vincoli |
|---|---|---|---|---|
| **P1 (Basso rischio, massimo impatto)** | **Stabilizzare l'altezza fissa di `readout_area` e uniformare `font-size` (`15px` costante) su `numeric_dir_label` + `setFixedHeight` / 1 riga fissa su `detail_label` (o riserva fissa 2 righe)** + evitare `setStyleSheet()` ridondanti quando cambia solo il testo | Causa #1 (`dial_resize_events = 18`, `pixmap_rebuilds = 18/18`, salto verticale `1–11 px`) | **Azzeramento completo (`18 → 0`)** dei resize del quadrante e dei rebuild `QPixmap` sulle transizioni `CALMA ↔ VALID`; dimezzamento dei `paintEvent` (`36 → 18`) e riduzione P95 da `4,20 ms` a `< 0,8 ms`. | Zero impatto metrologico o scientifico; richiede solo verifica layout su profili `COMPACT..ULTRA`. |
| **P2 (Basso rischio)** | **Non invocare `dial.update()` quando lo stato resta `CALMA`** (in `CompassDialCanvas.set_reading()`, se `is_calm and self._is_calm` non confrontare `direction_deg`, oppure passare `direction_deg=None` al dial pur preservando `wind_dir_raw_deg` nella `detail_label` e in diagnostica) | Anomalia #3 (`6/7` repaint inutili in calma continua `S7`) | **`0` `paintEvent` inutili** durante la calma prolungata, preservando integralmente la visualizzazione testuale della direzione grezza. | Verificare compatibilità con `test_v14_compass_validation.py` (`dial.direction_deg` in calma). |
| **P3 (Richiede decisione utente / P1–P3 fisiche)** | **Tuning puramente grafico dello smorzamento circolare** (es. costante di tempo $\tau \approx 0,30–0,45\text{ s}$, corrispondente ad `α ≈ 0,08–0,11` @ `33 ms` + eventuale deadband grafico `±1°–2°` sulla sola lancetta) | Concausa #4 (inseguimento 86% a `5 Hz` in `S3`) | Movimento fluido e leggibile della lancetta in presenza di turbolenza `5 Hz`, lasciando **invariati al 100%** valori numerici, grafici e frequenza di acquisizione. | Aumenta intenzionalmente il ritardo visivo della sola lancetta su step rapidi (`~0,8–1,2 s` a convergenza); da calibrare idealmente dopo la prova fisica P2/P3. |
| **P4 (Richiede approvazione esplicita)** | **Isteresi temporale puramente grafica sull'ingresso/uscita dalla visualizzazione `CALMA` della sola lancetta** (es. mantenere attenuata l'ultima posizione per `0,6–1,0 s` di grazia prima di nascondere la lancetta, oppure ripartire con smorzamento dall'ultimo angolo recente invece di teletrasportare, **senza alterare la soglia scientifica `calm_speed_threshold_mps = 0,0 m/s`** né lo stato `QualityCode.CALM` dei dati) | Causa #2 (lampeggio ON/OFF e `bypass_snaps = 9/9` su `0,0 ↔ 0,1 m/s`) | Elimina completamente lo sfarfallio ON/OFF della lancetta in aria quasi ferma **senza toccare la soglia metrologica `0,0 m/s`**. | Richiede chiara distinzione semantica (es. lancetta attenuata durante brevissimo transitorio vs nascosta in calma stabile) e approvazione esplicita dell'utente. |

---

**STATO AUDIT:**
```text
DATA VS RENDERING AUDIT COMPLETE
ROOT CAUSE IDENTIFIED
AWAITING USER APPROVAL BEFORE OPTIMIZATION.
```
