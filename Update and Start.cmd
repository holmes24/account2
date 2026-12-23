@echo off
setlocal
cd /d "%~dp0"
py -3.12 -B update.py
if errorlevel 1 pause
