@echo off
setlocal
title FieldLedger DEMO - keep this window open during the demo
cd /d "%~dp0"
if not exist "outputs\Demo data\accounts.sqlite3" call "%~dp0Reset demo.cmd" quiet
if not exist "outputs\Demo data\accounts.sqlite3" exit /b 1
netstat -ano | findstr /r /c:":8785 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo The demo is already running. Open http://localhost:8785
  echo.
  start "" http://localhost:8785
  pause
  exit /b 0
)
set "FIELDLEDGER_DATA=%~dp0outputs\Demo data"
set "FIELDLEDGER_DEMO=1"
set "SCANIFY_TOKEN="
echo.
echo  FieldLedger DEMO with made-up names. Your real data is not used.
echo  The browser will open at http://localhost:8785
echo  Logins: outputs\Demo files\Demo logins.txt
echo  Keep this window open during the demo. Close it to stop the demo.
echo.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:8785"
".venv\Scripts\python.exe" run_fieldledger.py 8785
