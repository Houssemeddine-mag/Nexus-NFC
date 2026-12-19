# Phone setup — app reads cards from your NFC phone and shows everything on PC

The PC app never touches NFC hardware itself. Your **phone is the reader**; the companion
app (`android-companion/`, "NFC Nexus Bridge") runs on it and transfers tag data to the PC
over USB (ADB tunnel) or Bluetooth. This page gets a real phone working end-to-end.

## 0. One-command install (Windows PC)
From the extracted `nfc-nexus-lab` folder, PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
(`install.bat` double-click does the same.) It installs Python deps into `pc-app\.venv`,
downloads official Android platform-tools if `adb` is missing, verifies the app + phone-path
proof, creates a desktop shortcut, and launches the app. macOS/Linux: `./install.sh`.

True download one-liner (once *you* host the zip — GitHub Release, your server, …):
```powershell
$env:NFC_NEXUS_URL = "https://YOUR-URL/nfc-nexus-lab.zip"
irm https://YOUR-URL/install.ps1 | iex
```

## 1. Put the bridge app on the phone
Option A (script, needs JDK 17 + Android SDK platform 34):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_phone_apk.ps1 -Install
```
Option B: open `android-companion/` in Android Studio → Run on your phone.
Verify the phone has NFC: Settings → Connected devices → NFC (must be ON during use).

## 2. USB connection (recommended)
1. Phone: Settings → About → tap *Build number* 7× → Developer options → **USB debugging ON**.
2. Plug in USB, set USB mode to **File transfer**, tap **Allow USB debugging** on the phone.
3. Open **NFC Nexus Bridge** on the phone → tap **Start USB bridge**.
4. PC app → Home → **My phone by USB cable**. This automatically runs **Phone Doctor**
   (finds adb, sees the phone, runs `adb forward tcp:18765 tcp:18765`, pings the bridge),
   connects, and reads the card in the phone's field.
5. Hold a tag at the phone's NFC area → press **READ IT** (or it auto-reads on connect).
   Everything — UID, family, maker, memory, stored text/links, writable state — transfers
   to the PC and is explained on Home; writes go PC → phone → tag with read-back verification.

Manual equivalent:
```bat
adb forward tcp:18765 tcp:18765
:: then in the PC app: transport = USB via ADB -> Connect -> Poll Tag
:: diagnose anytime:  python pc-app\app\phone_doctor.py
```

## 3. Bluetooth connection (no cable)
1. Pair phone ↔ PC in Windows Bluetooth settings.
2. Phone companion → **Start Bluetooth SPP bridge**.
3. PC app → transport **Bluetooth SPP**, target = the COM port Windows assigned
   (Inspector → *List COM ports* button) → Connect → READ IT.
(BLE GATT transport is defined in `docs/PROTOCOL.md`; SPP/USB are the complete paths in v0.3.)

## 4. No phone handy? Practice the identical flow
Home → **Practice phone (USB server sim)** starts a mock phone bridge on the same TCP
protocol/port and the PC connects with the real USB transport code. The automated proof:
```bat
python scripts\test_phone_bridge.py   :: …and the automated proof:
```
`scripts/test_phone_bridge.py` output ends with `✅ PASS` — PC read the phone tag,
enriched it, wrote NDEF, and verified read-back through the exact USB/TCP path.

## What transfers, exactly
| Direction | Data |
|---|---|
| Phone → PC | PING/device info (model, Android, NFC available), tag UID/SAK/ATQA/ATS, Android tech list, NDEF content hex, memory/page reads (`data_hex`), APDU responses |
| PC → Phone | Read/write/format commands, NDEF message to write, block hex, APDUs, ISO15693 frames, authenticate-with-your-key requests |

## Troubleshooting (Phone Doctor prints the same steps live)
| Symptom | Fix |
|---|---|
| `adb devices` empty | USB debugging off / cable data-pin / USB mode not File transfer. Replug, watch the phone prompt. |
| Companion not found warning | Build/install with `build_phone_apk.ps1 -Install`; package id is `com.nexustag.lab` in this repo’s template. |
| Tunnel OK but bridge no answer | Companion bridge not started, or app backgrounded/killed. Foreground it, tap Start USB bridge, keep screen on. |
| Poll says "No tag" | Tag not in the NFC field: mid-back of phone, hold still 1–2 s. Metal cases block NFC — remove case. |
| Tag detected but no NDEF | Card may be blank/raw/protected. Home explains; Memory tab shows bytes. Format (with confirmation) to start NDEF. |
| Classic/DESFire read fails | Phone chipset limits (see SUPPORTED_STANDARDS). The app reports the phone's tech list honestly per tag. |
| Write refused | Card is locked or password-protected — Home banner explains which, and the reversible fix. |
