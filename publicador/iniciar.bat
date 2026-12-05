@echo off
cd /d "%~dp0"
if not exist .venv (
  echo Preparando el Publicador por primera vez...
  py -3.12 -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
python app.py
pause
