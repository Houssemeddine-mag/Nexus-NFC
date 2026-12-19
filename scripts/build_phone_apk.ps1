<#
.SYNOPSIS
  Build the Android companion APK (debug) and optionally install it on a connected phone.
.DESCRIPTION
  Prereqs: JDK 17 (java on PATH), Android SDK with platform 34 + build-tools
  (ANDROID_HOME set, or install via Android Studio). No Gradle on PATH? This
  script downloads Gradle 8.7 into tools\ and generates the wrapper for you.
  Usage:  powershell -ExecutionPolicy Bypass -File scripts\build_phone_apk.ps1 [-Install]
#>
param([switch]$Install)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
$Comp = Join-Path $Root "android-companion"
$Tools = Join-Path $Root "tools"

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }

Step "Checking Java 17"
if (-not (Get-Command java -ErrorAction SilentlyContinue)) { throw "Java not found. Install JDK 17 (e.g. Microsoft Build of OpenJDK 17) and re-run." }
$oldEap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
java -version 2>&1 | Select-Object -First 1
$ErrorActionPreference = $oldEap
if ($LASTEXITCODE -ne 0) { throw "Java not found. Install JDK 17 (e.g. Microsoft Build of OpenJDK 17) and re-run." }

Step "Locating Gradle (downloading 8.7 into tools if needed)"
$gradle = Get-Command gradle -ErrorAction SilentlyContinue
$gradleBat = $null
if ($gradle) { $gradleBat = $gradle.Source }
else {
    $gradleDir = Join-Path $Tools "gradle-8.7"
    if (-not (Test-Path $gradleDir)) {
        New-Item -ItemType Directory -Force -Path $Tools | Out-Null
        $gz = Join-Path $Tools "gradle-8.7-bin.zip"
        Invoke-WebRequest -Uri "https://services.gradle.org/distributions/gradle-8.7-bin.zip" -OutFile $gz -UseBasicParsing
        Expand-Archive -Path $gz -DestinationPath $Tools -Force
    }
    $gradleBat = Join-Path $gradleDir "bin\gradle.bat"
}
Write-Host "    Gradle: $gradleBat"

if (-not (Test-Path (Join-Path $Comp "gradlew.bat"))) {
    Step "Generating Gradle wrapper in android-companion"
    Push-Location $Comp
    & $gradleBat wrapper --gradle-version 8.7 --distribution-type bin
    Pop-Location
}

Step "Building debug APK (assembleDebug)"
Push-Location $Comp
& .\gradlew.bat assembleDebug
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) { throw "Gradle build failed — see output above (Android SDK platform 34 installed? ANDROID_HOME set?)" }

$apk = Get-ChildItem -Path (Join-Path $Comp "app\build\outputs\apk\debug") -Filter "*.apk" | Select-Object -First 1
if (-not $apk) { throw "APK not found under app\build\outputs\apk\debug" }
Write-Host "`n[OK] APK built: $($apk.FullName)" -ForegroundColor Green

if ($Install) {
    Step "Installing on connected phone via adb"
    $adbCmd = Get-Command adb -ErrorAction SilentlyContinue
    $adbPath = if ($adbCmd) { $adbCmd.Source } else { Join-Path $Tools "platform-tools\adb.exe" }
    if (-not (Test-Path $adbPath)) { throw "adb not found. Run install.ps1 first (it downloads platform-tools), plug in the phone with USB debugging on, then retry with -Install." }
    & $adbPath devices
    & $adbPath install -r $apk.FullName
    Write-Host "[OK] Installed. Open 'NFC Nexus Bridge' on the phone, tap 'Start USB bridge'." -ForegroundColor Green
} else {
    Write-Host "Install it with:  adb install -r `"$($apk.FullName)`"" -ForegroundColor Yellow
    Write-Host "Or re-run this script with -Install while the phone is plugged in."
}
