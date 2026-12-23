@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
 py -3 -m venv .venv || goto error
)
set "PY=.venv\Scripts\python.exe"
if not exist .venv\ready (
 "%PY%" -m pip install -r requirements.txt || goto error
 echo ok>.venv\ready
)
if not exist .secret "%PY%" -c "import secrets,pathlib; pathlib.Path('.secret').open('x').write(secrets.token_hex(32))" || goto error
set /p SECRET_KEY=<.secret
"%PY%" -m flask --app app init || goto error
if not exist .configured (
 echo Create the planner password. Use at least 12 characters.
 "%PY%" -m flask --app app account planner admin || goto error
 echo ok>.configured
)
echo Open http://127.0.0.1:8080/plan and sign in as planner
"%PY%" -m waitress --listen=127.0.0.1:8080 app:app
:error
pause
