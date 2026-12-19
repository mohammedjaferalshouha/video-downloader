@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"

if exist "%~dp0.setup-ready" (
    if exist "%~dp0.venv\Scripts\pythonw.exe" (
        start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run_gui.py"
        exit /b 0
    )
    if exist "%~dp0.python-runtime-3.14\pythonw.exe" (
        start "" "%~dp0.python-runtime-3.14\pythonw.exe" "%~dp0run_gui.py"
        exit /b 0
    )
    if exist "%~dp0.venv\Scripts\python.exe" (
        start "" "%~dp0.venv\Scripts\python.exe" "%~dp0run_gui.py"
        exit /b 0
    )
    if exist "%~dp0.python-runtime-3.14\python.exe" (
        start "" "%~dp0.python-runtime-3.14\python.exe" "%~dp0run_gui.py"
        exit /b 0
    )
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start Video Downloader Setup.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
