@echo off
setlocal
title FieldLedger supervisor links - keep this window open so phones can reach the links
cd /d "%~dp0"
echo.
echo  This opens ONLY the supervisor link pages to phones outside this computer.
echo  Accounts pages and bank details stay on this computer.
echo  Keep FieldLedger running too. Close this window to stop outside access.
echo.
".venv\Scripts\python.exe" field_server.py
pause
