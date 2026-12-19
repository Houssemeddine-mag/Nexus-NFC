# NFC Nexus Lab

**Windows desktop NFC workbench + Android phone-as-reader bridge.**
The PC app does inspection, NDEF authoring, hex editing, APDU/ISO15693 consoles, an
authorization-gated security lab (AES-CMAC, key diversification, NTAG password & SUN calculators,
provisioning risk analysis) and a hash-chained audit log. The phone executes the NFC via
USB (ADB tunnel) or Bluetooth (SPP; BLE defined). A built-in simulator (NTAG213, Ultralight,
MIFARE Classic 1K, ICODE SLIX, DESFire EV2, FeliCa) lets you develop and rehearse everything
with **no hardware at all**.

> Scope, honestly: this is a lab/provisioning tool for **tags you own or are authorized to test**.
> It uses keys *you* hold (issuer/master keys) and transports APDUs. It does not recover keys,
> brute-force, clone protected credentials, or bypass payment/eID/government secure elements —
> those systems are secured by certified chips, PKI and HSMs, and no phone app can (or should)
> bypass them. See `docs/SECURITY_AND_AUTHORIZATION.md` and `docs/SUPPORTED_STANDARDS.md`.

## ⚡ One-command install (get the app running)
Windows, inside the extracted `nfc-nexus-lab` folder — one PowerShell command:
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
(or double-click `install.bat`.) It finds/installs Python, creates the venv, installs
dependencies, downloads official `adb` (platform-tools) if missing, verifies the app,
creates a desktop shortcut, and launches it. macOS/Linux: `./install.sh`.
True download one-liner — after *you* host the zip anywhere, use:
```powershell
$env:NFC_NEXUS_URL = "https://YOUR-URL/nfc-nexus-lab.zip"
irm https://YOUR-URL/install.ps1 | iex
```
Manual alternative: `cd pc-app && run_windows.bat`, or `pip install -r requirements.txt && python main.py`.

## 📱 Reading cards from your NFC phone (infos transfer to the PC)
1. Build/install the bridge on the phone: `scripts\build_phone_apk.ps1 -Install`
   (or open `android-companion/` in Android Studio). Details: `docs/PHONE_SETUP.md`.
2. Phone: Developer options → **USB debugging ON** → plug in → open **NFC Nexus Bridge** → **Start USB bridge**.
3. PC: Home → **My phone by USB cable** — auto-runs Phone Doctor (finds adb, sets
   `adb forward tcp:18765 tcp:18765`, pings the bridge), connects, and reads. Hold a tag at the phone
   and press **READ IT**: UID/type/memory/content/write-state all transfer and are explained.
   Bluetooth SPP works too (pair in Windows, pick its COM port).
4. No phone? Home → **Practice phone (USB server sim)** uses the identical transport code
   against a mock phone; automated proof: `python scripts\test_phone_bridge.py` → `✅ PASS`.
Build a single-file executable: `build_windows.bat` → `dist\NFCNexusLab.exe`
(Python 3.10+ required; Tkinter ships with the standard Windows Python installer.)

## Quick start (phone bridge)
See the ⚡/📱 sections above and `docs/PHONE_SETUP.md` (full step-by-step + troubleshooting).

## Friendly Home mode (v0.4) — start here
**Simple by default:** only Home · My Cards · Help are visible (tick *Expert mode* for all tabs).
A **live Activity log is always visible** at the bottom — every connect/read/write/error in plain
words, no hunting through tabs. Connection failures (the old raw `WinError 10061` popup) are now a
friendly guided dialog (what happened, exact fixes, FR hint, buttons: *Download USB tools now* /
*Retry* / *Practice phone*); USB connect auto-checks adb → phone → tunnel and retries while you
start the bridge on the phone. Already installed v0.3? Re-run the one-command installer in the
new folder — it updates in place and keeps your venv/shortcut.
### v0.3 Home mode
Open the app and you land on **🏠 Home (Easy)**: three steps — *Connect* (Simulator / phone USB / phone
Bluetooth), *Read* (one big button), then a plain-language explanation of everything about the card
(maker, type in everyday words, memory/free space, what's stored, and whether it is **open**,
**password-protected**, or **permanently read-only**). Guided actions write with automatic
read-back verification, undo, ready-made templates (website, Wi-Fi, contact, SMS, email, maps…),
batch labelling counter, copy-content-to-a-blank-tag, and password/lock controls that always say
whether the change is reversible. **Expert mode** (checkbox on Home) reveals the APDU console,
Virtual Smart Card, Audit/Trace and Standards tabs. *Honest boundary, stated in the app:* the
physical chip type cannot be changed (a sticker never becomes a DESFire) — what changes is content
type, writable ↔ password-protected ↔ permanently-read-only state, and ISO15693 AFI.

## What you can do
- **Inspector:** UID/SAK/ATQA/ATS, family & model detection (Type 1–5, Classic, DESFire, FeliCa),
  memory map, security capabilities, on-tag NDEF decode.
- **Memory/Hex:** read/write pages & blocks, hex dump, format/erase (guarded), lock (confirmation).
- **NDEF Composer:** Text / URI / MIME records → write to tag; parse what's on the tag.
- **APDU & ISO15693 consoles:** ISO7816-4 parsing, SELECT NDEF app & other presets, raw 15693 commands.
- **Security Lab (authorized-use gated + audit-logged):** AES-128 CMAC, master-key diversification,
  NTAG424 SUN/SDMac calculator, NTAG PWD_AUTH/AUTH0 checks, weak-provisioning risk analysis,
  authenticate with a key you hold. Keys are redacted in the audit log.
