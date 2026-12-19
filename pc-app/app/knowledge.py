"""
Friendly card knowledge layer: turn raw tag facts into plain-language explanations,
guided actions, templates and a glossary. Pure python, no hardware.

Also decodes:
 - Type 2 Capability Container (CC)
 - MIFARE Classic sector-trailer access bits
 - NTAG password/lock configuration *state* as reported by transports that expose it
Templates build real NDEF records via protocols.py.
"""
from __future__ import annotations

from typing import Any

from . import protocols

# ---------------------------------------------------------------- manufacturers
# First UID byte. Only well-documented assignments are listed with names; others
# deliberately say "not in our small table - check the chip datasheet".
MANUFACTURERS = {
    0x01: "Motorola / Freescale (legacy assignment)",
    0x02: "STMicroelectronics (commonly listed)",
    0x04: "NXP Semiconductors (Philips) — Ultralight, NTAG, Classic, DESFire",
    0x05: "Infineon Technologies",
    0x06: "Cypress / Infineon (commonly listed)",
    0x07: "Renesas (commonly listed)",
    0x08: "Sony (commonly listed)",
    0x09: "Thames / ASK (commonly listed)",
    0x0A: "EM Microelectronic (commonly listed)",
    0x0B: "Fudan Microelectronics (commonly listed)",
    0x18: "CTC / ASK?",
    0x1E: "unknown in this table",
    0x3D: "Fudan Microelectronics (commonly listed)",
    0xE0: "ISO15693 system/IC manufacturer prefix (not a 14443 UID manufacturer)",
}


def manufacturer_name(uid_hex: str) -> str:
    try:
        mfr = int(uid_hex[:2], 16)
    except Exception:
        return "unknown"
    return MANUFACTURERS.get(mfr, f"manufacturer code 0x{mfr:02X} (not in this app's small table — check the tag datasheet)")


# ---------------------------------------------------------------- CC decode
def decode_cc(cc: bytes) -> dict[str, Any]:
    """Decode a Type 2 Capability Container (4 bytes): E1 | version | size | access."""
    if len(cc) < 4:
        return {"raw_hex": cc.hex().upper(), "valid": False, "note": "Incomplete CC."}
    size_steps = cc[2]
    access = cc[3]
    return {
        "raw_hex": cc.hex().upper(),
        "valid": cc[0] == 0xE1,
        "mapping_version": f"{cc[1] >> 4}.{cc[1] & 0x0F} (0x{cc[1]:02X})",
        "memory_size_bytes_from_cc": size_steps * 8,
        "access_byte": f"0x{access:02X}",
        "access_meaning": ("Read/write open to everyone (before lock/password settings)."
                           if access == 0x00 else
                           "Restricted — read/write access is limited by this byte; see datasheet for this chip."),
        "note": "CC byte 2 × 8 = total tag memory size this CC was written for.",
    }


def type2_memory_stats(memory: bytes, tag_info: dict | None = None) -> dict[str, Any]:
    total = len(memory)
    cc = decode_cc(memory[12:16]) if total >= 16 else {}
    ndef = protocols.parse_type2_tlv(memory)
    ndef_len = len(ndef) if ndef else 0
    # User data starts at byte 16; last ~12 bytes are config on NTAG213-style layouts.
    config_reserve = 12 if total >= 144 else 0
    usable = max(0, total - 16 - config_reserve)
    return {
        "total_bytes": total,
        "cc": cc,
        "user_area_bytes_approx": usable,
        "ndef_message_bytes": ndef_len,
        "free_bytes_approx": max(0, usable - (ndef_len + 4)),
        "header_bytes": 16,
    }


# ---------------------------------------------------------------- Classic access bits
_CLASSIC_DATA_PERMS = {
    # (C1,C2,C3) -> (read, write, increment, decrement/transfer/restore) with keys A|B|- 
    (0, 0, 0): ("A|B", "A|B", "A|B", "A|B"),
    (0, 1, 0): ("A|B", "—", "—", "A|B"),
    (1, 0, 0): ("A|B", "B", "—", "—"),
    (1, 1, 0): ("A|B", "B", "A|B", "A|B"),
    (0, 0, 1): ("A|B", "—", "—", "A|B"),
    (0, 1, 1): ("B", "B", "—", "—"),
    (1, 0, 1): ("B", "—", "—", "—"),
    (1, 1, 1): ("—", "—", "—", "—"),
}


