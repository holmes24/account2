@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -B tools\interakt_rehearsal.py
pause
