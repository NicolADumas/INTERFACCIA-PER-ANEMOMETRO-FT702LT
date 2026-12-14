# Archivio Storico delle Versioni Precedenti (`docs/archive/`)

Questa cartella distingue chiaramente lo storico dello sviluppo dalla documentazione corrente della versione **V1.3.1** presente in `docs/` e `docs/audit/`.

---

## Baseline Storica Completa Preservata in Git

Tutti i documenti, i report dettagliati, gli audit preliminari e i benchmark delle fasi industriali precedenti (SQLite/WAL, esportazioni CSV/Excel/JSON, campagne multi-segmento, auto-reconnect, simulatore runtime e audit V1.3 Phase A) sono preservati integralmente e recuperabili in qualsiasi momento tramite il tag Git annotato:

- **Tag:** `v1.2.1-pre-v1.3-baseline`
- **Commit:** `eacc2c9` (branch `main`)

### Come consultare i documenti storici senza sporcare il workspace V1.3.1

```powershell
# Elencare tutti i vecchi documenti presenti nella baseline pre-riduzione
git ls-tree -r --name-only v1.2.1-pre-v1.3-baseline docs/

# Leggere un documento storico specifico (es. audit V1.3 Phase A o report V1.2)
git show v1.2.1-pre-v1.3-baseline:docs/v1.3_audit/AUDIT_MASTER_REPORT.md
git show v1.2.1-pre-v1.3-baseline:docs/v1.2/V1.2_FINAL_REPORT.md
```

### Fasi Archiviate nel Tag `v1.2.1-pre-v1.3-baseline`
- **V1.0:** implementazione iniziale Arduino Uno R3 + MAX485 + GUI desktop + SQLite/Export.
- **V1.1 (A/B/C):** GUI Refinement, Responsive Desktop Architecture (5 profili) e Display Settings.
- **V1.2 / V1.2.1:** Long-Running DAQ Hardening, Zero-Work rendering, ring buffer `O(1)`, test di fault injection e campagne multi-segmento.
- **Direct USB-RS485 + V1.3 Phase A Audit:** integrazione DSD TECH USB-RS485 e 15 rapporti di audit pre-semplificazione (`docs/v1.3_audit/`).