def decode_classic_access_bits(trailer: bytes) -> dict[str, Any]:
    """Decode a 16-byte MIFARE Classic sector trailer into per-block C1C2C3 + permissions.

    Trailer layout: KeyA(6) | access bits(4) | GPB(1) | KeyB(6).
    Access bytes pack inverted copies of the C bits — we verify the inversion matches,
    because a mismatch means the trailer is corrupted / non-standard.
    Data-block permission table follows NXP MF1S50xx documentation; trailer-block
    details are summarised (verify against your exact chip datasheet before changing bits —
    wrong access bits can permanently lock a sector).
    """
    if len(trailer) < 16:
        return {"valid": False, "note": "Trailer must be 16 bytes."}
    b6, b7, b8, gpb = trailer[6], trailer[7], trailer[8], trailer[9]

    def bits(byte: int) -> list[int]:
        return [(byte >> (7 - i)) & 1 for i in range(8)]

    x6, x7, x8 = bits(b6), bits(b7), bits(b8)
    # byte6: ~C2(3..0) ~C1(3..0) | byte7: C1(3..0) ~C3(3..0) | byte8: C3(3..0) C2(3..0)
    c1 = x7[0:4]; c2 = x8[4:8]; c3 = x8[0:4]
    inv_ok = (x6[0:4] == [1 - v for v in c2] and x6[4:8] == [1 - v for v in c1]
              and x7[4:8] == [1 - v for v in c3])
    blocks = []
    for blk in range(4):
        # Within each nibble the MSB is block 3 and the LSB is block 0.
        pos = 3 - blk
        cond = (c1[pos], c2[pos], c3[pos])
        if blk < 3:
            rd, wr, inc, dec = _CLASSIC_DATA_PERMS.get(cond, ("?", "?", "?", "?"))
            blocks.append({"block": blk, "type": "data", "C1C2C3": "".join(map(str, cond)),
                           "read_with": rd, "write_with": wr, "increment_with": inc,
                           "decrement_transfer_with": dec})
        else:
            blocks.append({"block": 3, "type": "trailer (keys + access bits)", "C1C2C3": "".join(map(str, cond)),
                           "note": "Trailer permissions depend on this condition — see datasheet before changing. "
                                   "Transport condition is 001."})
    is_transport = (b6, b7, b8) == (0xFF, 0x07, 0x80)
    return {
        "valid": inv_ok,
        "inverted_bits_consistent": inv_ok,
        "access_bytes_hex": f"{b6:02X}{b7:02X}{b8:02X}", "gpb_hex": f"{gpb:02X}",
        "is_transport_configuration": is_transport,
        "blocks": blocks,
        "warning": ("This sector uses the factory transport access bits (FF078069): functional, "
                    "but widely known — change keys/access for any real deployment."
                    if is_transport else
                    "Non-transport access bits. Changing trailer bits wrongly can permanently lock the sector — "
                    "only change with a known key and datasheet table in hand."),
    }


