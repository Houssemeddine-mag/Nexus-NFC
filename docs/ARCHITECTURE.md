# Architecture

```
┌──────────────────────── Windows PC ────────────────────────┐
│ NFC Nexus Lab (Python/tkinter, onefile .exe via PyInstaller)│
│  Inspector · Hex/Memory · NDEF Composer · APDU/15693 Console│
│  Security Lab (auth-gated) · Audit Logs (hash-chained)      │
│  protocols.py (NDEF/APDU/detection) · security_lab.py (CMAC)│
└───────────────┬───────────────────────────┬────────────────┘
        JSON-lines│  same protocol on         │ (roadmap: PC/SC,
        ┌─────────▼──────────┐        ┌───────▼────────────────┐
        │ SimulatorTransport │        │ UsbAdbTcp │ BtSpp │ Ble │
        │ (virtual tags)     │        └───────┬────────────────┘
        └────────────────────┘                │
                                   ┌──────────▼───────────────┐
                                   │ Android companion (Kotlin)│
                                   │ BridgeServer (TCP/SPP)    │
                                   │ NfcDispatcher: NfcA,      │
                                   │  IsoDep, NfcV, NfcF,      │
                                   │  MifareClassic/Ultralight │
                                   └──────────┬───────────────┘
                                              │ 13.56 MHz
                                     ┌────────▼─────────┐
                                     │ Tag / card under │
                                     │ test (yours/lab) │
                                     └──────────────────┘
```

Design decisions:
- **One JSON-lines protocol for every transport** (`docs/PROTOCOL.md`). Adding a PC/SC or
  Proxmark transport later means implementing `send(cmd)->dict`, nothing in the UI changes.
- **Simulator is a first-class transport**, not a mock hidden in tests — operators train and
  rehearse destructive ops (format/lock) against virtual NTAG/Classic/DESFire/15693/FeliCa tags.
- **PC enriches, phone executes:** the phone returns raw facts (UID/SAK/ATQA/techs, APDU
  responses); family detection, NDEF decode and risk analysis live in one auditable PC codebase.
- **Stdlib-first PC app:** GUI + simulator + NDEF/APDU run anywhere Python 3.10+ runs.
  `pyserial`/`bleak`/`cryptography` only unlock live BT/BLE/AES.
