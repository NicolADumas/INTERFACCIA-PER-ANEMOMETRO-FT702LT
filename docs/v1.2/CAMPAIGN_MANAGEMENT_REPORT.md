# FT702LT WIND DAQ — V1.2 P09 REPORT
## LONG-RUNNING CAMPAIGN MANAGEMENT (`CAMPAIGN_MANAGEMENT_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P09**: `SOFTWARE_VALIDATED`

---

## 1. Gerarchia e Modello Dati Campagne (`CampaignManager`)

Implementato [campaign_manager.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/campaign_manager.py) per campagne sperimentali multi-ora, multi-giorno e multi-settimana:

```
recordings/campaigns/<CMP_YYYYMMDD_HHMMSS_xxxxxx>/
├── campaign_manifest.json          # Manifest atomico (.tmp + os.replace)
├── seg1/session.sqlite3            # Segmento 1 (SEG_001)
├── seg2/session.sqlite3            # Segmento 2 (SEG_002) dopo interruzione
└── ...
```

### Funzionalità Principali
1. **Continuità Multi-Segmento & Interruzioni Esplicite**:
   - Ogni discontinuità (`USB_DISCONNECT`, `ARDUINO_RESET`, `UNCLEAN_PROCESS_EXIT`, ecc.) chiude o marca il segmento corrente `INTERRUPTED` e crea un `InterruptionRecord` esplicito con timestamp inizio/fine, durata e motivazione.
   - **Nessuna falsificazione o interpolazione dei dati mancanti** durante le interruzioni.
2. **Crash Recovery Cross-Process**:
   - `recover_interrupted_campaigns()` rileva all'avvio eventuali segmenti rimasti `ACTIVE` dopo chiusura anomala, legge i conteggi reali confermati in SQLite (`raw_samples` / `lookup_rows`), marca il segmento `INTERRUPTED` e registra `InterruptionRecord(reason="UNCLEAN_PROCESS_EXIT")`.
3. **Statistiche Aggregate O(1) RAM Multi-Segmento**:
   - `compute_campaign_aggregate_statistics(campaign_id, basis)` esegue streaming sequenziale sui database SQLite di tutti i segmenti mediante `RawLogger` (Welford + somme trigonometriche circolari/vettoriali), producendo media scalare, deviazione standard, min/max, media circolare wrap-safe (355° + 5° = 0.0°), risultante $R$ e vento vettoriale medio in **O(1) RAM**.
4. **Esportazione Selettiva & Pacchetto Completo**:
   - `export_segment()` esporta la Lookup Table CSV di un singolo segmento.
   - `export_campaign_bundle()` genera manifest JSON, `interruptions.csv`, `aggregate_statistics.json` e `combined_lookup.csv` (con colonna esplicita `segment_id` per tracciabilità scientifica).
5. **Pianificazione Spazio Disco & Storico**:
   - `estimate_storage_requirements()` delega a `SessionStorage.estimate_storage_planning()` e valuta margine di sicurezza `+25%` per campagne da 1, 7 o 30 giorni.
   - `list_campaigns()` restituisce l'elenco storico ordinato cronologicamente.
   - L'avvio ordinario dell'applicazione resta invariato in **Hardware Disconnesso**.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Esito |
|---|---|---|
| `test_p09_campaign_multisegment_interruption_recovery_aggregate_and_export` | CAMP-01..22 | **PASS** (forecast 30 gg `2.592.000` righe LUT, 2 segmenti + 2 interruzioni, cross-process recovery, media circolare wrap-safe `355° + 5° = 0.0°` e media velocità `8.0 m/s` esatti, export singolo e bundle completo) |
