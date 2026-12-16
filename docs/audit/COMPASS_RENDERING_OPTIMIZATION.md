# FT702LT V1.4 — Ottimizzazione Rendering Bussola (`COMPASS_RENDERING_OPTIMIZATION.md`)

> **Data:** 2026-12-16  
> **Modulo modificato:** esclusivamente [`gui_python/gui/widgets/wind_compass.py`](../../gui_python/gui/widgets/wind_compass.py) (zero modifiche a protocollo FT702LT, RS485, acquisizione, validazione scientifica, soglia calma `0,0 m/s`, grafico unificato, offset, Design System o thread).  
> **Evidenza pre-correzione preservata:** [`COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md`](COMPASS_DATA_RENDERING_FORENSIC_AUDIT.md) e grafici `assets/compass_forensic_*.png`.  
> **Validazione fisica su `COM4`:** `PENDING` (`COM4` non accessibile dal processo di test per `PermissionError`; accettazione visiva finale demandata all'utente sul sensore reale).

---

## 1. Cause Identificate e Interventi Applicati (`P1 → P2 → P4 → P3`)

### P1 — Stabilità del Layout e Cache `QPixmap` (`WindCompassWidget`, `CompassDialCanvas`)
- **Causa pre-fix:** `numeric_dir_label` oscillava tra `font-size: 15px` (`CALMA`, `STALE`, `ERRORE`) e `16px` (`LIVE`, `DISCONNESSO`) e `detail_label` (`setWordWrap(True)`) passava tra 1 e 2 righe; con i font reali Windows `Segoe UI` questo provocava `18` `resizeEvent` sul quadrante e `18/18` rebuild del `QPixmap` statico nello scenario `S6` su tutte le risoluzioni (`1280×720`, `1366×768`, `1920×1080`).
- **Correzione applicata:**
  - `font-size` unificato (`15px`, bold) su `numeric_dir_label` per tutti gli stati.
  - Nuovo metodo `_lock_readout_metrics()` (richiamato in `_build_ui()` e in `apply_tokens()` per piena compatibilità Responsive / High-DPI): blocca l'altezza verticale di `status_badge`, `numeric_dir_label`, `detail_label` (riserva fissa a `2` righe) e `readout_area` (`SizePolicy.Fixed` verticale).
  - `CompassDialCanvas.resizeEvent()` invalida `_static_pixmap` **soltanto** se `(width, height)` è effettivamente cambiato rispetto alla chiave cache corrente.

### P2 — Zero-Work in Calma Continua (`CompassDialCanvas.set_reading`)
- **Causa pre-fix:** durante `CALMA` prolungata (`S7`), la variazione della direzione grezza passata da `update_state()` invalidava `same_dir` in `set_reading()` causando `6/7` `paintEvent()` completamente inutili sul quadrante privo di lancetta.
- **Correzione applicata:** quando il quadrante è già in `CALMA` con lancetta nascosta e `is_active_valid` invariato, `set_reading()` aggiorna il target interno `_direction_deg` (preservando la telemetria e i testi di `detail_label` e `DiagnosticsPanel`) e ritorna `False` senza invocare `self.update()`.

### P4 — Continuità dello Stato Grafico & Isteresi di Ricomparsa (`CompassDialCanvas`)
- **Causa pre-fix:** ogni singolo campione `0,0 m/s` azzerava `_display_direction_deg = None`, causando lampeggiamenti ON/OFF e **bypass totale dello smorzamento (`9/9`)** durante l'alternanza `0,0 ↔ 0,1 m/s` (`S6`).
- **Correzione applicata:**
  - Separazione esplicita dei 5 stati: validità scientifica (`_is_active_valid`, `_is_calm`), visibilità lancetta (`_needle_visible`, proprietà `needle_visible`), ultimo angolo visualizzato preservato (`_last_display_direction_deg`), angolo target (`_direction_deg`) e stato interpolazione (`_anim_timer` + `_last_anim_ns`).
  - `display_direction_deg` restituisce **`None`** ogniqualvolta `_needle_visible` è `False`: in `CALMA`, `INVALID` o `DISCONNECTED` la lancetta è **immediatamente nascosta** e non rappresenta mai l'ultima direzione valida come misura corrente.
  - `_last_display_direction_deg` viene preservato attraverso transitori `CALMA` brevi (azzerato su `DISCONNECTED`/`INVALID`), consentendo al rientro in vento sostenuto (`S7`) un'interpolazione fluida senza bypass.
  - Introdotta una breve **isteresi puramente grafica di ricomparsa** dopo `CALMA` (`_calm_reappear_min_valid_samples = 2`, attiva **solo** con smorzamento abilitato): elimina i lampeggiamenti su singoli impulsi isolati `0,1 m/s` (`S6`), mentre **badge `LIVE`, valore numerico istantaneo, `detail_label`, grafico unificato e diagnostica riflettono immediatamente ogni singolo campione reale** e la soglia scientifica resta rigorosamente **`0,0 m/s`**.

### P3 — Smorzamento Circolare Dipendente dal Tempo Monotono (`step_damping`)
- **Causa pre-fix:** il coefficiente fisso `α = 0,28` a `33 ms` equivaleva a $\tau \approx 100\text{ ms}$ ($f_c \approx 1,59\text{ Hz}$), dipendente dalla cadenza reale del timer Qt e troppo rapido per attenuare il jitter a `5 Hz`.
- **Formula implementata (dipendente da `time.monotonic_ns()`):**
  $$\Delta\theta = \big((\theta_{\text{target}} - \theta_{\text{current}} + 180^\circ) \bmod 360^\circ\big) - 180^\circ \in [-180^\circ, 180^\circ)$$
  $$\alpha(\Delta t) = 1 - e^{-\Delta t / \tau}, \qquad \Delta t \in [0{,}005,\ 0{,}250]\text{ s}$$
  $$\theta_{\text{next}} = \big(\theta_{\text{current}} + \alpha(\Delta t) \cdot \Delta\theta\big) \bmod 360^\circ$$
- Timer dedicato della sola lancetta portato a **`16 ms` (`~60 FPS`) con `Qt.PreciseTimer`** (attivo solo durante il transitorio, arresto Zero-Work quando $|\Delta\theta - \text{step}| \le 0{,}25^\circ$, disattivabile tramite checkbox `Smorzamento grafico lancetta`; `MainWindow` e `PyQtGraph` restano invariati a `15 Hz`).

---

## 2. Progressione Misurata Passo-Passo (`Baseline → P1 → P2 → P4 → P3`)

Test con veri font Windows 11 `Segoe UI` su **`S6` (`1920×1080`, Damping ON)** e **`S7` (`1280×720`, Damping ON)**:

| Fase | `S6` Resize | `S6` `QPixmap` Rebuild | `S6` `Paint` | `S6` Flash / Bypass | `S6` P95 `paint` [ms] | `S7` Rebuild | `S7` Calma Ridond. | `S7` `Paint` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline (Pre-Fix)** | `18` | `18` | `36` | `9 / 9` | `4,20` | `2` | `6` | `44` |
| **Dopo P1 (Layout)** | **`0`** | **`0`** | `18` | `9 / 9` | `0,78` | **`0`** | `6` | `42` |
| **Dopo P2 (Calm Zero-Work)** | `0` | `0` | `18` | `9 / 9` | `0,92` | `0` | **`0`** | `36` |
| **Dopo P4 (Continuità + Isteresi)** | `0` | `0` | **`1`** | **`0 / 0`** | **`0,29`** | `0` | `0` | `36` |
| **Dopo P3 (`τ = 250 ms` finale)** | **`0`** | **`0`** | **`1`** | **`0 / 0`** | **`0,25`** | **`0`** | **`0`** | `46` *(rientro fluido)* |

---

## 3. Confronto Sperimentale delle Costanti di Tempo `τ` (`P3`)

Confronto diretto sul medesimo stream `5,00 Hz` (`1280×720`, Damping ON, `0` rebuild `QPixmap` e `0` resize in tutti i casi):

| $\tau$ [ms] | $f_c = \frac{1}{2\pi\tau}$ [Hz] | $t_{90\%} = 2{,}30\tau$ [ms] | `S3` Swing max (`±6° @ 5 Hz`) | `S3` Err. medio [°] | `S4` Err. medio [°] (`+120°`) | `S4` `Paint` | `S2` Err. medio [°] | `S5` (`359°/0°`) Err. medio [°] |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `100` | `1,59` | `230` | `5,14°` (`-14%`) | `2,53°` | `14,02°` | `42` | `2,21°` | `0,94°` |
| `150` | `1,06` | `345` | `4,66°` (`-22%`) | `3,26°` | `15,27°` | `60` | `3,19°` | `1,21°` |
| `200` | `0,80` | `461` | `4,70°` (`-22%`) | `3,44°` | `20,49°` | `67` | `4,26°` | `1,55°` |
| **`250` *(scelto)*** | **`0,64`** | **`576`** | **`3,90°` (`-35%`)** | `3,80°` | `26,48°` | `65` | `5,23°` | `1,81°` |
| `300` | `0,53` | `691` | `4,03°` (`-33%`) | `3,92°` | `31,60°` | `66` | `6,12°` | `1,94°` |

**Scelta motivata (`τ = 250 ms`):** fornisce la massima attenuazione del jitter a `5 Hz` (`6,0° → 3,90°`, `-35%`) mantenendo un tempo di assestamento al `90%` pari a `0,58 s` (reattivo ai veri cambi di direzione, senza la lentezza osservata a `300 ms`). Non è risultato necessario modificare la frequenza del timer da `33 ms` (`mean_paint_ms < 0,55 ms`).

---

## 4. Benchmark Completo Prima / Dopo sui 9 Scenari Controllati

*(Damping ON vs OFF, `1280×720` + `S6` a `1920×1080` con `Segoe UI` reale; `0` chiamate `repaint()` in tutti i casi.)*

| Scenario (`Damping ON`) | `Paint` Prima → Dopo | `QPixmap` Rebuild Prima → Dopo | `dial` Resize Prima → Dopo | Bypass / Flash Prima → Dopo | P95 `paint` [ms] Prima → Dopo | Max `paint` [ms] Dopo | Err. circ. media / max [°] Dopo | CPU 1-core [%] / WS [MB] Dopo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **S1. Direzione costante** | `1 → 1` | `0 → 0` | `0 → 0` | `1/1 → 1/1` *(init)* | `0,38 → 0,38` | `0,38` | `0,00 / 0,00` | `6,71% / 109,4 MB` |
| **S2. Velocità costante** | `75 → 79` | `0 → 0` | `0 → 0` | `1/1 → 1/1` *(init)* | `0,72 → 0,68` | `1,04` | `5,22 / 12,96` | `6,70% / 119,7 MB` |
| **S3. Piccole oscillazioni** | `77 → 80` | `0 → 0` | `0 → 0` | `1/1 → 1/1` *(init)* | `0,66 → 0,74` | `1,14` | `3,70 / 7,07` | `8,29% / 120,0 MB` |
| **S4. Variazioni improvvise** | `50 → 66` | `0 → 0` | `0 → 0` | `1/1 → 1/1` *(init)* | `0,82 → 0,59` | `1,39` | `26,08 / 115,68` | `5,92% / 121,0 MB` |
| **S5. Attraversamento `359°/0°`** | `66 → 74` | `0 → 0` | `0 → 0` | `1/1 → 1/1` *(init)* | `0,76 → 0,59` | `0,81` | `1,81 / 3,99` | `6,31% / 121,6 MB` |
| **S6. Alternanza `0,0/0,1 m/s` (HD)** | **`36 → 1`** | **`18 → 0`** | **`18 → 0`** | **`9/9 → 0/0`** | **`2,94 → 0,35`** | **`0,35`** | `0,00 / 0,00` | `5,53% / 121,7 MB` |
| **S6. Alternanza `0,0/0,1 m/s` (FHD)** | **`36 → 1`** | **`18 → 0`** | **`18 → 0`** | **`9/9 → 0/0`** | **`4,20 → 0,25`** | **`0,25`** | `0,00 / 0,00` | `5,93% / 136,2 MB` |
| **S7. Ingresso/uscita calma** | `44 → 46` *(0 in calma)* | **`2 → 0`** | **`2 → 0`** | `2/2 → 1/2` *(0 bypass uscita)* | `0,78 → 0,60` | `0,73` | `16,53 / 115,83` | `5,93% / 121,8 MB` |
| **S8. Apertura/chiusura diagnostica** | `80 → 82` | `3 → 3` *(attesi)* | `6 → 6` *(attesi)* | `1/1 → 1/1` *(init)* | `1,23 → 0,76` | `3,32` | `6,56 / 13,08` | `12,22% / 121,2 MB` |
| **S9. Ridimensionamento finestra** | `79 → 79` | `5 → 6` *(attesi)* | `8 → 8` *(attesi)* | `1/1 → 1/1` *(init)* | `1,11 → 1,14` | `2,07` | `8,33 / 16,10` | `9,47% / 128,7 MB` |

*(Con `Damping OFF`: errore circolare sempre `0,00°`, `0` resize e `0` rebuild `QPixmap` su `S1–S7`; in `S6` FHD `p95` ridotto da `4,04 ms` a `0,43 ms` grazie a P1; in `S7` `paintEvent` ridotti da `19` a `11` grazie a P2.)*

---

## 5. Grafici Comparativi Post-Fix (`P1–P4`)

### 5.1 Scenario `S6` — Alternanza `0,0 / 0,1 m/s` (`1920×1080`, `Segoe UI` reale)
![Post-Fix S6 Alternanza 0.0 / 0.1 m/s](assets/compass_opt_S6_alternating_00_01.png)

*Confronto rispetto a `assets/compass_forensic_S6_alternating_00_01.png`: i **18 spike rossi** di rebuild `QPixmap` sono scesi a **0**, i `paintEvent` in Damping ON da **36 a 1**, i lampeggi lancetta da **9 a 0**, con `P95 = 0,249 ms` e integrità totale dei campioni reali.*

### 5.2 Scenario `S7` — Ingresso e uscita dalla calma (`1280×720`)
![Post-Fix S7 Ingresso/Uscita Calma](assets/compass_opt_S7_calm_entry_exit.png)

*Confronto rispetto a `assets/compass_forensic_S7_calm_entry_exit.png`: **0** rebuild `QPixmap`, **`0 Hz` di `PaintEvent`** durante l'intera finestra di calma continua (`1,0–2,2 s`), e curva di rientro esponenziale continua ($\tau = 250\text{ ms}$) all'arrivo del vento sostenuto.*

### 5.3 Scenari `S3`, `S4` e `S5` Post-Fix (`τ = 250 ms`)
- Piccole oscillazioni `±6° @ 5 Hz`: [`assets/compass_opt_S3_small_oscillations.png`](assets/compass_opt_S3_small_oscillations.png)
- Variazioni improvvise step: [`assets/compass_opt_S4_abrupt_steps.png`](assets/compass_opt_S4_abrupt_steps.png)
- Attraversamento `359°/0°`: [`assets/compass_opt_S5_north_crossing.png`](assets/compass_opt_S5_north_crossing.png)

### 5.4 Confronto Animazione Lancetta `30 FPS` vs `60 FPS` (`16 ms`, `Qt.PreciseTimer`, `τ = 250 ms`)

Confronto diretto su `QEventLoop` nativo Windows (`1280×720`, `Segoe UI` reale, `τ = 250 ms`, P1–P4 attivi) tra `33 ms` (`CoarseTimer`) e `16 ms` (`Qt.PreciseTimer`):

| Scenario | Modo | Acq [Hz] | `plot_updates` | `Paint` | `QPixmap` Rebuild | FPS attivi | Pacing medio / std [ms] | P95 / P99 pacing [ms] | Passo ang. medio / max [°/frame] | CPU 1-core [%] / WS [MB] | Zero-Work fine |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **S1. Direzione costante** | 30 FPS (`33 ms`) | 5,00 | 18 | `1` | `0` | `0,0` | — | — | `0,00 / 0,00` | `2,93% / 107,2 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 4,99 | 18 | **`1`** | **`0`** | **`0,0`** | — | — | `0,00 / 0,00` | `3,30% / 116,9 MB` | **`STOP`** |
| **S3. Piccole oscillazioni** | 30 FPS (`33 ms`) | 5,00 | 18 | `85` | `0` | `21,28` | `47,00 / 6,79` | `56,60 / 58,59` | `0,73 / 1,47` | `5,50% / 117,8 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 4,99 | 18 | `249` | **`0`** | **`62,49`** | **`16,00 / 1,35`** | **`17,41 / 20,36`** | **`0,25 / 0,66`** | `9,90% / 118,0 MB` | **`STOP`** |
| **S4. Step `+120°`** | 30 FPS (`33 ms`) | 5,00 | 18 | `72` | `0` | `21,11` | `47,37 / 5,97` | `55,14 / 56,36` | `5,07 / 26,46` | `2,94% / 118,1 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 5,00 | 18 | `212` | **`0`** | **`62,43`** | **`16,02 / 1,00`** | **`17,17 / 20,19`** | **`1,70 / 8,71`** | `14,35% / 118,2 MB` | **`STOP`** |
| **S5. `359°/0°`** | 30 FPS (`33 ms`) | 5,00 | 18 | `75` | `0` | `21,07` | `47,47 / 5,88` | `55,13 / 56,52` | `0,36 / 0,76` | `6,61% / 118,8 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 5,00 | 18 | `227` | **`0`** | **`62,52`** | **`16,00 / 1,23`** | **`17,36 / 20,36`** | **`0,12 / 0,32`** | `8,44% / 119,0 MB` | **`STOP`** |
| **S6. `0,0 / 0,1 m/s`** | 30 FPS (`33 ms`) | 5,00 | 18 | `1` | `0` | `0,0` | — | — | `0,00 / 0,00` | `4,05% / 119,3 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 5,00 | 18 | **`1`** | **`0`** | **`0,0`** | — | — | `0,00 / 0,00` | `4,78% / 119,5 MB` | **`STOP`** |
| **S7. Ingresso/uscita calma** | 30 FPS (`33 ms`) | 5,00 | 18 | `51` | `0` | `21,48` | `46,56 / 5,75` | `52,24 / 54,05` | `2,81 / 19,57` | `4,41% / 119,5 MB` | `STOP` |
| | **60 FPS (`16 ms` Precise)** | 5,00 | 18 | `144` | **`0`** | **`62,42`** | **`16,02 / 1,25`** | **`17,70 / 20,64`** | **`0,96 / 7,44`** | `9,90% / 119,5 MB` | **`STOP`** |

- **Esito:** su Windows, `16 ms` + `Qt.PreciseTimer` triplica la fluidità reale (`~21,2 → ~62,5 FPS`), abbatte la deviazione standard del frame pacing dell'`80%` (`~6,0 → 1,0–1,35 ms`, `P99 ≈ 20,3 ms`), riduce di `3×` il passo angolare per frame (`S4 max: 26,46° → 8,71°`), mantiene **invariati** `plot_updates = 18`, acquisizione `5,00 Hz`, `0` rebuild `QPixmap` e **Zero-Work totale** (`1` paint in `S1` e `S6`).

---

## 5.5 Stabilizzazione del Segnale Circolare (`CircularDirectionFilter` & Coerenza $R$)

### Verifica Preliminare delle Rotazioni Complete (`360°`)
- Verifica esaustiva su `14.400` coppie $(a, b) \in [0..359]^2$: **`0` errori** di normalizzazione, accumulo angolare o attraversamento `0°/360°` in `shortest_angular_delta`.
- Origine confermata delle rotazioni complete osservate sul sensore reale: **sequenze turbolente / opposte nei dati reali** — es. due salti opposti consecutivi `0° → 180° → 0°` (`-180° + -180° = -360°`) oppure vortici dispersi `0° → 140° → 270° → 10°` (`+140° + 130° + 100° = +370°` in `0,6 s`).

### Pipeline & Matematica ($O(1)$ Tempo, $O(1)$ Memoria, Solo Percorso Visivo Bussola)
`Direzione reale → Direzione corretta → CircularDirectionFilter (solo nuovi campioni validi, tempo monotono) → Target lancetta → Smorzamento grafico 60 FPS (τ_graphical = 250 ms, cap 240°/s)`

$$x = \cos\theta, \qquad y = \sin\theta, \qquad \beta(\Delta t) = 1 - e^{-\Delta t / \tau_{\text{signal}}}$$
$$x_f \leftarrow (1 - \beta)x_f + \beta x, \qquad y_f \leftarrow (1 - \beta)y_f + \beta y \quad (\text{senza rinormalizzazione})$$
$$R = \sqrt{x_f^2 + y_f^2} \in [0, 1], \qquad \theta_f = \operatorname{atan2}(y_f, x_f) \bmod 360^\circ$$

- **Coerenza direzionale $R$ (isteresi Schmitt `R_low = 0,25`, `R_high = 0,35`, guardia vettore nullo `R < 1e-6`):** quando $R < 0{,}25$ (direzioni opposte o fortemente disperse), l'angolo filtrato resta fermo (nessuna rotazione arbitraria), la lancetta assume tinta ambra attenuata e `detail_label` mostra `Dir. instabile (R=...)` dentro il box fisso P1 (`0` resize, `0` rebuild `QPixmap`), senza alterare `LIVE`, i valori numerici istantanei, il grafico o la validazione.
- **Gestione ciclo di vita e bypass:** aggiornato **solo** su nuovi campioni validi non-`CALMA` (deduplicato su `(connection_id, sequence_id, received_monotonic_ns)`, mai ri-alimentato a `60 FPS`); reset automatico su disconnessione, errore o calma prolungata (`> 3,0 s`); disattivando `Smorzamento grafico lancetta` **entrambi i filtri visivi vengono bypassati istantaneamente**.

### Confronto Quantitativo `τ_signal` (`300–1500 ms`) & Limite Velocità Angolare

| Configurazione (`τ_graphical = 250 ms`, `60 FPS`) | `±5°` exc. (`rev`) | `±15°` exc. (`rev`) | `±45°` exc. (`rev`) | Opposte `20↔200°` exc. (`R_min`) | Dispersa `0–359°` exc. (`R_min`) | Rotaz. reale `360°` (`R_min`) | `359°/0°` exc. | Step `90°` $t_{90\%}$ | Step `120°` $t_{90\%}$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline (no filtro circolare)** | `111,4°` (28) | `334,1°` (28) | `1.002,3°` (28) | **`2.004,5°`** (`1,00`) | **`1.827,2°`** (`1,00`) | `398,2°` (`1,00`) | `36,0°` | `583 ms` | `583 ms` |
| `tau_signal = 300 ms` | `36,4°` (28) | `110,8°` (26) | `396,7°` (28) | `1.731,0°` (`0,03`) | `1.570,6°` (`0,26`) | `386,1°` (`0,96`) | `19,4°` | `917 ms` | `867 ms` |
| `tau_signal = 500 ms` | `23,1°` (26) | `69,4°` (26) | `247,2°` (26) | `0,0°` (`0,04`) | `143,0°` (`0,06`) | `376,2°` (`0,89`) | `14,0°` | `1.267 ms` | `1.167 ms` |
| **`tau_signal = 800 ms` *(scelto)*** | **`15,6°` (-86%)** (20) | **`45,1°` (-87%)** (22) | **`157,0°` (-84%)** (24) | **`0,0°` (-100%)** (`0,03`) | **`69,2°` (-96%)** (`0,03`) | **`364,0°`** (`0,76`) | **`11,1°`** | **`1.817 ms`** | **`1.633 ms`** |
| `tau_signal = 1000 ms` | `15,4°` (24) | `36,8°` (22) | `126,4°` (24) | `0,0°` (`0,00`) | `49,9°` (`0,00`) | `357,7°` (`0,68`) | `10,3°` | `2.217 ms` | `1.950 ms` |
| `tau_signal = 1500 ms` | `10,2°` (5) | `26,4°` (20) | `85,2°` (22) | `0,0°` (`0,01`) | `55,7°` (`0,07`) | `347,3°` (`0,49`) | `7,4°` | `3.183 ms` | `2.783 ms` |

- **Limite grafico velocità angolare (`240°/s`, valutato vs `180°/s` e `uncapped` a `τ_signal = 800 ms`):** `0 ms` di ritardo aggiunto su step `90°` (`1.817 ms`) e su rotazioni reali `360°` (`364,0°` invariati), ma riduce il picco di velocità su inversione `180°` da **`696,5°/s` a `240,0°/s`** (`-65,5%`) con soli `+233 ms` (`1.383 → 1.617 ms`).
- **Verifica Live 60 FPS su `MainWindow` (`τ_signal = 800 ms`, `1280×720`, `Segoe UI`):**
  - `real_360_rot`: **`62,5 FPS`**, `filter_updates = 18/18` (`1` per campione), `0` rebuild `QPixmap`, `height = [299]`, `14,8%` 1-core, `117,0 MB` WS.
  - `opposite_alt`: **`2` paint totali**, `0,0 FPS` idle, `0` rebuild `QPixmap`, `height = [299]`, `5,7%` 1-core, `117,4 MB` WS.
  - `scattered`: **`63,0 FPS`** sui transitori, `18/18` filter updates, `0` rebuild, `height = [299]`, `11,8%` 1-core, `107,3 MB` WS.
  - `calm_intermittent`: **`1` paint totale**, `0,0 FPS`, `9` filter updates (solo validi, `0` campioni calma alimentati), `0` rebuild, `6,5%` 1-core, `117,5 MB` WS.

---

## 6. Regressione Automatica & Stato Verifica Fisica

- **Suite Pytest completa:** **`152 / 152 PASS`** (`0` failed, `0` skipped, exit `0`, su `20` file — inclusa la verifica completa di `CircularDirectionFilter`, coerenza $R$, direzioni opposte, rotazione reale `360°`, calma prolungata e bypass OFF in `tests/test_v14_compass_validation.py`).
- **Verifica fisica su `COM4`:** **`PHYSICAL VISUAL ACCEPTANCE PENDING`** — l'accettazione visiva definitiva con il trasduttore FT702LT reale in laboratorio spetta all'utente.
