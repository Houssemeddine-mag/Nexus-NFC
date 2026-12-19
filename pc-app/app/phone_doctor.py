"""
Phone Doctor: step-by-step diagnosis/fix for 'app reads from my NFC phone over USB'.

Checks (each returns ok/warn/fail + plain fix):
 1. adb found (PATH, project tools/, or %LOCALAPPDATA%\\NFCNexusLab\\platform-tools)
 2. a phone/device appears in `adb devices`
 3. companion app package installed (com.nexustag.lab) — warn only, names may vary
 4. `adb forward tcp:18765` tunnel established (auto-fix attempted)
 5. phone bridge answers PING on 127.0.0.1:18765 and reports device info (NFC available)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.bridge import ADB_PORT
COMPANION_PACKAGE = "com.nexustag.lab"


def find_adb() -> str | None:
    found = shutil.which("adb")
    if found:
        return found
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "..", "..", "tools", "platform-tools", "adb.exe"),
        os.path.join(here, "..", "..", "tools", "platform-tools", "adb"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "NFCNexusLab", "platform-tools", "adb.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "NFCNexusLab", "platform-tools", "adb"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def _run(args: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:
        return 1, str(e)


def download_platform_tools() -> tuple[bool, str]:
    """Download official Android platform-tools (adb) into <repo>/tools/platform-tools.
    Used by the GUI's friendly fix button when adb is missing. Returns (ok, path_or_error)."""
    import urllib.request
    import zipfile
    here = os.path.dirname(os.path.abspath(__file__))
    tools_root = os.path.abspath(os.path.join(here, "..", "..", "tools"))
    dest_dir = os.path.join(tools_root, "platform-tools")
    adb_exe = os.path.join(dest_dir, "adb.exe" if os.name == "nt" else "adb")
    if os.path.isfile(adb_exe):
        return True, adb_exe
    os.makedirs(tools_root, exist_ok=True)
    archive_name = "platform-tools-latest-windows.zip" if os.name == "nt" else (
        "platform-tools-latest-darwin.zip" if sys.platform == "darwin" else "platform-tools-latest-linux.zip")
    url = f"https://dl.google.com/android/repository/{archive_name}"
    zip_path = os.path.join(tools_root, archive_name)
    try:
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tools_root)
    except Exception as e:
        return False, f"Download failed ({e}). Check internet, or install platform-tools from developer.android.com/platform-tools"
    return (os.path.isfile(adb_exe), adb_exe if os.path.isfile(adb_exe) else "adb still not found after download")


def list_devices(adb: str) -> list[str]:
    rc, out = _run([adb, "devices"])
    devs = []
    if rc == 0:
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devs.append(parts[0])
    return devs


def ensure_reverse(adb: str | None = None, serial_device: str | None = None) -> tuple[bool, str]:
    adb = adb or find_adb()
    if not adb:
        return False, "adb not found — run the one-command installer (it downloads platform-tools) or install Android platform-tools."
    args = [adb] + (["-s", serial_device] if serial_device else []) + ["forward", f"tcp:{ADB_PORT}", f"tcp:{ADB_PORT}"]
    rc, out = _run(args)
    return rc == 0, (f"USB tunnel ready: PC 127.0.0.1:{ADB_PORT} → phone" if rc == 0 else f"adb forward failed: {out}")


def companion_installed(adb: str | None = None, serial_device: str | None = None) -> bool | None:
    adb = adb or find_adb()
    if not adb:
        return None
    args = [adb] + (["-s", serial_device] if serial_device else []) + ["shell", "pm", "list", "packages", COMPANION_PACKAGE]
    rc, out = _run(args)
    return COMPANION_PACKAGE in out if rc == 0 else None


def ping_phone_bridge(timeout: float = 6.0) -> tuple[bool, str, dict]:
    """Try the PC TcpTransport against 127.0.0.1:18765 exactly as the GUI USB mode does."""
    from app.bridge import TcpTransport
    t = TcpTransport(timeout=timeout)
    try:
        pong = t.connect()
        info = t.send({"op": "GET_DEVICE_INFO"})
        device = info.get("device", {}) if isinstance(info, dict) else {}
        return True, f"Phone bridge answered: {device}", {"pong": pong, "device": info}
    except Exception as e:
        return False, str(e), {}
    finally:
        t.disconnect()


def diagnose_usb(auto_fix: bool = True) -> list[dict]:
    steps: list[dict] = []

    def add(name, status, detail, fix=""):
        steps.append({"step": name, "status": status, "detail": detail, "fix": fix})

    adb = find_adb()
    if adb:
        add("1. adb (Android platform-tools)", "ok", adb)
    else:
        add("1. adb (Android platform-tools)", "fail", "adb not found on this PC.",
            "Run install.ps1 (it downloads official platform-tools), or install from developer.android.com/platform-tools.")
        return steps

    devs = list_devices(adb)
    if devs:
        add("2. Phone seen by USB", "ok", f"{len(devs)} device(s): {', '.join(devs)}")
    else:
        add("2. Phone seen by USB", "fail", "No authorized Android device in `adb devices`.",
            "Plug the phone by USB; enable Developer options → USB debugging; tap 'Allow USB debugging' on the phone; "
            "set USB mode to File transfer. Then replug.")
        return steps

    inst = companion_installed(adb, devs[0])
    if inst:
        add("3. Companion app installed", "ok", COMPANION_PACKAGE)
    elif inst is False:
        add("3. Companion app installed", "warn", f"{COMPANION_PACKAGE} not found by that exact package name.",
            "Install/build the companion from android-companion/ (scripts/build_phone_apk.ps1), open it, tap "
            "'Start USB bridge'. (If you built it under a different package id, ignore this warning.)")
    else:
        add("3. Companion app installed", "warn", "Could not query packages.", "Check the companion is installed/opened.")

    if auto_fix:
        ok, msg = ensure_reverse(adb, devs[0])
        add("4. USB tunnel (adb forward)", "ok" if ok else "fail", msg,
            "" if ok else "Is the phone still unlocked/authorized? Replug and retry.")
        if not ok:
            return steps

    ok, detail, extra = ping_phone_bridge()
    if ok:
        dev = extra.get("device", {}).get("device", {}) if isinstance(extra.get("device"), dict) else {}
        add("5. Phone NFC bridge answers", "ok",
            f"{dev.get('name', 'phone')} • Android {dev.get('android', '?')} • NFC available: {dev.get('nfc_available')}")
    else:
        add("5. Phone NFC bridge answers", "fail", f"No answer on 127.0.0.1:{ADB_PORT} ({detail}).",
            "Open the NFC Nexus Bridge companion app on the phone, tap 'Start USB bridge', keep it in foreground, "
            "then run this doctor again. Keep the phone unlocked with a tag ready to tap.")
    return steps


def format_report(steps: list[dict]) -> str:
    icon = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
    lines = []
    for s in steps:
        lines.append(f"{icon.get(s['status'], '•')} {s['step']}: {s['detail']}")
        if s.get("fix"):
            lines.append(f"   👉 Fix: {s['fix']}")
    return "\n".join(lines)


if __name__ == "__main__":
    auto = "--no-fix" not in sys.argv
    print("📱 NFC Nexus Lab — Phone Doctor (USB)\n")
    print(format_report(diagnose_usb(auto_fix=auto)))
