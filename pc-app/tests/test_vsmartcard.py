"""Virtual Smart Card tests: upstream emulator adapter + our NFC applets + TCP server.
Run: python tests/test_vsmartcard.py   (from pc-app/)"""
import json
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import protocols as P
from app.simulator import SimulatorTransport
from app.virtual_card import DesfireSimApplet, FelicaSimApplet, Type4NdefApplet


class TestUpstreamAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.vsmartcard_adapter import load_upstream
        cls.ok, cls.why = load_upstream()
        if not cls.ok:
            raise unittest.SkipTest(cls.why)

    def test_atr_and_select_get_response(self):
        from app.vsmartcard_adapter import UpstreamVirtualCard
        c = UpstreamVirtualCard("iso7816")
        atr = c.get_atr()
        self.assertTrue(atr.hex().upper().startswith("3B"), atr.hex())
        r = c.execute("00A40000023F00")
        self.assertEqual(r["response_hex"], "610C")  # SELECT MF -> more data
        r = c.execute("00C0000006")
        self.assertIn("3F00", r["data_hex"])         # FCI carries MF FID 3F00

    def test_verify_pin_correct_and_wrong(self):
        from app.vsmartcard_adapter import UpstreamVirtualCard
        c = UpstreamVirtualCard("iso7816")
        ok = c.execute("00200001043132333400")       # VERIFY PIN '1234'
        self.assertEqual(ok["sw"], "9000")
        c2 = UpstreamVirtualCard("iso7816")
        bad = c2.execute("00200001043939393900")     # wrong PIN
        self.assertNotEqual(bad["sw"], "9000")

    def test_excluded_types_rejected(self):
        from app.vsmartcard_adapter import UpstreamVirtualCard
        with self.assertRaises(ValueError):
            UpstreamVirtualCard("ePass")   # identity applet intentionally not supported

    def test_transport_and_server(self):
        from app.vsmartcard_adapter import UpstreamVirtualCard, UpstreamVirtualTransport, VirtualCardServer
        t = UpstreamVirtualTransport("iso7816")
        t.connect()
        tag = t.send({"op": "POLL_TAG"})["tag"]
        self.assertIn("vsmartcard", tag["family"].lower())
        self.assertTrue(tag["ats"].startswith("3B"))
        t.disconnect()

        srv = VirtualCardServer(UpstreamVirtualCard("iso7816"), port=0)
        port = srv.start()
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                f = s.makefile("rwb", buffering=0)
                f.write(b'{"op":"PING"}\n')
                self.assertTrue(json.loads(f.readline())["pong"])
                f.write(b'{"op":"APDU","apdu_hex":"00200001043132333400"}\n')
                self.assertEqual(json.loads(f.readline())["response_hex"], "9000")
        finally:
            srv.stop()


class TestNfcApplets(unittest.TestCase):
    def test_type4_ndef_flow(self):
        ap = Type4NdefApplet(P.encode_text_record("applet test"))
        sel = ap.execute(bytes.fromhex("00A4040007D2760000850101"))
        self.assertTrue(sel.hex().upper().endswith("9000"))
        self.assertEqual(ap.execute(bytes.fromhex("00A4000C02E103")).hex(), "9000")
        cc = ap.execute(bytes.fromhex("00B000000F"))
        self.assertTrue(cc.hex().upper().startswith("000F20"))
        self.assertEqual(ap.execute(bytes.fromhex("00A4000C02E104")).hex(), "9000")
        ndef_file = ap.execute(bytes.fromhex("00B0000000"))
        ln = int.from_bytes(ndef_file[:2], "big")
        recs = P.parse_ndef(ndef_file[2:2 + ln])
        self.assertEqual(recs[0]["decoded"]["text"], "applet test")
        # UPDATE BINARY: replace NDEF with a URI record
        new = P.encode_uri_record("https://example.com")
        payload = len(new).to_bytes(2, "big") + new
        apdu = bytes.fromhex("00D60000") + bytes([len(payload)]) + payload
        self.assertEqual(ap.execute(apdu).hex(), "9000")
        self.assertEqual(ap.get_ndef(), new)

    def test_desfire_sim_auth_flow(self):
        from app.security_lab import aes_cmac_hex, crypto_available
        if not crypto_available():
            self.skipTest("cryptography not installed")
        ap = DesfireSimApplet()
        self.assertEqual(ap.execute(bytes.fromhex("905A000003000000")).hex(), "9100")
        ver = ap.execute(bytes.fromhex("9060000000"))
        self.assertTrue(ver.hex().upper().endswith("91AF"))
        ap.execute(bytes.fromhex("9060000000"))  # drain second part
        ch = ap.execute(bytes.fromhex("90AA00000100"))  # Authenticate key 0
        self.assertEqual(ch[0], 0xAF)
        expected = aes_cmac_hex(DesfireSimApplet.SIM_KEY_HEX, ch[1:].hex())
        resp = bytes.fromhex("90AF000010") + bytes.fromhex(expected)
        self.assertEqual(ap.execute(resp).hex(), "9100")
        self.assertTrue(ap.authenticated)

    def test_felica_polling_frame(self):
        fe = FelicaSimApplet(bytes.fromhex("012E3456789ABCDE"), bytearray(256))
        resp = fe.execute(bytes([3, 0x00, 0xFF, 0xFF]))
        self.assertEqual(resp[0], len(resp) - 1)   # length byte covers rest excl. CRC? (len byte = following incl CRC)
        self.assertEqual(resp[1], 0x01)
        self.assertEqual(resp[2:10].hex().upper(), "012E3456789ABCDE")

    def test_simulator_type4_route(self):
        tr = SimulatorTransport()
        tr.send({"op": "SET_SIM_TAG", "index": 4})  # DESFire sim tag
        r = tr.send({"op": "APDU", "apdu_hex": "00A4040007D2760000850101"})
        self.assertTrue(r["ok"] and r["response_hex"].endswith("9000"))
        r = tr.send({"op": "APDU", "apdu_hex": "00A4000C02E104"})
        self.assertEqual(r["response_hex"], "9000")
        r = tr.send({"op": "APDU", "apdu_hex": "00B0000000"})
        self.assertTrue(r["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
