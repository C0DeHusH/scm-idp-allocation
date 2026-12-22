@echo off
setlocal
cd /d "%~dp0"
set "DATABASE_URL=sqlite:///tower.db"
set "PRODUCTION="
set "VERCEL="
if not exist .venv\Scripts\python.exe py -3.12 -m venv .venv
if errorlevel 1 goto fail
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
if errorlevel 1 goto fail
python local.py
:fail
pause
