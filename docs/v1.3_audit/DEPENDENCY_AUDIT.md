# V1.3 Phase A — Dependency Audit

**Data:** 2026-12-14  
**Fonti verificate:** `requirements.txt`, `requirements-dev.txt`, `packaging/ft702lt_wind_daq.spec`, analisi AST di tutti gli import in `gui_python/`, `tests/` e `benchmarks/`.

---

## 1. Dipendenze Runtime (`requirements.txt`)

| Pacchetto | Vincolo Attuale | Moduli App che lo Importano | Necessario in V1.3? | Azione |
|---|---|---:|---|---|
| **`PySide6-Essentials`** | `>=6.7,<7.0` | `12` moduli (`gui_python/gui/**`, `main.py`) | **SÌ** (framework GUI, DPI, layout, QPainter) | **KEEP** |
| **`pyqtgraph`** | `>=0.13.7,<0.15` | `1` modulo (`wind_speed_plot.py`) | **SÌ** (grafici real-time ad alte prestazioni) | **KEEP** |
| **`pyserial`** (`serial`) | `>=3.5,<4.0` | `3` moduli (`direct_rs485_source.py`, `port_manager.py`, `serial_worker.py`) | **SÌ** (comunicazione COM Direct USB-RS485) | **KEEP** |
| **`numpy`** | `>=2.0,<3.0` | `5` moduli (`acquisition_buffer.py`, `circular_statistics.py`, `wind_statistics.py`, `period_lookup_recorder.py`, `wind_speed_plot.py`) | **SÌ** (ring buffer O(1), downsampling, statistiche) | **KEEP** |

> **Esito chiave:** `requirements.txt` contiene già **soltanto le 4 librerie strettamente indispensabili**! Nessuna libreria di export (`pandas`, `openpyxl`), nessun ORM (`sqlalchemy`), nessun server/TCP (`flask`, `fastapi`, `aiohttp`) e nessun wrapper LabVIEW è presente.

---

## 2. Libreria Standard Python — Riduzione Import Effettivi in V1.3

| Modulo Stdlib | Uso Attuale (`gui_python/`) | Stato Target V1.3 |
|---|---:|---|
| `sqlite3` | `3` moduli (`session_storage.py`, `recovery.py`, `campaign_manager.py`) | **REMOVE** (`0` import in V1.3!) |
| `csv` | `2` moduli (`exporter.py`, `campaign_manager.py`) | **REMOVE** (`0` import in V1.3!) |
| `shutil` | `2` moduli (`acquisition_controller.py` `disk_usage`, `campaign_manager.py`) | **REMOVE** (`0` import in V1.3!) |
| `subprocess` | `1` modulo (`main_window.py` `_open_recordings_dir`) | **REMOVE** (`0` import in V1.3!) |
| `json` | `7` moduli (config, preferences, storage, exporter, campaign, health_report) | **SIMPLIFY** (solo `config.py` e `preferences.py`) |
| `typing`, `dataclasses`, `threading`, `pathlib`, `math`, `logging`, `time`, `datetime`, `os`, `queue`, `uuid`, `enum`, `collections`, `random`, `abc`, `argparse`, `sys` | Core applicativo | **KEEP** |

---

## 3. Dipendenze di Sviluppo, Test, Packaging e Tool Esterni

| Strumento / Pacchetto | Dichiarazione / Percorso | Ruolo | Azione V1.3 |
|---|---|---|---|
| **`pytest`** | `requirements-dev.txt` (`>=8.0,<10.0`) | Suite di regressione automatica | **KEEP** (strumento di verifica) |
| **Graphify CLI** (`graphify.exe`) | Strumento esterno + `.agents/rules/graphify.md` | Knowledge Graph architetturale & anti-cicli | **KEEP** (non è dipendenza runtime; da non rimuovere!) |
| **PyInstaller** (opzionale) | `packaging/ft702lt_wind_daq.spec` (non installato in `.venv`) | Build eseguibile Windows portable | **KEEP** spec (aggiornare commenti eliminando `recordings`) |
| **Arduino IDE / `arduino-cli` / `AltSoftSerial`** | Documentati in `USER_GUIDE.md` / `firmware/` | Compilazione firmware Arduino Uno R3 | **REMOVE** da documentazione e requisiti in `FA03` (dopo validazione fisica Direct RS485) |
| **LabVIEW / NI-VISA** | Nessuna dipendenza presente | Solo riferimento funzionale storico | **ZERO dipendenze** (già assente) |
