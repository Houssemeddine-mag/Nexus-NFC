"""
Mock Android phone bridge server — speaks the *exact* Kotlin BridgeServer protocol
over TCP, backed by the simulator tags. Purpose:
  1. Prove the PC->phone data path (TcpTransport + enrichment + friendly GUI logic)
     end-to-end with zero hardware (scripts/test_phone_bridge.py, tests).
  2. Let users practise the USB phone flow ("Practice phone" transport) before
     connecting a real phone.

Response shapes intentionally mirror BridgeServer.kt: sak is an int (or null),
ndef_hex is a hex string, GET_DEVICE_INFO carries model/manufacturer/android.
"""
from __future__ import annotations

import json
import socketserver
import threading

from .simulator import SimulatorTransport


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        sim: SimulatorTransport = self.server.sim  # type: ignore[attr-defined]
        for raw in self.rfile:
            if not raw.strip():
                continue
            try:
                cmd = json.loads(raw.decode())
            except Exception:
                self.wfile.write(b'{"ok":false,"error":"bad json"}\n'); continue
            resp = self._dispatch(sim, cmd)
            self.wfile.write((json.dumps(resp) + "\n").encode())

    @staticmethod
    def _dispatch(sim: SimulatorTransport, cmd: dict) -> dict:
        op = str(cmd.get("op") or "").upper()
        if op == "PING":
            return {"ok": True, "pong": True, "device": "Android phone (NFC Nexus Bridge) (simulated)",
                    "transport": "phone-bridge"}
        if op == "GET_DEVICE_INFO":
            return {"ok": True, "device": {
                "name": "Pixel-sim (simulated phone)", "manufacturer": "MockCorp (simulated)",
                "android": "14 (simulated)", "nfc_available": True, "nfc_enabled": True,
                "note": "Simulated phone for practising the USB flow. Real phones report their own model/Android here."}}
        if op == "POLL_TAG":
            r = sim.send({"op": "POLL_TAG"})
            if not r.get("ok"):
                return r
            t = r.get("tag", {})
            def _int_or_none(v):
                try:
                    return int(v, 16) if isinstance(v, str) else v
                except Exception:
                    return None
            # Phone-shaped raw tag: no family/model fields — PC must enrich (protocols.enrich_tag_info).
            return {"ok": True, "tag": {
                "uid": t.get("uid", ""), "android_techs": t.get("android_techs", []),
                "sak": _int_or_none(t.get("sak")), "atqa": t.get("atqa", ""), "ats": t.get("ats", ""),
                "ndef_hex": t.get("ndef_hex", "")}}
        # Everything else delegates to the simulator tag engine unchanged.
        return sim.send(cmd)


class MockPhoneServer:
    """Threaded TCP server on 127.0.0.1:<port> (0 = ephemeral)."""
    def __init__(self, port: int = 8765, sim: SimulatorTransport | None = None):
        self.sim = sim or SimulatorTransport()
        self.port = port
        self._server: socketserver.ThreadingTCPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        class S(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True
        try:
            self._server = S(("127.0.0.1", self.port), _Handler)
        except OSError:
            # 8765 already taken (e.g. an earlier practice server, or a real phone tunnel):
            # fall back to a free ephemeral port — caller must connect to self.port.
            self.port = 0
            self._server = S(("127.0.0.1", 0), _Handler)
        self._server.sim = self.sim  # type: ignore[attr-defined]
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        try:
            if self._server:
                self._server.shutdown(); self._server.server_close()
        except Exception:
            pass

    # convenience for tests2scripts: cycle the simulated tag in the phone's field
    def cycle_tag(self):
        return self.sim.cycle_tag()