# ---------------------------------------------------------------- writable state
def writable_state_explanation(state: dict | None, tag_info: dict) -> dict[str, Any]:
    """Translate transport-reported write state into friendly guidance.

    Simulators/phone bridges may report: locked (permanent), password_protected+auth0,
    authenticated (this session), afi (15693). Real phones often cannot report NTAG
    config without reading config pages — then we say so honestly instead of guessing.
    """
    state = state or {}
    if state.get("locked"):
        return {"mode": "permanently_read_only", "color": "red", "can_write": False,
                "title": "🔒 Permanently read-only (locked)",
                "explanation": "This tag has been locked. Its memory can be read by any phone, but can never be "
                               "written again — not even by you. This was a one-time, one-way action.",
                "next_step": "Use a different, unlocked tag if you need to change the content."}
    if state.get("password_protected"):
        auth0 = state.get("auth0")
        if state.get("authenticated"):
            return {"mode": "password_protected_authenticated", "color": "amber", "can_write": True,
                    "title": "🔑 Password-protected — unlocked for this session",
                    "explanation": f"Writing is protected from page {auth0} onwards, but you authenticated "
                                   "successfully in this app session, so writes are allowed now.",
                    "next_step": "Write now, or remove password protection in Memory tab if you want open writing."}
        return {"mode": "password_protected", "color": "amber", "can_write": False,
                "title": "🔑 Password-protected",
                "explanation": f"Anyone can read this tag, but writing (from page {auth0}) needs its password. "
                               "This is reversible protection — it is NOT a permanent lock.",
                "next_step": "Enter the tag's password in Memory → Authenticate, then write. "
                             "Forgot it? There is no back door — that is the point of the protection."}
    if state.get("mode_known"):
        return {"mode": "open", "color": "green", "can_write": True,
                "title": "✅ Open for reading and writing",
                "explanation": "No lock or password is preventing writes. Anyone who can tap this tag with a "
                               "phone could also rewrite it — protect it if the content matters.",
                "next_step": "Write content, set a password, or (only once you are sure) make it permanently read-only."}
    return {"mode": "unknown", "color": "grey", "can_write": None,
            "title": "❔ Write state not reported by this reader",
            "explanation": "This transport/phone did not report lock/password configuration. Read the config "
                           "pages (Memory tab) or check the chip datasheet — do not assume a blank tag is writable forever.",
            "next_step": "Try a harmless write and read it back (Write & Verify). If it fails, the tag is locked/protected."}


# ---------------------------------------------------------------- templates
def _wifi_uri_text(ssid: str, password: str, auth: str = "WPA") -> str:
    # WIFI: QR payload format, also widely used as NDEF text/wifi content
    esc = lambda s: s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace('"', '\\"')
    hidden = "false"
    return f"WIFI:T:{auth};S:{esc(ssid)};P:{esc(password)};H:{hidden};;"


TEMPLATES: dict[str, dict[str, Any]] = {
    "Website link": {"kind": "URI", "value": "https://www.example.com",
                     "help": "Opens in the phone browser when tapped."},
    "Plain text note": {"kind": "Text", "value": "Hello from my NFC tag!",
                        "help": "Short text shown by NFC reader apps."},
    "Wi-Fi join (WPA)": {"kind": "Text", "value": _wifi_uri_text("MyNetwork", "MyPassword123"),
                         "help": "WIFI:T:WPA;S:...;P:...;; payload — many phones offer 'join network' from it."},
    "Phone a number": {"kind": "URI", "value": "tel:+213555000000",
                       "help": "Offers to dial the number."},
    "Send an SMS": {"kind": "URI", "value": "sms:+213555000000?&body=Hello",
                    "help": "Opens messaging with the text pre-filled."},
    "Send an email": {"kind": "URI", "value": "mailto:hello@example.com?subject=Hello%20from%20NFC",
                      "help": "Opens the mail app addressed and titled."},
    "Map location": {"kind": "URI", "value": "geo:36.3650,6.6100?q=Constantine",
                     "help": "Opens maps at the coordinates (adjust for your place)."},
    "Contact (vCard text)": {"kind": "Text", "value": "BEGIN:VCARD\nVERSION:3.0\nFN:Your Name\nTEL:+213555000000\nEMAIL:hello@example.com\nEND:VCARD",
                             "help": "vCard text — many reader apps offer 'save contact'."},
    "App deep link": {"kind": "URI", "value": "https://example.com/app?open=1",
                     "help": "Universal link / deep link into an app or web page."},
    "Product / inventory note": {"kind": "Text", "value": "SKU-0042 | Warehouse A | Checked 2026-12-18",
                                 "help": "Plain inventory label content."},
}


def template_record(name: str) -> bytes:
    t = TEMPLATES[name]
    if t["kind"] == "URI":
        return protocols.encode_uri_record(t["value"])
    return protocols.encode_text_record(t["value"])


