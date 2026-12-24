@echo off
setlocal
title FieldLedger RED DESIGN demo - keep this window open
cd /d "%~dp0"
netstat -ano | findstr /r /c:":8787 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo The red design is already running. Open http://127.0.0.1:8787
  echo.
  start "" http://127.0.0.1:8787
  pause
  exit /b 0
)
if not exist "outputs\Red design demo data\accounts.sqlite3" ".venv\Scripts\python.exe" -B tools\make_demo.py red
if not exist "outputs\Red design demo data\accounts.sqlite3" (
  echo The demo data could not be made. See the message above.
  pause
  exit /b 1
)
set "FIELDLEDGER_DATA=%~dp0outputs\Red design demo data"
set "FIELDLEDGER_DEMO=1"
set "FIELDLEDGER_DESIGN=red"
set "SCANIFY_TOKEN="
echo.
echo  FieldLedger with the optional red account book design, on made-up data.
echo  The normal app (port 8784) and demo (port 8785) are not changed.
echo  The browser will open at http://127.0.0.1:8787
echo  Logins: outputs\Red design demo files\Demo logins.txt
echo  Keep this window open. Close it to stop.
echo.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8787"
".venv\Scripts\python.exe" run_fieldledger.py 8787
