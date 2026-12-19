#!/usr/bin/env bash
# NFC Nexus Lab — one-command installer (macOS / Linux).
# From the extracted folder:   ./install.sh            (add --no-launch to skip launching)
# Download mode:               NFC_NEXUS_URL=https://YOUR-URL/nfc-nexus-lab.zip ./install.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
NO_LAUNCH=0
[ "${1:-}" = "--no-launch" ] && NO_LAUNCH=1

echo "==> NFC Nexus Lab installer"
if [ ! -f "$SCRIPT_DIR/pc-app/main.py" ]; then
  if [ -z "${NFC_NEXUS_URL:-}" ]; then
    echo "App files not found next to this script and NFC_NEXUS_URL is not set." >&2
    echo "Run ./install.sh from inside the extracted nfc-nexus-lab folder, or set NFC_NEXUS_URL to your zip URL." >&2
    exit 1
  fi
  echo "Downloading from $NFC_NEXUS_URL"
  mkdir -p "$SCRIPT_DIR"
  TMPZIP="$(mktemp)"
  if command -v curl >/dev/null 2>&1; then curl -L "$NFC_NEXUS_URL" -o "$TMPZIP"; else wget -O "$TMPZIP" "$NFC_NEXUS_URL"; fi
  python3 -m zipfile -e "$TMPZIP" "$SCRIPT_DIR"
  # Handle one-folder-deep archives (repo-main/...)
  if [ ! -f "$SCRIPT_DIR/pc-app/main.py" ]; then
    FOUND="$(find "$SCRIPT_DIR" -maxdepth 3 -path '*/pc-app/main.py' | head -1 || true)"
    [ -n "$FOUND" ] && SCRIPT_DIR="$(dirname "$(dirname "$FOUND")")"
  fi
fi
[ -f "$SCRIPT_DIR/pc-app/main.py" ] || { echo "pc-app/main.py not found — check the download." >&2; exit 1; }
echo "    [OK] App found at $SCRIPT_DIR"

command -v python3 >/dev/null 2>&1 || { echo "Python 3.10+ is required: install from https://www.python.org/downloads/ or your package manager, then re-run." >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || { echo "Python >= 3.10 required (found: $(python3 --version))" >&2; exit 1; }
echo "    [OK] $(python3 --version)"

PCAPP="$SCRIPT_DIR/pc-app"
[ -x "$PCAPP/.venv/bin/python" ] || python3 -m venv "$PCAPP/.venv"
VPY="$PCAPP/.venv/bin/python"
echo "==> Installing dependencies"
"$VPY" -m pip install --upgrade pip --quiet
"$VPY" -m pip install -r "$PCAPP/requirements.txt"
echo "    [OK] Dependencies installed"

echo "==> Checking adb (USB phone mode)"
if command -v adb >/dev/null 2>&1; then
  echo "    [OK] adb: $(command -v adb)"
elif [ -x "$SCRIPT_DIR/tools/platform-tools/adb" ]; then
  echo "    [OK] adb in project tools"
else
  echo "    [!] adb not found — install Android platform-tools (e.g. apt install adb / brew install --cask android-platform-tools)"
  echo "        Bluetooth SPP mode works without adb. See docs/PHONE_SETUP.md."
fi

echo "==> Verification (demo + phone-path proof)"
"$VPY" "$PCAPP/main.py" --demo | tail -3
"$VPY" "$SCRIPT_DIR/scripts/test_phone_bridge.py" | tail -2
echo "    [OK] Verification passed"

cat > "$PCAPP/NFCNexusLab.sh" <<'EOF'
#!/usr/bin/env bash
cd "$(dirname "$0")"
exec .venv/bin/python main.py
EOF
chmod +x "$PCAPP/NFCNexusLab.sh"

echo
echo "============================================================"
echo " NFC Nexus Lab installed. Launch:  $PCAPP/NFCNexusLab.sh"
echo " Phone (USB): enable USB debugging, start the companion"
echo " bridge on the phone, then Home -> My phone by USB cable."
echo "============================================================"

if [ "$NO_LAUNCH" -eq 0 ]; then
  echo "==> Launching..."
  nohup "$PCAPP/NFCNexusLab.sh" >/dev/null 2>&1 &
fi
