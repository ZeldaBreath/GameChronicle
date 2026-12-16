@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting GameChronicle with console output (http://127.0.0.1:18765)...
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
pause
