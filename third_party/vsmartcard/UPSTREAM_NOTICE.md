# Upstream component: virtualsmartcard (Virtual Smart Card Architecture)

- **Upstream:** https://github.com/frankmorgner/vsmartcard
- **Pinned commit:** `3e28d7ec43c0359d1bc701bad725486588040fc5`
- **License:** GNU GPL v3 — see `COPYING` in this directory. The vendored files retain their
  original copyright headers (Frank Morgner, Dominik Oepen, and contributors).
- **What this project is:** NFC Nexus Lab is an independent application. The files under
  `virtualsmartcard/` are a **separate component** linked at runtime by
  `pc-app/app/vsmartcard_adapter.py`. If you distribute a combined build containing this
  component, you must comply with the GPLv3 for that component (provide source, license text,
  and the notices here). This notice is documentation, not legal advice.

## Included (copied verbatim from `virtualsmartcard/src/vpicc/virtualsmartcard/`)
`VirtualSmartcard.py`, `CardGenerator.py`, `SmartcardFilesystem.py`, `SmartcardSAM.py`,
`SEutils.py`, `SWutils.py`, `TLVutils.py`, `utils.py`, `ConstantDefinitions.py`, `CryptoUtils.py`,
`cards/cryptoflex.py`, `cards/HandlerTest.py`, package `__init__` files.

These provide the proven parts we reuse: the ISO 7816 card OS (`Iso7816OS` INS dispatch,
ATR construction, GET RESPONSE chaining), the card filesystem/MF-DF-EF model, the SAM
(security access module: PIN verify, internal/external authenticate, PSO sign/decipher,
key generation), TLV utilities, and the CryptoFlex test card.

## Deliberately NOT vendored (use full upstream separately if your lab is authorized)
| Upstream file | Why excluded here |
|---|---|
| `cards/ePass.py`, `cards/nPA.py` (+ `CardGenerator` ePass/nPA builders, `npa-example-data`) | ICAO ePassport / German eID emulation. Populating identity data groups for a real person is document forgery tooling; a general-purpose NFC lab product must not ship it. Scheme owners testing terminals can build the full upstream in an isolated lab. |
| `cards/Relay.py`, `cards/RelayMiddleman.py` | Upstream describes this as usable for "relay or MitM attacks" against a physical card. Our relay (see adapter) is **transparent pass-through only** — no middleman APDU modification hooks. |
| C daemons (`vpcd`, `ifd-vpcd`, `pcsclite-vpcd`), `win32/BixVReader`, `pcsc-relay`, `ccid`, `remote-reader`, `ACardEmulator`, `TCardEmulator` | Native/driver components. On Windows a PC/SC virtual reader needs a signed minidriver/IFD — that is a separate, signed-driver product decision (see `docs/VSMARTCARD.md`). Fetch the full tree with `scripts/fetch_full_vsmartcard.py`. |

## Modifications to vendored files
None intended. If you patch them, record the patch here and keep the original headers.
Our adapter works around two upstream quirks without modifying upstream code:
1. `CardGenerator` imports `readline` (unavailable in some Windows Pythons) — the adapter
   installs an empty stub module first if the import would fail.
2. `CryptoUtils` uses PyCryptodome if present and falls back to stdlib `hmac`; DES/AES card
   operations need `pycryptodome` (see `pc-app/requirements.txt`).

## Other upstream projects (not vendored, documented in docs/VSMARTCARD.md)
Virtual Smart Card `vpcd` daemon + `vicc` emulator, PC/SC Relay, USB CCID Emulator,
Remote Smart Card Reader (Android), Android/TCard Emulators — all under the same repo/GPL.
