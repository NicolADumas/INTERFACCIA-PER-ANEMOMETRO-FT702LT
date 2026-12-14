# V1.3 Phase A — GUI & Diagnostics/Recovery Audit

**Data:** 2026-12-14  
**Vincolo:** Nessuna modifica alla GUI durante l'audit. Preservare Design System V1.1, layout responsive (5 profili), gestione High-DPI e Display Settings.

---

## 1. Inventario Completo dei Controlli GUI e Classificazione V1.3

| Pannello / Dialog | Controlli Attuali | Azione V1.3 |
|---|---|---|
| **ConnectionPanel** (`connection_panel.py`) | • `mode_combo`: *Arduino*, *Direct USB-RS485*, *Simulazione*<br>• `port_combo`, `Aggiorna porte`<br>• Strip Direct RS485: `Baud RS485`, `Attiva CU`, `Intervallo acquisizione [s]`, anteprima nominale/CUE<br>• Strip Simulazione: `Scenario`, `Freq [Hz]`, `Seed`, `SimBanner`<br>• `Connetti`, `Stop`, `Esci Schermo Intero (ESC)`, ingranaggio `Impostazioni`<br>• Riga stato: badge, stato sensore, descrizione porta, `● RX`, frequenza reale/nominale, contatore errori | **SIMPLIFY**: rimuovere la voce *Arduino* da `mode_combo` (dopo FA03), rendendo **Direct USB-RS485** l'opzione predefinita all'avvio (stato `DISCONNESSO`) e mantenendo **Simulazione** come seconda voce. Tutti gli altri controlli sono **KEEP**. |
| **KPI Strip** (`main_window.py`) | 4 card: Velocità istantanea, Direzione corretta/grezza, Stato/Qualità, Checksum | **KEEP** |
| **MeasurementPanel** (`measurement_panel.py`) | • `Ts` preset + `QDoubleSpinBox` (`0.2–3600 s`)<br>• `Modalità` (`SNAPSHOT` / `MEDIA INTERVALLO`)<br>• Checkbox `Salva dati grezzi` *(legata a SQLite)*<br>• Pulsante `Metadati...` (`OperatorMetadataDialog`) *(legato a persistenza/export)*<br>• Label `Sessione: <id>` *(legata a sessione persistente)*<br>• Pulsanti `Inizia misurazione`, `Termina misurazione`, `Reset periodo`<br>• Badge stato, `Durata`, contatori (`Righe LUT`, `Grezzi`, `Validi`, `Mancanti LUT`, `Invalidi`), banner avviso frequenza | **SIMPLIFY**: **REMOVE** `Salva dati grezzi`, `Sessione: <id>` e *(su conferma utente)* `Metadati...` / `OperatorMetadataDialog`. **KEEP** `Ts`, `Modalità`, `Inizia`/`Termina`/`Reset periodo`, durata, contatori e rate warning. |
| **WindSpeedPlotWidget** (`wind_speed_plot.py`) | Finestra `10–600 s`, `Scala massima [m/s]` (preset + custom `0.1–50`), `Scala automatica`, `Grafico direzione`, `Torna a Live`, banner superamento scala, grafico velocità (`t >= 0`), grafico direzione opzionale | **KEEP** integralmente |
| **WindCompassWidget** (`wind_compass.py`) | 4 aree verticali (intestazione+stato, bussola QPainter con cache `QPixmap`, lettura numerica, `Offset [°]` + `Riferimento` sotto la bussola) | **KEEP** integralmente |
| **LookupTableWidget** (`lookup_table.py`) | `info_label`, `Scorrimento automatico`, `◀ Pag. prec.`, `page_label`, `Pag. succ. ▶`, `Ultime righe` *(legati a SQLite)*, `QTableView` ordinabile | **SIMPLIFY**: **REMOVE** i 3 pulsanti di paginazione SQLite (`prev_btn`, `next_btn`, `latest_btn`) e `page_label`/`_load_db_page()`; **KEEP** tabella ordinabile su ring buffer RAM temporaneo, `Scorrimento automatico` e contatore righe chiare. |
| **StatisticsPanel** (`statistics_panel.py`) | `basis_combo` (*Grezzi validi* / *Righe LUT*), 2 card statistiche (Velocità + Circolari/Vettoriali), nota metrologica, **4 pulsanti export/cartella** (`Esporta LUT CSV`, `Esporta CSV Excel IT`, `Esporta Pacchetto Completo`, `Apri cartella registrazioni`) | **SIMPLIFY**: **REMOVE** i 4 pulsanti export/cartella e la riga dedicata; **KEEP** `basis_combo`, tutte le statistiche scientifiche e la nota metrologica. |
| **DiagnosticsPanel** (`diagnostics_panel.py`) | Griglia 21 campi (inclusi `Reset Arduino`, `Stato Arduino`, `Stato storage`, `Coda storage`, `Disco libero`, `Commit / WAL`), barra comandi `#PING`, `#INFO`, `#PROBE_BAUD`, `Esporta report diagnostico`, `Pulisci log`, `log_view` (500 righe), nota comandi futuri | **SIMPLIFY**: **REMOVE** `Reset Arduino`, `Stato Arduino` (rinominare `Stato sorgente`), `Stato storage`, `Coda storage`, `Disco libero`, `Commit / WAL`, pulsanti `#PING`/`#INFO`/`#PROBE_BAUD` e *(su conferma utente)* `Esporta report diagnostico`. **KEEP** contatori essenziali protocollo/RS485, health badge, jitter, coda campioni, ultimo frame, ultimo errore, `Pulisci log`, `log_view`. |
| **DisplaySettingsDialog** (`display_settings_dialog.py`) | Info monitor (`ScreenMetrics`), Risoluzione (`AUTO` + 8 preset), Modalità finestra (`Finestra`/`Massimizzata`/`Schermo intero`), Profilo layout (`AUTO` + 5 profili), `Applica`/`OK`/`Annulla`/`Ripristina`, `DisplayConfirmDialog` 15 s | **KEEP** integralmente |
| **Status Bar** (`main_window.py`) | Sorgente, Periodo/Sessione, Profilo responsive, Viewport DIP, Scaling DPI | **KEEP / SIMPLIFY** (`Periodo: ATTIVO/INATTIVO` invece di `Sessione: RECORDING`) |

