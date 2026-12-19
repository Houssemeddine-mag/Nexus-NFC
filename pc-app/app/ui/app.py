"""The rewritten NFC Nexus Lab desktop application.

Design goals: one obvious next action, plain words, no hidden failures, and an
always-visible activity log. Advanced features live behind 'Expert tools' so the
everyday flow stays calm.
"""
from __future__ import annotations

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import theme as T
from .content import HELP_STEPS, HELP_TROUBLESHOOT, STANDARDS_TEXT, WELCOME

KIND_PRACTICE = "🎓 Practice — no phone needed"
KIND_USB = "📱 My phone — USB cable"
KIND_BT = "📱 My phone — Bluetooth"
KIND_PHONE_SIM = "🧪 Practice phone — simulated USB"
KIND_BLE = "Bluetooth LE (phone, GATT)"
KIND_VIRTUAL = "VirtualSmartcard upstream (iso7816/cryptoflex in target)"

FRIENDLY = {
    "POLL_TAG": "read the card", "READ_MEMORY": "read card memory",
    "READ_MEMORY_FULL": "read the whole card", "WRITE_NDEF": "write to the card",
    "WRITE_BLOCK": "write a block", "FORMAT_NDEF": "format the card",
    "ERASE": "erase the card", "AUTHENTICATE": "check the password",
    "SET_NTAG_PASSWORD": "password-protect the card",
    "REMOVE_PASSWORD_PROTECTION": "remove password protection",
    "LOCK_TAG": "lock the card", "MAKE_READ_ONLY": "make the card read-only",
    "APDU": "send a smart-card command", "ISO15693": "send a Type-5 command",
    "SET_AFI": "change the Type-5 AFI", "CYCLE_SIM_TAG": "switch the demo card",
}


