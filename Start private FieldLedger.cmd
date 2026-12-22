@echo off
setlocal
cd /d "%~dp0"
where tailscale >nul 2>nul
if errorlevel 1 (
  echo Install Tailscale, sign in, then reopen this launcher. See docs\PRIVATE_ACCESS.md.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
if not exist ".venv\private-requirements.txt" goto install
fc /b requirements.txt .venv\private-requirements.txt >nul
if not errorlevel 1 goto launch
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
copy /y requirements.txt .venv\private-requirements.txt >nul
:launch
".venv\Scripts\python.exe" windows_private.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check the messages above and docs\PRIVATE_ACCESS.md. Python 3.12 and Tailscale are required.
pause
exit /b 1
