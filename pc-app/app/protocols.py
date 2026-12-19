"""
Protocol layer: tag-type detection, NDEF codec, APDU parsing, ISO14443/15693 CRCs.

Standards referenced:
 - ISO/IEC 14443-2/-3 (A/B proximity, anticollision, CRC-A/B, ATS)
 - ISO/IEC 15693 (vicinity, ICODE/SLIX), ISO/IEC 18000-3
 - ISO/IEC 18092 (NFCIP-1, NFC-A/B/F), JIS X 6319-4 (FeliCa)
 - NFC Forum: NDEF, Type 1-5 tag operation specs, LLCP/SNEP (documented, phone-bound)
 - ISO/IEC 7816-4 (APDU chaining, GET RESPONSE, SELECT)

This module is pure-python (no hardware, no crypto attack code). It parses and
builds *legitimate* frames for tags you own / are authorized to test.
"""
from __future__ import annotations

import struct
from typing import Any

# ---------------------------------------------------------------- URI prefixes
URI_PREFIXES = [
    "", "http://www.", "https://www.", "http://", "https://", "tel:", "mailto:",
    "ftp://anonymous:anonymous@", "ftp://ftp.", "ftps://", "sftp://", "smb://",
    "nfs://", "ftp://", "dav://", "news:", "telnet://", "imap:", "rtsp://",
    "urn:", "pop:", "sip:", "sips:", "tftp:", "btspp://", "btl2cap://",
    "btgoep://", "tcpobex://", "irdaobex://", "file://", "urn:epc:id:",
    "urn:epc:tag:", "urn:epc:pat:", "urn:epc:raw:", "urn:epc:", "urn:nfc:",
]

TNF_WELL_KNOWN = 0x01
TNF_MIME = 0x02
TNF_EXTERNAL = 0x04
TNF_ABSOLUTE_URI = 0x03


def _hx(b: bytes) -> str:
    return b.hex().upper()


