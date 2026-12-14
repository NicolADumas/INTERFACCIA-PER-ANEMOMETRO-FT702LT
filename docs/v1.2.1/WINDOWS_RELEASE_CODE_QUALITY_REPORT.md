# FT702LT WIND DAQ — C12 REPORT
## WINDOWS PORTABLE RELEASE & CODE QUALITY (`WINDOWS_RELEASE_CODE_QUALITY_REPORT.md`)

**Data**: 2026-12-04  
**Stato Gate C12**: **VALIDATED WITH LIMITATIONS** *(Audit code quality e configurazione packaging `PASS`; build `.exe` `BUILD-02..13` classificata `BLOCKED`/`NOT RUN` perché `PyInstaller` non è installato in `.venv` e l'installazione pacchetti richiede rete/autorizzazione utente)*

---

## 1. Audit Packaging Windows Portable (`BUILD-01`, `BUILD-12`, `BUILD-14`)

- **Spec verificata**: [packaging/ft702lt_wind_daq.spec](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/packaging/ft702lt_wind_daq.spec)
  - Entrypoint relativo `gui_python/main.py` (nessun path assoluto di sviluppo).
  - Include `config/default_config.json`, hidden imports `serial.tools.list_ports_windows` e template PyQtGraph per PySide6; esclude `tkinter`, `matplotlib`, `scipy`, `pandas`.
- **Script build**: [packaging/build_windows_portable.bat](file:///c:/Users/mashbull/OneDrive%20-%20Politecnico%20di%20Bari/Desktop/UNIVERSITA'/MAGISTRALE/SENSORS%20AND%20TRANSDUCERS/progetto%20WMS/interface/INTERFACCIA-PER-ANEMOMETRO-FT702LT/packaging/build_windows_portable.bat) — indipendente da Antigravity.
- **Separazione dati e indipendenza OneDrive**: `SessionStorage.default_local_data_dir()` risolve `%LOCALAPPDATA%\FT702LT-WindDAQ` su Windows (directory scrivibile dall'utente fuori da OneDrive e fuori da `Program Files`), senza migrare automaticamente le sessioni esistenti senza consenso.
- **Stato `PyInstaller` in `.venv`**: `importlib.util.find_spec('PyInstaller') -> False`.
  - **Stato `BUILD-02..11`**: **`BLOCKED`** (installare con `.venv\Scripts\pip install pyinstaller` fuori sandbox, quindi eseguire `packaging\build_windows_portable.bat`).
  - **Stato `BUILD-13` (ambiente Windows pulito senza Python)**: **`NOT RUN`**.

---

## 2. Audit Statico Code Quality (C12.5)

Scansione AST eseguita su tutti i **50 moduli Python** di `gui_python/` (`14.385 LOC`):

| Controllo Statico | Risultato Misurato | Esito |
|---|---|---|
| **Cicli di importazione (`gui_python/`)** | **`0`** su `50` moduli | **PASS** |
| **Separazione DAQ → GUI** | `0` import da `gui_python.gui` verso `acquisition/storage/communication/analysis/core` | **PASS** |
| **Bare `except:`** | **`0`** occorrenze | **PASS** |
| **Eccezioni `except ...: pass`** | `20` occorrenze ispezionate manualmente: **100% cleanup best-effort** (`unlink` file `.tmp` in `finally`, `conn.close()`, `wal_checkpoint` in chiusura, `shutil.disk_usage` fallback) | **PASS** |
| **Leak dialoghi Qt (individuato in C05)** | Corretto con `try: dlg.exec() finally: dlg.deleteLater()` in `MainWindow` e `MeasurementPanel` | **PASS** |
| **Architetture parallele / nuove dipendenze** | `0` librerie aggiunte, `0` sistemi paralleli introdotti | **PASS** |

**Esito Gate C12**: **VALIDATED WITH LIMITATIONS** (`BUILD-02..13` `BLOCKED`/`NOT RUN` fino a installazione autorizzata di `PyInstaller`).
