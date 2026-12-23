@echo off
setlocal
cd /d "%~dp0"
set "FIELDLEDGER_DATA=%CD%\outputs\TrainingDB"
set "FIELD_PORT=18787"
set "FIELDLEDGER_TEST_AARMORI=1"
set "SCANIFY_TOKEN="
if not exist "%FIELDLEDGER_DATA%\accounts.sqlite3" (
 echo Training workspace missing.
 pause
 exit /b 1
)
echo This opens only the training supervisor links and Interakt callback through ngrok.
echo Keep training Accounts open on port 18786. Press Ctrl+C to close this tunnel.
".venv\Scripts\python.exe" field_server.py
pause
