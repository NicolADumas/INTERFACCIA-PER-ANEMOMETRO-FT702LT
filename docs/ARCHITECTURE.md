# Architettura Software — FT702LT Wind DAQ (V1.3.1)

## 1. Principi Architetturali

FT702LT Wind DAQ V1.3.1 è un'applicazione desktop **single-hardware-source**, **event-driven**, **thread-safe** e **100% RAM-only**, composta da **40 moduli Python** (`11.175` LOC, `0` cicli di importazione), **3 thread runtime** e **1 coda limitata**.

Non esistono database, moduli di esportazione, né generatori di simulazione nel codice applicativo `gui_python/`.

```mermaid
flowchart LR
    subgraph HW["Acquisizione Hardware (Worker Thread)"]
        FT["FT702LT (24V DC)"] --> DSD["DSD TECH USB-RS485"]
        DSD --> SRC["DirectRS485DataSource\n(PySerial + Framing + Parser)"]
    end

    subgraph Core["DAQ Core (Controller Thread)"]
        SRC -->|"queue.Queue(2048)"| CTRL["AcquisitionController"]
        CTRL --> STATE["ApplicationState"]
        CTRL --> BUF["AcquisitionBuffer\n(NumPy Ring Buffer 12.000)"]
        CTRL --> PM["MeasurementPeriodManager\n(FIFO 2.000 + O(1) Stats)"]
    end

    subgraph GUI["Interfaccia Desktop (Qt Main Thread)"]
        BUF -->|"Zero-Work rev"| PLOT["WindSpeedPlotWidget"]
        STATE -->|"Zero-Work rev"| COMP["WindCompassWidget"]
        PM -->|"Sync incrementale"| LUT["LookupTableWidget"]
        PM --> STATS["StatisticsPanel"]
        CTRL --> DIAG["DiagnosticsPanel\n(12 parametri essenziali)"]
    end
```

---

## 2. Separazione dei Package (`gui_python/`)

| Package | File operativi | Responsabilità |
|---|---:|---|
| `core/` | 6 | Modelli immutabili (`models.py`), `AppConfig` (`config.py`), 4 eventi tipizzati (`events.py`), `Clock` monotono/UTC (`clock.py`), stato thread-safe (`application_state.py`), preferenze grafiche (`preferences.py`). |
| `communication/` | 6 | Contratto `DataSource`, protocollo autonomo `$WIMWV`/`$WVWVP`/`CUE`/`CUD` + framing (`ft702lt_direct_protocol.py`), worker `DirectRS485DataSource`, `PortManager` (+ `serial_worker.py` e `serial_protocol.py` legacy temporanei fino a `FA05`). |
| `analysis/` | 3 | Validazione fisica, offset e calma (`data_validation.py`), statistiche circolari/vettoriali (`circular_statistics.py`), statistiche batch + `OnlineWindStatistics` `O(1)` (`wind_statistics.py`). |
| `acquisition/` | 5 | Ring buffer NumPy `O(1)` (`acquisition_buffer.py`), scheduler senza deriva (`sampling_scheduler.py`), registratore `SNAPSHOT`/`INTERVAL_MEAN` (`period_lookup_recorder.py`), gestore periodo RAM-only (`measurement_period.py`), orchestratore (`acquisition_controller.py`). |
| `gui/` | 12 | `DesignTokens`/`ScreenMetrics` (`design_system.py`), cache QSS (`theme.py`), `ResponsiveLayoutController`, `MainWindow`, 7 pannelli widget + `DisplaySettingsDialog`. |
| `main.py` | 1 | Entry point CLI (`--config`, `--log-level`), logging console-only. |

---

## 3. Concorrenza e Ownership

1. **Thread Sorgente (`DirectRS485Source-*`):** possiede esclusivamente l'handle `serial.Serial` e il buffer di framing RX (`4.096` byte). Emette eventi immutabili in `_event_queue` con `put_nowait()`.
2. **Thread Dispatcher (`AcquisitionControllerLoop`):** unico consumatore della coda eventi; aggiorna stato, ring buffer, `MeasurementPeriodManager` e contatori diagnostici; esegue `tick()` dello scheduler per emettere righe `MISSING` anche in assenza di nuovi campioni.
3. **Thread GUI (`MainThread` Qt):** legge esclusivamente snapshot thread-safe su timer adattivo con **Zero-Work guard** (salta i widget con revisione invariata e sospende il rendering quando la finestra è minimizzata o una scheda è nascosta).

---

## 4. Isolamento Legacy Arduino (`FA05 PENDING HARDWARE`)

Il canale primario Direct USB-RS485 (`ft702lt_direct_protocol.py` + `direct_rs485_source.py`) ha **zero dipendenze** da `serial_protocol.py`, `serial_worker.py` e `firmware/ft702lt_uno/`. I file legacy restano temporaneamente selezionabili fino al completamento della validazione fisica sul sensore reale FT702LT con DSD TECH USB-RS485.