class NexusApp:
    def __init__(self, root: tk.Tk, *, make_transport, is_practice_kind,
                 audit_path: str, version: str):
        self.root = root
        self.make_transport = make_transport
        self.is_practice_kind = is_practice_kind
        self.version = version
        self.audit_path = audit_path

        from app.audit import AuditLog
        from app.card_library import CardLibrary
        from app.simulator import SimulatorTransport

        self.audit = AuditLog(path=audit_path, operator="lab-operator")
        self.library = CardLibrary()
        self.transport = SimulatorTransport()
        self.kind = KIND_PRACTICE
        self.last_tag: dict = {}
        self.last_memory = b""
        self.copy_source_hex = ""
        self.undo_ndef_hex: str | None = None
        self.writes_verified = 0
        self.connected = False

        self.operator = tk.StringVar(value="lab-operator")
        self.conn_text = tk.StringVar(value="Not connected — using Practice mode")
        self.status_text = tk.StringVar(value=WELCOME.splitlines()[0])
        self.expert = tk.BooleanVar(value=False)
        self.com_port = tk.StringVar(value="")
        self.ble_address = tk.StringVar(value="")
        self.home_kind = tk.StringVar(value="Website link")
        self.home_value = tk.StringVar(value="https://example.com")
        self.batch_text = tk.StringVar(value="0 cards written and verified this session")
        self.pwd = tk.StringVar(value="")
        self.save_name = tk.StringVar(value="")
        self.mem_offset = tk.StringVar(value="0")
        self.mem_length = tk.StringVar(value="128")
        self.write_unit = tk.StringVar(value="4")
        self.write_data = tk.StringVar(value="")
        self.apdu_hex = tk.StringVar(value="00A4040007D2760000850101")
        self.iso_hex = tk.StringVar(value="0200")
        self.cmac_key = tk.StringVar(value="")
        self.cmac_msg = tk.StringVar(value="")
        self.div_master = tk.StringVar(value="")
        self.div_uid = tk.StringVar(value="")
        self.sun_key = tk.StringVar(value="")
        self.sun_uid = tk.StringVar(value="")
        self.sun_counter = tk.StringVar(value="00000000")
        self.vc_type = tk.StringVar(value="iso7816")
        self.vc_apdu = tk.StringVar(value="00A40000023F00")

        self._build_shell()
        self._build_home()
        self._build_cards()
        self._build_tools()
        self._build_help()
        self._apply_expert()
        self._refresh_library()
        self._refresh_audit()
        self._set_status("Ready. Connect a phone, or press READ CARD in Practice mode.", "info")

    # ------------------------------------------------------------------ shell
    def _build_shell(self):
        root = self.root
        root.title(f"NFC Nexus Lab {self.version} — card workbench")
        root.geometry("1240x720")
        root.minsize(1000, 620)
        T.setup(root)

        head = tk.Frame(root, bg=T.SURFACE, height=76)
        head.pack(side="top", fill="x")
        tk.Label(head, text="NFC NEXUS LAB", bg=T.SURFACE, fg=T.ACCENT,
                 font=T.f(19, "bold")).pack(side="left", padx=(20, 8), pady=14)
        tk.Label(head, text="Read and write cards with your phone", bg=T.SURFACE,
                 fg=T.MUTED, font=T.f(10)).pack(side="left", pady=14)
        pill = tk.Label(head, textvariable=self.conn_text, bg=T.CARD, fg=T.SUCCESS,
                        font=T.f(10, "bold"), padx=12, pady=6)
        pill.pack(side="right", padx=12)
        self.conn_pill = pill
        ttk.Checkbutton(head, text="Expert tools", variable=self.expert,
                        command=self._apply_expert).pack(side="right", padx=(4, 12))

        body = tk.Frame(root, bg=T.BG)
        body.pack(side="top", fill="both", expand=True)

        nav = tk.Frame(body, bg=T.SURFACE, width=190)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        tk.Label(nav, text="MENU", bg=T.SURFACE, fg=T.MUTED,
                 font=T.f(9, "bold")).pack(anchor="w", padx=18, pady=(18, 6))
        self.nav_buttons = {}
        for key, text, cmd in (
            ("home", "  Home", lambda: self._show("home")),
            ("cards", "  My Cards", lambda: self._show("cards")),
            ("tools", "  Expert tools", lambda: self._show("tools")),
            ("help", "  Help", lambda: self._show("help")),
        ):
            b = ttk.Button(nav, text=text, command=cmd, style="Nav.TButton")
            b.pack(fill="x", padx=8, pady=3)
            self.nav_buttons[key] = b
        tk.Label(nav, text="Made for tags you own\nor are authorized to test.",
                 bg=T.SURFACE, fg=T.MUTED, font=T.f(9),
                 justify="left", wraplength=160).pack(side="bottom", padx=18, pady=18)

        self.content = tk.Frame(body, bg=T.BG)
        self.content.pack(side="left", fill="both", expand=True)
        self.sections: dict[str, tk.Frame] = {}

        log_outer = tk.Frame(root, bg=T.BORDER, padx=1, pady=1, height=140)
        log_outer.pack(side="bottom", fill="x", padx=10, pady=(0, 10))
        log_outer.pack_propagate(False)
        log = tk.Frame(log_outer, bg=T.CARD)
        log.pack(fill="both", expand=True)
        top = tk.Frame(log, bg=T.CARD)
        top.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(top, text="ACTIVITY", bg=T.CARD, fg=T.ACCENT,
                 font=T.f(10, "bold")).pack(side="left")
        ttk.Button(top, text="Save log", style="Ghost.TButton",
                   command=self._save_log).pack(side="right", padx=2)
        ttk.Button(top, text="Clear", style="Ghost.TButton",
                   command=lambda: self._set_text(self.log_box, "")).pack(side="right", padx=2)
        self.log_box = T.textbox(log, height=5)
        self.log_box.pack(fill="both", expand=True, padx=8, pady=6)

    def _section(self, key: str):
        f = tk.Frame(self.content, bg=T.BG)
        self.sections[key] = f
        return f

    def _show(self, key: str):
        if key == "tools" and not self.expert.get():
            self.expert.set(True)
            self._apply_expert()
        for k, f in self.sections.items():
            if k == key:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        self.nav_buttons[key].configure(style="Primary.TButton")
        for k, b in self.nav_buttons.items():
            if k != key:
                b.configure(style="Nav.TButton")
        self.root.update_idletasks()

    def _apply_expert(self):
        state = "normal" if self.expert.get() else "disabled"
        self.nav_buttons["tools"].configure(state=state)

    # ------------------------------------------------------------- shared ops
    def _log(self, msg: str, kind: str = "info"):
        import time
        icon = {"info": "•", "ok": "✓", "warn": "!", "error": "x", "step": "→"}.get(kind, "•")
        self.log_box.insert("end", f"[{time.strftime('%H:%M:%S')}] {icon} {msg}\n")
        self.log_box.see("end")
        if int(self.log_box.index("end").split(".")[0]) > 500:
            self.log_box.delete("1.0", "100.0")

    @staticmethod
    def _set_text(widget, text: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")

    def _set_status(self, text: str, kind: str = "info"):
        self.status_text.set(text)
        color = {"info": T.TEXT, "ok": T.SUCCESS, "warn": T.WARN, "error": T.DANGER}.get(kind, T.TEXT)
        try:
            self.status_label.configure(foreground=color)
        except Exception:
            pass
        self._log(text, kind)

    def _set_conn(self, text: str, ok: bool):
        self.conn_text.set(text)
        self.conn_pill.configure(fg=T.SUCCESS if ok else T.MUTED)

    def _save_log(self):
        dest = filedialog.asksaveasfilename(defaultextension=".txt",
                                            initialfile="nfc-activity.txt",
                                            filetypes=[("Text", "*.txt")])
        if dest:
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(self.log_box.get("1.0", "end"))

    def _send(self, cmd: dict, label: str, *, sensitive: bool = False) -> dict:
        friendly = FRIENDLY.get(label, label.replace("_", " ").lower())
        try:
            self.audit.operator = self.operator.get().strip() or "lab-operator"
            resp = self.transport.send(cmd)
            self.audit.append(label, json.dumps(cmd)[:800], keep_secrets=False)
            self._refresh_audit()
            if not resp.get("ok", True):
                err = resp.get("error") or resp.get("note") or "the reader said no"
                self._status_only(f"Couldn't {friendly}: {err}", "warn")
                self._log(f"Couldn't {friendly}: {err}", "warn")
            else:
                self._status_only(f"Done: {friendly}.", "ok")
                if label != "PING":
                    self._log(f"Done: {friendly}.", "ok")
            return resp
        except Exception as exc:
            from app.friendly_errors import explain_error
            expl = explain_error(exc, friendly)
            self.audit.append(label + " FAILED", expl["technical"])
            self._refresh_audit()
            self._status_only(f"{expl['title']} — see Activity for the fix.", "error")
            self._log(f"{expl['title']}: {expl['what']}", "error")
            for fix in expl["fixes"][:2]:
                self._log(f"Fix: {fix}", "step")
            return {"ok": False, "error": expl["technical"]}

    def _status_only(self, text: str, kind: str = "info"):
        self.status_text.set(text)
        color = {"info": T.TEXT, "ok": T.SUCCESS, "warn": T.WARN, "error": T.DANGER}.get(kind, T.TEXT)
        try:
            self.status_label.configure(foreground=color)
        except Exception:
            pass

    # ------------------------------------------------------------------ Home
    def _build_home(self):
        home = T.scrollable(self._section("home"))
        self.home_canvas = home._canvas

        # Status strip (always visible on Home)
        strip = T.card(home, padx=16, pady=(14, 8))
        self.status_label = ttk.Label(strip, textvariable=self.status_text, style="Card.TLabel",
                                      wraplength=950, justify="left")
        self.status_label.pack(anchor="w", padx=14, pady=10)

        # STEP 1 — connect
        c = T.card(home, padx=16, pady=6)
        T.section(c, "Step 1 — Connect a reader", "Choose how you want to read cards. You can change this any time.")
        row = tk.Frame(c, bg=T.CARD)
        row.pack(fill="x", padx=14, pady=(0, 6))
        T.button(row, "Connect to my phone (USB)", self._connect_usb, style="Primary.TButton", padx=6)
        T.button(row, "Practice — no phone needed", self._connect_practice, style="Success.TButton", padx=6)
        T.button(row, "Disconnect", self._disconnect, style="Ghost.TButton", padx=6)
        more = tk.Frame(c, bg=T.CARD)
        more.pack(fill="x", padx=14, pady=(0, 10))
        ttk.Label(more, text="Other options", style="CardMuted.TLabel").pack(side="left", padx=(0, 8))
        T.button(more, "Bluetooth (COM port)", self._connect_bt, padx=3)
        T.button(more, "Practice phone (USB simulation)", self._connect_phone_sim, padx=3)
        ttk.Entry(more, textvariable=self.com_port, width=10).pack(side="left", padx=4)
        ttk.Label(more, text="COM port (optional)", style="CardMuted.TLabel").pack(side="left")

        # STEP 2 — read
        r = T.card(home, padx=16, pady=6)
        T.section(r, "Step 2 — Read the card", "Hold the card flat against the phone's NFC area (usually the middle of the back).")
        rrow = tk.Frame(r, bg=T.CARD)
        rrow.pack(fill="x", padx=14, pady=(0, 8))
        T.button(rrow, "READ CARD", self._poll, style="Big.TButton", padx=0)
        T.button(rrow, "Switch demo card", self._cycle_demo, padx=10)
        ttk.Label(rrow, textvariable=self.batch_text, style="CardMuted.TLabel").pack(side="left", padx=10)

        result = tk.Frame(r, bg=T.CARD_ALT, padx=1, pady=1)
        result.pack(fill="x", padx=14, pady=(0, 12))
        inner = tk.Frame(result, bg=T.CARD_ALT)
        inner.pack(fill="x")
        self.badge = tk.Label(inner, text="No card read yet", bg=T.CARD, fg=T.MUTED,
                              font=T.f(11, "bold"), padx=10, pady=4)
        self.badge.pack(anchor="w", padx=12, pady=(10, 4))
        self.summary = ttk.Label(inner, text="Card: —    UID: —    Memory: —    Content: —",
                                 style="Card.TLabel", wraplength=950, justify="left")
        self.summary.pack(anchor="w", padx=12, pady=2)
        self.explain_box = T.textbox(inner, height=10, mono=False)
        self.explain_box.configure(state="disabled")
        self.explain_box.pack(fill="x", padx=12, pady=(6, 12))

        # STEP 3 — write
        w = T.card(home, padx=16, pady=6)
        T.section(w, "Step 3 — Write something (verified afterwards)",
                  "Pick a ready-made content type or type your own. We read the card back to confirm.")
        wrow = tk.Frame(w, bg=T.CARD)
        wrow.pack(fill="x", padx=14, pady=(0, 4))
        from app.knowledge import TEMPLATES
        self.home_kind.set(next(iter(TEMPLATES)))
        ttk.Combobox(wrow, textvariable=self.home_kind, state="readonly", width=26,
                     values=list(TEMPLATES)).pack(side="left", padx=3)
        ttk.Entry(wrow, textvariable=self.home_value, width=52).pack(side="left", padx=3)
        T.button(wrow, "Write & verify", self._write_template, style="Primary.TButton", padx=6)
        T.button(wrow, "Undo last write", self._undo_write, padx=3)
        self.template_help = ttk.Label(w, text="", style="CardMuted.TLabel", wraplength=950, justify="left")
        self.template_help.pack(anchor="w", padx=14, pady=(0, 8))
        try:
            self.template_help.configure(text=TEMPLATES[self.home_kind.get()]["help"])
        except Exception:
            pass

        # Protection and saving
        p = T.card(home, padx=16, pady=6)
        T.section(p, "Protect or save this card",
                  "A password can be removed later. Making a card read-only cannot be undone.")
        prow = tk.Frame(p, bg=T.CARD)
        prow.pack(fill="x", padx=14, pady=(0, 4))
        ttk.Entry(prow, textvariable=self.pwd, width=14).pack(side="left", padx=3)
        ttk.Label(prow, text="4-byte hex password (e.g. A1B2C3D4)", style="CardMuted.TLabel").pack(side="left", padx=4)
        T.button(prow, "Protect writes", self._protect, padx=3)
        T.button(prow, "Remove protection", self._unprotect, padx=3)
        T.button(prow, "Make permanently read-only", self._lock, style="Danger.TButton", padx=3)
        srow = tk.Frame(p, bg=T.CARD)
        srow.pack(fill="x", padx=14, pady=(2, 12))
        ttk.Entry(srow, textvariable=self.save_name, width=24).pack(side="left", padx=3)
        T.button(srow, "Save to My Cards", self._save_card, padx=3)
        T.button(srow, "Copy content to blank card", self._copy_blank, padx=3)

        tk.Label(home, text="A sticker can never change the physical chip. What changes is the content, "
                            "whether writes need a password, or whether the card becomes permanently read-only.",
                 bg=T.BG, fg=T.MUTED, font=T.f(9), wraplength=980,
                 justify="left").pack(anchor="w", padx=18, pady=10)

    def _connect_usb(self):
        self._log("Preparing USB connection to the phone…", "step")
        try:
            from app import bridge as B
            from app import phone_doctor as PD
            msg = B.adb_reverse_setup()
            self._log(f"USB tunnel: {msg}", "ok" if "OK" in msg else "warn")
            adb = PD.find_adb()
            devs = PD.list_devices(adb) if adb else []
            self._log(f"ADB devices: {', '.join(devs) if devs else 'none'}",
                      "ok" if devs else "warn")
            if not devs:
                messagebox.showinfo("Phone not found", "Connect the phone by USB, set USB mode to File transfer, "
                                    "and accept the 'Allow USB debugging' prompt. Then press Connect again.")
                return
        except Exception as exc:
            self._log(f"USB pre-check: {exc}", "warn")
        self._connect(KIND_USB)

    def _connect_practice(self):
        self._connect(KIND_PRACTICE)

    def _connect_phone_sim(self):
        self._connect(KIND_PHONE_SIM)

    def _connect_bt(self):
        self._connect(KIND_BT)

    def _connect(self, kind: str):
        try:
            self.transport.disconnect()
        except Exception:
            pass
        target = self.com_port.get().strip() if "Bluetooth" in kind else ""
        try:
            t = self.make_transport(kind, target)
            self.transport = t
            self.kind = kind
            def waiting(n, _e):
                self._log(f"Waiting for the phone bridge (attempt {n}/6). Keep the bridge app open.", "step")
                self.root.update_idletasks()
            if hasattr(t, "connect") and "retries" in t.connect.__code__.co_varnames:
                resp = t.connect(retries=6, delay=1.0, on_attempt=waiting)
            else:
                resp = t.connect()
            device = resp.get("device", "ready") if isinstance(resp, dict) else "ready"
            if isinstance(device, dict):
                device = device.get("name") or device.get("device") or "phone"
            self.connected = True
            self._set_conn(f"Connected: {device}", True)
            self._set_status(f"Connected to {device}. Hold a card at the reader and press READ CARD.", "ok")
            self.audit.append("CONNECT", f"{kind} -> {str(resp)[:200]}")
            self._poll()
        except Exception as exc:
            from app.friendly_errors import explain_error
            expl = explain_error(exc, "connecting")
            self._set_conn("Not connected — choose Practice or try again", False)
            self._set_status(f"{expl['title']} — see Activity for fixes.", "error")
            for fix in expl["fixes"]:
                self._log(f"Fix: {fix}", "step")
            self.audit.append("CONNECT_FAILED", expl["technical"])
            messagebox.showerror(expl["title"], expl["what"] + "\n\n" + "\n".join(expl["fixes"]))

    def _disconnect(self):
        try:
            self.transport.disconnect()
        except Exception:
            pass
        server = getattr(self.transport, "_mock_phone_server", None)
        if server:
            try:
                server.stop()
            except Exception:
                pass
        from app.simulator import SimulatorTransport
        self.transport = SimulatorTransport()
        self.kind = KIND_PRACTICE
        self.connected = False
        self.last_tag = {}
        self.last_memory = b""
        self._set_conn("Not connected — using Practice mode", False)
        self._set_status("Disconnected. Practice mode is ready — press READ CARD.", "info")
        self._refresh_home()

    def _poll(self):
        resp = self._send({"op": "POLL_TAG"}, "POLL_TAG")
        from app.protocols import enrich_tag_info
        tag = enrich_tag_info(resp.get("tag", {}) or {})
        self.last_tag = tag
        self._update_inspector(tag, resp)
        self._refresh_home()
        if tag:
            name = tag.get("model_guess") or tag.get("family") or "card"
            self._log(f"Card read: {name} (UID {tag.get('uid')}).", "ok")
        else:
            self._log("No card in the field. Hold a card at the reader for a second, then press READ CARD again.", "warn")

    def _cycle_demo(self):
        self._send({"op": "CYCLE_SIM_TAG"}, "CYCLE_SIM_TAG")
        self._poll()

    def _read_full_memory(self) -> bytes:
        size = int(self.last_tag.get("memory_bytes") or 0)
        if size <= 0:
            return b""
        try:
            r = self._send({"op": "READ_MEMORY", "offset": 0, "length": size}, "READ_MEMORY_FULL")
            data = bytes.fromhex(r.get("data_hex", ""))
            return data if len(data) == size else b""
        except Exception:
            return b""

    def _write_ndef(self, ndef: bytes, label: str = "WRITE_NDEF") -> dict:
        from app import protocols as P
        try:
            before = self._read_full_memory()
            prev = P.parse_type2_tlv(before) if before else None
            self.undo_ndef_hex = (prev or bytes.fromhex(self.last_tag.get("ndef_hex") or "")).hex().upper() or None
        except Exception:
            self.undo_ndef_hex = self.last_tag.get("ndef_hex") or None
        r = self._send({"op": "WRITE_NDEF", "ndef_hex": ndef.hex().upper()}, label)
        if not r.get("ok"):
            self._set_status("Write refused: " + str(r.get("error") or "the card said no"), "error")
            return {"ok": False, "verified": False}
        self._poll()
        got = (self.last_tag.get("ndef_hex") or "").upper()
        verified = False
        try:
            verified = bytes.fromhex(got) == ndef
        except Exception:
            pass
        if verified:
            self.writes_verified += 1
            self.batch_text.set(f"{self.writes_verified} cards written and verified this session")
            self.audit.append("WRITE_VERIFIED", f"{label} ndef_bytes={len(ndef)}")
            self._set_status("Written and verified — the card contains exactly what you sent.", "ok")
        else:
            self.audit.append("WRITE_UNVERIFIED", "write ok but read-back differed (card moved?)")
            self._set_status("Write reported success but read-back differed. Hold the card still and press READ CARD.", "warn")
        return {"ok": True, "verified": verified}

    def _write_template(self):
        from app import protocols as P
        from app.knowledge import TEMPLATES, template_record
        name = self.home_kind.get()
        value = self.home_value.get().strip()
        if name in TEMPLATES:
            rec = template_record(name)
        elif name == "Link":
            rec = P.encode_uri_record(value)
        else:
            rec = P.encode_text_record(value)
        self._write_ndef(P.encode_ndef([rec]), "HOME_WRITE_NDEF")

    def _undo_write(self):
        if not self.undo_ndef_hex:
            messagebox.showinfo("Undo", "Nothing to undo yet. A successful write remembers the previous content.")
            return
        if not messagebox.askyesno("Undo write", "Restore the content that was on the card before your last write?"):
            return
        try:
            self._write_ndef(bytes.fromhex(self.undo_ndef_hex), "UNDO_WRITE_NDEF")
        except Exception as exc:
            self._set_status(f"Could not undo: {exc}", "error")

    def _password(self) -> str | None:
        pwd = "".join(self.pwd.get().split()).upper()
        if len(pwd) != 8:
            messagebox.showwarning("Password", "NTAG passwords are 4 bytes = 8 hex characters, e.g. A1B2C3D4.\n"
                                               "Write it down: a forgotten password cannot be recovered.")
            return None
        try:
            bytes.fromhex(pwd)
        except ValueError:
            messagebox.showwarning("Password", "Use hex characters only (0-9, A-F).")
            return None
        return pwd

    def _protect(self):
        pwd = self._password()
        if not pwd:
            return
        if not messagebox.askyesno("Protect writes", "Anyone can still READ this card, but writing will need the password. "
                                                     "You can remove it later if you know the password. Continue?"):
            return
        self._send({"op": "SET_NTAG_PASSWORD", "pwd_hex": pwd, "auth0": 4}, "SET_NTAG_PASSWORD", sensitive=True)
        self._poll()

    def _unprotect(self):
        pwd = self._password()
        if not pwd:
            return
        if not messagebox.askyesno("Remove protection", "Remove password protection so the card is writable again?"):
            return
        self._send({"op": "REMOVE_PASSWORD_PROTECTION", "pwd_hex": pwd},
                   "REMOVE_PASSWORD_PROTECTION", sensitive=True)
        self._poll()

    def _lock(self):
        if messagebox.askyesno("Permanent lock", "This cannot be undone: the card can never be written again. Continue?"):
            if simpledialog.askstring("Confirm permanent lock", "Type LOCK to confirm:") == "LOCK":
                self._send({"op": "MAKE_READ_ONLY", "confirm": "LOCK"}, "MAKE_READ_ONLY")
                self._poll()

    def _save_card(self):
        if not self.last_tag:
            messagebox.showinfo("My Cards", "Read a card first, then save it here.")
            return
        name = self.save_name.get().strip() or self.last_tag.get("model_guess") or "My card"
        self.library.add(name, self.last_tag, self.last_memory or None, notes="Saved from Home")
        self._refresh_library()
        self._set_status(f"Saved '{name}' to My Cards.", "ok")

    def _copy_blank(self):
        src = self.copy_source_hex or self.last_tag.get("ndef_hex")
        if not src:
            messagebox.showinfo("Copy content", "First READ a card that has content. Then place a blank writable card "
                                                "and press this again.")
            return
        if not messagebox.askyesno("Copy content", "Copy the content you just read onto the card now in the field? "
                                                   "Only copy cards you own."):
            return
        try:
            self._write_ndef(bytes.fromhex(src), "COPY_NDEF_TO_TAG")
        except Exception as exc:
            self._set_status(f"Copy failed: {exc}", "error")

    def _refresh_home(self):
        if not hasattr(self, "explain_box"):
            return
        tag = self.last_tag
        if not tag:
            self.badge.configure(text="No card read yet", fg=T.MUTED, bg=T.CARD)
            self.summary.configure(text="Card: —    UID: —    Memory: —    Content: —")
            self._set_text(self.explain_box, WELCOME)
            return
        from app import knowledge as K
        from app import protocols as P
        mem = b""
        if self.is_practice_kind(self.kind) and tag.get("memory_bytes") and int(tag.get("unit_bytes") or 0) == 4:
            mem = self._read_full_memory()
        self.last_memory = mem
        records = tag.get("ndef_records") or None
        if not records and tag.get("ndef_hex"):
            try:
                records = P.parse_ndef(bytes.fromhex(tag["ndef_hex"]))
            except Exception:
                records = None
        self.copy_source_hex = ""
        if mem:
            try:
                ndef = P.parse_type2_tlv(mem)
                if ndef:
                    self.copy_source_hex = ndef.hex().upper()
                    records = P.parse_ndef(ndef)
            except Exception:
                pass
        elif tag.get("ndef_hex"):
            self.copy_source_hex = tag["ndef_hex"]
        try:
            expl = K.explain_tag(tag, mem or None, records)
        except Exception as exc:
            self._set_text(self.explain_box, f"Could not explain this card yet: {exc}")
            return
        state = expl.get("writable", {})
        mode = state.get("mode", "unknown")
        color = T.DANGER if mode == "permanently_read_only" else (T.WARN if "password" in mode else T.SUCCESS)
        self.badge.configure(text=state.get("title", "Card state unknown"), fg=color, bg=T.CARD)
        content = "none"
        if records:
            parts = []
            for rec in records[:2]:
                decoded = rec.get("decoded")
                if isinstance(decoded, dict):
                    part = decoded.get("text") or decoded.get("uri") or decoded.get("kind")
                else:
                    part = decoded
                parts.append(str(part or rec.get("type_text") or "data"))
            content = ", ".join(parts)
        self.summary.configure(text=(
            f"Card: {tag.get('model_guess') or tag.get('family') or 'unknown'}    "
            f"UID: {tag.get('uid') or '—'}    "
            f"Memory: {tag.get('memory_bytes', '?')} bytes    "
            f"Content: {content[:90]}"
        ))
        self._set_text(self.explain_box, expl["text"])

    def _update_inspector(self, tag: dict, resp: dict):
        if not hasattr(self, "inspector_box"):
            return
        if not tag:
            self._set_text(self.inspector_box, "No tag detected. " + json.dumps(resp, indent=2)[:600])
            return
        lines = [
            "TAG INSPECTOR", "",
            f"Model (guess): {tag.get('model_guess') or tag.get('model')}",
            f"Family: {tag.get('family')}    Standard: {tag.get('standard')}",
            f"UID: {tag.get('uid')} ({tag.get('uid_len_bytes')} bytes, maker {tag.get('manufacturer_id')})",
            f"SAK / ATQA: {tag.get('sak')} / {tag.get('atqa')}    ATS: {tag.get('ats') or '—'}",
            f"Phone techs: {', '.join(tag.get('android_techs') or [])}",
            f"Memory: {tag.get('memory_bytes')} bytes ({tag.get('units')} x {tag.get('unit_bytes')}B)",
            "", "Security capabilities:",
        ]
        lines += [f"  • {s}" for s in tag.get("security_capabilities", [])]
        lines += ["", "Memory map:"] + list(tag.get("memory_map", []))
        for rec in tag.get("ndef_records", []):
            lines.append(f"NDEF: {rec.get('type_text')} → {rec.get('decoded')}")
        self._set_text(self.inspector_box, "\n".join(lines))

    # -------------------------------------------------------------- My Cards
    def _build_cards(self):
        f = self._section("cards")
        head = tk.Frame(f, bg=T.BG)
        head.pack(fill="x", padx=20, pady=(18, 6))
        ttk.Label(head, text="My Cards", style="H1.TLabel").pack(side="left")
        T.button(head, "Refresh", self._refresh_library, style="Ghost.TButton", padx=8)
        ttk.Label(f, text="Snapshots of cards you have read. Compare two cards or export a report.",
                  style="Subtitle.TLabel").pack(anchor="w", padx=20)
        pane = T.card(f, padx=20, pady=10)
        self.cards_list = tk.Listbox(pane, bg=T.INPUT_BG, fg=T.TEXT, selectbackground=T.ACCENT_DARK,
                                     selectforeground="#FFFFFF", font=T.f(10), height=12,
                                     borderwidth=0, highlightthickness=0)
        self.cards_list.pack(fill="both", expand=True, padx=10, pady=10)
        bar = tk.Frame(f, bg=T.BG)
        bar.pack(fill="x", padx=20, pady=6)
        T.button(bar, "View card", self._card_view, padx=4)
        T.button(bar, "Compare selected (2)", self._card_compare, padx=4)
        T.button(bar, "Export HTML report", self._card_export, padx=4)
        T.button(bar, "Use as write source", self._card_source, padx=4)
        T.button(bar, "Delete", self._card_delete, style="Danger.TButton", padx=4)
        self.card_detail = T.textbox(f, height=10)
        self.card_detail.configure(state="disabled")
        self.card_detail.pack(fill="both", expand=True, padx=20, pady=(6, 16))

    def _selected_cards(self):
        out = []
        for i in self.cards_list.curselection():
            if i < len(self.library.cards):
                out.append(self.library.cards[i])
        return out

    def _refresh_library(self):
        if not hasattr(self, "cards_list"):
            return
        self.cards_list.delete(0, "end")
        for c in self.library.cards:
            self.cards_list.insert("end", f"{c.get('name', 'Card')}   •   {c.get('saved_at', '')[:19]}   •   {c.get('tag', {}).get('uid', '')}")

    def _card_view(self):
        cards = self._selected_cards()
        if not cards:
            messagebox.showinfo("My Cards", "Select a card in the list first.")
            return
        c = cards[0]
        text = f"Name: {c.get('name')}\nSaved: {c.get('saved_at')}\nID: {c.get('id')}\n\n"
        for k, v in c.get("tag", {}).items():
            text += f"{k}: {v}\n"
        text += f"\nNotes: {c.get('notes', '')}\nMemory SHA256: {c.get('memory_sha256', '')[:16]}…"
        self._set_text(self.card_detail, text)

    def _card_compare(self):
        cards = self._selected_cards()
        if len(cards) < 2:
            messagebox.showinfo("Compare", "Select two cards in the list (hold Ctrl while clicking).")
            return
        self._set_text(self.card_detail, "\n".join(self.library.diff(cards[0], cards[1])))

    def _card_export(self):
        cards = self._selected_cards()
        if not cards:
            messagebox.showinfo("Export", "Select a card first.")
            return
        dest = filedialog.asksaveasfilename(defaultextension=".html",
                                            initialfile="nfc-card-report.html",
                                            filetypes=[("HTML", "*.html")])
        if dest:
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(self.library.html_report(cards[0]))
            self._set_status(f"Report saved to {dest}", "ok")

    def _card_source(self):
        cards = self._selected_cards()
        if not cards:
            messagebox.showinfo("Write source", "Select a card first.")
            return
        import binascii
        mem = cards[0].get("memory_hex") or ""
        if not mem:
            messagebox.showinfo("Write source", "That snapshot has no stored memory to copy.")
            return
        try:
            from app.protocols import parse_type2_tlv
            ndef = parse_type2_tlv(bytes.fromhex(mem))
            if ndef:
                self.copy_source_hex = ndef.hex().upper()
                self._set_status("Content loaded. Place a blank card and press 'Copy content to blank card' on Home.", "ok")
            else:
                self._set_status("No NDEF message found in that snapshot.", "warn")
        except Exception as exc:
            self._set_status(f"Could not load content: {exc}", "error")

    def _card_delete(self):
        cards = self._selected_cards()
        if not cards or not messagebox.askyesno("Delete", "Delete the selected card snapshot?"):
            return
        self.library.delete(cards[0]["id"])
        self._refresh_library()
        self._set_text(self.card_detail, "")

    # ----------------------------------------------------------- Expert tools
    def _build_tools(self):
        f = self._section("tools")
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True, padx=14, pady=12)
        self.tools_nb = nb

        # Inspector
        insp = tk.Frame(nb, bg=T.BG)
        nb.add(insp, text="Inspector")
        row = tk.Frame(insp, bg=T.BG)
        row.pack(fill="x", padx=10, pady=8)
        T.button(row, "Refresh", self._poll, padx=4)
        T.button(row, "Switch demo card", self._cycle_demo, padx=4)
        ttk.Entry(row, textvariable=self.operator, width=18).pack(side="left", padx=8)
        ttk.Label(row, text="Operator for audit log", style="Muted.TLabel").pack(side="left")
        self.inspector_box = T.textbox(insp, height=20)
        self.inspector_box.configure(state="disabled")
        self.inspector_box.pack(fill="both", expand=True, padx=10, pady=6)

        # Memory
        mem = tk.Frame(nb, bg=T.BG)
        nb.add(mem, text="Memory")
        r1 = tk.Frame(mem, bg=T.BG)
        r1.pack(fill="x", padx=10, pady=8)
        ttk.Label(r1, text="Offset", style="Muted.TLabel").pack(side="left")
        ttk.Entry(r1, textvariable=self.mem_offset, width=8).pack(side="left", padx=4)
        ttk.Label(r1, text="Length", style="Muted.TLabel").pack(side="left", padx=8)
        ttk.Entry(r1, textvariable=self.mem_length, width=8).pack(side="left", padx=4)
        T.button(r1, "Read memory", self._mem_read, padx=8)
        self.mem_box = T.textbox(mem, height=14)
        self.mem_box.pack(fill="both", expand=True, padx=10, pady=4)
        r2 = tk.Frame(mem, bg=T.BG)
        r2.pack(fill="x", padx=10, pady=6)
        ttk.Label(r2, text="Block/page", style="Muted.TLabel").pack(side="left")
        ttk.Entry(r2, textvariable=self.write_unit, width=8).pack(side="left", padx=4)
        ttk.Entry(r2, textvariable=self.write_data, width=32).pack(side="left", padx=8)
        T.button(r2, "Write hex", self._mem_write, padx=4)
        T.button(r2, "Format as NDEF", self._mem_format, padx=4)
        T.button(r2, "Erase", self._mem_erase, style="Danger.TButton", padx=4)

        # NDEF composer
        ndef = tk.Frame(nb, bg=T.BG)
        nb.add(ndef, text="NDEF Composer")
        ttk.Label(ndef, text="Build an NDEF message and write it to the card.", style="Subtitle.TLabel").pack(anchor="w", padx=12, pady=8)
        r = tk.Frame(ndef, bg=T.BG)
        r.pack(fill="x", padx=12, pady=4)
        self.ndef_kind = tk.StringVar(value="Text")
        ttk.Combobox(r, textvariable=self.ndef_kind, state="readonly", width=10,
                     values=["Text", "URI", "MIME"]).pack(side="left", padx=4)
        self.ndef_value = tk.StringVar(value="Hello from NFC Nexus Lab")
        ttk.Entry(r, textvariable=self.ndef_value, width=46).pack(side="left", padx=4)
        self.ndef_mime = tk.StringVar(value="text/plain")
        ttk.Entry(r, textvariable=self.ndef_mime, width=14).pack(side="left", padx=4)
        T.button(r, "Build", self._ndef_build, padx=4)
        T.button(r, "Write & verify", self._ndef_write, style="Primary.TButton", padx=4)
        self.ndef_box = T.textbox(ndef, height=16)
        self.ndef_box.pack(fill="both", expand=True, padx=12, pady=8)

        # APDU / ISO15693
        ap = tk.Frame(nb, bg=T.BG)
        nb.add(ap, text="APDU / Type 5")
        self.apdu_preset = tk.StringVar(value="(choose a preset)")
        from app.protocols import APDU_PRESETS
        r = tk.Frame(ap, bg=T.BG)
        r.pack(fill="x", padx=12, pady=8)
        ttk.Combobox(r, textvariable=self.apdu_preset, state="readonly", width=28,
                     values=["(choose a preset)"] + list(APDU_PRESETS)).pack(side="left", padx=4)
        T.button(r, "Load preset", self._apdu_preset, padx=4)
        r2 = tk.Frame(ap, bg=T.BG)
        r2.pack(fill="x", padx=12, pady=4)
        ttk.Entry(r2, textvariable=self.apdu_hex, width=52).pack(side="left", padx=4)
        T.button(r2, "Send APDU", self._apdu_send, style="Primary.TButton", padx=4)
        r3 = tk.Frame(ap, bg=T.BG)
        r3.pack(fill="x", padx=12, pady=4)
        ttk.Label(r3, text="Type 5 frame", style="Muted.TLabel").pack(side="left")
        ttk.Entry(r3, textvariable=self.iso_hex, width=30).pack(side="left", padx=4)
        T.button(r3, "Send", self._iso_send, padx=4)
        self.apdu_box = T.textbox(ap, height=14)
        self.apdu_box.pack(fill="both", expand=True, padx=12, pady=8)

        # Security Lab
        sec = tk.Frame(nb, bg=T.BG)
        nb.add(sec, text="Security Lab")
        ttk.Label(sec, text="Use only keys you own or are authorized to test. Keys are redacted in the audit log.",
                  style="Warn.TLabel", wraplength=900).pack(anchor="w", padx=12, pady=8)
        inputs = [
            ("Key (32 hex)", self.cmac_key, 36), ("Message hex", self.cmac_msg, 30),
            ("Master key", self.div_master, 36), ("UID", self.div_uid, 22),
            ("SUN key", self.sun_key, 36), ("Counter", self.sun_counter, 14),
        ]
        grid = tk.Frame(sec, bg=T.BG)
        grid.pack(fill="x", padx=12, pady=4)
        for i, (lbl, var, w) in enumerate(inputs):
            row = i // 2
            col = (i % 2) * 2
            ttk.Label(grid, text=lbl, style="Muted.TLabel").grid(row=row, column=col, sticky="w", padx=6, pady=4)
            ttk.Entry(grid, textvariable=var, width=w).grid(row=row, column=col + 1, sticky="w", padx=4, pady=4)
        bar = tk.Frame(sec, bg=T.BG)
        bar.pack(fill="x", padx=12, pady=8)
        for text, cmd in (("AES-CMAC", self._sec_cmac), ("Diversify key", self._sec_div),
                          ("NTAG424 SUN MAC", self._sec_sun), ("Generate AES key", self._sec_gen),
                          ("Analyze card risk", self._sec_risk)):
            T.button(bar, text, cmd, padx=4)
        self.sec_box = T.textbox(sec, height=14)
        self.sec_box.pack(fill="both", expand=True, padx=12, pady=6)

        # Virtual card
        vc = tk.Frame(nb, bg=T.BG)
        nb.add(vc, text="Virtual Card")
        r = tk.Frame(vc, bg=T.BG)
        r.pack(fill="x", padx=12, pady=10)
        ttk.Combobox(r, textvariable=self.vc_type, state="readonly", width=14,
                     values=["iso7816", "cryptoflex"]).pack(side="left", padx=4)
        T.button(r, "Create / power on", self._vc_create, padx=4)
        T.button(r, "Serve on TCP", self._vc_server, padx=4)
        r2 = tk.Frame(vc, bg=T.BG)
        r2.pack(fill="x", padx=12, pady=4)
        ttk.Entry(r2, textvariable=self.vc_apdu, width=52).pack(side="left", padx=4)
        T.button(r2, "Send APDU", self._vc_apdu, style="Primary.TButton", padx=4)
        self.vc_box = T.textbox(vc, height=16)
        self.vc_box.pack(fill="both", expand=True, padx=12, pady=8)

        # Audit
        au = tk.Frame(nb, bg=T.BG)
        nb.add(au, text="Audit log")
        r = tk.Frame(au, bg=T.BG)
        r.pack(fill="x", padx=12, pady=8)
        T.button(r, "Verify chain", self._audit_verify, padx=4)
        T.button(r, "Export JSON", self._audit_export, padx=4)
        self.audit_box = T.textbox(au, height=18)
        self.audit_box.pack(fill="both", expand=True, padx=12, pady=6)

        # Standards
        st = tk.Frame(nb, bg=T.BG)
        nb.add(st, text="Standards")
        box = T.textbox(st, height=20)
        self._set_text(box, STANDARDS_TEXT)
        box.pack(fill="both", expand=True, padx=12, pady=12)

        self.vc_card = None
        self.vc_server_obj = None

    # tool callbacks
    def _mem_read(self):
        try:
            off = int(self.mem_offset.get(), 0)
            ln = int(self.mem_length.get(), 0)
        except ValueError:
            messagebox.showwarning("Memory", "Offset and length must be numbers (0x10 works too).")
            return
        r = self._send({"op": "READ_MEMORY", "offset": off, "length": ln}, "READ_MEMORY")
        data = bytes.fromhex(r.get("data_hex", ""))
        rows = []
        for i in range(0, len(data), 16):
            ch = data[i:i + 16]
            rows.append(f"{off + i:04X}  " + " ".join(f"{b:02X}" for b in ch).ljust(47) + "  " +
                        "".join(chr(b) if 32 <= b < 127 else "." for b in ch))
        self._set_text(self.mem_box, "\n".join(rows) if rows else r.get("error", "No data returned."))

    def _mem_write(self):
        try:
            unit = int(self.write_unit.get(), 0)
            bytes.fromhex(self.write_data.get().strip())
        except ValueError:
            messagebox.showwarning("Write", "Enter a valid block number and hex data.")
            return
        self._send({"op": "WRITE_BLOCK", "unit": unit, "data_hex": self.write_data.get().strip()}, "WRITE_BLOCK")
        self._poll()

    def _mem_format(self):
        if messagebox.askyesno("Format", "Formatting erases previous content. Continue?"):
            self._send({"op": "FORMAT_NDEF"}, "FORMAT_NDEF")
            self._poll()

    def _mem_erase(self):
        if messagebox.askyesno("Erase", "Erase all data on this card? This cannot be undone."):
            self._send({"op": "ERASE"}, "ERASE")
            self._poll()

    def _ndef_build(self):
        from app import protocols as P
        kind = self.ndef_kind.get()
        val = self.ndef_value.get()
        try:
            if kind == "URI":
                rec = P.encode_uri_record(val)
            elif kind == "MIME":
                rec = P.encode_mime_record(self.ndef_mime.get().strip() or "text/plain", val.encode())
            else:
                rec = P.encode_text_record(val)
            msg = P.encode_ndef([rec])
            self.ndef_msg = msg
            self._set_text(self.ndef_box, f"{len(msg)} bytes\n{msg.hex().upper()}\n\nRecords:\n" +
                           "\n".join(str(r.get("decoded")) for r in P.parse_ndef(msg)))
        except Exception as exc:
            self._set_status(f"Could not build NDEF: {exc}", "error")

    def _ndef_write(self):
        if not getattr(self, "ndef_msg", None):
            self._ndef_build()
        if getattr(self, "ndef_msg", None):
            self._write_ndef(self.ndef_msg)

    def _apdu_preset(self):
        from app.protocols import APDU_PRESETS
        val = APDU_PRESETS.get(self.apdu_preset.get())
        if val:
            self.apdu_hex.set(val if isinstance(val, str) else val.hex().upper())
            self._set_text(self.apdu_box, f"Loaded preset: {self.apdu_preset.get()}\n{self.apdu_hex.get()}")

    def _apdu_send(self):
        r = self._send({"op": "APDU", "apdu_hex": self.apdu_hex.get().strip()}, "APDU")
        from app.protocols import parse_apdu
        try:
            parsed = parse_apdu(self.apdu_hex.get().strip())
        except Exception as exc:
            parsed = {"error": str(exc)}
        self._set_text(self.apdu_box, "Command:\n" + json.dumps(parsed, indent=2) +
                       "\n\nResponse:\n" + json.dumps(r, indent=2))

    def _iso_send(self):
        r = self._send({"op": "ISO15693", "command_hex": self.iso_hex.get().strip()}, "ISO15693")
        self._set_text(self.apdu_box, json.dumps(r, indent=2))

    def _sec_cmac(self):
        from app.security_lab import aes_cmac_hex
        try:
            out = aes_cmac_hex(self.cmac_key.get().strip(), self.cmac_msg.get().strip())
            self._set_text(self.sec_box, f"AES-CMAC: {out}")
        except Exception as exc:
            self._set_text(self.sec_box, f"Could not calculate CMAC: {exc}")

    def _sec_div(self):
        from app.security_lab import diversify_key
        try:
            r = diversify_key(self.div_master.get().strip(), self.div_uid.get().strip())
            self._set_text(self.sec_box, json.dumps(r, indent=2))
        except Exception as exc:
            self._set_text(self.sec_box, f"Could not diversify: {exc}")

    def _sec_sun(self):
        from app.security_lab import ntag424_sun_mac
        try:
            r = ntag424_sun_mac(self.sun_key.get().strip(), self.div_uid.get().strip(),
                                self.sun_counter.get().strip())
            self._set_text(self.sec_box, json.dumps(r, indent=2))
        except Exception as exc:
            self._set_text(self.sec_box, f"Could not calculate SUN MAC: {exc}")

    def _sec_gen(self):
        from app.security_lab import generate_aes128_key
        key = generate_aes128_key()
        self.cmac_key.set(key)
        self._set_text(self.sec_box, f"New key (store it safely): {key}")

    def _sec_risk(self):
        from app.security_lab import analyze_tag_risk
        r = analyze_tag_risk(self.last_tag or {"family": "Unknown"},
                             {"key_hex": self.cmac_key.get().strip()} if self.cmac_key.get().strip() else {})
        self._set_text(self.sec_box, "\n".join(f"[{f['severity']}] {f['finding']}\n   → {f.get('remediation', '')}" for f in r))

    def _vc_create(self):
        try:
            from app.vsmartcard_adapter import UpstreamVirtualCard
            self.vc_card = UpstreamVirtualCard(self.vc_type.get())
            self.vc_card.power_up()
            self._set_text(self.vc_box, f"Card: {self.vc_type.get()}\nATR: {self.vc_card.get_atr()}")
        except Exception as exc:
            self._set_text(self.vc_box, f"Could not create virtual card: {exc}")

    def _vc_apdu(self):
        if not self.vc_card:
            self._set_text(self.vc_box, "Create a virtual card first.")
            return
        r = self.vc_card.execute(self.vc_apdu.get().strip())
        self._set_text(self.vc_box, json.dumps(r, indent=2))

    def _vc_server(self):
        try:
            from app.vsmartcard_adapter import VirtualCardServer
            if not self.vc_card:
                self._vc_create()
            if self.vc_server_obj:
                self.vc_server_obj.stop()
                self.vc_server_obj = None
                self._set_text(self.vc_box, "Virtual-card server stopped.")
                return
            self.vc_server_obj = VirtualCardServer(self.vc_card)
            port = self.vc_server_obj.start()
            self._set_text(self.vc_box, f"Virtual-card server listening on 127.0.0.1:{port}")
        except Exception as exc:
            self._set_text(self.vc_box, f"Could not start server: {exc}")

    def _audit_verify(self):
        ok, msg = self.audit.verify()
        self._set_text(self.audit_box, f"Chain {'OK' if ok else 'BROKEN'}: {msg}\n\nEntries: {len(self.audit.entries)}")
        self._set_status(f"Audit chain: {msg}", "ok" if ok else "error")

    def _audit_export(self):
        dest = filedialog.asksaveasfilename(defaultextension=".json", initialfile="nfc-audit.json",
                                            filetypes=[("JSON", "*.json")])
        if dest:
            self.audit.export_json(dest)
            self._set_status(f"Audit exported to {dest}", "ok")

    def _refresh_audit(self):
        if not hasattr(self, "audit_box"):
            return
        ok, msg = self.audit.verify()
        lines = [f"Audit chain: {msg}", f"Entries: {len(self.audit.entries)}", ""]
        for e in self.audit.entries[-40:]:
            lines.append(f"{e.get('seq')}. [{e.get('ts_utc', '')[:19]}] {e.get('action')} — {e.get('detail_redacted', '')[:120]}")
        self._set_text(self.audit_box, "\n".join(lines))

    # ------------------------------------------------------------------- Help
    def _build_help(self):
        f = self._section("help")
        inner = T.scrollable(f)
        ttk.Label(inner, text="Help", style="H1.TLabel").pack(anchor="w", padx=20, pady=(16, 4))
        ttk.Label(inner, text="Short guide to reading and writing cards with your phone.",
                  style="Subtitle.TLabel").pack(anchor="w", padx=20)
        for i, (title, body) in enumerate(HELP_STEPS, 1):
            c = T.card(inner, padx=20, pady=5)
            T.section(c, title)
            ttk.Label(c, text=body, style="Card.TLabel", wraplength=920,
                      justify="left").pack(anchor="w", padx=14, pady=(0, 12))
        c = T.card(inner, padx=20, pady=8)
        T.section(c, "If something goes wrong")
        for title, body in HELP_TROUBLESHOOT:
            ttk.Label(c, text=f"{title}: {body}", style="Card.TLabel",
                      wraplength=920, justify="left").pack(anchor="w", padx=14, pady=3)
        c2 = T.card(inner, padx=20, pady=8)
        T.section(c2, "Glossary")
        from app.knowledge import GLOSSARY
        for word, meaning in sorted(GLOSSARY.items()):
            ttk.Label(c2, text=f"{word} — {meaning}", style="Card.TLabel",
                      wraplength=920, justify="left").pack(anchor="w", padx=14, pady=1)


def launch(*, make_transport, is_practice_kind, audit_path: str, version: str):
    root = tk.Tk()
    app = NexusApp(root, make_transport=make_transport, is_practice_kind=is_practice_kind,
                   audit_path=audit_path, version=version)
    app._show("home")
    root.after(150, lambda: app.home_canvas.yview_moveto(0))
    root.mainloop()
