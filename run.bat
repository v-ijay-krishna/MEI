@echo off
title MEI
cd /d "%~dp0"
echo.
echo  ===== MEI =====
echo.
rem Pick a Python version that all audio libraries support (3.10 - 3.13). Newest first.
set "PY="
for %%V in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY if exist "D:\MINICONDA\python.exe" set "PY=D:\MINICONDA\python.exe"
if not defined PY (
  echo Could not find Python 3.10 - 3.13. Install Python 3.12 from https://www.python.org/downloads/
  pause & exit /b 1
)
echo Using: %PY%
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating a virtual environment...
  %PY% -m venv .venv > setup_log.txt 2>&1 || (echo Could not create venv. Details in setup_log.txt & pause & exit /b 1)
)
if not exist ".venv\installed.flag" (
  echo Installing packages ^(first run only, 1-3 minutes, please wait^)...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >> setup_log.txt 2>&1
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt >> setup_log.txt 2>&1 || (echo Install failed. Details in setup_log.txt & pause & exit /b 1)
  echo ok> ".venv\installed.flag"
  echo Packages installed.
)
echo.
echo  Starting... your browser will open at http://localhost:8000
echo  Keep this window open while you use the app. Close it to stop.
echo.
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
echo.
echo The server stopped. If you saw an error above, send a screenshot.
pause
