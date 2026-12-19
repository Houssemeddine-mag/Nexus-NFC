"""Connection-failure friendliness tests (the WinError 10061 screenshot regression).
Run: python tests/test_connection_friendly.py   (from pc-app/)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.friendly_errors import explain_error


class TestFriendlyErrors(unittest.TestCase):
    def test_connection_refused_10061_is_friendly(self):
        e = ConnectionRefusedError(10061, "No connection could be made", "127.0.0.1")
        d = explain_error(e, "connecting")
        self.assertIn("phone bridge", d["title"].lower())
        self.assertNotIn("WinError", d["title"])              # never a raw OS popup headline
        self.assertTrue(d["fixes"])
        self.assertIn("Start USB bridge", " ".join(d["fixes"]))
        self.assertIn("NFC Nexus Bridge", d["french"])        # FR hint for FR-locale Windows

    def test_timeout_friendly(self):
        d = explain_error(TimeoutError("timed out"), "connecting")
        self.assertIn("Retry", " ".join(d["fixes"]))

    def test_generic_error_still_friendly(self):
        d = explain_error(ValueError("something odd"), "reading")
        self.assertTrue(d["title"].startswith("⚠️"))
        self.assertTrue(d["fixes"])

    def test_technical_detail_preserved_for_log(self):
        d = explain_error(ConnectionRefusedError(10061, "refused"), "connecting")
        self.assertIn("10061", d["technical"])


class TestTransportLabels(unittest.TestCase):
    def test_friendly_labels_dispatch(self):
        sys.path.insert(0, os.path.dirname(__file__))
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "nexus_main", os.path.join(os.path.dirname(__file__), "..", "main.py"))
        mod = importlib.util.module_from_spec(spec)
        # module-level code only defines functions/constants (GUI starts under __main__)
        spec.loader.exec_module(mod)

        sim = mod.make_transport("🎓 Practice — no phone needed", "")
        self.assertEqual(sim.kind, "simulator")

        usb = mod.make_transport("📱 My phone — USB cable", "")
        self.assertEqual(usb.kind, "tcp-usb-adb")

        phone_sim = mod.make_transport("🧪 Practice phone — simulated USB", "")
        try:
            r = phone_sim.connect(retries=3, delay=0.2)
            self.assertTrue(r.get("pong"))
        finally:
            phone_sim.disconnect()
            srv = getattr(phone_sim, "_mock_phone_server", None)
            if srv:
                srv.stop()

    def test_is_practice_kind(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "nexus_main2", os.path.join(os.path.dirname(__file__), "..", "main.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(mod.is_practice_kind("🎓 Practice — no phone needed"))
        self.assertFalse(mod.is_practice_kind("📱 My phone — USB cable"))
        self.assertFalse(mod.is_practice_kind("🧪 Practice phone — simulated USB"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
