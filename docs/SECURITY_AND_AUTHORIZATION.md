# Security model & authorized use

NFC Nexus Lab is a **provisioning and authorized security-testing workbench** for tags you own
or are contracted to test (a startup lab, a university lab, an OEM QA bench). It is built so that
legitimate work is easy and misuse is visibly out of scope.

## Controls built in
1. **Authorization gate (Security Lab tab):** key operations stay disabled until the operator
   explicitly confirms ownership/authorization for the tag under test.
2. **Hash-chained audit log** (`audit_log.jsonl`): every PC→tag action records operator identity,
   timestamp, action and redacted detail, chained by SHA-256 and verifiable/exportable.
   Long hex secrets (keys) are redacted before logging.
3. **No key-recovery, no brute force, no cloning paths:** there is intentionally no code that
   recovers MIFARE Classic keys, extracts secure-element keys, or clones protected sectors/files
   without the legitimate key. `AUTHENTICATE` only ever tries the key the operator typed.
4. **Irreversible-action guards:** tag locking requires a confirmation token and a dialog;
   writes are bounds-checked (simulator) and header pages are flagged in the UI.
5. **Link hygiene:** USB bridge binds phone-loopback only (ADB tunnel); Bluetooth relies on OS
   pairing. Production master keys belong in an HSM/KMS — the app holds no key store of its own.

## What "military / government grade" actually requires (and this app does not fake)
High-assurance NFC (e.g. eID, access, payment) derives security from:
- certified secure elements (Common Criteria EAL) whose keys never leave the chip,
- issuer PKI and GlobalPlatform secure channels (SCP03) terminated in an HSM/SAM,
- diversified per-card keys, transaction CMACs, SUN/SDM freshness — all *provisioned by the issuer*,
- certified personalisation facilities and audited key ceremonies.

A phone app — including this one — can **transport APDUs and calculate CMACs with keys you are
authorised to use in the lab**. It cannot manufacture issuer trust, and any tool claiming to
"bypass" those systems should be treated as fraud. If your startup sells secure-NFC testing,
sell the auditable provisioning/risk workflow here, plus (for high assurance) a certified
personalisation partner and HSM-backed key management.

## Virtual smart cards & relay (v0.2 additions)
- The vendored upstream `virtualsmartcard` emulator runs **test cards only** (default test PIN `1234`
  is printed in logs by upstream — never deploy these values). Its SAM crypto operates on keys
  generated inside the emulator for lab testing.
- Upstream `ePass`/`nPA` identity-document applets and the `RelayMiddleman` APDU-modification hook
  are **not shipped** in this product (see `third_party/vsmartcard/UPSTREAM_NOTICE.md`): one is
  document-forgery-capable personalisation, the other is a man-in-the-middle hook. Our phone relay
  is transparent pass-through only, and every APDU is audit-logged by the calling code.
- The virtual-card TCP server binds `127.0.0.1` by default. Do not expose it on a LAN without
  adding authentication/encryption — whoever can reach it can use the test card.

## Operator rules
- Test locks/password policy on the simulator or sacrificial tags first — lock bits are one-time.
- Never deploy factory/default keys (the risk analyzer flags the well-known ones); generate per-tag
  diversified keys from your master key in your HSM/KMS.
- Keep the audit log with the job file; export it for customer acceptance testing.
- MIFARE Classic (Crypto1) is legacy: acceptable for teaching/legacy maintenance, not for new
  secure deployments — recommend DESFire EV3 or NTAG424 DNA with AES and SUN/SDM where freshness matters.
