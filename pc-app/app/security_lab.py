"""
Security Lab - *authorized* key management & configuration auditing.

SCOPE (read this before extending):
 This module helps a lab *provision and audit tags it owns*:
   - AES-CMAC calculations with keys you legitimately hold (issuer/master keys)
   - DESFire-style key diversification from a master key you hold
   - NTAG password / AUTH0 configuration checks
   - NTAG424 SDM/SUN message authentication with your SDM key
   - Configuration risk analysis (flags weak provisioning choices)

 It deliberately does NOT implement key-recovery attacks (e.g. Crypto1
 keystream recovery), brute force, sector cloning without keys, or bypasses
 for payment/ID/government credentials. Those require the issuer's keys/HSM
 and, for high-assurance programmes, certified personalisation - not a phone.
 The GUI requires an explicit "I own / am authorized for this tag" confirmation
 and writes every action to the hash-chained audit log.
"""
from __future__ import annotations

import os
from typing import Any

try:
    from cryptography.hazmat.primitives import cmac
    from cryptography.hazmat.primitives.ciphers import algorithms
    _HAVE_CRYPTO = True
except Exception:  # pragma: no cover
    _HAVE_CRYPTO = False


def crypto_available() -> bool:
    return _HAVE_CRYPTO


def aes_cmac_hex(key_hex: str, msg_hex: str) -> str:
    """AES-128-CMAC(key, msg) -> hex. Keys/messages must be supplied by the operator."""
    if not _HAVE_CRYPTO:
        raise RuntimeError("Install 'cryptography' (pip install cryptography) for AES operations.")
    key = bytes.fromhex(key_hex)
    msg = bytes.fromhex(msg_hex) if msg_hex else b""
    if len(key) != 16:
        raise ValueError("AES-128 key must be 16 bytes (32 hex chars).")
    c = cmac.CMAC(algorithms.AES(key))
    c.update(msg)
    return c.finalize().hex().upper()


def diversify_key(master_key_hex: str, uid_hex: str, app_id_hex: str = "000000",
                  key_no: int = 0, model: str = "DESFireEV2") -> dict[str, Any]:
    """
    Diversify an application key from a master key you hold.

    EV2/EV3 style (simplified, parameterised for lab validation against your
    issuer spec):  K_div = CMAC(master, 0x01-ish domain || UID || AppID || KeyNo)
    Real deployments vary by generation/spec version - always verify the
    derivation against the card issuer's personalisation spec before production.
    """
    uid = bytes.fromhex(uid_hex)
    app = bytes.fromhex(app_id_hex) if app_id_hex else b"\x00\x00\x00"
    if len(uid) == 7 and len(app) == 3:
        msg = b"\x01" + uid + app + bytes([key_no])
    elif len(uid) == 4 and len(app) == 3:
        msg = uid + app + bytes([key_no])
    else:
        msg = uid + app + bytes([key_no])
    derived = aes_cmac_hex(master_key_hex, msg.hex())
    return {"model": model, "derived_key_hex": derived, "derivation_input_hex": msg.hex().upper(),
            "note": "Verify against issuer personalisation spec; generations differ."}


def ntag424_sun_mac(sdmmec_key_hex: str, uid_hex: str, read_counter_hex: str,
                    extra_data_hex: str = "") -> dict[str, Any]:
    """
    NTAG424 DNA SDM/SUN authentication value (lab calculator with YOUR SDM key).

    Input per NTAG424 spec is constructed from UID + SDM read counter (+ optional
    extra data) under the SDM key with AES-CMAC. Parameterised here so the lab
    can validate against a vendor example vector before trusting production code.
    """
    msg = bytes.fromhex(uid_hex) + bytes.fromhex(read_counter_hex) + (
        bytes.fromhex(extra_data_hex) if extra_data_hex else b"")
    mac = aes_cmac_hex(sdmmec_key_hex, msg.hex())
    return {"sun_mac_hex": mac, "input_hex": msg.hex().upper(),
            "note": "Compare truncated MAC with the tag's SUN/SDMac per NTAG424 spec."}


