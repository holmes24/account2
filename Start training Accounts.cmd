@echo off
setlocal
cd /d "%~dp0"
set "FIELDLEDGER_DATA=%CD%\outputs\TrainingDB"
set "FIELDLEDGER_TEST_AARMORI=1"
set "SCANIFY_TOKEN="
if not exist "%FIELDLEDGER_DATA%\accounts.sqlite3" (
 echo Training workspace missing.
 pause
 exit /b 1
)
echo Training Accounts at http://localhost:18786
".venv\Scripts\python.exe" -m uvicorn server:app --host 127.0.0.1 --port 18786 --no-access-log
pause
