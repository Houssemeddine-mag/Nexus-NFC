"""Phone-bridge transfer tests: PC TcpTransport <-> mock Android phone (exact companion protocol).
Run: python tests/test_phone_bridge.py   (from pc-app/)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import protocols
from app.bridge import TcpTransport
from app.phone_simulator import MockPhoneServer


class TestPhoneBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MockPhoneServer(port=0)
        cls.port = cls.server.start()
        cls.t = TcpTransport(host="127.0.0.1", port=cls.port, timeout=10)
        cls.t.connect()

    @classmethod
    def tearDownClass(cls):
        cls.t.disconnect()
        cls.server.stop()

    def test_ping_and_device_info_transferred(self):
        info = self.t.send({"op": "GET_DEVICE_INFO"})
        self.assertTrue(info["ok"])
        dev = info["device"]
        self.assertIn("name", dev)
        self.assertTrue(dev.get("nfc_available"))

    def test_poll_raw_shape_then_pc_enrichment(self):
        raw = self.t.send({"op": "POLL_TAG"})["tag"]
        # phone shape: no family field, int SAK
        self.assertNotIn("family", raw)
        self.assertIsInstance(raw.get("sak"), int)
        tag = protocols.enrich_tag_info(raw)
        self.assertIn("Type 2", tag["family"])
        self.assertTrue(tag["ndef_records"])  # content transferred + parsed on PC

    def test_write_ndef_via_phone_and_read_back(self):
        ndef = protocols.encode_ndef([protocols.encode_text_record("via phone bridge")])
        w = self.t.send({"op": "WRITE_NDEF", "ndef_hex": ndef.hex().upper()})
        self.assertTrue(w["ok"], w)
        raw2 = self.t.send({"op": "POLL_TAG"})["tag"]
        self.assertEqual(bytes.fromhex(raw2["ndef_hex"]), ndef)


if __name__ == "__main__":
    unittest.main(verbosity=2)
