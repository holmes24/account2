@echo off
setlocal
title FieldLedger - keep this window open while you use the app
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Install Python 3.12, create .venv and install requirements.txt as described in README.md.
  pause
  exit /b 1
)
netstat -ano | findstr /r /c:":8784 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo FieldLedger is already running in another window.
  echo Close that other black FieldLedger window first, then double-click this file again.
  echo ^(If you cannot find it, restart the computer and double-click this file.^)
  echo.
  pause
  exit /b 1
)
echo.
echo  FieldLedger is starting. Your browser will open at http://127.0.0.1:8784
echo  Keep this window open while you work. Close it to stop FieldLedger.
echo  Updates are picked up by themselves: just refresh the browser.
echo.
start "" cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8784"
".venv\Scripts\python.exe" run_fieldledger.py 8784
