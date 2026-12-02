# Changelog — FT702LT Wind Acquisition & Analysis System

## [1.2.0] — 2026-12-02 — Professional Long-Running DAQ Architecture & Performance Hardening

### Added
- **P01 DAQ Hardening**: Anti-burst deadline skipping (`missed_deadlines`, `total_attempts`), `(connection_id, sequence_id, arduino_unwrapped_ms)` duplicate detection preserving identical wind readings with distinct sequences, inter-sample jitter tracking (`jitter_ms_avg`, `jitter_ms_max`), `DataReconciliationSnapshot`.
- **P02 Concurrency & Backpressure**: Adaptive idle dispatcher timeout (`0.5 s` idle vs `0.05 s` recording), `sample_queue_hwm` / `storage_queue_hwm` high-water marks, critical fault isolation on overflow/exceptions.
- **P03 O(1) Ring Buffer**: Preallocated circular NumPy `AcquisitionBuffer` (`int64/float64/bool`, monotonic `revision`), vectorized `break_direction_wraps()`, visual-only `downsample_peak_preserving(max_points=2000)`.
- **P04 Durability & Streaming Export**: Configurable `PRAGMA synchronous=NORMAL|FULL|EXTRA`, periodic `PRAGMA wal_checkpoint(PASSIVE)`, `SessionStorage.create_online_backup()`, `verify_integrity()`, `default_local_data_dir()`, `estimate_storage_planning()`, O(1)-RAM streaming `export_statistics_summary()` (`batch_size=250`, `BEGIN DEFERRED`), `cancel_event` with `.tmp` cleanup.
- **P05/P06 Rendering & Zero-Work Architecture**: Revision-gated `MainWindow._refresh_ui()` (`RevisionSnapshot`), minimized-window rendering suspension with automatic resync on restore, hidden-tab update suspension with instant resync on tab switch, DPR-aware `QPixmap` static dial cache in `CompassDialCanvas`, incremental `LookupTableModel.sync_live_rows()`, elimination of per-packet `setStyleSheet()` and GUI-thread `stat()` calls.
- **P07 Reliability**: Rate-limited structured `FaultEvent` log, opt-in hardware-only `ReconnectManager` with exponential backoff and strict prohibition of simulation fallback or wrong-port switching, active watchdog (`check_watchdog()`).
- **P08 Health Monitor**: Integrated `HealthStatus` (`OFFLINE/HEALTHY/DEGRADED/CRITICAL`), jitter, deadlines/duplicates, queue HWM, WAL/commit telemetry, cached disk free MB, and atomic JSON diagnostic report export (`gui_python/core/health_report.py`) inside `DiagnosticsPanel`.
- **P09 Campaign Management**: Multi-segment long-running `CampaignManager` (`gui_python/acquisition/campaign_manager.py`) with explicit `InterruptionRecord`, cross-process crash recovery, O(1)-RAM circular/Welford aggregate statistics across segments, single-segment and combined campaign bundle export.
- **P10/P12 Tooling & Packaging**: Reproducible 60 s benchmark (`benchmarks/v12_baseline.py`), standalone real-time endurance runner (`benchmarks/endurance_runner.py`), PyInstaller Windows portable spec & script (`packaging/ft702lt_wind_daq.spec`, `packaging/build_windows_portable.bat`), full V1.2 engineering reports (`docs/v1.2/`).

### Verified Improvements (60 s Benchmark, V1.1 vs V1.2)
- Idle Disconnected CPU: `17.18% → 1.67%` 1-core (`-90.3%`, `0.21%` total system).
- Minimized Idle CPU: `19.68% → 1.09%` 1-core (`-94.5%`).
- Simulation 5 Hz Live CPU: `28.57% → 9.19%` 1-core (`-67.8%`).
- Minimized Recording 5 Hz CPU: `40.13% → 1.72%` 1-core (`-95.7%`, `0.21%` total system).
- Peak `tracemalloc` RAM: `15.51 MB → 5.79 MB` (`-62.6%`); Pytest suite: `155 / 155` PASS (`132` V1.1 + `23` V1.2).

## [1.1.0] — 2026-12-02 — GUI Refinement, Responsive Desktop Architecture & Display Settings
- Fixed layout overlaps, negative time axis, compass Offset/Reference controls below dial, configurable manual/auto wind speed scale, Hardware Disconnected startup, 5 responsive profiles, High-DPI support, and Display Settings dialog (`132 / 132` pytest PASS, commit `519c22c`).

## [1.0.0] — 2026-12-02 — Initial Complete Release
- Arduino Uno R3 + MAX485 RS485 firmware, Python PySide6/PyQtGraph DAQ desktop application, 16-scenario simulator, SQLite WAL storage, Lookup Table, circular statistics, CSV/JSON exporters (`41 / 41` pytest PASS).
