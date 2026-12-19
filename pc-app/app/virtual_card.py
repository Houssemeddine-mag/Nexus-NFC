"""
Our own NFC-side applets for the simulator (written for NFC Nexus Lab).

The virtual*smart*card subsystem has two halves:
  1. Upstream GPLv3 ISO7816 emulator  -> app/vsmartcard_adapter.py (third_party/vsmartcard)
  2. NFC applets below (this file): Type-4 NDEF applet, a workflow-level DESFire-style
     applet, and a FeliCa-style framing applet. These model *tag/card behaviour for
     provisioning-workflow testing*. Where a real card uses issuer cryptography we either
     (a) use a clearly-labelled SIMPLIFIED formula that only works against this simulator,
     or (b) refuse and point at the Security Lab calculators that work with real keys.
     Nothing here recovers keys, clones protected data, or bypasses authentication.
"""
from __future__ import annotations

import os

from . import protocols


def _sw(b: int, b2: int) -> bytes:
    return bytes([b, b2])


class Type4NdefApplet:
    """NFC Forum Type 4 Tag application (AID D2760000850101), ISO7816-4 files.

    Files: CC (E103) capability container, NDEF file (E104) = 2-byte NLEN + NDEF.
    Supports SELECT (app/file), READ BINARY, UPDATE BINARY. State is per-instance.
    """
    AID = bytes.fromhex("D2760000850101")
    CC_FID = 0xE103
    NDEF_FID = 0xE104

    def __init__(self, ndef: bytes = b"", max_ndef: int = 1024):
        self.max_ndef = max_ndef
        self.cc = bytes.fromhex("000F20003B00340406E104") + bytes([max_ndef >> 8, max_ndef & 0xFF]) + bytes.fromhex("00")
        self.set_ndef(ndef)
        self.selected_file: int | None = None
        self.app_selected = False

    def set_ndef(self, ndef: bytes) -> None:
        self.ndef_file = len(ndef).to_bytes(2, "big") + ndef

    def get_ndef(self) -> bytes:
        ln = int.from_bytes(self.ndef_file[:2], "big")
        return self.ndef_file[2:2 + ln]

    def _file_bytes(self) -> bytes | None:
        if self.selected_file == self.CC_FID:
            return self.cc
        if self.selected_file == self.NDEF_FID:
            return self.ndef_file
        return None

    def execute(self, apdu: bytes) -> bytes:
        if len(apdu) < 4:
            return _sw(0x67, 0x00)
        cla, ins, p1, p2 = apdu[0], apdu[1], apdu[2], apdu[3]
        data = apdu[5:5 + apdu[4]] if len(apdu) > 4 and apdu[4] != 0 else b""
        le = apdu[-1] if len(apdu) > 4 and len(apdu) == 5 + apdu[4] + 1 else None
        if ins == 0xA4:  # SELECT
            if p1 == 0x04:  # by AID
                if data == self.AID:
                    self.app_selected = True
                    self.selected_file = None
                    # FCI for the NDEF app (minimal, T=CL style): 6F10 <84 08 AID> <A5 04 9F6D0102> 9000
                    return bytes.fromhex("6F108408A0000000031010A5049F6D01029000")
                return _sw(0x6A, 0x82)
            if p1 == 0x00 and len(data) == 2:  # by FID
                fid = int.from_bytes(data, "big")
                if fid in (self.CC_FID, self.NDEF_FID) and self.app_selected:
                    self.selected_file = fid
                    return _sw(0x90, 0x00)
                return _sw(0x6A, 0x82)
            return _sw(0x6A, 0x86)
        if ins == 0xB0:  # READ BINARY (offset in P1<<8|P2, SFI form not used here)
            content = self._file_bytes()
            if content is None:
                return _sw(0x69, 0x86)
            offset = (p1 << 8) | p2
            if offset >= len(content):
                return _sw(0x6B, 0x00)
            count = 256 if (le in (0, None)) else le
            return content[offset:offset + count] + _sw(0x90, 0x00)
        if ins == 0xD6:  # UPDATE BINARY
            if self.selected_file != self.NDEF_FID:
                return _sw(0x69, 0x86)
            offset = (p1 << 8) | p2
            buf = bytearray(self.ndef_file)
            end = offset + len(data)
            if end > len(buf):
                buf.extend(b"\x00" * (end - len(buf)))
            buf[offset:end] = data
            self.ndef_file = bytes(buf[:2 + self.max_ndef])
            return _sw(0x90, 0x00)
        return _sw(0x6D, 0x00)


