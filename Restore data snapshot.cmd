@echo off
setlocal
cd /d "%~dp0"
rem Copies the saved data (logins, ULBs, PCs, field supervisors, rate master, sheets)
rem from data-snapshot into data, which is where FieldLedger reads it.
if not exist "data-snapshot\accounts.sqlite3" (
  echo No data snapshot found in this folder.
  pause
  exit /b 1
)
if exist "data\accounts.sqlite3" (
  echo This computer already has FieldLedger data in the "data" folder.
  echo To avoid overwriting it, nothing was copied.
  echo If you really want to replace it, rename the "data" folder first and run this again.
  pause
  exit /b 1
)
mkdir data 2>nul
copy /y "data-snapshot\accounts.sqlite3" "data\accounts.sqlite3" >nul
xcopy /e /i /y /q "data-snapshot\files" "data\files" >nul
echo Data restored. Now double-click "Start FieldLedger.cmd" and sign in with your usual login.
echo The Scanify connection key is not included: enter it again under Integrations.
pause
