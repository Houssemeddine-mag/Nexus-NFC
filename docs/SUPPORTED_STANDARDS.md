# Supported standards — honest matrix

"Support" has three levels in this codebase. Conflating them is how NFC projects over-promise.

**L1 Implemented (PC app):** parsing, building, detection tables, logging, simulator execution.
**L2 Live via phone:** executed by Android NFC APIs *if your phone's chipset exposes them*.
**L3 Issuer-secured:** requires keys/certificates/HSM you legitimately hold. The app calculates
and transports; it does not (and cannot) invent issuer trust.

| Standard / family | L1 PC | L2 Phone | L3 Notes |
|---|---|---|---|
| ISO/IEC 14443-2/-3A/B (anticollision, ATS, CRC-A/B) | ✔ detection (`protocols.detect_tag`, CRC-A/B) | ✔ via NfcA/NfcB/IsoDep properties where exposed | Raw frame control is a reader-chip feature (Proxmark/PN532), not a phone feature |
| ISO/IEC 14443-4 + ISO/IEC 7816-4 APDU | ✔ APDU parser/presets/chaining guidance | ✔ IsoDep.transceive | App selection & status words (6A82, 6985…) are per-applet |
| ISO/IEC 15693 / 18000-3 (Type 5, ICODE SLIX2, ST25TV) | ✔ sim commands, detection | ✔ NfcV.transceive on most phones | Password-protected SLIX2/ST25TV features need the vendor password you hold |
| ISO/IEC 18092 NFCIP-1 (NFC-A/B/F) | documented | Reader mode A/B/F/V | Peer-to-peer LLCP/SNEP is OS-managed and not exposed to apps anymore |
| FeliCa JIS X 6319-4 (Type 3) | ✔ detection + sim stub | ⚠ only if phone exposes NfcF | Service/block access control is issuer-configured |
| NFC Forum Type 1 (TOPAZ) | detection | ⚠ NfcA where exposed | Legacy; treat as read-mostly |
| NFC Forum Type 2 (Ultralight, NTAG21x/22x) | ✔ full flat model, NDEF TLV, format, lock model, PWD_AUTH/AUTH0 checks | ✔ NfcA/MifareUltralight/Ndef | Lock bits & password are one-way/config — test on sim first |
| NFC Forum Type 4 (14443-4 NDEF app) | ✔ APDU presets (SELECT D2760000850101…) | ✔ IsoDep | File sizes/CC per applet |
| NFC Forum Type 5 (15693 NDEF) | ✔ sim | ✔ NfcV | — |
| NFC Forum NDEF (Text, URI, MIME, External, Smart Poster) | ✔ full codec incl. UTF-16 text, URI prefix table, short/long records | via Ndef APIs *and* raw writes | SNEP/LLCP transport: OS-bound |
| MIFARE Classic (Crypto1) | ✔ sim model, risk analyzer flags it legacy | ⚠ MifareClassic API; many chipsets refuse arbitrary-key auth | **Legacy only.** No key-recovery anywhere in this product. Migrate customers to DESFire EV3 / NTAG424. |
| MIFARE DESFire EV1/EV2/EV3 (AES), NTAG424 DNA (SUN/SDM) | ✔ APDU console, CMAC, diversification & SUN calculators (your keys) | ✔ IsoDep APDU transport | Mutual auth & provisioning need your application/master keys from your HSM/KMS and the issuer personalisation spec |
| GlobalPlatform SCP02/SCP03, EMV payment, eID/government PKI | risk/provisioning *workflow* only | ✘ secure element does not expose keys to the phone OS | Requires issuer CA, SAM/HSM, certified personalisation. This app must never be marketed as bypassing these. |
| Virtual smart cards — upstream `vsmartcard` (GPLv3) | ✔ vendored in-process ISO7816/CryptoFlex emulator (`Iso7816OS`, SAM PIN/auth/PSO), ATR, SELECT/GET RESPONSE, EF filesystem; TCP virtual-card server; our Type-4/DESFire-sim/FeliCa-sim applets | n/a (PC-side) | ePass/nPA identity applets + MitM `RelayMiddleman` deliberately **not** vendored; full native `vpcd`/BixVReader PC/SC driver path documented in `docs/VSMARTCARD.md` (Windows needs a signed driver) |

## Roadmap transports (same JSON protocol)
1. **PC/SC** (`pyscard`): ACR122U/ACS readers — deterministic 14443 behaviour on Windows, no phone in the loop.
2. **USB NFC readers** (PN532-class, Proxmark3): raw frames for genuine RF/lab research.
3. **BLE GATT server** on Android (UUIDs in `PROTOCOL.md`) for cable-free pairing.

These matter because a phone is a *convenient lab bridge*, not a metrology-grade NFC instrument.
