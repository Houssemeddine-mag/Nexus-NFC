"""Core logic tests (run: python -m pytest tests/  or  python tests/test_core.py)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import protocols as P
from app.audit import AuditLog
from app.security_lab import analyze_tag_risk, crypto_available, diversify_key, key_findings
from app.simulator import SimulatorTransport


class TestNdef(unittest.TestCase):
    def test_text_roundtrip(self):
        msg = P.encode_ndef([P.encode_text_record("hello lab", "en")])
        recs = P.parse_ndef(msg)
        self.assertEqual(recs[0]["decoded"]["text"], "hello lab")
        self.assertEqual(recs[0]["decoded"]["language"], "en")

    def test_uri_roundtrip(self):
        msg = P.encode_ndef([P.encode_uri_record("https://www.example.com/x")])
        recs = P.parse_ndef(msg)
        self.assertEqual(recs[0]["decoded"]["uri"], "https://www.example.com/x")

    def test_multi_record(self):
        msg = P.encode_ndef([P.encode_text_record("a"), P.encode_uri_record("tel:+213555")])
        recs = P.parse_ndef(msg)
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[1]["decoded"]["uri"], "tel:+213555")

    def test_type2_tlv(self):
        ndef = P.encode_ndef([P.encode_text_record("tlv")])
        mem = bytearray(144)
        mem[16:16 + len(P.build_type2_tlv(ndef))] = P.build_type2_tlv(ndef)
        self.assertEqual(P.parse_type2_tlv(bytes(mem)), ndef)


class TestDetectionAndApdu(unittest.TestCase):
    def test_crc_a_known_empty(self):
        # CRC-A of empty input is the init value little-endian.
        self.assertEqual(P.crc_a(b""), bytes([0x63, 0x63]))

    def test_apdu_parse(self):
        p = P.parse_apdu("00A4040007D2760000850101")
        self.assertEqual((p["cla"], p["ins"], p["lc"]), ("00", "A4", 7))
        self.assertEqual(p["data_hex"], "D2760000850101")

    def test_detect_ntag(self):
        info = P.detect_tag(bytes.fromhex("04A1B2C3D4E5F6"), 0x00, bytes.fromhex("4400"),
                            None, ["android.nfc.tech.NfcA"])
        self.assertIn("Type 2", info["family"])


class TestSimulator(unittest.TestCase):
    def test_poll_write_read_ndef(self):
        tr = SimulatorTransport()
        tag = tr.send({"op": "POLL_TAG"})["tag"]
        self.assertEqual(tag["uid"], "04A1B2C3D4E5F6")
        ndef = P.encode_ndef([P.encode_text_record("written by test")])
        r = tr.send({"op": "WRITE_NDEF", "ndef_hex": ndef.hex().upper()})
        self.assertTrue(r["ok"])
        tag2 = tr.send({"op": "POLL_TAG"})["tag"]
        texts = [rec.get("decoded", {}).get("text") for rec in tag2["ndef_records"]]
        self.assertIn("written by test", texts)

    def test_block_bounds(self):
        tr = SimulatorTransport()
        r = tr.send({"op": "WRITE_BLOCK", "unit": 9999, "data_hex": "AABB"})
        self.assertFalse(r["ok"])

    def test_lock_requires_confirm(self):
        tr = SimulatorTransport()
        self.assertFalse(tr.send({"op": "LOCK_TAG"})["ok"])
        self.assertTrue(tr.send({"op": "LOCK_TAG", "confirm": "LOCK"})["ok"])


class TestAuditAndSecurity(unittest.TestCase):
    def test_audit_chain_and_redaction(self):
        a = AuditLog(path=None)
        a.append("AUTHENTICATE", "key=FFFFFFFFFFFF sector=0")
        ok, _ = a.verify()
        self.assertTrue(ok)
        self.assertIn("REDACTED", a.entries[0]["detail_redacted"])

    def test_weak_key_flag(self):
        f = key_findings("FF" * 16)
        self.assertEqual(f[0]["severity"], "CRITICAL")

    def test_risk_analyzer(self):
        findings = analyze_tag_risk({"family": "MIFARE Classic", "security_capabilities": ["Crypto1"]},
                                     {"key_hex": "FF" * 16, "ndef_writable": True})
        sevs = {f["severity"] for f in findings}
        self.assertIn("HIGH", sevs)
        self.assertIn("CRITICAL", sevs)

    @unittest.skipUnless(crypto_available(), "cryptography not installed")
    def test_diversify_deterministic(self):
        a = diversify_key("00" * 16, "04A1B2C3D4E5F6", "000000", 0)
        b = diversify_key("00" * 16, "04A1B2C3D4E5F6", "000000", 0)
        self.assertEqual(a["derived_key_hex"], b["derived_key_hex"])
        self.assertEqual(len(a["derived_key_hex"]), 32)


if __name__ == "__main__":
    unittest.main(verbosity=2)
