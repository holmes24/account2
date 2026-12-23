@echo off
setlocal
title Reset the FieldLedger demo
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start FieldLedger once first, so that its program files are ready.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" tools\demo.py reset
pause
