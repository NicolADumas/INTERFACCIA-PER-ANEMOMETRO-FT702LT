@echo off
setlocal enabledelayedexpansion

REM Resolve repository directory safely even when path contains spaces or apostrophes
set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"
pushd "%REPO_DIR%" || exit /b 1

echo ============================================================
echo   FT702LT Wind DAQ - Setup Ambiente Python Windows
echo ============================================================
echo Cartella progetto: "%REPO_DIR%"

REM Prefer Python 3.12 via py launcher, fallback to default python
set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3.12 --version >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=py -3.12"
    ) else (
        py -3 --version >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERRORE] Python non trovato nel PATH. Installare Python 3.12+ da python.org.
        popd
        exit /b 1
    )
)

echo Interprete selezionato: %PY_CMD%
%PY_CMD% --version

if not exist ".venv\Scripts\python.exe" (
    echo Creazione virtual environment .venv...
    %PY_CMD% -m venv ".venv"
    if errorlevel 1 (
        echo [ERRORE] Impossibile creare .venv.
        popd
        exit /b 1
    )
)

echo Aggiornamento pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    popd
    exit /b 1
)

echo Installazione dipendenze applicative e di test...
".venv\Scripts\python.exe" -m pip install -r "requirements-dev.txt"
if errorlevel 1 (
    echo [ERRORE] Installazione dipendenze fallita.
    popd
    exit /b 1
)

echo.
echo [OK] Setup completato con successo!
echo Avvio GUI:          run_windows.bat
echo Avvio Simulazione:  run_windows.bat --simulate
echo Esecuzione test:    ".venv\Scripts\python.exe" -m pytest -v
popd
exit /b 0