---

## 2. Audit Diagnostica, Affidabilità & Recovery (Sezione 15)

| Meccanismo | Stato Attuale | Necessario in V1.3? | Decisione |
|---|---|---|---|
| **Gestione errori seriali** (`PORT_BUSY`, `PORT_NOT_FOUND`, `DISCONNECTED`, `TIMEOUT`, `NON_ASCII`, `LINE_TOO_LONG`) | Implementato in `DirectRS485DataSource` + `AcquisitionController` | **SÌ** (critico per uso hardware reale) | **KEEP** |
| **`ReconnectManager`** (opt-in, backoff esponenziale, stessa porta COM, divieto assoluto simulazione) | `reconnect_manager.py` (`241` LOC) | **SÌ** (affidabilità disconnessioni USB-RS485) | **KEEP** |
| **Health Status (`OFFLINE`/`HEALTHY`/`DEGRADED`/`CRITICAL`) & Watchdog** | Calcolato in `AcquisitionController.get_diagnostics()` | **SÌ** (semplificato senza trigger `STORAGE_ERROR` e `disk_free_mb`) | **SIMPLIFY** |
| **Rate-limiting fault storm** (`_fault_rate_limit` + `deque(maxlen=200)`) | In `AcquisitionController` | **SÌ** (protegge log e UI da raffiche di errori RS485) | **KEEP** |
| **Logging applicativo** (`RotatingFileHandler` in `main.py` + `DiagnosticsPanel.log_view` 500 righe) | `logs/ft702lt_daq.log` + log UI | **SÌ** (file log tecnico opzionale/limitato o console + log UI; non salva misure) | **KEEP / SIMPLIFY** |
| **Crash Recovery SQLite** (`recovery.py`) | Scansiona `recordings/` per DB interrotti | **NO** (nessun DB in V1.3) | **REMOVE** (FA04) |
| **Report Diagnostico JSON** (`health_report.py`) | Esportazione manuale JSON su disco | **Opzionale** (decisione utente) | **REMOVE (consigliato)** o **KEEP** |

---

## 3. Proposta GUI Essenziale V1.3 (Senza Alterare il Design System V1.1)

La gerarchia visiva V1.1 resta **identica** (barra connessione -> barra periodo -> splitter grafico+bussola -> area inferiore adattiva LUT/Statistiche/Diagnostica -> status bar), ma sensibilmente **più pulita e leggibile**:
- Eliminazione di `~12` controlli non più pertinenti (Arduino `#` commands, 4 pulsanti export/cartella, 3 pulsanti paginazione DB, `Salva dati grezzi`, `Metadati...`, 6 campi diagnostici SQLite/Arduino).
- `ConnectionPanel` parte immediatamente pronto per **Direct USB-RS485** (stato `DISCONNESSO`) con la sola alternativa esplicita **Simulazione**.
- Nessun dialogo bloccante di recovery DB all'avvio e nessuna promessa fuorviante di "salvataggio su disco" alla chiusura.
