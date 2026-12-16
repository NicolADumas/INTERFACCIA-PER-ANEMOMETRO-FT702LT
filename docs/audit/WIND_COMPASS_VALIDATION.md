# Validazione e Ottimizzazione della Bussola (`WIND_COMPASS_VALIDATION.md`)

> **Fase:** V1.4 — Fase 1 (`GATE 1: COMPASS SOFTWARE VERIFIED — PHYSICAL ACCEPTANCE PENDING`)  
> **Moduli analizzati:** `gui_python/communication/ft702lt_direct_protocol.py`, `gui_python/analysis/data_validation.py`, `gui_python/gui/widgets/wind_compass.py`

---

## 1. Evidenza Sperimentale Preliminare (Prima Prova Reale su `COM4`)

Durante la prima acquisizione reale in modalità `CU` con convertitore **DSD TECH FTDI** su **`COM4`** (`19200` baud, `8N1`):
- `987` campioni ricevuti, `987` validi, `0` invalidi, `0` errori checksum, `0` timeout, `0` campioni persi.
- Ultimo frame reale osservato: **`$WIMWV,266,R,000.0,M,A*3C`**.

Tracciatura verificata sul codice per questo frame:
1. `parse_nmea_mwv_frame()` verifica XOR `0x3C` → `wind_dir_deg = 266`, `wind_speed_mps = 0.0`, `reference = "R"`, `units = "M"`, `status = "A"`, `ok = True`.
2. `build_validated_sample(..., calm_threshold_mps=0.0)` rileva `0.0 <= 0.0` → **`QualityCode.CALM`**, `is_valid = True`, preservando `wind_dir_raw_deg = 266` e il frame originale in diagnostica.
3. `WindCompassWidget.update_state()` riceve `QualityCode.CALM` → mostra badge **`CALMA`**, etichetta **`CALMA — dir. N/S`**, dettaglio `0.0 m/s • direzione grezza 266° non significativa`, e **nasconde la lancetta** (`is_calm=True`).

---

## 2. Audit Completo del Percorso Dati e della Rappresentazione Grafica

| Elemento Verificato | Implementazione | Esito |
|---|---|---|
| Decodifica direzione NMEA MWV / Polar WVP | Campo 1 (`0..359`) in `$WIMWV`, campo 2 (`0..359`) in `$WI,WVP=`; nessun cast silenzioso a zero | **VERIFICATO** |
| Convenzione meteorologica | Vento *proveniente da* `θ`: marcatore triangolare sul bordo esterno ad azimut `θ`, asta verso il centro | **VERIFICATO** |
| Orientamento N/E/S/O | `0° = N` (in alto, `-90°` matematici), `90° = E` (destra), `180° = S` (basso), `270° = O` (sinistra) | **VERIFICATO** |
| Offset direzionale | `apply_direction_offset`: `(raw_deg + offset_deg) % 360.0` in `[0, 360)` (software, non altera `CF` del sensore) | **VERIFICATO** |
| Riferimento direzionale | `SENSOR_RELATIVE` / `TRUE_NORTH_VERIFIED` selezionabile sotto la bussola (Area D) | **VERIFICATO** |
| Gestione della calma (`0.0 m/s`) | Soglia mantenuta rigorosamente a **`0.0 m/s`** (nessun aumento arbitrario); a `0.0 m/s` la lancetta è nascosta e lo stato è `CALMA`, preservando frame e dati grezzi in diagnostica | **VERIFICATO** |
| Campioni invalidi / `STALE` / Disconnessione | Su invalido o disconnesso la lancetta è rimossa (`None`); su `STALE` appare attenuata con badge `STALE` | **VERIFICATO** |
| Continuità `359° ↔ 0°` | Implementato percorso angolare minimo `delta = ((target - current + 180) % 360) - 180` | **VERIFICATO** |

### Distinzione tra instabilità fisica reale e rendering
- **Causa dell'instabilità osservata in laboratorio:** a velocità nulle/quasi nulle (alternanza `0.0 m/s` ↔ micro-correnti `0.1–0.2 m/s`), la direzione misurata dal trasduttore varia rapidamente tra `0°` e `359°` perché la componente del flusso è fisicamente quasi nulla. **Non è un errore di decodifica né di rotazione del `QPainter`.**
- La soglia di calma resta **`0.0 m/s`**: eventuali soglie `> 0` richiederanno evidenza sperimentale mirata e approvazione esplicita dell'utente.

---

## 3. Smorzamento Circolare Puramente Grafico (Opzionale e Disattivabile)

Introdotto in `CompassDialCanvas` ([wind_compass.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA%27/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/gui/widgets/wind_compass.py)) con controllo `Smorzamento grafico lancetta` nell'Area D:

$$\Delta\theta = \big((\theta_{\text{target}} - \theta_{\text{display}} + 180^\circ) \bmod 360^\circ\big) - 180^\circ \in [-180^\circ, 180^\circ)$$

### Garanzie verificate
- **Solo grafico:** influenza esclusivamente l'angolo `_display_direction_deg` usato in `painter.rotate(...)`. Non altera mai `numeric_dir_label`, `detail_label`, i grafici `WindSpeedPlotWidget`, la frequenza di acquisizione, il filtro `FL` dell'FT702LT né la latenza seriale.
- **Zero-Work:** il `QTimer` di interpolazione (`33 ms`) gira **solo** mentre $|\Delta\theta| > 0{,}25^\circ$ con misura attiva valida; si arresta automaticamente a convergenza, in `CALMA`, su errore/disconnessione o quando disabilitato.
- **Transizioni verificate in `tests/test_v14_compass_validation.py`:** `350° → 10°` (`+20°`), `10° → 350°` (`-20°`), `359° → 0°` (`+1°`), `0° → 359°` (`-1°`), inversioni di `180°`, ingresso/uscita da `CALMA` (nessun trascinamento da angoli vecchi), disconnessione durante l'interpolazione.
- **Preservati:** `QPainter`, cache `QPixmap` statica DPR-aware e Design System V1.1.

---

**`GATE 1: COMPASS SOFTWARE VERIFIED — PHYSICAL ACCEPTANCE PENDING.`**
