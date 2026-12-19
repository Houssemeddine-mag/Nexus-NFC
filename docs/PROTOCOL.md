# Bridge protocol (PC ↔ phone) — v0.1

One transport, three carriers. The PC app, the Simulator and the Android app all speak the
**same JSON-lines protocol**, so flows developed in the simulator run unchanged on a phone.

## Carriers
| Carrier | PC side | Phone side | Notes |
|---|---|---|---|
| USB | TCP `127.0.0.1:18765` | TCP server on the phone | Requires `adb forward tcp:18765 tcp:18765` (USB debugging). No SDK/driver needed on PC beyond platform-tools. |
| Bluetooth SPP | Serial COM port (pyserial) | RFCOMM server, UUID `B8F61372-3D5B-4E2B-9C1A-4D2E7A91C001` | Windows pairing creates the COM port. |
| Bluetooth LE | `bleak` GATT client | GATT server (follow-up) | Nordic UART: service `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`, write `...0002`, notify `...0003`. Messages are newline-terminated; BLE MTU fragmentation is handled by newline reassembly on both sides. |
| Simulator | in-process | — | `SimulatorTransport` implements every op below against virtual tags. |

## Framing
UTF-8 JSON, one object per line (`\n`-terminated). Requests are objects with an `op` field.
Responses are objects with `ok: true|false` plus op-specific fields or `error`.

## Operations
| op | fields | returns |
|---|---|---|
| `PING` | — | `pong`, device, transport |
| `GET_DEVICE_INFO` | — | device model/Android, NFC availability, chipset caveats |
| `POLL_TAG` | — | `tag{uid, sak, atqa, ats, android_techs}` (PC enriches to family/model/memory-map/NDEF parse) |
| `READ_MEMORY` | `offset`, `length` | `data_hex` (Type 2/5 flat; Classic block slice) |
| `WRITE_BLOCK` | `unit` (page/block), `data_hex` | written count. Bounds-checked in sim; real tag enforces locks/access bits. |
| `WRITE_MEMORY` | `offset`, `data_hex` | simulator/serial path |
| `AUTHENTICATE` | `key_hex` (**operator-supplied**), `sector` | Classic sector auth result / NTAG PWD_AUTH result (sim). Keys are redacted in the PC audit log. |
| `SET_NTAG_PASSWORD` | `pwd_hex`, `auth0` | simulator config update (real NTAG: write config pages via WRITE_BLOCK after PWD_AUTH as your threat model requires) |
| `FORMAT_NDEF` | `text?` | clears user area, optionally writes a Text NDEF TLV (Type 2/5). Application-based tags are provisioned via APDU instead. |
| `WRITE_NDEF` | `ndef_hex` | wraps NDEF in a Type 2 TLV and writes at the user-area offset (simulator/full path) |
| `ERASE` | — | zeroes user area (simulator) |
| `LOCK_TAG` | `confirm:"LOCK"` | sets lock state; **irreversible on real tags** — confirmation token + UI dialog required |
| `APDU` | `apdu_hex` (ISO7816-4 short/extended) | `response_hex` incl. SW1SW2, via IsoDep on phone |
| `ISO15693` | `command_hex` (flags+cmd+params) | `response_hex`, via NfcV transceive on phone |
| `GET_TRACE` | — | frame trace of recent exchanges (simulator) |

## Example session (USB)
```
PC → {"op":"PING"}
←  {"ok":true,"pong":true,"device":"Android phone (NFC Nexus Bridge)"}
PC → {"op":"POLL_TAG"}
←  {"ok":true,"tag":{"uid":"04A1B2C3D4E5F6","sak":0,"atqa":"4400","ats":"","android_techs":["android.nfc.tech.NfcA","android.nfc.tech.Ndef"]}}
PC → {"op":"APDU","apdu_hex":"00A4040007D2760000850101"}
←  {"ok":true,"response_hex":"6F118408A0000000031010A5049F6D016D...9000"}
```

## Security of the link itself
- USB/ADB: loopback + USB cable. Do not expose the phone TCP server on a LAN (bind is loopback by design).
- Bluetooth SPP: rely on OS pairing (encryption). LE: require bonding in production.
- The protocol has **no authentication by design in v0.1** because it never leaves the cable/pairing;
  for a productised lab bridge add a per-session token or restrict to the above carriers only.
