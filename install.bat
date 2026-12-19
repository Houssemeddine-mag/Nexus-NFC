@echo off
REM NFC Nexus Lab — one-click installer (double-click this file).
REM Equivalent command:  powershell -ExecutionPolicy Bypass -File .\install.ps1
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
