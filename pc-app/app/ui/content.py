"""Plain-language copy shown in the friendly UI."""

WELCOME = (
    "Welcome. This app turns your NFC phone into a card reader.\n\n"
    "1. Connect your phone by USB (or use Practice to try it with no phone).\n"
    "2. Hold a card against the phone and press READ CARD.\n"
    "3. We explain what the card is, what's on it, and what you can safely change.\n\n"
    "Everything the app does is listed in the Activity log at the bottom."
)

HELP_STEPS = [
    ("Connect your phone",
     "On the phone: install the 'NFC Nexus Bridge' app, turn on USB debugging, plug in the USB cable "
     "and tap Allow. Then tap 'Connect to my phone' here. Keep the bridge app open while you work."),
    ("Read a card",
     "Hold the card flat against the NFC area on the back of the phone (usually the middle). "
     "Keep it still for a second and press READ CARD. Move a metal case out of the way if reading fails."),
    ("Understand the result",
     "The app shows the card family, a plain-language explanation, how much memory is free, "
     "what is stored on it and whether it is open, password-protected or permanently read-only."),
    ("Write safely",
     "Pick a ready-made template (link, Wi-Fi, contact, SMS, email) or type your own text. "
     "Writes are verified by reading the card back. Undo is offered for reversible writes."),
    ("Protection",
     "A password protects writes and can be removed if you know the password. "
     "Making a card permanently read-only cannot be undone — the app asks you to type LOCK to confirm."),
    ("Practice mode",
     "Practice uses a simulated card with the exact same code path as a real phone. "
     "It is the fastest way to learn the workflow without hardware."),
]

HELP_TROUBLESHOOT = [
    ("Phone not detected", "Use a data-capable USB cable, set USB mode to File transfer, and accept the "
                           "'Allow USB debugging' prompt on the phone."),
    ("Connected but no card", "Hold the card at the phone's NFC spot for 1–2 seconds. Remove thick or metal "
                              "cases. Press READ CARD again."),
    ("Card detected but no content", "The card may be blank, raw or already protected. The Memory and Tools "
                                     "screens show the actual bytes."),
    ("Write refused", "The card is locked or password-protected. The result explains which and whether the "
                      "change is reversible."),
    ("Classic / DESFire limits", "Phones expose only the NFC primitives their chipset supports. "
                                 "The app reports the phone's tech list honestly."),
]

STANDARDS_TEXT = """WHAT THIS APP SUPPORTS

PC-side parsing, building, logging and simulator: full.
Live phone execution: depends on the phone's NFC chipset and Android APIs.
Keys are only ever your own issuer/master keys — the app never recovers keys or clones secure elements.

  ISO 14443 A/B, ATS, CRC-A/B ............. detection and inspector
  ISO 14443-4 / 7816-4 APDU (T=CL) ........ APDU console, presets, chaining notes
  ISO 15693 / Type 5 ....................... NfcV read/write and raw frames
  NFC Forum Type 2 (NTAG/Ultralight) ....... page read/write, NDEF TLV, format, locks, passwords
  NFC Forum Type 4 ......................... APDU NDEF app select/read/update
  NFC Forum Type 5 ......................... block commands via NfcV
  NDEF (text, URI, MIME, SmartPoster) ...... full codec
  MIFARE Classic ........................... simulator plus phone API where the chipset allows
  DESFire / NTAG424 ........................ APDU console and key calculators with your keys
  Virtual smart cards ...................... in-process ISO7816 emulator and TCP virtual-card server

NOT SUPPORTED (by design): brute-forcing keys, cloning protected credentials, or bypassing
payment / eID / government secure elements. Those need issuer HSMs and certificates.
"""
