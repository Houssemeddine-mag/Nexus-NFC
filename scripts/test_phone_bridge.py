#!/usr/bin/env python3
"""
Prove the phone->PC transfer path end-to-end WITHOUT a physical phone:
starts the mock phone bridge (exact Android companion protocol over TCP),
then uses the real PC TcpTransport (the 'USB via ADB' code path) to:
  PING -> GET_DEVICE_INFO -> POLL_TAG (raw phone shape) -> PC enriches it
  -> WRITE_NDEF -> read back -> verify content arrived on the 'phone tag'.

Run:  python scripts/test_phone_bridge.py     (exit 0 = PASS)
With a real phone: connect USB, `adb reverse tcp:8765 tcp:8765`, start the
companion bridge, then run Phone Doctor:  python pc-app/app/phone_doctor.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pc-app"))

from app.bridge import TcpTransport
from app.phone_simulator import MockPhoneServer
from app import protocols


def main() -> int:
    server = MockPhoneServer(port=0)
    port = server.start()
    print(f"📱 Mock phone bridge listening on 127.0.0.1:{port} (same protocol as the Android companion)")
    t = TcpTransport(host="127.0.0.1", port=port, timeout=10)
    try:
        pong = t.connect()
        print("PING ->", pong)
        info = t.send({"op": "GET_DEVICE_INFO"})
        print("GET_DEVICE_INFO ->", info.get("device"))

        poll = t.send({"op": "POLL_TAG"})
        raw = poll.get("tag", {})
        print("POLL_TAG (raw phone shape) ->", raw)
        assert raw.get("uid"), "phone returned no UID"

        tag = protocols.enrich_tag_info(raw)   # <-- the PC-side enrichment the GUI now always applies
        print(f"ENRICHED -> family={tag.get('family')} model={tag.get('model_guess')} "
              f"standard={tag.get('standard')} sak={tag.get('sak')} records={tag.get('ndef_records')}")
        assert tag.get("family") and "Type 2" in tag["family"]
        assert tag.get("ndef_records"), "PC did not receive/parse the phone tag's NDEF content"

        ndef = protocols.encode_ndef([protocols.encode_text_record("hello from phone path test"),
                                      protocols.encode_uri_record("https://example.com/phone")])
        w = t.send({"op": "WRITE_NDEF", "ndef_hex": ndef.hex().upper()})
        print("WRITE_NDEF ->", w)
        assert w.get("ok"), w

        poll2 = t.send({"op": "POLL_TAG"})
        tag2 = protocols.enrich_tag_info(poll2.get("tag", {}))
        got = bytes.fromhex(tag2.get("ndef_hex") or "")
        texts = [r.get("decoded", {}).get("text") for r in tag2.get("ndef_records", [])]
        uris = [r.get("decoded", {}).get("uri") for r in tag2.get("ndef_records", [])]
        print("READ-BACK records ->", tag2.get("ndef_records"))
        assert got == ndef, f"read-back mismatch: {got.hex()} != {ndef.hex()}"
        assert "hello from phone path test" in texts and "https://example.com/phone" in uris

        print("\n✅ PASS — PC app read the phone tag, enriched it, wrote NDEF and verified read-back "
              "through the exact USB/TCP phone-bridge path.")
        return 0
    finally:
        t.disconnect()
        server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
