"""
NFC Nexus Lab - desktop workbench (the phone is the NFC reader).

Windows: python main.py        (or double-click NFCNexusLab.bat)
Smoke:   python main.py --demo (no window; used by the installer and tests)

The interface lives in app/ui/. This module keeps the small, transport-facing API
used by the tests and by the headless demo.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import __version__
from app.audit import AuditLog
from app.bridge import adb_reverse_setup, list_serial_ports
from app.simulator import SimulatorTransport
from app.ui.content import STANDARDS_TEXT

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIT_PATH = os.path.join(HERE, "audit_log.jsonl")

SIMPLE_TRANSPORTS = ["🎓 Practice — no phone needed", "📱 My phone — USB cable",
                     "📱 My phone — Bluetooth", "🧪 Practice phone — simulated USB"]
EXPERT_TRANSPORTS_EXTRA = ["Bluetooth LE (phone, GATT)",
                           "VirtualSmartcard upstream (iso7816/cryptoflex in target)"]


def is_practice_kind(kind: str) -> bool:
    return ("no phone needed" in kind) or kind.startswith("Simulator")


def make_transport(kind: str, target: str = ""):
    """Build a transport matching the chosen connection kind."""
    if "simulated USB" in kind or kind.startswith("Phone simulator"):
        from app.bridge import TcpTransport
        from app.phone_simulator import MockPhoneServer
        srv = MockPhoneServer(port=8765)
        srv.start()  # falls back to a free port if 8765 is busy
        t = TcpTransport(port=srv.port)
        t._mock_phone_server = srv
        return t
    if kind.startswith("VirtualSmartcard"):
        from app.vsmartcard_adapter import UpstreamVirtualTransport
        return UpstreamVirtualTransport(target.strip() or "iso7816")
    if is_practice_kind(kind):
        return SimulatorTransport()
    if "USB cable" in kind or kind.startswith("USB"):
        msg = adb_reverse_setup()
        print(msg)
        from app.bridge import TcpTransport
        return TcpTransport(host=os.environ.get("NFC_NEXUS_PHONE_HOST", "127.0.0.1"))
    if "Bluetooth LE" in kind:
        from app.bridge import BleTransport
        if not target.strip():
            raise ValueError("Enter the phone BLE address (MAC) from the companion app.")
        return BleTransport(target.strip())
    if "Bluetooth" in kind:
        from app.bridge import SerialTransport
        port = target.strip() or (list_serial_ports()[0] if list_serial_ports() else "COM3")
        return SerialTransport(port)
    raise ValueError(f"Unknown connection type: {kind}")


def run_demo() -> int:
    print("=== NFC Nexus Lab headless demo (Simulator) ===")
    audit = AuditLog(path=None, operator="demo-operator")
    tr = SimulatorTransport()

    def op(cmd, label):
        r = tr.send(cmd)
        audit.append(label, json.dumps(cmd)[:300])
        print(f"\n[{label}] -> ok={r.get('ok')} {str(r)[:500]}")
        return r

    op({"op": "PING"}, "PING")
    for idx, name in [(0, "NTAG213"), (2, "MIFARE Classic 1K"), (4, "DESFire EV2")]:
        tr.send({"op": "SET_SIM_TAG", "index": idx})
        info = op({"op": "POLL_TAG"}, f"POLL {name}")
        tag = info.get("tag", {})
        print(f"  detected: family={tag.get('family')} model={tag.get('model_guess')} "
              f"UID={tag.get('uid')} SAK={tag.get('sak')} ATQA={tag.get('atqa')}")
    tr.send({"op": "SET_SIM_TAG", "index": 0})
    from app import protocols
    ndef = protocols.encode_ndef([
        protocols.encode_text_record("Nexus startup demo"),
        protocols.encode_uri_record("https://example.com/lab")])
    op({"op": "WRITE_NDEF", "ndef_hex": ndef.hex().upper()}, "WRITE_NDEF (Text+URI)")
    info = op({"op": "POLL_TAG"}, "POLL after write")
    for rec in info.get("tag", {}).get("ndef_records", []):
        print("  NDEF record:", rec.get("type_text"), rec.get("decoded"))
    op({"op": "READ_MEMORY", "offset": 16, "length": 64}, "READ_MEMORY user area")
    op({"op": "APDU", "apdu_hex": "00A4040007D2760000850101"}, "APDU SELECT NDEF app")
    try:
        from app.security_lab import diversify_key, crypto_available
        if crypto_available():
            print("\n[Security Lab] diversification (your master key, demo value):")
            print(diversify_key("00112233445566778899AABBCCDDEEFF", "04A1B2C3D4E5F6", "000000", 0))
        else:
            print("\n[Security Lab] 'cryptography' package not installed - AES ops skipped (see requirements.txt).")
    except Exception as e:
        print("Security Lab demo note:", e)
    tr.send({"op": "SET_SIM_TAG", "index": 4})
    op({"op": "APDU", "apdu_hex": "00A4040007D2760000850101"}, "APDU SELECT Type4 NDEF app")
    op({"op": "APDU", "apdu_hex": "00A4000C02E104"}, "APDU SELECT NDEF file E104")
    op({"op": "APDU", "apdu_hex": "00B0000000"}, "APDU READ NDEF file")
    try:
        from app.vsmartcard_adapter import UpstreamVirtualCard
        vc = UpstreamVirtualCard("iso7816")
        print(f"\n[VirtualSmartcard upstream] ATR={vc.get_atr().hex().upper()}")
        for a in ["00A40000023F00", "00C0000006", "00200001043132333400"]:
            r = vc.execute(a)
            print(f"  {a} -> {r['response_hex']}")
            audit.append("VC_APDU_DEMO", f"{a} -> {r['response_hex']}")
    except Exception as e:
        print(f"\n[VirtualSmartcard upstream] skipped: {e}")
    ok, msg = audit.verify()
    print(f"\nAudit chain: {msg} (ok={ok})")
    print("=== demo complete ===")
    return 0 if ok else 1


def run_gui():
    from app.ui import launch
    launch(make_transport=make_transport, is_practice_kind=is_practice_kind,
           audit_path=AUDIT_PATH, version=__version__)


def main() -> int:
    parser = argparse.ArgumentParser(description="NFC Nexus Lab")
    parser.add_argument("--demo", action="store_true", help="run a headless simulator demo")
    args = parser.parse_args()
    if args.demo:
        return run_demo()
    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
