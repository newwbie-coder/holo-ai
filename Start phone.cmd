@echo off
cd /d "%~dp0"
echo Starting phone calls. Keep this window open while you want the number to answer.
".venv\Scripts\python.exe" -u scripts\start_phone.py
pause
