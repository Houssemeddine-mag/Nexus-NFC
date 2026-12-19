<#
.SYNOPSIS
  NFC Nexus Lab — one-command installer (Windows).
.DESCRIPTION
  Download, install dependencies, set up USB phone tools (adb), verify the phone
  data path, create a desktop shortcut and launch the app.

  From an extracted zip (the normal case) run in PowerShell inside the folder:
      powershell -ExecutionPolicy Bypass -File .\install.ps1

  As a true one-liner after YOU publish the zip somewhere (GitHub Release, your
  server...), replace YOUR-URL and run:
      irm https://YOUR-URL/install.ps1 | iex
  or set the URL first:
      $env:NFC_NEXUS_URL = "https://YOUR-URL/nfc-nexus-lab.zip"
      irm https://YOUR-URL/install.ps1 | iex

  Options: -NoLaunch  -SkipAdb  -SkipShortcut  -SourceUrl <url-to-zip>
#>
param(
    [switch]$NoLaunch,
    [switch]$SkipAdb,
    [switch]$SkipShortcut,
    [string]$SourceUrl = ""
)
$ErrorActionPreference = "Stop"
# Windows consoles default to cp1252; force UTF-8 so Python scripts printing emoji don't crash.
$env:PYTHONIOENCODING = "utf-8"

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "    [OK] $msg" -ForegroundColor Green }
function Write-Warn2($msg){ Write-Host "    [!]  $msg" -ForegroundColor Yellow }

# ---------------------------------------------------------------- locate / download
$ScriptRoot = $PSScriptRoot
if (-not $ScriptRoot) { $ScriptRoot = Join-Path $env:LOCALAPPDATA "NFCNexusLab\src" }
$AppMain = Join-Path $ScriptRoot "pc-app\main.py"

if (-not (Test-Path $AppMain)) {
    $url = $SourceUrl
    if (-not $url) { $url = $env:NFC_NEXUS_URL }
    if (-not $url) {
        throw "App files not found next to this script and no download URL given. " +
              "Either run .\install.ps1 from inside the extracted nfc-nexus-lab folder, " +
              "or set `$env:NFC_NEXUS_URL to the URL of nfc-nexus-lab.zip and retry."
    }
    Write-Step "Downloading NFC Nexus Lab from $url"
    New-Item -ItemType Directory -Force -Path $ScriptRoot | Out-Null
    $zip = Join-Path $env:TEMP "nfc-nexus-lab.zip"
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    Write-Step "Extracting to $ScriptRoot"
    Expand-Archive -Path $zip -DestinationPath $ScriptRoot -Force
    # GitHub archives nest one folder deep (repo-main\pc-app\...) — find the real root.
    if (-not (Test-Path $AppMain)) {
        $found = Get-ChildItem -Path $ScriptRoot -Recurse -Filter "main.py" -ErrorAction SilentlyContinue |
                 Where-Object { $_.Directory.Name -eq "pc-app" } | Select-Object -First 1
        if ($found) { $ScriptRoot = $found.Directory.Parent.FullName; $AppMain = Join-Path $ScriptRoot "pc-app\main.py" }
    }
    if (-not (Test-Path $AppMain)) { throw "Downloaded archive does not contain pc-app\main.py — check the URL." }
}
Write-Ok "App found at $ScriptRoot"

# ---------------------------------------------------------------- Python
Write-Step "Checking Python 3.10+"
$PyExe = $null; $PyPre = @()
foreach ($cand in @("python", "py")) {
    try {
        if ($cand -eq "py") { & py -3 --version *> $null; if ($LASTEXITCODE -eq 0) { $PyExe = "py"; $PyPre = @("-3"); break } }
        else { & python --version *> $null; if ($LASTEXITCODE -eq 0) { $PyExe = "python"; break } }
    } catch { }
}
if (-not $PyExe) {
    Write-Warn2 "Python not found — trying winget install of Python 3.13..."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Python.Python.3.13 -e --accept-package-agreements --accept-source-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User")
        if (Get-Command python -ErrorAction SilentlyContinue) { $PyExe = "python" }
    }
}
if (-not $PyExe) {
    throw "Python 3.10+ is required. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run this installer."
}
$ver = (& $PyExe @PyPre --version) -join " "
Write-Ok "$ver ($PyExe $PyPre)"

