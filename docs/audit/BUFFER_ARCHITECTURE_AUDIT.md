# Audit dell'Architettura dei Buffer e della Memoria — FT702LT V1.4 (*Real-Time Wind Monitoring*)

> **Aggiornamento:** 2026-12-16 (Architettura finale **CU-Only** — vedi [FINAL_CU_ONLY_SIMPLIFICATION.md](FINAL_CU_ONLY_SIMPLIFICATION.md))  
> **Stato:** Memoria strettamente limitata `O(1)` RAM-only; **zero file di misure su disco**.

---

## 1. Inventario Completo di Buffer e Code in RAM (CU-Only)

| Struttura | Modulo | Tipo & Capacità | Responsabilità Unica | Impronta RAM max |
|---|---|---|---|---|
| **1. Buffer di Framing RS485** | `FT702LTStreamFramingBuffer` (`ft702lt_direct_protocol.py`) | `bytearray`, limite rigido `512 B` (frame max `128 B`) | Riassemblaggio byte RS485, frammenti/concatenati, resync su `$`, rigetto non-ASCII (usato in setup e live CU) | `0,5 KB` |
| **2. Coda Eventi Acquisizione** | `AcquisitionController._event_queue` (`acquisition_controller.py`) | `queue.Queue(maxsize=2048)` | Disaccoppiamento Producer (`DirectRS485Worker`) → Consumer (`AcquisitionController`) con backpressure esplicita | `~0,4 MB` (picco) |
| **3. Unico Ring Buffer Live NumPy** | `AcquisitionBuffer` (`acquisition_buffer.py`) | 4 array circolari NumPy preallocati (`capacity = 12.000`: `t`, `speed`, `dir`, `valid`) | Serie temporale unica per il grafico unificato doppio asse Y (`30–600 s`, gap `NaN`, break wrap `359°↔0°`, downsampling peak-preserving) | `~0,38 MB` fissi |
| **4. Log Diagnostico RAM** | `DiagnosticsPanel` (`diagnostics_panel.py`) | `QPlainTextEdit` (`maximumBlockCount = 150`) | Ultimi `150` eventi diagnostici/errori nel pannello collassabile | `< 30 KB` |
| **5. Snapshot GUI (transienti)** | `LivePlotData`, `DiagnosticsSnapshot` | Dataclass immutabili create solo su cambio revisione | Passaggio thread-safe senza esporre riferimenti mutabili alla GUI | Transiente |

**Totale RAM dati applicativi (escluso runtime Python/Qt):** **`< 1 MB` strettamente limitati (`O(1)` nel tempo)**, verificato sul soak test continuo da `600,01 s` (`benchmarks/results/v14_monitoring_soak_600s.json`: Private Memory `+1,87 MB`, Working Set picco `131,99 MB`, `0` errori, `0` drop).