# ---------------------------------------------------------------- detection
def detect_tag(uid: bytes, sak: int | None, atqa: bytes | None,
               ats: bytes | None = None, techs: list[str] | None = None) -> dict[str, Any]:
    """Identify a tag family from UID/SAK/ATQA/ATS/tech list (ISO14443-3 tables)."""
    techs = techs or []
    uid_h = _hx(uid) if uid else ""
    mfr = uid[0] if uid else None
    atqa_h = _hx(atqa) if atqa else ""
    sak_h = f"{sak:02X}" if sak is not None else "-"

    info: dict[str, Any] = {
        "uid": uid_h, "uid_len_bytes": len(uid), "manufacturer_id": (
            f"0x{mfr:02X}" if mfr is not None else "-"),
        "sak": sak_h, "atqa": atqa_h, "ats": _hx(ats) if ats else "",
        "android_techs": techs, "family": "Unknown", "model_guess": "Unknown",
        "standard": "-", "memory_bytes": 0, "unit_bytes": 4,
        "units": 0, "security_capabilities": [], "notes": "",
    }

    # ISO15693 UID starts with 0xE0; FeliCa via NfcF tech / ATS absent + 8-byte UID
    if any("NfcV" in t for t in techs) or (uid and uid[0] == 0xE0 and len(uid) == 8):
        info.update(family="NFC Forum Type 5", model_guess="ISO15693 (e.g. ICODE SLIX / ST25TV)",
                    standard="ISO/IEC 15693, ISO/IEC 18000-3 M1, NFC Forum Type 5",
                    memory_bytes=112, unit_bytes=4, units=28,
                    security_capabilities=["UID lockable / AFI / DSFID (model dependent)",
                                           "Optional password (SLIX2/ST25TV) - requires issuer/vendor key"],
                    notes="Vicinity (ISO15693) 13.56 MHz. Read by NfcV transceive on Android.")
        return info

    if any("NfcF" in t for t in techs):
        info.update(family="NFC Forum Type 3", model_guess="FeliCa (JIS X 6319-4)",
                    standard="ISO/IEC 18092 (NFC-F), JIS X 6319-4",
                    memory_bytes=256, unit_bytes=16, units=16,
                    security_capabilities=["Mutual authentication with session keys (issuer-managed)",
                                           "AES/DES service-level access control"],
                    notes="FeliCa services/blocks are accessed by service code, not flat memory.")
        return info

    if sak is not None and atqa:
        # ATQA decoding (ISO14443-3A): bits 5-4 = anticollision level (UID size)
        bit45 = (atqa[1] >> 4) & 0x03 if len(atqa) >= 2 else 0
        uid_size = {0: 4, 1: 7, 2: 10}.get(bit45, len(uid))
        if uid_size != len(uid) and len(uid) in (4, 7, 10):
            uid_size = len(uid)
        info["uid_size_from_atqa"] = uid_size

        # SAK bit 6 (0x20) = ISO14443-4 compliant. SAK 0x00 = Type 2 (Ultralight/NTAG).
        # SAK 0x08/0x09/0x18 = MIFARE Classic Mini/1K/4K (SAK bit 4 must not be read as 14443-4).
        if sak & 0x20:
            info.update(family="NFC Forum Type 4", model_guess="ISO14443-4 / DESFire family",
                        standard="ISO/IEC 14443-4, ISO/IEC 7816-4, NFC Forum Type 4",
                        memory_bytes=0, unit_bytes=0, units=0,
                        security_capabilities=["AES-128 (DESFire EV1/EV2/EV3, NTAG424 DNA)",
                                               "CMAC transaction MAC, diversified application keys",
                                               "SUN / SDM secure unique NFC (NTAG424) with issuer SDM key"],
                        notes="Application/file based, not flat memory. Use APDU console. "
                              "Keys are issuer-owned - the lab only uses keys you legitimately hold.")
            return info

        if sak == 0x00 and len(uid) in (4, 7, 10):
            info.update(family="NFC Forum Type 2", model_guess="MIFARE Ultralight / NTAG (Type 2)",
                        standard="ISO/IEC 14443-3A, NFC Forum Type 2",
                        memory_bytes=144, unit_bytes=4, units=45,
                        security_capabilities=["Lock bits / permanent lock (UL) ",
                                               "NTAG21x: 32-bit PWD_AUTH, AUTH0, NFC counter, ECC on NTAG213+ variants"],
                        notes="Ultralight 64B / UL-C 192B / NTAG213 144B / NTAG215 504B / NTAG216 888B. "
                              "Exact size from the physical tag; simulator defaults to NTAG213 layout.")
            return info

        if sak in (0x08, 0x09, 0x18):
            info.update(family="MIFARE Classic", model_guess="MIFARE Classic (Mini/1K/4K or 1K clone)",
                        standard="ISO/IEC 14443-3A (proprietary Crypto1)",
                        memory_bytes=1024, unit_bytes=16, units=64,
                        security_capabilities=["Crypto1 (legacy, 48-bit keys per sector) - treat as legacy only",
                                               "Per-sector Key A/Key B + access bits"],
                        notes="Backends on many phones restrict Classic key handling by chipset. "
                              "Use only tags/keys you own in the lab; see Security Lab policy.")
            return info

    if techs:
        joined = " ".join(techs)
        if "MifareClassic" in joined:
            info.update(family="MIFARE Classic", model_guess="MIFARE Classic",
                        standard="ISO/IEC 14443-3A", memory_bytes=1024, unit_bytes=16, units=64,
                        security_capabilities=["Crypto1 per-sector keys"])
        elif "MifareUltralight" in joined or "Ndef" in joined:
            info.update(family="NFC Forum Type 2", model_guess="Ultralight / NTAG (Type 2)",
                        standard="ISO/IEC 14443-3A, NFC Forum Type 2",
                        memory_bytes=144, unit_bytes=4, units=45,
                        security_capabilities=["Lock bits", "NTAG21x PWD_AUTH (model dependent)"])
        elif "IsoDep" in joined:
            info.update(family="ISO14443-4", model_guess="ISO14443-4 / Type 4 / DESFire",
                        standard="ISO/IEC 14443-4, ISO/IEC 7816-4",
                        security_capabilities=["Application-dependent (AES-128 on modern DESFire/NTAG424)"])
    return info


def enrich_tag_info(raw: dict[str, Any]) -> dict[str, Any]:
    """Enrich a raw tag dict (as returned by the Android phone bridge) with the PC-side
    detection the simulator already provides: family/model/standard/memory/security caps
    and parsed NDEF records. Simulator tags already carry these — enrichment is idempotent
    and never overwrites existing fields. This is what makes phone reads display the same
    friendly 'everything about this card' information as simulator reads."""
    tag = dict(raw or {})
    if not tag.get("family"):
        def _unhex(s: Any) -> bytes:
            try:
                return bytes.fromhex(str(s or ""))
            except Exception:
                return b""
        sak_raw = tag.get("sak")
        try:
            sak_int = int(sak_raw, 16) if isinstance(sak_raw, str) else sak_raw
        except Exception:
            sak_int = None
        detected = detect_tag(_unhex(tag.get("uid")), sak_int, _unhex(tag.get("atqa")) or None,
                              _unhex(tag.get("ats")) or None, list(tag.get("android_techs") or []))
        for k, v in detected.items():
            tag.setdefault(k, v)
        # detect_tag returns sak as hex string; keep a numeric copy for other consumers
        tag.setdefault("sak_int", sak_int)
    if not tag.get("ndef_records") and tag.get("ndef_hex"):
        try:
            ndef = bytes.fromhex(str(tag["ndef_hex"]))
            tag["ndef_records"] = [
                {k: (v.hex().upper() if isinstance(v, bytes) else v) for k, v in r.items()
                 if k not in ("payload", "type", "id")}
                for r in parse_ndef(ndef)]
        except Exception:
            pass
    return tag


