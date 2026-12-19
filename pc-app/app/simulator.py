"""In-PC Simulator transport: same JSON command protocol as USB/BT phone bridge.

This is what lets you develop/test the whole workbench with zero hardware.
Commands understood by *every* transport (simulator today, phone tomorrow):

  PING | GET_DEVICE_INFO | POLL_TAG | READ_MEMORY {offset,length}
  WRITE_MEMORY {offset,data_hex} | READ_BLOCK {unit} | WRITE_BLOCK {unit,data_hex}
  FORMAT_NDEF {text?} | ERASE | APDU {apdu_hex} | ISO15693 {command_hex}
  AUTHENTICATE {key_hex,unit?/sector?} | SET_NTAG_PASSWORD {pwd_hex,auth0}
  LOCK_TAG {confirm:"LOCK"} | GET_TRACE

All frames are recorded in the trace (like a protocol analyser).
"""
from __future__ import annotations

import time

from . import protocols
from .tag_models import VirtualTag, default_simulator_tags, memory_map_lines
from .virtual_card import DesfireSimApplet, FelicaSimApplet, Type4NdefApplet


class SimulatorTransport:
    name = "Simulator (no hardware)"
    kind = "simulator"

    def __init__(self, tags: list[VirtualTag] | None = None):
        self.tags = tags or default_simulator_tags()
        self.index = 0
        self.trace: list[dict] = []
        self.connected = True
        # Stateful NFC applets (app/virtual_card.py), one set per simulator:
        self._type4 = Type4NdefApplet(protocols.encode_text_record("hello lab"))
        self._desfire = DesfireSimApplet()
        self._felica_by_uid = {t.uid: FelicaSimApplet(t.uid, t.memory) for t in self.tags
                               if "FeliCa" in t.model}

    # -- surface shared with real transports ----------------------------------
    def connect(self) -> dict:
        return self.status()

    def disconnect(self) -> None:
        self.connected = False

    def status(self) -> dict:
        t = self.current()
        return {"ok": True, "transport": self.kind, "device": "Virtual NFC Lab",
                "model": "Simulator", "nfc_available": True, "nfc_enabled": True,
                "current_tag_model": t.model if t else None}

    def current(self) -> VirtualTag:
        return self.tags[self.index]

    def cycle_tag(self) -> VirtualTag:
        self.index = (self.index + 1) % len(self.tags)
        return self.current()

    # -- writable-state model (friendly read-only/password/lock handling) -------
    def _writable_state(self, tag: VirtualTag) -> dict:
        auth0 = tag.keys.get("auth0")
        protected = auth0 is not None and int(auth0) != 0xFF
        flat = tag.unit_bytes == 4
        return {
            "locked": bool(tag.extra.get("locked_sim")),
            "password_protected": protected,
            "auth0": int(auth0) if auth0 is not None else None,
            "authenticated": bool(tag.extra.get("authenticated_sim")),
            "mode_known": flat or bool(tag.sector_bytes),
            "afi": tag.extra.get("afi"),
        }

    def _write_guard(self, tag: VirtualTag, offset: int) -> str | None:
        """Return a friendly refusal message, or None if the write may proceed (simulator rules)."""
        st = self._writable_state(tag)
        if st["locked"]:
            return ("This tag is PERMANENTLY locked (read-only). Its content can be read but never written again. "
                    "Use a different, unlocked tag.")
        if st["password_protected"] and not st["authenticated"] and offset >= 16:
            page = offset // 4
            if st["auth0"] is None or page >= int(st["auth0"]):
                return (f"This tag is password-protected from page {st['auth0']} (PWD_AUTH). Authenticate with the "
                        "tag password first (Memory tab), or remove protection if you know it.")
        return None

    def _log(self, direction: str, payload: dict | str) -> None:
        self.trace.append({"t": round(time.time(), 3), "dir": direction, "data": payload})

    # -- command dispatch ------------------------------------------------------
    def send(self, cmd: dict) -> dict:
        self._log(">> PC", cmd)
        try:
            resp = self._dispatch(cmd)
        except Exception as e:  # simulator must never crash the UI
            resp = {"ok": False, "error": str(e)}
        self._log("<< TAG", resp if len(str(resp)) < 600 else str(resp)[:600] + "…")
        return resp

    def _dispatch(self, cmd: dict) -> dict:
        op = str(cmd.get("op") or cmd.get("command") or "").upper()
        tag = self.current()
        if op == "PING":
            return {"ok": True, "pong": True, **self.status()}
        if op == "GET_DEVICE_INFO":
            return {"ok": True, "device": {"transport": self.kind, "name": "Virtual NFC Lab",
                    "phone_limits": "n/a (simulator)", "simulated_tags": [t.model for t in self.tags]}}
        if op == "SET_SIM_TAG":
            idx = int(cmd.get("index", 0))
            if 0 <= idx < len(self.tags):
                self.index = idx
            return {"ok": True, "current": self.current().model}
        if op == "CYCLE_SIM_TAG":
            t = self.cycle_tag()
            return {"ok": True, "current": t.model}
        if op == "POLL_TAG":
            info = tag.info(protocols)
            info["memory_map"] = memory_map_lines(tag)
            info["extra"] = tag.extra
            info["writable_state"] = self._writable_state(tag)
            ndef = protocols.parse_type2_tlv(bytes(tag.memory)) if tag.unit_bytes == 4 else None
            info["ndef_hex"] = ndef.hex().upper() if ndef else ""
            info["ndef_records"] = []
            if ndef:
                try:
                    info["ndef_records"] = [
                        {k: (v.hex().upper() if isinstance(v, bytes) else v) for k, v in r.items()
                         if k not in ("payload", "type", "id")}
                        for r in protocols.parse_ndef(ndef)]
                except Exception as e:
                    info["ndef_parse_error"] = str(e)
            return {"ok": True, "tag": info}
        if op == "READ_MEMORY":
            off = int(cmd.get("offset", 0)); ln = int(cmd.get("length", 64))
            data = bytes(tag.memory[off:off + ln])
            return {"ok": True, "offset": off, "length": len(data), "data_hex": data.hex().upper()}
        if op == "WRITE_MEMORY":
            off = int(cmd.get("offset", 0)); data = bytes.fromhex(str(cmd.get("data_hex", "")))
            if off + len(data) > len(tag.memory):
                return {"ok": False, "error": "Write beyond tag memory (simulator bounds check)."}
            guard = self._write_guard(tag, off)
            if guard:
                return {"ok": False, "error": guard}
            tag.memory[off:off + len(data)] = data
            return {"ok": True, "written": len(data), "offset": off}
        if op == "READ_BLOCK":
            u = int(cmd.get("unit", cmd.get("block", cmd.get("page", 0))))
            a = u * tag.unit_bytes
            return {"ok": True, "unit": u, "offset": a,
                    "data_hex": bytes(tag.memory[a:a + tag.unit_bytes]).hex().upper()}
        if op == "WRITE_BLOCK":
            u = int(cmd.get("unit", cmd.get("block", cmd.get("page", 0))))
            data = bytes.fromhex(str(cmd.get("data_hex", "")))
            a = u * tag.unit_bytes
            if a + len(data) > len(tag.memory):
                return {"ok": False, "error": "Block beyond tag memory (simulator bounds check)."}
            guard = self._write_guard(tag, a)
            if guard:
                return {"ok": False, "error": guard}
            tag.memory[a:a + len(data)] = data
            return {"ok": True, "written": len(data), "unit": u}
        if op == "FORMAT_NDEF":
            text = str(cmd.get("text", ""))
            if tag.unit_bytes != 4:
                return {"ok": False, "error": f"{tag.model}: flat FORMAT_NDEF only applies to Type 2/5. "
                                               "Use APDU provisioning for application-based tags."}
            guard = self._write_guard(tag, 16)
            if guard:
                return {"ok": False, "error": guard}
            for i in range(16, len(tag.memory)):
                tag.memory[i] = 0x00
            if text:
                tlv = protocols.build_type2_tlv(protocols.encode_text_record(text))
                tag.memory[16:16 + len(tlv)] = tlv
            return {"ok": True, "formatted": True, "note": "User area zeroed; CC/header preserved in sim."}
        if op == "ERASE":
            guard = self._write_guard(tag, 16)
            if guard:
                return {"ok": False, "error": guard}
            for i in range(16, len(tag.memory)):
                tag.memory[i] = 0x00
            return {"ok": True, "erased": True}
        if op == "WRITE_NDEF":
            ndef_hex = str(cmd.get("ndef_hex", ""))
            ndef = bytes.fromhex(ndef_hex)
            if tag.unit_bytes != 4:
                return {"ok": False, "error": "WRITE_NDEF (flat) only for Type 2/5 simulator tags."}
            guard = self._write_guard(tag, 16)
            if guard:
                return {"ok": False, "error": guard}
            tlv = protocols.build_type2_tlv(ndef)
            # zero user area first so old longer messages don't linger
            for i in range(16, len(tag.memory)):
                tag.memory[i] = 0x00
            if 16 + len(tlv) > len(tag.memory):
                return {"ok": False, "error": "NDEF message does not fit simulator tag."}
            tag.memory[16:16 + len(tlv)] = tlv
            return {"ok": True, "ndef_bytes": len(ndef), "tlv_bytes": len(tlv)}
        if op == "APDU":
            return self._apdu(tag, str(cmd.get("apdu_hex", "")))
        if op == "ISO15693":
            return self._iso15693(tag, str(cmd.get("command_hex", "")))
        if op == "AUTHENTICATE":
            return self._authenticate(tag, cmd)
        if op == "SET_NTAG_PASSWORD":
            if "NTAG" not in tag.model and "Ultralight" not in tag.model:
                return {"ok": False, "error": "SET_NTAG_PASSWORD only for NTAG/Ultralight family (sim)."}
            if tag.extra.get("locked_sim"):
                return {"ok": False, "error": "This tag is permanently locked — its password/lock configuration can no longer be changed."}
            pwd = str(cmd.get("pwd_hex", "00000000")).upper()
            tag.keys["ntag_pwd_hex"] = pwd
            tag.keys["auth0"] = int(cmd.get("auth0", 4))
            tag.extra["authenticated_sim"] = False
            protected = tag.keys["auth0"] != 0xFF
            return {"ok": True, "password_protected": protected, "auth0": tag.keys["auth0"],
                    "note": ("Simulator: password protection ON from page "
                             f"{tag.keys['auth0']} (authenticate to write protected pages)."
                             if protected else
                             "Simulator: AUTH0=FF — password protection OFF, tag open for writing "
                             "(reversible state, no permanent lock was set).")}
        if op == "REMOVE_PASSWORD_PROTECTION":
            if "NTAG" not in tag.model and "Ultralight" not in tag.model:
                return {"ok": False, "error": "REMOVE_PASSWORD_PROTECTION is NTAG/Ultralight-only (sim)."}
            if tag.extra.get("locked_sim"):
                return {"ok": False, "error": "Permanently locked tag: password protection cannot be removed (nothing can be changed)."}
            current = str(tag.keys.get("ntag_pwd_hex", "")).upper()
            supplied = str(cmd.get("pwd_hex", "")).upper()
            if current and supplied and current != supplied:
                return {"ok": False, "error": "Wrong password — protection NOT removed. (On a real tag there is no recovery.)"}
            tag.keys["auth0"] = 0xFF
            tag.extra["authenticated_sim"] = False
            return {"ok": True, "password_protected": False,
                    "note": "Password protection removed (AUTH0=FF). Tag is open for writing again. "
                            "This does NOT undo any permanent lock bits."}
        if op == "SET_AFI":
            if "ISO15693" not in tag.model and "ICODE" not in tag.model:
                return {"ok": False, "error": "SET_AFI only applies to ISO15693/Type 5 tags (sim)."}
            if tag.extra.get("locked_sim"):
                return {"ok": False, "error": "Locked tag: AFI can no longer be changed (simulator)."}
            afi = int(cmd.get("afi", 0)) & 0xFF
            tag.extra["afi"] = afi
            return {"ok": True, "afi": afi, "note": f"Simulator AFI set to 0x{afi:02X}."}
        if op in ("LOCK_TAG", "MAKE_READ_ONLY"):
            if str(cmd.get("confirm", "")) != "LOCK":
                return {"ok": False, "error": "LOCK_TAG requires confirm='LOCK' (irreversible on real tags)."}
            tag.extra["locked_sim"] = True
            return {"ok": True, "locked_sim": True,
                    "warning": "SIMULATOR lock set. On real NTAG/UL tags locking is one-time/permanent."}
        if op == "GET_TRACE":
            return {"ok": True, "trace": self.trace[-200:]}
        return {"ok": False, "error": f"Unknown op '{op}'"}

    def _apdu(self, tag: VirtualTag, apdu_hex: str) -> dict:
        raw_hex = "".join(str(apdu_hex).split()).upper()
        # FeliCa frames are not ISO7816 APDUs — route the raw frame to the applet.
        if "FeliCa" in tag.model:
            applet = self._felica_by_uid.get(tag.uid) or FelicaSimApplet(tag.uid, tag.memory)
            resp = applet.execute(bytes.fromhex(raw_hex) if raw_hex else b"")
            return {"ok": True, "response_hex": resp.hex().upper(),
                    "note": "FeliCa simulator applet (app/virtual_card.py). Real FeliCa runs via NfcF on the phone."}
        parsed = protocols.parse_apdu(apdu_hex)
        ins = parsed["ins"]
        # Type-4 NDEF applet: SELECT NDEF app (D2760000850101) or file ops after it.
        if "D2760000850101" in raw_hex or (self._type4.app_selected and ins in ("A4", "B0", "D6")):
            resp = self._type4.execute(bytes.fromhex(parsed["raw_hex"]))
            return {"ok": True, "apdu": parsed, "response_hex": resp.hex().upper(),
                    "note": "NFC Forum Type 4 NDEF applet (simulator). CC=E103, NDEF file=E104."}
        # DESFire native commands (CLA 90): workflow applet, simplified auth (see virtual_card.py).
        if "DESFire" in tag.model and parsed["cla"] == "90":
            resp = self._desfire.execute(bytes.fromhex(parsed["raw_hex"]))
            return {"ok": True, "apdu": parsed, "response_hex": resp.hex().upper(),
                    "note": "DESFire SIM applet: auth formula simplified for workflow testing. "
                            "Real cards: Security Lab diversification + IsoDep/PC-SC with your issuer keys."}
        # Canned, clearly-labelled simulator responses for common lab flows.
        if ins == "A4":   # SELECT
            return {"ok": True, "apdu": parsed, "response_hex": "9000",
                    "note": "SELECT accepted (simulator). Real tag: check 6A82 if app missing."}
        if ins == "B0":   # READ BINARY
            return {"ok": True, "apdu": parsed, "response_hex": bytes(tag.memory[:32]).hex().upper() + "9000",
                    "note": "Simulator returns first 32 memory bytes + 9000."}
        if "DESFire" in tag.model:
            if ins in ("0A", "0C", "A4"):
                return {"ok": True, "apdu": parsed, "response_hex": "AF" + "00" * 16,
                        "note": "DESFire sim: challenge frame stub. Real auth needs your provisioned key/material."}
            return {"ok": True, "apdu": parsed, "response_hex": "9100",
                    "note": "DESFire sim stub frame. Provision via issuer spec on real hardware."}
        if "FeliCa" in tag.model:
            return {"ok": True, "apdu": parsed, "response_hex": "9000",
                    "note": "FeliCa sim stub. Real FeliCa uses service/block commands via NfcF."}
        return {"ok": True, "apdu": parsed, "response_hex": "9000",
                "note": "Simulator APDU accepted. Connect a phone/PC-SC reader for a live tag."}

    def _iso15693(self, tag: VirtualTag, cmd_hex: str) -> dict:
        raw = bytes.fromhex(cmd_hex) if cmd_hex else b""
        if "ISO15693" not in tag.model and "ICODE" not in tag.model:
            return {"ok": False, "error": "Current simulator tag is not ISO15693. Cycle to SLIX."}
        code = raw[1] if len(raw) >= 2 else None
        first = raw[0] if raw else 0
        names = {0x01: "Inventory", 0x20: "Read Single Block", 0x21: "Write Single Block",
                 0x22: "Lock Block", 0x23: "Read Multiple Blocks", 0x24: "Select", 0x2B: "Authenticate (model-dep)"}
        return {"ok": True, "command_code": f"{code:02X}" if code is not None else "-",
                "command_name": names.get(code, "Custom/other"), "flags": f"{first:02X}",
                "response_hex": tag.uid.hex().upper() + "00",
                "note": "Simulator: Inventory returns UID. Real NfcV transceive used on phone."}

    def _authenticate(self, tag: VirtualTag, cmd: dict) -> dict:
        key = str(cmd.get("key_hex", "")).upper()
        # Simulator authenticates against the *simulator's own* demo key only.
        # This models "authenticate with a key you hold" - it is not a recovery attack.
        expected = str(tag.keys.get("sim_sector_key_hex", "")).upper()
        if tag.sector_bytes and expected:
            ok = (key == expected)
            if ok:
                tag.extra["authenticated_sim"] = True
                tag.extra["authenticated_sector_sim"] = cmd.get("sector", 0)
            return {"ok": ok, "authenticated": ok, "sector": cmd.get("sector", 0),
                    "note": "Simulator key check (demo key). A real Classic auth is chipset/driver dependent."}
        if "ntag_pwd_hex" in tag.keys:
            ok = (key == str(tag.keys["ntag_pwd_hex"]).upper())
            if ok:
                tag.extra["authenticated_sim"] = True
            return {"ok": ok, "authenticated": ok,
                    "note": ("NTAG password accepted — writes to protected pages are allowed in this session (simulator)."
                             if ok else
                             "NTAG password rejected. Check the password you set for this tag (simulator). "
                             "On a real tag a forgotten password cannot be recovered.")}
        return {"ok": False, "authenticated": False,
                "note": "No simulator key configured for this tag model. Use Security Lab calculators "
                        "with your issuer key instead."}