# ---------------------------------------------------------------- venv + deps
$PcApp = Join-Path $ScriptRoot "pc-app"
$VenvPy = Join-Path $PcApp ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Step "Creating virtual environment (pc-app\.venv)"
    & $PyExe @PyPre -m venv (Join-Path $PcApp ".venv")
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed." }
}
Write-Step "Installing app dependencies"
& $VenvPy -m pip install --upgrade pip --quiet
& $VenvPy -m pip install -r (Join-Path $PcApp "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed — check your internet connection and retry." }
Write-Ok "Dependencies installed (PC app, Bluetooth/USB serial, BLE, crypto, upstream vsmartcard deps)"

# ---------------------------------------------------------------- adb (for USB phone mode)
if (-not $SkipAdb) {
    Write-Step "Checking adb for USB phone connection"
    $adbCmd = Get-Command adb -ErrorAction SilentlyContinue
    $toolsDir = Join-Path $ScriptRoot "tools\platform-tools"
    $localAdb = Join-Path $toolsDir "adb.exe"
    if ($adbCmd) {
        Write-Ok "adb already available: $($adbCmd.Source)"
    } elseif (Test-Path $localAdb) {
        Write-Ok "adb found in project tools: $localAdb"
    } else {
        Write-Warn2 "adb not found — downloading official Android platform-tools (Google) into tools\..."
        try {
            $ptZip = Join-Path $env:TEMP "platform-tools-latest-windows.zip"
            Invoke-WebRequest -Uri "https://dl.google.com/android/repository/platform-tools-latest-windows.zip" -OutFile $ptZip -UseBasicParsing
            New-Item -ItemType Directory -Force -Path (Join-Path $ScriptRoot "tools") | Out-Null
            Expand-Archive -Path $ptZip -DestinationPath (Join-Path $ScriptRoot "tools") -Force
            if (Test-Path $localAdb) { Write-Ok "adb installed: $localAdb" }
        } catch {
            Write-Warn2 "platform-tools download failed ($($_.Exception.Message)). USB phone mode will need adb later — see docs/PHONE_SETUP.md."
        }
    }
    # Make project adb visible to this session + future terminals (user PATH).
    if ((Test-Path $localAdb) -and (-not $adbCmd)) {
        $env:Path = "$toolsDir;$env:Path"
        $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
        if ($userPath -notlike "*$toolsDir*") {
            [Environment]::SetEnvironmentVariable("Path", "$userPath;$toolsDir", "User")
            Write-Ok "Added tools\platform-tools to your user PATH."
        }
    }
}

# ---------------------------------------------------------------- smoke tests
Write-Step "Running built-in verification (simulator demo + phone-path proof)"
& $VenvPy (Join-Path $PcApp "main.py") --demo | Select-Object -Last 3
if ($LASTEXITCODE -ne 0) { throw "App demo failed — see output above." }
& $VenvPy (Join-Path $ScriptRoot "scripts\test_phone_bridge.py") | Select-Object -Last 2
if ($LASTEXITCODE -ne 0) { throw "Phone-path test failed — see output above." }
Write-Ok "Verification passed"

# ---------------------------------------------------------------- launcher + shortcut
$Launcher = Join-Path $PcApp "NFCNexusLab.bat"
@"
@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" main.py
) else (
  python main.py
)
"@ | Set-Content -Path $Launcher -Encoding ASCII
Write-Ok "Launcher created: $Launcher"

if (-not $SkipShortcut) {
    try {
        $desktop = [Environment]::GetFolderPath("Desktop")
        $lnk = Join-Path $desktop "NFC Nexus Lab.lnk"
        $shell = New-Object -ComObject WScript.Shell
        $sc = $shell.CreateShortcut($lnk)
        $sc.TargetPath = $Launcher
        $sc.WorkingDirectory = $PcApp
        $sc.Description = "NFC Nexus Lab — phone-as-NFC-reader workbench (USB/Bluetooth/simulator)"
        $sc.Save()
        Write-Ok "Desktop shortcut created: $lnk"
    } catch { Write-Warn2 "Shortcut creation skipped: $($_.Exception.Message)" }
}

Write-Host "`n============================================================" -ForegroundColor Cyan
Write-Host " NFC Nexus Lab installed successfully." -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host @"
Next — connect your NFC phone (USB):
  1) On the phone: install & open the NFC Nexus Bridge companion
     (build it with scripts\build_phone_apk.ps1, or Android Studio — see docs\PHONE_SETUP.md)
  2) Enable Developer options -> USB debugging, plug in USB, tap Allow on phone.
  3) In the app: Home -> 'My phone by USB cable' (auto-runs Phone Doctor + adb reverse),
     start the bridge in the phone app, then READ IT with a card in place.
No phone handy? Home -> Practice (Simulator) or Practice phone (USB server sim).
"@

if (-not $NoLaunch) {
    Write-Step "Launching NFC Nexus Lab..."
    Start-Process $Launcher
}