- **Audit & Trace:** every action hash-chained (`audit_log.jsonl`), frame trace, JSON export, chain verify.
- **Simulator:** six virtual tags; identical command protocol to the real phone transports.
- **Virtual Smart Card tab (v0.2, upstream `vsmartcard`, GPLv3):** vendored upstream ISO 7816
  emulator in-process (ATR, SELECT/GET RESPONSE chaining, EF filesystem, PIN VERIFY, SAM
  authenticate/PSO ops, CryptoFlex test card) + our Type-4 NDEF / DESFire-sim / FeliCa-sim applets,
  a TCP virtual-card server for other lab processes, and a transparent phone-relay class.
  Deliberately excluded from the vendored copy: upstream `ePass`/`nPA` identity applets and the
  `RelayMiddleman` MitM hook (see `third_party/vsmartcard/UPSTREAM_NOTICE.md`, `docs/VSMARTCARD.md`).
  `python scripts/fetch_full_vsmartcard.py` fetches the complete upstream tree (vpcd, BixVReader
  Windows virtual reader, pcsc-relay, remote-reader…) for advanced, authorized lab builds —
  note Windows PC/SC visibility needs a signed driver, which is a separate programme.

## Repo layout
```
install.ps1 / install.bat / install.sh   one-command installers (venv + deps + adb + verify + shortcut + launch)
pc-app/                 Windows app (main.py + app/ core modules + tests/)
  app/protocols.py      detection tables, NDEF codec, APDU parser, CRC-A/B
  app/tag_models.py     virtual tag layouts (NTAG/UL/Classic/15693/DESFire/FeliCa)
  app/simulator.py      SimulatorTransport (the JSON ops, see docs/PROTOCOL.md)
  app/bridge.py         USB-ADB TCP · BT SPP/serial COM · BLE GATT transports
  app/security_lab.py   CMAC / diversification / SUN / risk analysis (your keys only)
  app/audit.py          hash-chained audit log with secret redaction
  app/vsmartcard_adapter.py  upstream virtualsmartcard adapter + virtual-card TCP server + transparent relay
  app/virtual_card.py   our NFC applets: Type-4 NDEF, DESFire-sim, FeliCa-sim
  app/knowledge.py      plain-language card explanations, CC/Classic-access decoders, templates, glossary
  app/card_library.py   My Cards library: snapshots, compare/diff, HTML report export (card_library.json)
  app/phone_doctor.py   USB phone diagnostics/auto-fix (adb, tunnel, bridge ping) + CLI
  app/phone_simulator.py  mock Android phone bridge server (exact companion protocol) for practice/tests
scripts/test_phone_bridge.py    end-to-end phone-path proof (mock phone ⇄ real PC TCP transport) → ✅ PASS
scripts/build_phone_apk.ps1     build + optionally install the Android companion APK
third_party/vsmartcard/ UPSTREAM virtualsmartcard Python emulator, GPLv3 (COPYING + UPSTREAM_NOTICE.md)
scripts/fetch_full_vsmartcard.py  optional: clone FULL upstream (vpcd/BixVReader/relay…) at pinned commit
android-companion/      Kotlin phone app: Reader Mode + TCP/SPP bridge + per-tech NFC ops
docs/
  VSMARTCARD.md         upstream architecture, integration map, Windows driver-signing reality
  PROTOCOL.md           wire protocol for all transports
  SUPPORTED_STANDARDS.md  honest L1/L2/L3 support matrix (14443, 15693, FeliCa, Types 1–5, DESFire, EMV/eID…)
  SECURITY_AND_AUTHORIZATION.md  lab rules, what high-assurance really requires
  ARCHITECTURE.md
```

## Tests
```bat
cd pc-app
python tests/test_core.py        :: 14 core tests (NDEF, detection, simulator, audit, security lab)
python tests/test_vsmartcard.py  :: upstream virtual card (ATR/SELECT/PIN), Type-4/DESFire/FeliCa applets, TCP server
python tests/test_friendly.py    :: knowledge layer, Classic access/CC decoding, password↔lock cycle, My Cards library
python tests/test_connection_friendly.py :: WinError-10061 regression: friendly errors, transport label dispatch
python main.py --demo            :: end-to-end simulator + upstream-card walkthrough
```

## Known hard limits (phone NFC, not this software)
Phone NFC controllers decide which primitives Android exposes. Many phones cannot do raw
14443B, arbitrary MIFARE Classic keys, or FeliCa; none expose secure-element keys.
Plan a lab around (a) phone bridge for Type 2/4/5 provisioning convenience, plus
(b) a deterministic PC reader (ACR122U / PN532 / Proxmark3) on the roadmap transport for
deep RF work. The protocol is already transport-agnostic to make (b) a drop-in.

## Suggested next steps for a startup product
1. BLE GATT server completion in the companion (UUIDs are specified).
2. PC/SC transport (`pyscard`) for ACR122U-class readers — best first hardware purchase.
3. Encrypted key vault (HSM/KMS integration) instead of typed hex keys; per-job operator accounts.
4. Tag-template library: provision an NTAG424/DESFire fleet profile end-to-end, with acceptance-test reports from the audit export.
5. Installer + code signing for customer delivery.
