@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"
echo Starting GameChronicle with console output (http://127.0.0.1:18765)...
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
) else (
    echo [GameChronicle] .venv\Scripts\python.exe not found. Please create .venv and install requirements.txt first.
)
pause
