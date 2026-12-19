# Virtual Smart Card subsystem (upstream `vsmartcard` integration)

Upstream: https://github.com/frankmorgner/vsmartcard (Frank Morgner et al., **GPLv3**),
pinned at `3e28d7ec43c0359d1bc701bad725486588040fc5`. Full notice: `third_party/vsmartcard/UPSTREAM_NOTICE.md`.

## The upstream architecture (what exists up there)
```
Application (PC/SC) ──► vpcd (virtual PC/SC reader driver/daemon)
                              │  socket (port 35963-ish protocol)
                    vicc (card emulator process) ──► SmartcardOS
                              │                         ├─ Iso7816OS + SAM (iso7816 / ePass profiles)
                              │                         ├─ nPA OS (German eID), CryptoFlex OS
                              │                         └─ RelayOS (physical card via local reader)
Android: Remote Smart Card Reader ── IsoDep/NfcF ──► vpcd   (phone-as-remote-reader)
         Android Smart Card Emulator / TCardEmulator (card in phone, HCE-style)
pcsc-relay: contactless emulator (libnfc/OpenPICC/Android emulator) ──► real/virtual card connector
ccid: USB CCID virtual reader (hardware-shaped)
Windows: win32/BixVReader — a PC/SC virtual-reader (minidriver) project
```
Key insight: upstream splits **reader driver (`vpcd`/BixVReader)** from **card emulator
(`vicc` + Python `virtualsmartcard` package)**. Making Windows *applications* see a virtual
reader requires that driver, properly signed/installed — it is not something a Python app can
fake, and unsigned kernel/user-mode driver distribution to customers is a signing programme
(EV cert + Microsoft attestation), budgeted separately.

## What NFC Nexus Lab integrates now
| Layer | Implementation | Where |
|---|---|---|
| Upstream card OS (in-process) | Vendored `virtualsmartcard` Python package (filtered): `Iso7816OS` INS dispatch, MF/DF/EF filesystem, SAM (PIN, authenticate, PSO sign/decipher, keygen), CryptoFlex test card. Drove it in tests: SELECT MF → `610C`, GET RESPONSE → FCI, VERIFY PIN `1234` → `9000`, wrong PIN → `63xx`. | `third_party/vsmartcard/`, `app/vsmartcard_adapter.py` |
| Same protocol as everything else | `UpstreamVirtualTransport` implements `PING/POLL_TAG/APDU/POWER_*` like the Simulator/phone transports — select it in the PC app's transport dropdown (`VirtualSmartcard upstream`, target = card type). `POLL_TAG` reports the ATR. | adapter, GUI tab “Virtual Smart Card” |
| Virtual-card TCP server | JSON-lines server (`PING/APDU/POWER_UP…`) exposing a virtual card to other lab processes/machines — cross-platform lab terminal testing without a signed driver. Default `127.0.0.1:35964`. | `VirtualCardServer` in adapter |
| NFC applets (ours) | Type-4 NDEF applet (AID `D2760000850101`, CC `E103`, NDEF `E104` read/update), DESFire-style workflow applet (simplified, clearly-labelled auth formula), FeliCa Polling/Read framing. | `app/virtual_card.py`, wired into `SimulatorTransport` |
| Transparent phone relay (ours) | APDU pass-through phone(IsoDep)→PC with **no modification hooks**, for cards you own. | `TransparentPhoneRelay` in adapter |

## Deliberately excluded (and why)
- **`cards/ePass.py` / `cards/nPA.py`** — ICAO ePassport and German eID applets with dataset-file
  personalisation (names, document numbers, biometrics DGs). Shipping identity-document emulation
  in a general product is forgery tooling; scheme labs authorized by the issuer can build full
  upstream separately (script below) in an isolated environment.
- **`cards/Relay.py` + `RelayMiddleman`** — upstream itself describes this hook as enabling
  "relay or MitM attacks" (undetectable APDU modification between terminal and card).
  Our relay is transparent-only and every APDU is audit-logged by the caller.
- **C daemons/drivers** (`vpcd`, `ifd-vpcd`, `pcsc-relay`, `ccid`, BixVReader) — native code,
  Windows driver-signing implications. Documented here, fetchable below, not vendored (48 MB tree).

## Using the full upstream (advanced, separate build)
```bash
python scripts/fetch_full_vsmartcard.py   # clones pinned upstream into third_party/vsmartcard-full (GPLv3)
# Linux/macOS quick path (upstream docs): build vpcd + ifd-vpcd, run:
#   vicc -t iso7816            # connects to vpcd; PC/SC apps then see a virtual reader
#   vicc -R -t iso7816         # reversed: vicc waits for vpcd
# Windows path: build/install win32/BixVReader (signed driver required for production PCs)
```
Our `$VSMARTCARD_PATH` env var / the `vsmartcard-full` layout above is auto-detected by the
adapter, so a full upstream Python install takes precedence-compatible paths without code changes.

## License hygiene
The vendored package is GPLv3 (see `third_party/vsmartcard/COPYING` + NOTICE). Keep it a separate,
attributed component, ship its source/license with any combined distribution, and don't strip the
per-file copyright headers. Our adapter/applets/GUI are separate files that *use* it at runtime.
(This is practical guidance, not legal advice.)
