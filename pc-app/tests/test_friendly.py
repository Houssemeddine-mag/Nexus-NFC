"""Friendly-mode tests: knowledge layer, library, writable-state simulator rules.
Run: python tests/test_friendly.py   (from pc-app/)"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import protocols as P
from app.card_library import CardLibrary
from app.knowledge import (TEMPLATES, decode_cc, decode_classic_access_bits,
                           explain_tag, search_glossary, template_record,
                           writable_state_explanation)
from app.simulator import SimulatorTransport
from app.tag_models import ntag213


class TestKnowledge(unittest.TestCase):
    def test_decode_cc_ntag213(self):
        d = decode_cc(bytes.fromhex("E1101200"))
        self.assertTrue(d["valid"])
        self.assertEqual(d["memory_size_bytes_from_cc"], 144)
        self.assertIn("Read/write open", d["access_meaning"])

    def test_classic_transport_trailer(self):
        trailer = bytes.fromhex("FFFFFFFFFFFF" + "FF078069" + "FFFFFFFFFFFF")
        d = decode_classic_access_bits(trailer)
        self.assertTrue(d["valid"])
        self.assertTrue(d["is_transport_configuration"])
        data_block = d["blocks"][0]
        self.assertEqual(data_block["C1C2C3"], "000")
        self.assertEqual(data_block["read_with"], "A|B")

    def test_explain_ntag_plain_words(self):
        tr = SimulatorTransport()
        tag = tr.send({"op": "POLL_TAG"})["tag"]
        mem = bytes(tr.current().memory)
        out = explain_tag(tag, mem)
        self.assertIn("hello lab", out["text"])
        self.assertIn("NXP", out["text"])          # manufacturer in plain words
        self.assertIn("can do", out["text"].lower())
        self.assertIn("no app can do", out["text"].lower())  # honest limits section

    def test_writable_explanations(self):
        locked = writable_state_explanation({"locked": True}, {})
        self.assertEqual(locked["mode"], "permanently_read_only")
        prot = writable_state_explanation({"password_protected": True, "auth0": 4, "authenticated": False}, {})
        self.assertEqual(prot["mode"], "password_protected")
        self.assertFalse(prot["can_write"])
        unknown = writable_state_explanation({}, {})
        self.assertEqual(unknown["mode"], "unknown")

    def test_templates_build_valid_ndef(self):
        for name in TEMPLATES:
            recs = P.parse_ndef(P.encode_ndef([template_record(name)]))
            self.assertEqual(len(recs), 1, name)

    def test_glossary_search(self):
        self.assertIn("Lock bits", search_glossary("lock"))
        self.assertGreater(len(search_glossary("")), 10)


class TestWritableStateSimulator(unittest.TestCase):
    def test_password_protect_auth_unprotect_lock_cycle(self):
        tr = SimulatorTransport()
        ndef = P.encode_text_record("protected write").hex().upper()
        r = tr.send({"op": "SET_NTAG_PASSWORD", "pwd_hex": "A1B2C3D4", "auth0": 4})
        self.assertTrue(r["ok"] and r["password_protected"])
        # write refused while protected + unauthenticated
        self.assertFalse(tr.send({"op": "WRITE_NDEF", "ndef_hex": ndef})["ok"])
        # wrong password refused, right password unlocks this session
        self.assertFalse(tr.send({"op": "AUTHENTICATE", "key_hex": "00000000"})["ok"])
        self.assertTrue(tr.send({"op": "AUTHENTICATE", "key_hex": "A1B2C3D4"})["ok"])
        self.assertTrue(tr.send({"op": "WRITE_NDEF", "ndef_hex": ndef})["ok"])
        # remove protection needs the right password, then open again
        self.assertFalse(tr.send({"op": "REMOVE_PASSWORD_PROTECTION", "pwd_hex": "DEADBEEF"})["ok"])
        self.assertTrue(tr.send({"op": "REMOVE_PASSWORD_PROTECTION", "pwd_hex": "A1B2C3D4"})["ok"])
        state = tr.send({"op": "POLL_TAG"})["tag"]["writable_state"]
        self.assertFalse(state["password_protected"])
        # permanent lock: everything refused after
        self.assertTrue(tr.send({"op": "MAKE_READ_ONLY", "confirm": "LOCK"})["ok"])
        self.assertFalse(tr.send({"op": "WRITE_NDEF", "ndef_hex": ndef})["ok"])
        self.assertFalse(tr.send({"op": "ERASE"})["ok"])
        self.assertFalse(tr.send({"op": "FORMAT_NDEF"})["ok"])
        state = tr.send({"op": "POLL_TAG"})["tag"]["writable_state"]
        self.assertTrue(state["locked"])

    def test_afi_set(self):
        tr = SimulatorTransport()
        tr.send({"op": "SET_SIM_TAG", "index": 3})
        self.assertTrue(tr.send({"op": "SET_AFI", "afi": 7})["ok"])
        self.assertEqual(tr.send({"op": "POLL_TAG"})["tag"]["writable_state"]["afi"], 7)


class TestLibrary(unittest.TestCase):
    def test_save_diff_report_delete(self):
        with tempfile.TemporaryDirectory() as td:
            lib = CardLibrary(os.path.join(td, "lib.json"))
            tag = ntag213()
            from app.tag_models import memory_map_lines  # noqa: F401 (ensure models import clean in lib context)
            protocols_tag = SimulatorTransport().send({"op": "POLL_TAG"})["tag"]
            snap1 = lib.add("Test NTAG", protocols_tag, bytes(tag.memory), notes="lab bench")
            # modify a copy
            mem2 = bytearray(tag.memory)
            mem2[20] ^= 0xFF
            snap2 = lib.add("Test NTAG v2", protocols_tag, bytes(mem2))
            diffs = lib.diff(snap1, snap2)
            self.assertTrue(any("differs" in d for d in diffs))
            report = lib.html_report(snap1)
            self.assertIn("Test NTAG", report)
            self.assertIn("NXP", report)
            self.assertTrue(lib.delete(snap1["id"]))
            self.assertEqual(len(lib.cards), 1)
            # persistence across reload
            lib2 = CardLibrary(os.path.join(td, "lib.json"))
            self.assertEqual(len(lib2.cards), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
