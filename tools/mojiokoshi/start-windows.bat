@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist .venv\ok goto run
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is required: https://www.python.org/downloads/
  pause
  exit /b 1
)
echo First-time setup. This takes a few minutes...
py -3 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python -m pip install -q -r requirements.txt
if errorlevel 1 goto fail
echo ok> .venv\ok
:run
.venv\Scripts\python app.py
pause
exit /b 0
:fail
echo Setup failed. Please check your internet connection and try again.
pause
exit /b 1
