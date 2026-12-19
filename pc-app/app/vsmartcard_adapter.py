"""
Adapter between NFC Nexus Lab and the upstream virtualsmartcard emulator.

OUR code in this file. The emulator itself is upstream GPLv3 code vendored in
third_party/vsmartcard/ (see third_party/vsmartcard/UPSTREAM_NOTICE.md) — or a
user-installed full upstream checkout via $VSMARTCARD_PATH / scripts/fetch_full_vsmartcard.py.

What we use upstream (in-process, no vpcd daemon needed):
  CardGenerator('iso7816'|'cryptoflex') -> (MF filesystem, SAM) -> Iso7816OS.execute(APDU)
That gives a real ISO7816-4 card OS: SELECT/GET RESPONSE chaining, EF/DF filesystem,
VERIFY PIN, internal/external authenticate, PSO sign/decipher, key generation...

What we deliberately do NOT expose: upstream ePass/nPA identity applets and the
RelayMiddleman MitM hooks (not vendored — see UPSTREAM_NOTICE.md).

Two extra services built on top (our code):
  * VirtualCardServer — TCP JSON-lines server exposing a virtual card to other
    lab machines/terminals (the cross-platform equivalent of vicc<->vpcd, minus
    the signed PC/SC driver that Windows requires for OS-level readers).
  * TransparentPhoneRelay — forwards APDUs to a physical card via the phone bridge
    (IsoDep) with NO modification. For cards you own, in your lab, audit-logged by caller.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))


def _ensure_readline_stub() -> None:
    """Upstream CardGenerator does `import readline` / pyreadline3 — absent on some
    Windows Pythons. It is unused by our in-process API, so stub it if missing."""
    try:
        import readline  # noqa: F401
        return
    except Exception:
        pass
    try:
        import pyreadline3  # noqa: F401
        return
    except Exception:
        sys.modules.setdefault("readline", types.ModuleType("readline"))


def upstream_search_paths() -> list[str]:
    paths: list[str] = []
    env = os.environ.get("VSMARTCARD_PATH", "").strip()
    if env:
        paths.append(env)
    paths.append(os.path.join(_REPO_ROOT, "third_party", "vsmartcard"))
    # full-upstream checkout layout (scripts/fetch_full_vsmartcard.py)
    paths.append(os.path.join(_REPO_ROOT, "third_party", "vsmartcard-full",
                              "virtualsmartcard", "src", "vpicc"))
    return [p for p in paths if os.path.isdir(os.path.join(p, "virtualsmartcard"))]


def load_upstream():
    """Import upstream virtualsmartcard package modules or raise with guidance."""
    for p in upstream_search_paths():
        if p not in sys.path:
            sys.path.insert(0, p)
    _ensure_readline_stub()
    try:
        from virtualsmartcard.CardGenerator import CardGenerator  # noqa: F401
        from virtualsmartcard.VirtualSmartcard import Iso7816OS  # noqa: F401
        return True, "upstream virtualsmartcard importable"
    except Exception as e:
        return False, (f"upstream virtualsmartcard not available ({e}). "
                       "Use the vendored copy in third_party/vsmartcard or run "
                       "python scripts/fetch_full_vsmartcard.py (GPLv3 upstream).")


class UpstreamVirtualCard:
    """One upstream-emulated ISO7816 / CryptoFlex card, driven in-process."""

    SUPPORTED_TYPES = ("iso7816", "cryptoflex")

    def __init__(self, card_type: str = "iso7816", pin: str = "1234"):
        if card_type not in self.SUPPORTED_TYPES:
            raise ValueError(f"Unsupported virtual card type '{card_type}'. "
                             f"Supported here: {self.SUPPORTED_TYPES}. (ePass/nPA/relay are "
                             "intentionally not vendored — see UPSTREAM_NOTICE.md.)")
        ok, why = load_upstream()
        if not ok:
            raise RuntimeError(why)
        import logging
        logging.getLogger().setLevel(logging.WARNING)
        from virtualsmartcard.CardGenerator import CardGenerator
        self.card_type = card_type
        self._gen = CardGenerator(card_type)
        mf, sam = self._gen.getCard()
        if card_type == "cryptoflex":
            from virtualsmartcard.cards.cryptoflex import CryptoflexOS
            self._os = CryptoflexOS(mf, sam)
        else:
            from virtualsmartcard.VirtualSmartcard import Iso7816OS
            self._os = Iso7816OS(mf, sam)
        self.pin = pin  # upstream iso7816 default PIN is '1234' (simulator/test card)
        self.powered = True

    # -- SmartcardOS passthrough -------------------------------------------------
    def get_atr(self) -> bytes:
        atr = self._os.getATR()
        return atr if isinstance(atr, bytes) else bytes(atr, "latin1")

    def power_up(self) -> None:
        self._os.powerUp(); self.powered = True

    def power_down(self) -> None:
        self._os.powerDown(); self.powered = False

    def reset(self) -> None:
        self._os.reset(); self.powered = True

    def execute(self, apdu_hex: str) -> dict:
        """Send a C-APDU (hex) to the emulated card; return R-APDU + SW breakdown."""
        raw = bytes.fromhex("".join(str(apdu_hex).split()))
        resp = self._os.execute(raw)
        if isinstance(resp, str):
            resp = resp.encode("latin1")
        sw = resp[-2:].hex().upper() if len(resp) >= 2 else ""
        return {"ok": True, "response_hex": resp.hex().upper(), "sw": sw,
                "data_hex": resp[:-2].hex().upper() if len(resp) > 2 else "",
                "card_type": self.card_type}


class UpstreamVirtualTransport:
    """Same send(cmd)->dict protocol as SimulatorTransport/TcpTransport, backed by
    an upstream virtual card. Lets the whole GUI drive the emulator unchanged."""
    kind = "vsmartcard-upstream"
    name = "VirtualSmartcard upstream (in-process)"

    def __init__(self, card_type: str = "iso7816"):
        self.card: UpstreamVirtualCard | None = None
        self.card_type = card_type
        self.trace: list[dict] = []

    def connect(self) -> dict:
        self.card = UpstreamVirtualCard(self.card_type)
        return self.status()

    def disconnect(self) -> None:
        try:
            if self.card:
                self.card.power_down()
        except Exception:
            pass
        self.card = None

    def status(self) -> dict:
        return {"ok": True, "transport": self.kind, "device": "virtualsmartcard (upstream, GPLv3)",
                "card_type": self.card_type, "atr": self.card.get_atr().hex().upper() if self.card else ""}

    def send(self, cmd: dict) -> dict:
        if self.card is None:
            self.connect()
        op = str(cmd.get("op") or cmd.get("command") or "").upper()
        assert self.card is not None
        try:
            if op == "PING":
                r = self.status(); r["pong"] = True; return r
            if op == "GET_DEVICE_INFO":
                return {"ok": True, "device": {"transport": self.kind, "card_type": self.card_type,
                        "atr": self.card.get_atr().hex().upper()}}
            if op == "POLL_TAG":
                return {"ok": True, "tag": {
                    "uid": "", "sak": "20", "atqa": "", "ats": self.card.get_atr().hex().upper(),
                    "android_techs": ["virtualsmartcard.Iso7816OS"],
                    "family": "Virtual ISO7816 smart card (upstream vsmartcard)",
                    "model_guess": f"virtualsmartcard type={self.card_type}",
                    "standard": "ISO/IEC 7816-4 (incl. SAM crypto ops)",
                    "memory_bytes": 0, "unit_bytes": 0, "units": 0,
                    "security_capabilities": ["PIN VERIFY (upstream default test PIN 1234 - simulator only)",
                                              "INTERNAL/EXTERNAL AUTHENTICATE, PSO SIGN/DECIPHER via upstream SAM"],
                    "notes": "In-process upstream emulator. Use APDU console; see docs/VSMARTCARD.md for vpcd/PC-SC driver path.",
                    "memory_map": ["Upstream MF/DF/EF filesystem (SmartcardFilesystem.py). SELECT by FID/name, READ BINARY/RECORD."],
                    "ndef_records": [], "extra": {"atr": self.card.get_atr().hex().upper(), "upstream": True}}}
            if op == "APDU":
                r = self.card.execute(str(cmd.get("apdu_hex", "")))
                self.trace.append({"cmd": cmd.get("apdu_hex"), "resp": r.get("response_hex")})
                return r
            if op in ("POWER_UP", "POWER_DOWN", "RESET"):
                if op == "POWER_UP":
                    self.card.power_up()
                elif op == "POWER_DOWN":
                    self.card.power_down()
                else:
                    self.card.reset()
                return {"ok": True, "powered": self.card.powered}
            return {"ok": False, "error": f"UpstreamVirtualTransport: unsupported op '{op}' "
                                           "(use APDU console / POLL / POWER ops). "
                                           "For flat-memory tags use the Simulator or phone transport."}
        except Exception as e:
            return {"ok": False, "error": str(e)}


class TransparentPhoneRelay:
    """Transparent APDU relay to a physical card in the phone's field.

    NO middleman modification (unlike upstream RelayMiddleman): bytes in -> bytes out,
    every APDU is returned to the caller for audit logging. Only for cards you own.
    `send_cmd` is any callable(dict)->dict, e.g. TcpTransport.send or SimulatorTransport.send.
    """
    def __init__(self, send_cmd):
        self._send = send_cmd

    def execute(self, apdu_hex: str) -> dict:
        return self._send({"op": "APDU", "apdu_hex": apdu_hex})

    def get_device_info(self) -> dict:
        return self._send({"op": "GET_DEVICE_INFO"})


class VirtualCardServer:
    """TCP JSON-lines server exposing an UpstreamVirtualCard to other lab processes.

    Protocol (one JSON per line):
      {"op":"PING"}                    -> {"ok":true,"pong":true,"atr":...}
      {"op":"APDU","apdu_hex":"..."}   -> {"ok":true,"response_hex":...,"sw":...}
      {"op":"POWER_UP"|"POWER_DOWN"|"RESET"}
    This is the platform-friendly stand-in for vicc<->vpcd: any terminal script can
    use it, and on Windows it avoids needing a signed PC/SC virtual-reader driver.
    For OS-level PC/SC visibility see docs/VSMARTCARD.md (vpcd + BixVReader upstream).
    """
    def __init__(self, card: UpstreamVirtualCard, host: str = "127.0.0.1", port: int = 35964):
        self.card = card
        self.host, self.port = host, port
        self._srv: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> int:
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((self.host, self.port))
        self._srv.listen(8)
        self._srv.settimeout(0.5)
        self.port = self._srv.getsockname()[1]
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop.set()
        try:
            if self._srv:
                self._srv.close()
        except Exception:
            pass
        if self._thread:
            self._thread.join(timeout=2)

    def _serve(self) -> None:
        assert self._srv is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            buf = b""
            f = conn.makefile("rwb", buffering=0)
            try:
                while not self._stop.is_set():
                    line = f.readline()
                    if not line:
                        break
                    try:
                        resp = self._dispatch(json.loads(line.decode()))
                    except Exception as e:
                        resp = {"ok": False, "error": str(e)}
                    f.write((json.dumps(resp) + "\n").encode())
            except OSError:
                pass

    def _dispatch(self, cmd: dict) -> dict:
        op = str(cmd.get("op") or "").upper()
        if op == "PING":
            return {"ok": True, "pong": True, "atr": self.card.get_atr().hex().upper(),
                    "card_type": self.card.card_type}
        if op == "APDU":
            return self.card.execute(str(cmd.get("apdu_hex", "")))
        if op == "POWER_UP":
            self.card.power_up(); return {"ok": True, "powered": True}
        if op == "POWER_DOWN":
            self.card.power_down(); return {"ok": True, "powered": False}
        if op == "RESET":
            self.card.reset(); return {"ok": True, "powered": True}
        return {"ok": False, "error": f"unknown op {op}"}
