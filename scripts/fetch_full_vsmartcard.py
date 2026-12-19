#!/usr/bin/env python3
"""
Fetch the FULL upstream virtualsmartcard tree (GPLv3) for advanced builds:
vpcd daemon, BixVReader (Windows virtual reader), pcsc-relay, ccid, remote-reader, ...

This is OPTIONAL. NFC Nexus Lab already vendors the filtered Python emulator in
third_party/vsmartcard (see UPSTREAM_NOTICE.md for what was excluded and why:
ePass/nPA identity applets and the MitM Relay hooks are not shipped in the lab app;
only use a full upstream build inside an isolated, authorized scheme lab).

Usage:  python scripts/fetch_full_vsmartcard.py [--dest DIR]
Pinned: https://github.com/frankmorgner/vsmartcard @ 3e28d7ec43c0359d1bc701bad725486588040fc5
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

UPSTREAM = "https://github.com/frankmorgner/vsmartcard.git"
PINNED = "3e28d7ec43c0359d1bc701bad725486588040fc5"


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    default_dest = os.path.join(os.path.dirname(here), "third_party", "vsmartcard-full")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dest", default=default_dest)
    args = ap.parse_args()

    print("Upstream virtualsmartcard is GPLv3 (Frank Morgner et al.).")
    print("Only fetch/use the full tree (incl. ePass/nPA/relay components) in an")
    print("isolated lab you are authorized for. See docs/VSMARTCARD.md.\n")
    if os.path.exists(os.path.join(args.dest, ".git")):
        print(f"Already present: {args.dest} (pull manually to update; pinned = {PINNED})")
        return 0
    os.makedirs(os.path.dirname(args.dest), exist_ok=True)
    for cmd in (["git", "clone", "--depth", "50", UPSTREAM, args.dest],
                ["git", "-C", args.dest, "checkout", PINNED]):
        print("+", " ".join(cmd))
        r = subprocess.run(cmd)
        if r.returncode != 0:
            print("Clone/checkout failed. Check network/git and retry.", file=sys.stderr)
            return r.returncode
    print(f"\nFull upstream ready at {args.dest} @ {PINNED}")
    print("Python package auto-detection: the adapter looks in "
          "third_party/vsmartcard-full/virtualsmartcard/src/vpicc (or set $VSMARTCARD_PATH).")
    print("Native vpcd / Windows BixVReader builds: follow upstream virtualsmartcard/win32 docs "
          "(Windows drivers must be signed for production machines).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
