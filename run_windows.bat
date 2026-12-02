@echo off
setlocal

REM Resolve repository directory safely even when path contains spaces or apostrophes
set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"
pushd "%REPO_DIR%" || exit /b 1

if not exist ".venv\Scripts\python.exe" (
    echo [AVVISO] Ambiente .venv non trovato. Eseguire prima setup_windows.bat.
    popd
    exit /b 1
)

".venv\Scripts\python.exe" -m gui_python.main %*
set "EXIT_CODE=%errorlevel%"
popd
exit /b %EXIT_CODE%
