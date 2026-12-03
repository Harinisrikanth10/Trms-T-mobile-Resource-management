@echo off
REM Double-click this file to start TRMS on Windows.
cd /d "%~dp0backend"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)
echo Installing required packages (first run only)...
%PY% -m pip install -r requirements.txt
echo.
echo Starting TRMS. Open http://127.0.0.1:5000 in your browser. Press Ctrl+C to stop.
%PY% app.py
pause
