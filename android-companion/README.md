# NFC Nexus Lab — Android companion (phone = NFC reader)

Build with Android Studio (Arctic Fox+), SDK 26+, Kotlin. Run on a phone with NFC.
This app does **reader mode only** — it is not a card emulator in this build.

## What it does
- Starts a bridge server on **TCP 18765** (JSON-lines, same protocol as the PC simulator); it auto-starts when the app opens.
- Starts a **Bluetooth RFCOMM (SPP)** server with a fixed service UUID (shown in-app), so Windows can
  pair it as a virtual COM port (`pyserial` on the PC).
- Uses NFC Reader Mode (`enableReaderMode`, flags: NFC-A/B/F/V + skip NDEF check off) and keeps the
  last tag + its technologies for commands arriving on the bridge thread.
- Commands: `PING`, `GET_DEVICE_INFO`, `POLL_TAG`, `READ_MEMORY`, `WRITE_BLOCK`, `APDU` (IsoDep
  transceive), `ISO15693` (NfcV transceive), `READ_BLOCK`, `FORMAT_NDEF``/``WRITE_NDEF` (via Ndef API
  where the tag allows), `AUTHENTICATE` (MifareClassic.authenticateSectorWithKeyA/B **with a key you supply**).

See `BridgeServer.kt` (transport) and `NfcDispatcher.kt` (per-tech operations). `MainActivity.kt`
owns lifecycle, permissions and the on-screen status (tag UID, connected transport).

## Connect from Windows
**USB (recommended):**
```bat
adb forward tcp:18765 tcp:18765
```
Then in the PC app: transport = *USB via ADB*, Connect, Poll Tag.

**Bluetooth SPP:** pair phone↔PC in Windows Bluetooth settings, note the incoming COM port,
in the PC app: transport = *Bluetooth SPP*, target = `COMx`, Connect.

**Bluetooth LE:** BLE GATT is defined in the PC protocol doc (`docs/PROTOCOL.md`) with the Nordic
UART UUIDs. The Android skeleton exposes the same UUIDs in `MainActivity` comments — finishing the
GATT server is a small follow-up using `BluetoothGattServer` (the TCP/SPP path is complete first).

## Phone limits you must expect (hardware, not bugs)
| Capability | Reality |
|---|---|
| NTAG/Ultralight (Type 2) read/write | ✔ via NfcA / MifareUltralight / Ndef on virtually all NFC phones |
| ISO14443-4 APDU (Type 4, DESFire, NTAG424) | ✔ via IsoDep, if the tag/OS allows the app/APDU |
| ISO15693 (Type 5) | ✔ via NfcV on most phones (transceive); some OEM builds restrict raw commands |
| FeliCa (Type 3) | ⚠ only on phones whose NFC stack exposes NfcF (common in JP/international SKUs, absent on some US SKUs) |
| MIFARE Classic sectors | ⚠ `MifareClassic` API only; many Broadcom-chip phones cannot authenticate with arbitrary keys at all. The app reports this in `GET_DEVICE_INFO`. |
| Raw 14443B frames, raw RATS/anticollision tweaks, Crypto1 research | ✘ not exposed by phone NFC controllers — use a Proxmark3/PN532/ACR122U (PC transport roadmap) |
| Payment/eID secure elements | ✘ issuer keys & certification required; this app never attempts access |

Check your phone before you promise a customer anything: Settings → the inspector in the PC app
shows `android_techs` for a real tag, which tells you exactly which APIs fired.

## Security notes
- The TCP server binds **localhost only**. It is reachable from Windows *only* through the ADB
  reverse tunnel (USB cable). Do not bind 0.0.0.0 on the LAN without adding TLS + pairing auth.
- Bluetooth RFCOMM relies on OS pairing/encryption.
- Keys sent in `AUTHENTICATE` travel over that local tunnel and are **redacted in the PC audit log**.
  Use short-lived lab keys; keep production master keys in an HSM/KMS, never in this app.
