"""
Translate raw OS/socket/serial errors into friendly explanations with fixes.

The screenshot that motivated this module showed a raw
"[WinError 10061] Aucune connexion..." popup with an OK button and no guidance.
Now every connection failure becomes: what happened (plain words), why, and
the exact next tap. A short French line is included because many Windows
installs in the target region are FR-locale (the OS error itself was French).
"""
from __future__ import annotations


def explain_error(exc: BaseException, context: str = "") -> dict:
    """Return {title, what, fixes[list], technical} — never leak raw WinError as the headline."""
    msg = str(exc)
    low = msg.lower()
    errno = getattr(exc, "errno", None)

    def doc(title, what, fixes, fr=""):
        return {"title": title, "what": what, "fixes": fixes, "french": fr,
                "technical": f"{type(exc).__name__}: {msg}"}

    # --- connection refused: nothing listening where we expected the phone bridge
    if errno == 10061 or "10061" in msg or "connection refused" in low or "actively refused" in low:
        return doc(
            "📱 No answer from the phone bridge",
            "Your PC knocked on the phone-bridge door (127.0.0.1:8765) and nobody answered. "
            "That almost always means one of these: the companion app isn't running on the phone yet, "
            "or the USB tunnel (adb reverse) isn't set up on this PC.",
            ["On the phone: open 'NFC Nexus Bridge' and tap 'Start USB bridge' (keep it open, screen on).",
             "Phone plugged in by USB with USB debugging ON? (Developer options → USB debugging)",
             "Press Retry below — the app re-checks adb, finds your phone, and re-opens the tunnel automatically.",
             "No phone handy? Use 'Practice phone (simulated USB)' — identical flow, no hardware."],
            fr="Sur le téléphone : ouvrez « NFC Nexus Bridge » et appuyez sur « Start USB bridge », puis Réessayer.")

    if errno == 10060 or "timed out" in low or "timeout" in low:
        return doc(
            "⏳ The phone took too long to answer",
            "The connection started but the phone bridge didn't reply in time. The companion app may be "
            "closed, backgrounded, or the USB cable/Bluetooth link dropped.",
            ["Open 'NFC Nexus Bridge' on the phone, tap 'Start USB bridge', keep it in front of you.",
             "Replug the USB cable (or re-pair Bluetooth) and press Retry.",
             "Still stuck? 'Practice phone (simulated USB)' proves the PC side works instantly."],
            fr="Vérifiez que l'application pont est ouverte au premier plan sur le téléphone, puis réessayez.")

    if "adb" in low and "not found" in low or "no such file" in low and "adb" in low:
        return doc(
            "🔌 USB tools (adb) not found",
            "This PC doesn't have the Android USB tools (adb) that create the phone tunnel.",
            ["Press 'Download USB tools now' below (official Google platform-tools, ~10 MB), then Retry.",
             "Or re-run the one-command installer: powershell -ExecutionPolicy Bypass -File .\\install.ps1",
             "Bluetooth mode does not need adb at all."],
            fr="Les outils USB Android (adb) sont introuvables sur ce PC.")

    if "authorization" in low or "unauthorized" in low or "no permissions" in low:
        return doc(
            "🔓 Phone USB access not allowed yet",
            "Android is waiting for you to approve USB debugging on the phone itself.",
            ["Look at the phone screen: tap 'Allow' on 'Allow USB debugging?' (tick 'Always allow').",
             "If no prompt appeared, unplug/replug the cable and make sure USB debugging is ON.",
             "Then press Retry."],
            fr="Sur le téléphone, acceptez « Autoriser le débogage USB ».")

    if "no devices" in low or "device not found" in low or "adb devices" in low:
        return doc(
            "📱 Phone not seen over USB",
            "adb is running, but no authorized Android device answered.",
            ["Plug the phone in (data cable, not charge-only if possible), USB mode = File transfer.",
             "Settings → Developer options → USB debugging ON, then tap 'Allow' on the phone prompt.",
             "Try a different USB port/cable, then Retry."],
            fr="Le téléphone n'est pas détecté en USB : vérifiez le câble et le débogage USB.")

    if "com" in low and ("serial" in low or "port" in low or "permission" in low or "access" in low):
        return doc(
            "📶 Bluetooth/USB serial port problem",
            "The COM port for the Bluetooth/phone connection couldn't be opened (wrong port, "
            "already open, or device not paired).",
            ["Pair the phone in Windows Bluetooth settings first, then 'List COM ports' in Inspector to find its port.",
             "Close other apps that might hold the port (PuTTY, Arduino IDE, another NFC app).",
             "On the phone, keep the companion's Bluetooth bridge started, then Retry."],
            fr="Le port COM Bluetooth est introuvable ou déjà utilisé.")

    if "not connected" in low or "no tag" in low or "closed the connection" in low:
        return doc(
            "🔌 Connection dropped",
            "The phone bridge connection was lost — phone app closed, cable unplugged, or tag moved out of reach mid-operation.",
            ["Keep the companion app open in front of you and the card still against the phone.",
             "Press Retry to reconnect automatically."],
            fr="La connexion a été interrompue : gardez l'application ouverte et réessayez.")

    # --- generic fallback still friendly
    return doc(
        "⚠️ Something went wrong",
        f"The last action didn't work ({context or 'operation'}). The technical detail is in the live log at the bottom.",
        ["Read the last lines in the Activity log below — they say which step failed.",
         "If it was a phone connection, press Retry after starting 'NFC Nexus Bridge' on the phone.",
         "Practice (Simulator) mode always works — use it to confirm the PC side, then reconnect the phone."],
        fr="Consultez le journal d'activité en bas de la fenêtre pour le détail.")
