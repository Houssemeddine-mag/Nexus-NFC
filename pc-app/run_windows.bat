@echo off
REM NFC Nexus Lab - run on Windows (double-click works too)
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel% neq 0 (
  echo Python 3.10+ was not found on PATH. Install it from python.org
  echo and tick "Add python.exe to PATH", then re-run this file.
  pause
  exit /b 1
)
python -m pip install -r requirements.txt
python main.py --demo
echo.
echo Opening the desktop app. Close the demo window above is not needed - the app opens below...
python main.py
pause
