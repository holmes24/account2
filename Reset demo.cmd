@echo off
setlocal
title Reset the FieldLedger demo
cd /d "%~dp0"
netstat -ano | findstr /r /c:":8785 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo The demo is still running. Close the black "FieldLedger DEMO" window first, then double-click this file again.
  echo.
  pause
  exit /b 1
)
echo.
echo  Making fresh demo data with dates around today. This takes about 15 seconds.
echo  Your real data is not touched.
echo.
".venv\Scripts\python.exe" -B tools\make_demo.py
if errorlevel 1 (
  echo.
  echo  The demo data could not be made. See the message above.
  pause
  exit /b 1
)
if not "%~1"=="quiet" pause
