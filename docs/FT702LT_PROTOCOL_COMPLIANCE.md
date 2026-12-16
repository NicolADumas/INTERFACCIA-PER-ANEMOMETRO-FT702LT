# FT702LT — Conformità del Protocollo Software (V1.4 CU-Only)

> **Moduli verificati:** `gui_python/communication/ft702lt_direct_protocol.py` e `gui_python/communication/cu_setup_verifier.py`  
> **Manuale di riferimento:** FT Technologies FT702LT Digital RS485 (**A4206-4-EN**, Luglio 2017)

---

## 1. Matrice di Conformità (Architettura CU-Only)

| Requisito A4206-4-EN | Implementazione V1.4 | Evidenza & Esito |
|---|---|---|
| **NMEA 0183 MWV (`$WIMWV,045,R,020.0,M,A*3D`)** | `parse_nmea_mwv_frame()` in `ft702lt_direct_protocol.py` | **CONFORME** — validato su test automatici e su `987/987` frame reali su `COM4` (`$WIMWV,266,R,000.0,M,A*3C`) |
| **Polar WVP (`$WI,WVP=020.0,045,0*73`)** | `parse_ft702lt_wvp_frame()` (`expected_talker_id` configurabile) | **CONFORME** — zero occorrenze dell'errata forma `$WVWVP` nel codice e nella documentazione |
| **Checksum XOR 8-bit (`$...*XX`)** | `compute_xor_checksum()` / `format_xor_checksum()` | **CONFORME** — obbligatorio in RX e TX; wildcard `*//` bloccato in esercizio ordinario |
| **Validazione Listener/Talker ID (2 char ASCII)** | `validate_ft702lt_id()` | **CONFORME** — rigetta caratteri non stampabili, `$`, `,`, `*` e wildcard `//` di default |
| **Codifica ASCII stretta + Framing limitato** | `FT702LTStreamFramingBuffer` (`128 B` frame / `512 B` buffer) | **CONFORME** — rigetto esplicito `NON_ASCII` senza `errors="ignore"`, gestione frammenti/concatenati |
| **Continuous Update (`CUEsssss`, passi `0,2 s`)** | `build_ft702lt_cue_command()` + `FT702LTCUSetupVerifier` | **CONFORME** — `00001..59999`, verifica obbligatoria di almeno 2 frame validi ricevuti |
| **Disabilitazione `CUD` entro `4 s` dall'accensione** | `build_ft702lt_cud_command()` + `_run_cud_powerup_window()` | **CONFORME LATO SOFTWARE** — richiede conferma reale tramite handshake `SV?` prima di procedere |
| **Integrità misure invalide/mancanti** | `build_validated_sample()` (`data_validation.py`) | **CONFORME** — mai sostituiti con `0.0`; soglia calma rigorosamente `0,0 m/s` |

---

## 2. Perimetro Funzionale Rispetto alle Capacità Native del Sensore

Il manuale **A4206-4-EN** documenta ulteriori comandi nativi del trasduttore (es. `BR`, `CF`, `DF`, `DG`, `DL`, `ER`, `FL`, `HT`, `ID`, `MM`, `PR`, `RS`, `SN`, `UC`, `US`, `WV?`). Nella versione **V1.4 — *Real-Time Wind Monitoring*** tali comandi non costituiscono un ambiente applicativo: l'applicazione utilizza esclusivamente la ricezione continua CU (`$WIMWV` / `$WI,WVP=`) e i soli primitivi di setup tecnico (`CUD`, `CUE`, handshake `SV?`), garantendo che nessun parametro interno del trasduttore venga alterato.
