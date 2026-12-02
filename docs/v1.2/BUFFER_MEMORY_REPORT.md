# FT702LT WIND DAQ — V1.2 P03 REPORT
## BUFFER & MEMORY OPTIMIZATION (`BUFFER_MEMORY_REPORT.md`)

**Data**: 2026-12-02  
**Stato Gate P03**: `SOFTWARE_VALIDATED`

---

## 1. Difetti Rimossi e Ottimizzazioni Strutturali

1. **Eliminazione Allocazione Dead-Code O(N) in `AcquisitionBuffer.get_plot_data()`**:
   - In V1.1, `get_plot_data()` allocava 4 liste Python fino a 12.000 elementi ad ogni frame (15 Hz) e le scartava immediatamente prima di ricostruire gli array.
   - Riscritto integralmente [acquisition_buffer.py](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/gui_python/acquisition/acquisition_buffer.py) come **ring buffer circolare NumPy preallocato** (`int64`, `float64`, `bool`).
   - Inserimento rigorosamente **O(1)** senza ritenzione di oggetti Python `WindSample` nel buffer live.
   - Esposti `capacity`, `size` e contatore monotonico `revision` per Zero-Work GUI gating.
2. **Vettorizzazione `break_direction_wraps()`**:
   - Sostituito il ciclo Python elemento-per-elemento con calcolo vettoriale NumPy su salti angolari `> 180°` (attraversamento `359° ↔ 0°`) con inserimento `NaN` senza artefatti verticali.
3. **Downsampling Peak-Preserving (`downsample_peak_preserving()`)**:
   - Aggregazione min-max per bucket a scopo **esclusivamente visivo** quando il numero di punti supera `max_points=2000`.
   - Preserva esattamente il massimo e il minimo locale di ogni bucket (nessuna attenuazione delle raffiche) e preserva esplicitamente eventuali interruzioni `NaN`.
   - I dati sottostanti in memoria (`float64`) e su SQLite **non vengono mai alterati**.
4. **Statistiche Online O(1) RAM**:
   - Confermato utilizzo di `RawLogger` (algoritmo incrementale di Welford + somme trigonometriche circolari/vettoriali) sia in sessione live, sia in `export_statistics_summary()`, sia nel calcolo aggregato multi-segmento di `CampaignManager`.

---

## 2. Validazione Automatica (Pytest)

| Test | Requisiti | Risultato Misurato | Soglia P00 | Esito |
|---|---|---|---|---|
| `test_p03_ring_buffer_bounded_memory_1m_insertions` | BUF-01, BUF-04, BUF-05, BUF-12 | 1.000.000 inserimenti, `size == 12_000`, crescita `tracemalloc <= 1.0 MB` | `<= 1.0 MB` | **PASS** |
| `test_p03_peak_preserving_downsampling_keeps_extremes_and_nans` | BUF-14, BUF-15 | 100.000 → ≤ 2.000 punti, picco `42.7 m/s`, minimo `0.1 m/s` e `NaN` preservati esattamente | Exact extremes | **PASS** |
| `test_p03_vectorized_direction_wrap_break` | BUF-16 | 2 attraversamenti Nord → 2 `NaN` inseriti correttamente | Exact wrap breaks | **PASS** |
| `test_p04_streaming_export_stats_o1_ram_and_cancel_cleanup` | BUF-18, STORE-18 | Picco RAM export statistiche streaming `< 2.0 MB` (con `batch_size=250`) | `<= 2.0 MB` | **PASS** |