# ---------------------------------------------------------------- CRCs
def crc_a(data: bytes) -> bytes:
    """ISO14443-3A CRC (poly 0x8408 reflected, init 0x6363, low byte first)."""
    crc = 0x6363
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def crc_b(data: bytes) -> bytes:
    """ISO14443-3B CRC (init 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def crc_15693(data: bytes) -> bytes:
    out = crc_b(data)
    return bytes([out[0] ^ 0xFF, out[1] ^ 0xFF]) if False else out  # wire CRC per spec appended by stack


# ---------------------------------------------------------------- NDEF
def parse_ndef(data: bytes) -> list[dict[str, Any]]:
    """Parse an NDEF message into records (TNF/type/id/payload + decoded views)."""
    records: list[dict[str, Any]] = []
    i = 0
    while i < len(data):
        if i >= len(data):
            break
        header = data[i]; i += 1
        mb, me, cf, sr, il = (header >> 7) & 1, (header >> 6) & 1, (header >> 5) & 1, (header >> 4) & 1, (header >> 3) & 1
        tnf = header & 0x07
        if tnf == 0x07:
            raise ValueError("RESERVED TNF=0x07 in NDEF header")
        if sr:
            if i >= len(data): break
            type_len = data[i]; i += 1
            payload_len = data[i]; i += 1
        else:
            if i + 4 > len(data): break
            type_len = data[i]
            payload_len = struct.unpack(">I", data[i + 1:i + 5])[0]
            i += 5
        id_len = 0
        if il:
            if i >= len(data): break
            id_len = data[i]; i += 1
        typ = data[i:i + type_len]; i += type_len
        rid = data[i:i + id_len]; i += id_len
        payload = data[i:i + payload_len]; i += payload_len
        rec: dict[str, Any] = {
            "mb": bool(mb), "me": bool(me), "cf": bool(cf), "sr": bool(sr), "il": bool(il),
            "tnf": tnf, "type": typ, "type_text": _decode_type(typ, tnf),
            "id": rid, "payload": payload, "payload_hex": _hx(payload),
        }
        if tnf == TNF_WELL_KNOWN and typ == b"T" and payload:
            rec["decoded"] = decode_text_payload(payload)
        elif tnf == TNF_WELL_KNOWN and typ == b"U" and payload:
            rec["decoded"] = decode_uri_payload(payload)
        elif tnf == TNF_WELL_KNOWN and typ == b"Sp":
            rec["decoded"] = {"kind": "Smart Poster (parse inner records from payload)"}
        records.append(rec)
        if me:
            break
    return records


def _decode_type(typ: bytes, tnf: int) -> str:
    try:
        return typ.decode("utf-8")
    except Exception:
        return _hx(typ)


def decode_text_payload(payload: bytes) -> dict[str, Any]:
    if not payload:
        return {}
    status = payload[0]
    utf16 = bool(status & 0x80)
    lang_len = status & 0x3F
    lang = payload[1:1 + lang_len].decode("ascii", "replace")
    body = payload[1 + lang_len:]
    text = body.decode("utf-16" if utf16 else "utf-8", "replace")
    return {"kind": "Text", "language": lang, "encoding": "UTF-16" if utf16 else "UTF-8", "text": text}


def decode_uri_payload(payload: bytes) -> dict[str, Any]:
    if not payload:
        return {}
    prefix = URI_PREFIXES[payload[0]] if payload[0] < len(URI_PREFIXES) else ""
    rest = payload[1:].decode("utf-8", "replace")
    return {"kind": "URI", "uri": prefix + rest, "prefix_code": payload[0]}


def encode_text_record(text: str, lang: str = "en") -> bytes:
    lang_b = lang.encode("ascii")
    payload = bytes([lang_b.__len__()]) + lang_b + text.encode("utf-8")
    return _encode_record(TNF_WELL_KNOWN, b"T", b"", payload, first=True, last=True)


def encode_uri_record(uri: str) -> bytes:
    best_code, best_len = 0, 0
    for code, prefix in enumerate(URI_PREFIXES):
        if prefix and uri.startswith(prefix) and len(prefix) > best_len:
            best_code, best_len = code, len(prefix)
    payload = bytes([best_code]) + uri[best_len:].encode("utf-8")
    return _encode_record(TNF_WELL_KNOWN, b"U", b"", payload, first=True, last=True)


def encode_mime_record(mime: str, data: bytes) -> bytes:
    return _encode_record(TNF_MIME, mime.encode("ascii"), b"", data, first=True, last=True)


def _encode_record(tnf: int, typ: bytes, rid: bytes, payload: bytes, first: bool, last: bool) -> bytes:
    sr = len(payload) <= 255
    il = len(rid) > 0
    header = (0x80 if first else 0) | (0x40 if last else 0) | (0x10 if sr else 0) | (0x08 if il else 0) | tnf
    out = bytearray([header, len(typ)])
    if sr:
        out.append(len(payload))
    else:
        out += struct.pack(">I", len(payload))
    if il:
        out.append(len(rid))
    out += typ + rid + payload
    return bytes(out)


def encode_ndef(records: list[bytes]) -> bytes:
    """Join records built individually, fixing MB/ME on first/last (short-form assumed)."""
    if not records:
        return b""
    out = bytearray()
    for idx, rec in enumerate(records):
        b = bytearray(rec)
        if idx == 0:
            b[0] |= 0x80
        else:
            b[0] &= ~0x80
        if idx == len(records) - 1:
            b[0] |= 0x40
        else:
            b[0] &= ~0x40
        out += b
    return bytes(out)


def parse_type2_tlv(memory: bytes) -> bytes | None:
    """Extract NDEF payload from a Type 2 (NTAG/Ultralight) memory image."""
    # Data area starts at page 4 = byte 16 typically; scan from there for TLV.
    i = 16
    while i + 1 < len(memory):
        tag = memory[i]
        if tag == 0x00:      # NULL TLV
            i += 1; continue
        if tag == 0xFE:      # Terminator
            return None
        if i + 1 >= len(memory):
            return None
        length = memory[i + 1]; i += 2
        if length == 0xFF:   # 3-byte length
            if i + 1 >= len(memory): return None
            length = (memory[i] << 8) | memory[i + 1]; i += 2
        if tag == 0x03:      # NDEF Message TLV
            return memory[i:i + length]
        i += length
    return None


def build_type2_tlv(ndef: bytes) -> bytes:
    if len(ndef) < 0xFF:
        return b"\x03" + bytes([len(ndef)]) + ndef + b"\xFE"
    return b"\x03\xFF" + struct.pack(">H", len(ndef)) + ndef + b"\xFE"


# ---------------------------------------------------------------- APDU
def parse_apdu(apdu_hex: str) -> dict[str, Any]:
    s = "".join(apdu_hex.split()).replace("0x", "").replace("0X", "")
    if len(s) % 2:
        s = "0" + s
    try:
        raw = bytes.fromhex(s)
    except ValueError as e:
        raise ValueError(f"Invalid hex APDU: {e}") from e
    if len(raw) < 4:
        raise ValueError("APDU must be at least 4 bytes (CLA INS P1 P2)")
    cla, ins, p1, p2 = raw[0], raw[1], raw[2], raw[3]
    rest = raw[4:]
    lc = le = None; data = b""
    if len(rest) == 1 and not (0x90 <= rest[0] <= 0x9F):  # short Le forms are ambiguous; treat 1-byte tail as Le
        le = rest[0]
    elif rest:
        if not rest[0] == 0x00:
            lc = rest[0]
            if len(rest) < 1 + lc:
                raise ValueError(f"Lc={lc} but only {len(rest)-1} data byte(s) present")
            data = rest[1:1 + lc]
            tail = rest[1 + lc:]
            le = tail[0] if len(tail) == 1 else (256 if tail == b"\x00" else None)
        else:
            # Extended length - keep raw, let reader/stack handle
            data = rest
    return {"cla": f"{cla:02X}", "ins": f"{ins:02X}", "p1": f"{p1:02X}", "p2": f"{p2:02X}",
            "lc": lc, "data_hex": _hx(data), "le": le, "raw_hex": _hx(raw), "length": len(raw)}


APDU_PRESETS = {
    "SELECT NDEF Tag App (D2760000850101)": "00A4040007D2760000850101",
    "SELECT application by AID (example)": "00A4040007A0000000031010",
    "READ BINARY (SFI 1, offset 0)": "00B08100",
    "UPDATE BINARY (SFI 1, offset 0, empty)": "00D6810000",
    "GET RESPONSE": "00C00000",
    "DESFire SELECT APPLICATION 0x000000 (sim example)": "90A4000003000000",
    "FeliCa Polling (example frame, no CRC in slot)": "FFFF0000",
    "ISO15693 Inventory AFI=00 (via NfcV transceive)": "260100",
}