class DesfireSimApplet:
    """Workflow-level DESFire-style applet for simulator tags.

    Native-command shape with a SIMPLIFIED auth formula (documented divergence):
      SELECT APPLICATION (5A)        -> 9100
      GET VERSION      (60)          -> version bytes + 91AF (more data) then 00C0-style drain via GET VERSION again -> 9100
      AUTHENTICATE     (AA keyno)    -> AF + 16B challenge
      AUTHENTICATE     (AF response) -> expects AES-CMAC(sim_key, challenge)[:16];
                                        sim_key defaults to all-zero (simulator only!).
    Real DESFire EV2/EV3 uses AES mutual authentication derived from your issuer keys —
    use Security Lab diversification + a PC/SC reader/phone IsoDep path for real cards.
    """
    SIM_KEY_HEX = "00" * 16

    def __init__(self):
        self.selected_app: bytes | None = None
        self.challenge: bytes | None = None
        self.authenticated = False
        self._version_pending = False

    def execute(self, apdu: bytes) -> bytes:
        if len(apdu) < 2:
            return _sw(0x91, 0x00)
        ins = apdu[1]
        data = apdu[5:5 + apdu[4]] if len(apdu) > 4 and apdu[4] != 0 else b""
        if ins == 0x5A:  # SelectApplication
            self.selected_app = data[:3] if len(data) >= 3 else b"\x00\x00\x00"
            self.authenticated = False
            return bytes([0x91, 0x00])
        if ins == 0x60:  # GetVersion
            if not self._version_pending:
                self._version_pending = True
                version = bytes.fromhex("20") + b"\x02\x01" + b"NexusSimLab"[:3].ljust(3, b"\x00")
                return version + bytes([0x91, 0xAF])
            self._version_pending = False
            return bytes.fromhex("010405060708") + bytes([0x91, 0x00])
        if ins == 0xAA:  # AuthenticateISO / Authenticate
            self.challenge = os.urandom(16)
            return b"\xaf" + self.challenge
        if ins == 0xAF:  # Authenticate response (SIMPLIFIED formula, see docstring)
            if self.challenge is None:
                return bytes([0x91, 0xAE])
            try:
                from .security_lab import aes_cmac_hex
                expected = aes_cmac_hex(self.SIM_KEY_HEX, self.challenge.hex())
                ok = data.hex().upper() == expected[:len(data.hex())]
            except Exception:
                ok = False
            self.challenge = None
            self.authenticated = ok
            return bytes([0x91, 0x00 if ok else 0xAE])
        if ins == 0xA4:  # ISO7816 SELECT wrapper (90A4...)
            self.selected_app = data[:3] if data else b"\x00\x00\x00"
            return _sw(0x90, 0x00)
        return bytes([0x91, 0x0C])  # command not supported (sim)


def felica_crc16(data: bytes) -> bytes:
    """FeliCa CRC16 (x^16+x^12+x^5+1, init 0, reflected low-byte first on wire)."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


class FelicaSimApplet:
    """Minimal FeliCa framing for the simulator: Polling (00) + Read/Write Without Encryption (06/08)."""

    def __init__(self, idm: bytes, memory: bytearray):
        self.idm = idm
        self.memory = memory  # 16 blocks x 16B behaviour over the flat sim memory

    def _frame(self, body: bytes) -> bytes:
        framed = bytes([len(body) + 2]) + body
        return framed + felica_crc16(framed)

    def execute(self, frame: bytes) -> bytes:
        if len(frame) < 3:
            return b""
        cmd = frame[1]
        if cmd == 0x00:  # Polling -> response 01 + IDm + PMm + ReqData
            pmm = bytes.fromhex("01FE000000000000")
            return self._frame(b"\x01" + self.idm + pmm + b"\x00")
        if cmd in (0x06, 0x08):  # Read/Write Without Encryption
            try:
                nblocks = frame[9] if len(frame) > 9 else 0
                block_no = frame[11] if len(frame) > 11 else 0
            except IndexError:
                nblocks, block_no = 0, 0
            if cmd == 0x06:
                off = (block_no % 16) * 16
                data = bytes(self.memory[off:off + 16])
                return self._frame(b"\x07" + self.idm + b"\x00" + bytes([nblocks]) + data)
            return self._frame(b"\x09" + self.idm + b"\x00")
        return self._frame(b"\xff" + self.idm + b"\x01\xff")
