"""Virtual tag models for the built-in Simulator (no hardware needed).

Simulator exists so a startup/lab can develop provisioning flows, test the
PC UI/logs and train operators *before* touching real cards. Real-tag memory
layouts below follow the public vendor/NFC-Forum structures; the simulator
is intentionally faithful for NTAG/Ultralight/Classic flat memory and
approximate (explicitly labelled) for application-based tags (DESFire/FeliCa).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .protocols import build_type2_tlv, encode_text_record


@dataclass
class VirtualTag:
    model: str
    uid: bytes
    sak: int | None
    atqa: bytes | None
    ats: bytes | None
    techs: list[str]
    memory: bytearray
    unit_bytes: int = 4          # page (Type2/15693) or block (Classic)
    sector_bytes: int | None = None  # Classic: 64
    keys: dict = field(default_factory=dict)   # simulator-only stored keys (lab test tags)
    extra: dict = field(default_factory=dict)

    @property
    def units(self) -> int:
        return len(self.memory) // self.unit_bytes if self.unit_bytes else 0

    def info(self, protocols) -> dict:
        d = protocols.detect_tag(self.uid, self.sak, self.atqa, self.ats, self.techs)
        d["model"] = self.model
        d["memory_hex_len"] = len(self.memory)
        return d


def _pad(mem: bytearray, filler: int = 0x00) -> bytearray:
    return mem


def ntag213(uid: bytes = bytes.fromhex("04A1B2C3D4E5F6")) -> VirtualTag:
    """NTAG213: 144 bytes = 45 pages x4. Pages 0-3 config/header, page 4+ user data."""
    mem = bytearray(144)
    mem[0:3] = uid[0:3]
    mem[3] = 0x00                       # BCC0 placeholder
    mem[4:7] = uid[3:6]                 # remaining UID bytes 3..5 (page overlap is approximate in sim; length must stay 144)
    mem[7] = 0x48                       # internal / BCC1 placeholder
    # Capability Container at page 3 in the real layout (bytes 12-15):
    mem[12:16] = bytes.fromhex("E1101200")  # CC: 144-byte tag
    # Default NDEF text "hello lab" stored from byte 16
    tlv = build_type2_tlv(encode_text_record("hello lab"))
    mem[16:16 + len(tlv)] = tlv
    # Config pages (42-44): AUTH0=0xFF (no password), ACCESS=0, lock bytes open
    mem[164 - 20:164 - 20] = b""        # no-op guard
    mem[-12:-8] = bytes.fromhex("00000000")   # locks
    mem[-8:-4] = bytes.fromhex("FF000000")    # AUTH0=FF -> password disabled, ACCESS=PWD_AUTH off
    return VirtualTag(model="NTAG213 (simulator)", uid=uid, sak=0x00,
                      atqa=bytes.fromhex("4400"), ats=None,
                      techs=["android.nfc.tech.NfcA", "android.nfc.tech.Ndef"],
                      memory=mem, unit_bytes=4,
                      keys={"ntag_pwd_hex": "00000000", "auth0": 0xFF},
                      extra={"cc": "E1101200", "type": "Type 2"})


def ultralight(uid: bytes = bytes.fromhex("04DEADBEEF01")) -> VirtualTag:
    mem = bytearray(64)
    mem[0:3] = uid[0:3]; mem[3] = 0x00
    mem[4:7] = uid[3:6]; mem[7] = 0x48
    mem[12:16] = bytes.fromhex("E1100300")  # CC for 64-byte UL
    tlv = build_type2_tlv(encode_text_record("ultralight demo"))
    mem[16:16 + len(tlv)] = tlv
    return VirtualTag(model="MIFARE Ultralight (simulator)", uid=uid, sak=0x00,
                      atqa=bytes.fromhex("4400"), ats=None,
                      techs=["android.nfc.tech.MifareUltralight", "android.nfc.tech.Ndef"],
                      memory=mem, unit_bytes=4, extra={"cc": "E1100300", "type": "Type 2"})


def mifare_classic_1k(uid: bytes = bytes.fromhex("049A1B2C")) -> VirtualTag:
    """1K: 16 sectors x (4 blocks x16B). Trailer = KeyA(6)+access(4)+GPB(1)+KeyB(6)."""
    mem = bytearray(1024)
    mem[0:4] = uid
    mem[4] = 0x08  # SAK inside block0 (mirrored info)
    for sector in range(16):
        base = sector * 64
        trailer = base + 48
        mem[trailer:trailer + 6] = b"\xff" * 6          # Key A (factory demo value - SIM ONLY)
        mem[trailer + 6:trailer + 10] = bytes.fromhex("FF078069")  # access bits + GPB (transport config)
        mem[trailer + 10:trailer + 16] = b"\xff" * 6     # Key B
        # sector 0 block1/2: demo NDEF-ish payload
        if sector == 0:
            payload = build_type2_tlv(encode_text_record("classic demo"))
            mem[16:16 + len(payload)] = payload
    return VirtualTag(model="MIFARE Classic 1K (simulator)", uid=uid, sak=0x08,
                      atqa=bytes.fromhex("0400"), ats=None,
                      techs=["android.nfc.tech.MifareClassic"],
                      memory=mem, unit_bytes=16, sector_bytes=64,
                      keys={"sim_sector_key_hex": "FFFFFFFFFFFF"},
                      extra={"type": "Classic", "warning": "Simulator factory key only; never deploy."})


def iso15693_slix(uid: bytes = bytes.fromhex("E0040150A1B2C3D4")) -> VirtualTag:
    mem = bytearray(112)
    mem[0:8] = uid
    tlv = build_type2_tlv(encode_text_record("icode demo"))
    mem[8:8 + len(tlv)] = tlv
    return VirtualTag(model="ICODE SLIX (ISO15693 simulator)", uid=uid, sak=None, atqa=None,
                      ats=None, techs=["android.nfc.tech.NfcV"],
                      memory=mem, unit_bytes=4, extra={"type": "Type 5"})


def desfire_ev2(uid: bytes = bytes.fromhex("04F1E2D3C4B5A6")) -> VirtualTag:
    """Application-based tag: flat memory is NOT meaningful. Simulator answers canned APDUs."""
    return VirtualTag(model="MIFARE DESFire EV2 (simulator, APDU/file based)", uid=uid,
                      sak=0x20, atqa=bytes.fromhex("0344"), ats=bytes.fromhex("0577B1800200C5"),
                      techs=["android.nfc.tech.IsoDep"],
                      memory=bytearray(512), unit_bytes=16,
                      keys={"sim_app_master_key_hex": "00" * 16},
                      extra={"type": "Type 4", "aid_example": "A0000003", "key_type": "AES128 (sim)"})


def felica(uid: bytes = bytes.fromhex("012E3456789ABCDE")) -> VirtualTag:
    return VirtualTag(model="FeliCa (simulator, service based)", uid=uid,
                      sak=None, atqa=None, ats=None, techs=["android.nfc.tech.NfcF"],
                      memory=bytearray(256), unit_bytes=16,
                      extra={"type": "Type 3", "idm": "012E3456789ABCDE"})


def default_simulator_tags() -> list[VirtualTag]:
    return [ntag213(), ultralight(), mifare_classic_1k(), iso15693_slix(), desfire_ev2(), felica()]


def memory_map_lines(tag: VirtualTag) -> list[str]:
    lines: list[str] = []
    if tag.sector_bytes:  # Classic
        lines.append("MIFARE Classic 1K: 16 sectors x 4 blocks x 16B. Block 3 of each sector = trailer "
                     "(KeyA | access bits+GPB | KeyB).")
        for s in range(len(tag.memory) // 64):
            lines.append(f"  Sector {s:2d}: blocks {s*4}..{s*4+3}  (trailer byte offset {s*64+48})")
        return lines
    if tag.unit_bytes == 4:
        lines.append(f"{tag.model}: {len(tag.memory)//4} pages x 4B. Pages 0-3 = UID/lock/CC header "
                     f"(do not overwrite blindly), page 4+ = user/NDEF data, last pages = config.")
        for p in range(0, len(tag.memory) // 4, 8):
            lines.append(f"  Pages {p:2d}..{p+7:2d}  offset {p*4:3d}..{p*4+31:3d}")
        return lines
    lines.append(f"{tag.model}: service/file based - use APDU/ISO15693 console, not flat memory.")
    return lines