# ---------------------------------------------------------------- main explainer
TYPE_FRIENDLY = {
    "NFC Forum Type 1": ("The classic 'smart poster' style tag (TOPAZ). Small memory, usually read-mostly. "
                         "Common in older posters/labels."),
    "NFC Forum Type 2": ("The everyday rewritable sticker/tag family: MIFARE Ultralight and NTAG21x. "
                         "Cheap, works with every phone. This is what most people mean by 'an NFC tag'."),
    "NFC Forum Type 3": ("FeliCa (Sony, Japan) — used in transit cards like Suica. Service/block based, "
                         "often issuer-controlled."),
    "NFC Forum Type 4": ("'Smart card' style NFC tag (ISO 14443-4): files and applications instead of flat "
                         "memory. Examples: DESFire, NTAG424, payment-adjacent cards."),
    "NFC Forum Type 5": ("ISO 15693 vicinity tag (icode SLIX etc.): longer read range, numbered blocks. "
                         "Popular for library/book tagging and asset labels."),
    "MIFARE Classic": ("The old 1K/4K card family (2000s access cards). Legacy cryptography (Crypto1) — "
                       "fine for learning/legacy maintenance, not for new secure systems."),
    "ISO14443-4": ("ISO 14443-4 'smart card' interface — applications/files over APDUs (DESFire, NTAG424…)."),
}


def explain_tag(tag_info: dict[str, Any], memory: bytes | None = None,
                ndef_records: list[dict] | None = None) -> dict[str, Any]:
    """Build the friendly 'everything about this card' explanation."""
    fam = str(tag_info.get("family") or "")
    model = str(tag_info.get("model") or tag_info.get("model_guess") or "Unknown card")
    uid = str(tag_info.get("uid") or "")
    lines: list[str] = []
    lines.append(f"📇 {model}")
    lines.append(f"   Family: {fam}  •  Standard: {tag_info.get('standard', '-')}")
    if uid:
        lines.append(f"   ID (UID): {uid}  •  Made by: {manufacturer_name(uid)}")
        if len(uid) == 14:
            lines.append("   ℹ️ 7-byte UID: first byte is the manufacturer, the rest is the unique serial. "
                         "A 'random ID' UID (04… with random part) is normal on modern NTAGs.")
    if fam in TYPE_FRIENDLY:
        lines.append(f"   {TYPE_FRIENDLY[fam]}")

    # Memory / NDEF
    stats = None
    if memory:
        try:
            stats = type2_memory_stats(memory, tag_info)
        except Exception:
            stats = None
    if stats:
        lines.append(f"   Memory: {stats['total_bytes']} bytes total, about {stats['user_area_bytes_approx']} "
                     f"bytes usable for content, {stats['free_bytes_approx']} bytes free right now.")
        if stats["ndef_message_bytes"]:
            lines.append(f"   Stored content size: {stats['ndef_message_bytes']} bytes (NDEF message).")
    elif tag_info.get("memory_bytes"):
        lines.append(f"   Memory size (by type): {tag_info['memory_bytes']} bytes.")

    # Content in human words
    recs = ndef_records
    if recs is None and memory:
        try:
            ndef = protocols.parse_type2_tlv(memory)
            recs = protocols.parse_ndef(ndef) if ndef else []
        except Exception:
            recs = []
    if recs:
        lines.append("")
        lines.append("📄 What is stored on it (in plain words):")
        for r in recs:
            dec = r.get("decoded") or {}
            if dec.get("kind") == "Text":
                lines.append(f"   • Text ({dec.get('language', '?')}): “{dec.get('text', '')}”")
            elif dec.get("kind") == "URI":
                lines.append(f"   • Link/action: {dec.get('uri', '')}")
            else:
                lines.append(f"   • Data record type '{r.get('type_text')}': {str(r.get('payload_hex', ''))[:80]}…")
    elif memory is not None:
        lines.append("")
        lines.append("📄 Stored content: no recognisable NDEF message found — the tag is blank, formatted "
                     "differently, or contains raw (non-NDEF) data. Use Memory tab to inspect bytes.")

    # Capabilities / writable state
    ws = writable_state_explanation(tag_info.get("writable_state"), tag_info)
    lines.append("")
    lines.append(f"{ws['title']}")
    lines.append(f"   {ws['explanation']}")
    lines.append(f"   👉 Next step: {ws['next_step']}")

    caps = tag_info.get("security_capabilities") or []
    if caps:
        lines.append("")
        lines.append("🛡️ Security features of this card type:")
        for c in caps:
            lines.append(f"   • {c}")

    lines.append("")
    lines.append("✅ Things you can do:  Read it • Inspect memory • Write text/links (if writable) • "
                 "Password-protect (NTAG) • Make permanently read-only (one-way!) • Save a copy in My Cards • Export a report.")
    lines.append("🚫 Things no app can do:  Change the physical chip type (a sticker will never become a DESFire) • "
                 "Unlock a permanently locked tag • Recover a forgotten tag password • Read/bypass issuer secure cards.")
    return {"text": "\n".join(lines), "writable": ws, "stats": stats, "manufacturer": manufacturer_name(uid) if uid else "unknown"}


