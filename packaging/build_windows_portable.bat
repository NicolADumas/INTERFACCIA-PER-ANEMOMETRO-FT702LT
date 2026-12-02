@echo off
REM Build reproducible portable Windows distribution for FT702LT Wind DAQ V1.2
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found. Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r gui_python\requirements.txt pyinstaller
    exit /b 1
)

".venv\Scripts\python.exe" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [ERROR] PyInstaller not installed in .venv. Install with: .venv\Scripts\pip install pyinstaller
    exit /b 2
)

echo [INFO] Building FT702LT-WindDAQ portable bundle...
".venv\Scripts\pyinstaller.exe" --clean --noconfirm packaging\ft702lt_wind_daq.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 3
)

echo [OK] Portable distribution created at: dist\FT702LT-WindDAQ\FT702LT-WindDAQ.exe
endlocal
