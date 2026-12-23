@echo off
setlocal
title FieldLedger DEMO - keep this window open
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start FieldLedger once first, so that its program files are ready.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" tools\demo.py start
pause
