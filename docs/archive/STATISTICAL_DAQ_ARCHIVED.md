# Archivio Storico — Sottosistema DAQ Statistico e Lookup Table (Rimosso in V1.4)

> **Stato:** **ARCHIVIATO (NON PIÙ PRESENTE NEL RUNTIME V1.4)**  
> **Recuperabilità Git:** l'implementazione integrale è preservata nello storico Git nel tag **`v1.3.1-pre-v1.4-baseline`** (commit `0c7e30f`) e nei commit precedenti del branch `v1.4-essential-interface`.

---

## 1. Motivazione della Rimozione

Nel passaggio finale della V1.4 a **FT702LT V1.4 — *Real-Time Wind Monitoring*** (architettura **CU-Only**), l'utente ha autorizzato l'eliminazione integrale del sottosistema di registrazione temporanea a periodi, Lookup Table FIFO e statistiche cumulative (seguita dalla rimozione dell'ambiente QUERY e dei residui legacy Arduino).

L'applicazione si concentra ora esclusivamente sul monitoraggio continuo in tempo reale (**`Continuous Update — CU`**) su collegamento diretto **FT702LT → DSD TECH USB-RS485 → PySerial** (velocità e direzione istantanee, grafico unificato a doppio asse Y `t ≥ 0 s`, bussola su `Nord geografico verificato` con smorzamento grafico opzionale e diagnostica seriale collassabile).

---

## 2. Moduli e Componenti Rimossi

### 2.1 GUI Rimossa (3 moduli)
- `gui_python/gui/widgets/measurement_panel.py` (`MeasurementPanel`): controllo periodo (`Ts`, `SNAPSHOT`/`INTERVAL_MEAN`, pulsanti *Inizia/Termina/Reset*, durata e contatori di periodo).
- `gui_python/gui/widgets/lookup_table.py` (`LookupTableWidget`, `LookupTableModel`): vista tabellare FIFO da `2.000` righe.
- `gui_python/gui/widgets/statistics_panel.py` (`StatisticsPanel`): pannello statistiche cumulative con selettore `RAW_VALID` / `LOOKUP_TABLE`.
- Rimossi inoltre da `MainWindow` il `QTabWidget` inferiore e il `lower_splitter`; `DiagnosticsPanel` è ora un pannello autonomo nella parte inferiore.

### 2.2 Backend Rimosso (5 moduli)
- `gui_python/acquisition/sampling_scheduler.py` (`SamplingScheduler`): griglia temporale senza deriva $I_n = (t_{n-1}, t_n]$ con $t_n = t_0 + \operatorname{round}(n \cdot T_s \cdot 10^9)$.
- `gui_python/acquisition/period_lookup_recorder.py` (`PeriodLookupRecorder`): aggregatore `SNAPSHOT` stretto, `INTERVAL_MEAN` e righe `MISSING`.
- `gui_python/acquisition/measurement_period.py` (`MeasurementPeriodManager`): ciclo `IDLE / RECORDING / COMPLETED / INTERRUPTED`, coda FIFO `deque(maxlen=2000)` e doppi accumulatori statistici.
- `gui_python/analysis/wind_statistics.py` (`OnlineWindStatistics` basato su Welford `O(1)`, `compute_wind_statistics_from_samples`).
- `gui_python/analysis/circular_statistics.py` (`compute_circular_statistics`, `compute_vector_mean_wind`, risultante $R$, deviazione circolare $\sqrt{-2\ln R}$).

### 2.3 Tipi, Configurazioni e Test Rimossi
- Da `core/models.py`: `SessionState`, `SamplingMode`, `StatisticsSource`, `LookupRow` e campi periodo/statistiche da `RevisionSnapshot` (ridotto da `7` a `4` contatori).
- Da `core/config.py` e `config/default_config.json`: `SamplingConfig`, `default_sampling_period_s`, `default_sampling_mode`, `max_lookup_rows_ram`.
- Test eliminati in quanto dedicati esclusivamente alle funzionalità rimosse: `tests/test_circular_statistics.py`, `tests/test_sampling.py`, `tests/test_statistics.py`.

---

## 3. Funzioni Preservate (Non Rimosse)

Sono rimasti **integralmente attivi** tutti i componenti scientifici del monitoraggio reale e della bussola:
- Protocollo FT702LT (`$WIMWV`, `$WI,WVP=`, `CUE`/`CUD`, checksum XOR, framing `512 B`, catalogo 18 famiglie).
- Validazione fisica (`data_validation.py`: range `[0..50] m/s`, `[0..359]°`, offset `(raw + off) mod 360°`, soglia calma rigorosamente `0.0 m/s`).
- Bussola direzionale (`wind_compass.py`: convenzione meteorologica, stato `CALMA`, smorzamento circolare puramente grafico su percorso minimo `((target - current + 180) % 360) - 180`).
- Ring Buffer NumPy `O(1)` (`12.000` campioni) per grafici real-time `t ≥ 0 s` e `DiagnosticsPanel` autonomo.
