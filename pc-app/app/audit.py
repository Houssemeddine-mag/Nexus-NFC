"""Tamper-evident audit log (hash-chained JSONL) for a security-testing lab.

Every sensitive PC->phone action is appended with seq, timestamp, operator,
action, redacted detail, previous hash and this entry's SHA-256. Export the
file to prove (a) what was done, (b) in what order, (c) by whom - and detect
deletion/tampering of history.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone

_SECRET_RE = re.compile(r"\b[0-9A-Fa-f]{12,}\b")


def redact(text: str, keep_full: bool = False) -> str:
    if keep_full:
        return text
    def _sub(m: re.Match) -> str:
        s = m.group(0)
        return s[:4] + "…REDACTED(…" + s[-2:] + ")" if len(s) > 8 else "***"
    return _SECRET_RE.sub(_sub, str(text))


class AuditLog:
    def __init__(self, path: str | None = None, operator: str = "lab-operator"):
        self.path = path
        self.operator = operator
        self.entries: list[dict] = []
        self._prev = "0" * 64
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if line:
                            e = json.loads(line)
                            self.entries.append(e)
                            self._prev = e.get("hash", self._prev)
            except Exception:
                pass

    def append(self, action: str, detail: str = "", *, keep_secrets: bool = False) -> dict:
        entry = {
            "seq": len(self.entries) + 1,
            "ts_utc": datetime.now(timezone.utc).isoformat(),
            "epoch": round(time.time(), 3),
            "operator": self.operator,
            "action": action,
            "detail_redacted": redact(detail, keep_full=keep_secrets),
            "prev_hash": self._prev,
        }
        canonical = json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()
        entry["hash"] = hashlib.sha256(canonical).hexdigest()
        self.entries.append(entry)
        self._prev = entry["hash"]
        if self.path:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        return entry

    def verify(self) -> tuple[bool, str]:
        prev = "0" * 64
        for e in self.entries:
            if e.get("prev_hash") != prev:
                return False, f"Chain break at seq {e.get('seq')}: prev_hash mismatch"
            body = {k: e[k] for k in ("seq", "ts_utc", "epoch", "operator", "action",
                                       "detail_redacted", "prev_hash")}
            calc = hashlib.sha256(json.dumps(body, sort_keys=True,
                                             separators=(",", ":")).encode()).hexdigest()
            if calc != e.get("hash"):
                return False, f"Hash mismatch at seq {e.get('seq')}"
            prev = e["hash"]
        return True, f"OK - {len(self.entries)} entries, chain intact"

    def export_json(self, dest: str) -> None:
        with open(dest, "w", encoding="utf-8") as fh:
            json.dump({"app": "NFC Nexus Lab", "exported": datetime.now(timezone.utc).isoformat(),
                       "verify": self.verify()[1], "entries": self.entries}, fh, indent=2)