def generate_aes128_key() -> str:
    return os.urandom(16).hex().upper()


def key_findings(key_hex: str, *, role: str = "application key") -> list[dict[str, Any]]:
    """Flag obviously weak *provisioned* keys (single equality/pattern checks only)."""
    findings: list[dict[str, Any]] = []
    k = "".join(key_hex.split()).upper()
    weak_exact = {
        "00000000000000000000000000000000": "all-zero key",
        "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF": "all-FF key",
        "FFFFFFFFFFFF": "all-FF 48-bit key (factory-style value)",
        "000000000000": "all-zero 48-bit key",
        "A0A1A2A3A4A5": "well-known demo 48-bit key A0A1A2A3A4A5",
        "D3F7D3F7D3F7D3F7D3F7D3F7D3F7D3F7": "well-known demo AES key D3F7...",
    }
    if k in weak_exact:
        findings.append({"severity": "CRITICAL", "finding": f"{role}: {weak_exact[k]} - do not deploy."})
    if len(k) == 32 and len(set(k)) <= 2:
        findings.append({"severity": "HIGH", "finding": f"{role}: very low hex diversity."})
    if k and k == k[::-1] and len(k) >= 16:
        findings.append({"severity": "MEDIUM", "finding": f"{role}: palindromic key pattern."})
    advantages = "Rotate to a random/diversified per-tag key issued from your HSM/KMS."
    for f in findings:
        f["remediation"] = advantages
    return findings or [{"severity": "OK", "finding": f"{role}: no trivial weak pattern detected "
                                                      "(this is NOT a proof of strength)."}]


def ntag_password_findings(auth0: int, pwd_hex: str, access: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if auth0 == 0xFF:
        out.append({"severity": "INFO", "finding": "AUTH0=FF: PWD_AUTH disabled - anyone can write "
                                                    "protected pages (fine for public NDEF, not for secured data)."})
    else:
        out.append({"severity": "INFO", "finding": f"AUTH0=0x{auth0:02X}: pages >= AUTH0 require PWD_AUTH."})
        if (access & 0x01) == 0:
            out.append({"severity": "MEDIUM", "finding": "ACCESS.PWD_AUTH=0: NFC counter / read may not need "
                                                          "password - confirm this matches your threat model."})
        out += key_findings(pwd_hex, role="NTAG password")
    return out


def analyze_tag_risk(tag_info: dict, config: dict | None = None) -> list[dict[str, Any]]:
    """Configuration audit for a tag the operator owns. config keys (all optional):
    auth0, ntag_pwd_hex, ntag_access, key_hex, key_role, ndef_writable, lock_bits_open"""
    config = config or {}
    findings: list[dict[str, Any]] = []
    fam = str(tag_info.get("family", "")) + str(tag_info.get("model_guess", ""))
    if "Classic" in fam or "Crypto1" in " ".join(tag_info.get("security_capabilities", [])):
        findings.append({"severity": "HIGH", "finding": "MIFARE Classic uses legacy Crypto1; "
                                                        "do not use for new high-security deployments. "
                                                        "Prefer DESFire EV3 / NTAG424 DNA with AES."})
    if config.get("ndef_writable") and "auth0" not in config:
        findings.append({"severity": "MEDIUM", "finding": "NDEF area writable without tag password - "
                                                          "any phone can rewrite content. Protect or lock."})
    if config.get("lock_bits_open"):
        findings.append({"severity": "MEDIUM", "finding": "Lock bits open: configuration can still be "
                                                          "changed (locking is usually one-time - test on sim first)."})
    if "auth0" in config:
        findings += ntag_password_findings(int(config["auth0"]), str(config.get("ntag_pwd_hex", "")),
                                           int(config.get("ntag_access", 0)))
    if config.get("key_hex"):
        findings += key_findings(str(config["key_hex"]), role=str(config.get("key_role", "application key")))
    if not findings:
        findings.append({"severity": "OK", "finding": "No configuration issues detected by these checks."})
    return findings