# ---------------------------------------------------------------- glossary
GLOSSARY: dict[str, str] = {
    "NFC": "Near Field Communication — tap-to-talk radio (13.56 MHz) between phone/reader and tag, a few centimetres.",
    "UID": "The card's factory serial number (4, 7 or 10 bytes). It identifies the chip; it is NOT a password and anyone can read it.",
    "SAK / ATQA / ATS": "Bytes the card answers with during tap-in: SAK says what kind of card it is, ATQA helps the reader talk to it, ATS (14443-4 cards) lists supported features.",
    "NDEF": "NFC Data Exchange Format — the standard 'envelope' for content on a tag (text, links...). Most reader apps look for NDEF first.",
    "Record": "One item inside an NDEF message: a Text record, a URI record, a MIME record, etc. A tag can hold several.",
    "Type 2 / NTAG / Ultralight": "Cheap rewritable sticker tags (4-byte pages). NTAG213/215/216 differ mainly in memory size. The default choice for tags you write yourself.",
    "Type 4 / DESFire": "Smart-card-style NFC: applications and files instead of pages, stronger crypto (AES). Used for access/payment-adjacent systems.",
    "Type 5 / ISO 15693": "Vicinity tags (ICODE SLIX): numbered blocks, longer range, library/asset labels.",
    "FeliCa (Type 3)": "Sony's system behind Suica transit cards: services and blocks, often issuer-locked.",
    "MIFARE Classic": "Legacy 1K/4K cards with per-sector keys. Great for learning; do not build new secure systems on Crypto1.",
    "Lock bits": "One-time switches in the tag. Once set, those pages can never be written again. There is no undo — this app makes you confirm by typing LOCK.",
    "Password protection (PWD_AUTH)": "NTAG feature: writing needs a 4-byte password you choose. Reversible (you can remove it if you know the password). Different from permanent locking!",
    "AUTH0": "NTAG setting: pages from this number onwards require the password to write. AUTH0=FF means 'no password protection'.",
    "Read-only vs writable": "Read-only = content can be read but not changed. Three kinds: (1) factory read-only behaviour, (2) password-protected (reversible), (3) permanently locked (one-way). This app always tells you which kind you are dealing with.",
    "Formatting": "Preparing a tag's user area to hold NDEF (and in our app: clearing old content). Formatting does not change the chip type and does not undo permanent locks.",
    "APDU": "Application Protocol Data Unit — the command envelope smart cards (Type 4/DESFire) understand, like 'SELECT application' or 'READ FILE'. Expert tab.",
    "ATR": "Answer To Reset — a smart card's 'hello, this is me' byte string when powered by a reader.",
    "Sector / trailer (Classic)": "Classic cards are split into sectors; each sector's last block (trailer) holds its two keys and access bits. Wrong trailer bits can lock a sector forever.",
    "Virtual smart card": "A software smart card (upstream virtualsmartcard) for testing terminals/apps without plastic. Test PIN 1234 in this app is a demo, never a real credential.",
    "HCE": "Host Card Emulation — a phone pretending to be a card. Phones do this to other readers; it does not turn your phone into a tag-writing reader for Classic crypto.",
}


def search_glossary(query: str) -> dict[str, str]:
    q = (query or "").lower().strip()
    if not q:
        return dict(GLOSSARY)
    return {k: v for k, v in GLOSSARY.items() if q in k.lower() or q in v.lower()}
