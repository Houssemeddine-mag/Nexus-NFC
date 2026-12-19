@echo off
REM Build a single-file Windows .exe:  dist\NFCNexusLab.exe
REM Includes the vendored upstream virtualsmartcard package (GPLv3, third_party/vsmartcard).
setlocal
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --onefile --windowed --name NFCNexusLab ^
  --paths ..\third_party\vsmartcard ^
  --hidden-import serial --hidden-import bleak --hidden-import cryptography ^
  --hidden-import virtualsmartcard.VirtualSmartcard ^
  --hidden-import virtualsmartcard.CardGenerator ^
  --hidden-import virtualsmartcard.SmartcardFilesystem ^
  --hidden-import virtualsmartcard.SmartcardSAM ^
  --hidden-import virtualsmartcard.cards.cryptoflex ^
  --add-data "..\third_party\vsmartcard\COPYING;third_party\vsmartcard" ^
  --add-data "..\third_party\vsmartcard\UPSTREAM_NOTICE.md;third_party\vsmartcard" ^
  main.py
echo.
echo Built: dist\NFCNexusLab.exe
echo Note: the .exe is unsigned - Windows SmartScreen will warn on first run.
echo Note: this build contains GPLv3 virtualsmartcard code - ship COPYING/NOTICE with it.
pause
