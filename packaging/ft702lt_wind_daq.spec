# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir portable specification for FT702LT Wind DAQ V1.2 (Windows 10/11).

Build command:
    pyinstaller --clean --noconfirm packaging/ft702lt_wind_daq.spec

Runtime guarantees:
- Zero hardcoded developer paths.
- Mutable user data (recordings, logs, preferences) stored in user-writable
  %LOCALAPPDATA%/FT702LT-WindDAQ or alongside portable executable if configured.
- Ordinary startup strictly enters Hardware Disconnected mode.
"""

from pathlib import Path

block_cipher = None
ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(ROOT / "gui_python" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "config" / "default_config.json"), "config"),
    ],
    hiddenimports=[
        "serial.tools.list_ports_windows",
        "pyqtgraph.graphicsItems.ViewBox.axisCtrlTemplate_pyside6",
        "pyqtgraph.graphicsItems.PlotItem.plotConfigTemplate_pyside6",
        "pyqtgraph.imageview.ImageViewTemplate_pyside6",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FT702LT-WindDAQ",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FT702LT-WindDAQ",
)
