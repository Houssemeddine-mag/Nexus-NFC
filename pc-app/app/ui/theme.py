"""Visual language for the rewritten NFC Nexus Lab UI.

One palette, one set of fonts, a handful of reusable widget builders. Every screen
uses these so the app looks and behaves consistently.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# Palette (dark, high-contrast, calm)
BG = "#0B1120"
SURFACE = "#111C33"
CARD = "#17243D"
CARD_ALT = "#1D2C49"
BORDER = "#30425F"
TEXT = "#E8EEF9"
MUTED = "#9AABC4"
ACCENT = "#38BDF8"
ACCENT_DARK = "#0369A1"
SUCCESS = "#34D399"
WARN = "#FBBF24"
DANGER = "#F87171"
INPUT_BG = "#0A1428"

FONT = "Segoe UI"
MONO = "Consolas"


def f(size: int, weight: str = "normal") -> tuple[str, int, str]:
    return (FONT, size, weight)


def setup(root: tk.Tk) -> ttk.Style:
    root.configure(bg=BG)
    try:
        root.option_add("*Font", f(10))
    except Exception:
        pass
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(".", background=BG, foreground=TEXT, font=f(10))
    style.configure("TFrame", background=BG)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure("Card.TFrame", background=CARD, relief="flat")
    style.configure("TLabel", background=BG, foreground=TEXT, font=f(10))
    style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=f(10))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=f(10))
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=f(9))
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=f(22, "bold"))
    style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=f(11))
    style.configure("H1.TLabel", background=BG, foreground=ACCENT, font=f(15, "bold"))
    style.configure("CardH.TLabel", background=CARD, foreground=ACCENT, font=f(12, "bold"))
    style.configure("Success.TLabel", background=BG, foreground=SUCCESS, font=f(11, "bold"))
    style.configure("Warn.TLabel", background=BG, foreground=WARN, font=f(11, "bold"))
    style.configure("Danger.TLabel", background=BG, foreground=DANGER, font=f(11, "bold"))

    # Buttons: primary action, secondary action, quiet link-style, danger
    for name, bg, fg, active in (
        ("TButton", CARD_ALT, TEXT, ACCENT_DARK),
        ("Primary.TButton", ACCENT_DARK, "#FFFFFF", "#0284C7"),
        ("Success.TButton", "#047857", "#FFFFFF", "#059669"),
        ("Danger.TButton", "#7F1D1D", "#FFFFFF", "#991B1B"),
        ("Ghost.TButton", BG, MUTED, CARD_ALT),
    ):
        style.configure(name, background=bg, foreground=fg, font=f(10, "bold"),
                        padding=(12, 8), borderwidth=0, relief="flat")
        style.map(name, background=[("active", active), ("disabled", CARD)],
                  foreground=[("disabled", MUTED)])

    style.configure("Big.TButton", background=ACCENT_DARK, foreground="#FFFFFF",
                    font=f(14, "bold"), padding=(18, 14), borderwidth=0, relief="flat")
    style.map("Big.TButton", background=[("active", "#0284C7"), ("disabled", CARD)],
              foreground=[("disabled", MUTED)])

    style.configure("Nav.TButton", background=SURFACE, foreground=MUTED, font=f(11, "bold"),
                    padding=(16, 10), borderwidth=0, relief="flat", anchor="w")
    style.map("Nav.TButton", background=[("active", CARD_ALT), ("selected", CARD_ALT)],
              foreground=[("selected", ACCENT), ("active", TEXT)])

    style.configure("TEntry", fieldbackground=INPUT_BG, foreground=TEXT,
                    insertcolor=TEXT, padding=6, borderwidth=1)
    style.configure("TCombobox", fieldbackground=INPUT_BG, foreground=TEXT,
                    insertcolor=TEXT, padding=5, borderwidth=1)
    style.map("TCombobox", fieldbackground=[("readonly", INPUT_BG)],
              foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", ACCENT_DARK)])
    style.configure("TCheckbutton", background=BG, foreground=TEXT, font=f(10))
    style.configure("Card.TCheckbutton", background=CARD, foreground=TEXT, font=f(10))
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background=SURFACE, foreground=MUTED,
                    font=f(10), padding=(12, 7), borderwidth=0)
    style.map("TNotebook.Tab", background=[("selected", CARD_ALT)],
              foreground=[("selected", ACCENT)])
    style.configure("TProgressbar", background=ACCENT, troughcolor=CARD_ALT, borderwidth=0)
    return style


def card(parent, *, padx=0, pady=0, fill="x", side="top", bg=CARD):
    """A raised surface used for every block of content."""
    outer = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
    inner = tk.Frame(outer, bg=bg)
    inner.pack(fill="both", expand=True)
    outer.pack(fill=fill, side=side, padx=padx, pady=pady)
    return inner


def label(parent, text, *, style="TLabel", **kw):
    return ttk.Label(parent, text=text, style=style, **kw)


def section(parent, title, subtitle: str | None = None, *, step: str | None = None):
    """A titled block header with an optional numbered step chip."""
    head = tk.Frame(parent, bg=CARD)
    head.pack(fill="x", pady=(0, 6))
    if step:
        chip = tk.Label(head, text=step, bg=ACCENT_DARK, fg="#FFFFFF",
                        font=f(11, "bold"), padx=9, pady=3)
        chip.pack(side="left", padx=(0, 8))
    ttk.Label(head, text=title, style="CardH.TLabel").pack(side="left")
    if subtitle:
        ttk.Label(parent, text=subtitle, style="CardMuted.TLabel",
                  wraplength=900, justify="left").pack(fill="x", pady=(0, 8))
    return head


def button(parent, text, command, *, style="TButton", side="left", padx=4, pady=4, **kw):
    b = ttk.Button(parent, text=text, command=command, style=style, **kw)
    b.pack(side=side, padx=padx, pady=pady)
    return b


def textbox(parent, *, height=10, mono=True, readonly=False):
    w = tk.Text(parent, height=height, bg=INPUT_BG, fg=TEXT, insertbackground=TEXT,
                font=(MONO if mono else FONT, 10), wrap="word", relief="flat",
                padx=8, pady=6)
    if readonly:
        w.configure(state="disabled")
    return w


def set_text(widget, text: str):
    try:
        widget.configure(state="normal")
    except Exception:
        pass
    widget.delete("1.0", "end")
    widget.insert("end", text)
    try:
        widget.configure(state="disabled")
    except Exception:
        pass


def scrollable(parent):
    """A vertical scroll frame; returns the inner frame to place content in."""
    outer = tk.Frame(parent, bg=BG)
    outer.pack(fill="both", expand=True)
    canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
    sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    inner = tk.Frame(canvas, bg=BG)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    inner.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
    inner._canvas = canvas  # lets the app reset the view to the top
    return inner
