# Archivio Storico delle Versioni Precedenti (`docs/archive/`)

Questa cartella funge da indice compatto per distinguere la documentazione corrente della versione **V1.4 CU-Only** (`docs/` e `docs/audit/`) dalle versioni precedenti preservate integralmente nello storico Git.

---

## Baseline Storiche Preservate in Git

Tutte le componenti rimosse durante la semplificazione universitaria (firmware Arduino C++, `serial_protocol.py`, `serial_worker.py`, DAQ statistico/Lookup Table, SQLite/WAL, esportazioni CSV/Excel/JSON, campagne multi-segmento, simulatore runtime, benchmark e audit superati) sono recuperabili in qualsiasi momento tramite i due tag Git annotati:

| Tag Git | Commit | Contenuto Preservato |
|---|---|---|
| **`v1.2.1-pre-v1.3-baseline`** | `eacc2c9` | Versione industriale completa: Arduino + Direct RS485, SQLite/WAL, export, campagne, simulatore runtime, 15 audit V1.3 Phase A (`docs/v1.3_audit/`). |
| **`v1.3.1-pre-v1.4-baseline`** | `0c7e30f` | Versione RAM-only pre-V1.4: firmware `firmware/ft702lt_uno/` (`1.277` LOC C++), `serial_worker.py`, `serial_protocol.py`, DAQ statistico, Lookup Table, benchmark/audit V1.3.1. |

### Comandi di consultazione (senza modificare il workspace V1.4)

```powershell
# Elencare file storici nella baseline V1.3.1 (es. firmware Arduino o DAQ statistico)
git ls-tree -r --name-only v1.3.1-pre-v1.4-baseline firmware/

# Leggere un documento o modulo storico specifico
git show v1.2.1-pre-v1.3-baseline:docs/v1.3_audit/AUDIT_MASTER_REPORT.md
git show v1.3.1-pre-v1.4-baseline:gui_python/communication/serial_worker.py
```
