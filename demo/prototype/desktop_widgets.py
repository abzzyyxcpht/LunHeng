"""Small native Tk primitives used by the manuscript workbench."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


THEMES = {
    # V5 Modern Minimalism: pure neutral canvas, crisp white cards, deep graphite ink, restrained jade brand accent.
    "light": ("#f7f8fa", "#ffffff", "#0f172a", "#475569", "#e2e8f0", "#0d6b5f", "#f1f5f9", "#e6f4f1"),
    # Legacy preference key retained for backward compatibility, mapped to cool modern neutral slate (zero yellow/parchment).
    "paper": ("#f1f5f9", "#ffffff", "#0f172a", "#475569", "#cbd5e1", "#0d6b5f", "#e9eff5", "#e0f2ef"),
    "dark": ("#090d12", "#10151c", "#f1f5f9", "#94a3b8", "#232e3c", "#5cd6c2", "#0d131a", "#13312e"),
}

def palette(theme):
    global PAPER, CARD, INK, MUTED, RULE, RED, SIDEBAR, NAV_ACTIVE, STATUS, ACCENT, ON_ACCENT, ACCENT_HOVER
    PAPER,CARD,INK,MUTED,RULE,RED,SIDEBAR,NAV_ACTIVE = THEMES.get(theme, THEMES["light"])
    ACCENT = RED
    dark = theme == "dark"
    ON_ACCENT, ACCENT_HOVER = ("#062520", "#7de4d3") if dark else ("#ffffff", "#095248")
    STATUS = {"confirmed": ("已确认", "#ff94a4" if dark else "#b4263b", "#3d1d26" if dark else "#fcecef"),
              "unverified": ("待核实", "#f5c962" if dark else "#854d0e", "#241f16" if dark else "#f8f6f0"),
              "resolved": ("已解决", "#6ee7a0" if dark else "#1b6543", "#153324" if dark else "#e6f4ec")}


palette("light")


def theme_controls(root, fonts):
    """Give shared Tk controls the same surface, selection and focus roles as content."""
    style = ttk.Style(root)
    style.configure(".", background=CARD, foreground=INK, font=fonts(10),
                    lightcolor=CARD, darkcolor=RULE, bordercolor=RULE, focuscolor=ACCENT)
    style.configure("TEntry", fieldbackground=CARD, foreground=INK, padding=4, insertcolor=INK)
    style.configure("TCombobox", fieldbackground=CARD, background=PAPER, foreground=INK, padding=3)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)],
              selectbackground=[("readonly", CARD)], selectforeground=[("readonly", INK)])
    style.configure("Vertical.TScrollbar", background=RULE, troughcolor=PAPER,
                    lightcolor=RULE, darkcolor=RULE, arrowcolor=MUTED, borderwidth=0)
    style.configure("Treeview.Heading", background=PAPER, foreground=MUTED,
                    font=fonts(9, bold=True), relief="flat", padding=(4, 3))
    style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PAPER,
                    lightcolor=ACCENT, darkcolor=ACCENT)
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", NAV_ACTIVE)
    root.option_add("*TCombobox*Listbox.selectForeground", INK)


class Type:
    def __init__(self, root, base_size=10):
        available = {name.casefold(): name for name in tkfont.families(root)}

        def pick(candidates, fallback):
            return next((available[n.casefold()] for n in candidates if n.casefold() in available), fallback)

        default = tkfont.nametofont("TkDefaultFont").actual("family")
        self.sans = pick(("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", "Segoe UI", "WenQuanYi Micro Hei"), default)
        self.serif = self.sans  # Legacy reading-role callers inherit the workspace typography.
        self.mono = pick(("Cascadia Mono", "Menlo", "Consolas", "DejaVu Sans Mono"), default)
        self.cache = {}
        self.base_size = base_size

    def __call__(self, size=10, *, bold=False, family="sans"):
        key = (size, bold, family)
        if key not in self.cache:
            self.cache[key] = tkfont.Font(family=getattr(self, family), size=max(8, size+self.base_size-10), weight="bold" if bold else "normal")
        return self.cache[key]


def frame(parent, *, bg=None, **kwargs):
    return tk.Frame(parent, bg=bg or parent.cget("bg"), highlightthickness=0, bd=0, **kwargs)


def label(parent, text, font, *, color=None, bg=None, wrap=False, **kwargs):
    widget = tk.Label(parent, text=text, font=font, fg=color or INK, bg=bg or parent.cget("bg"),
                      anchor="w", justify="left", bd=0, highlightthickness=0, padx=0, pady=0, **kwargs)
    if wrap:
        widget.configure(wraplength=360)
        def fit(event):
            width = max(35, event.width-3)
            if int(widget.cget("wraplength")) != width:
                widget.configure(wraplength=width)
        widget.bind("<Configure>", fit)
    return widget


def card(parent, **kwargs):
    return tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=RULE, bd=0, **kwargs)


def line(parent, *, color=None):
    return tk.Frame(parent, bg=color or RULE, height=1, bd=0)


def button(parent, text, command, font, *, kind="secondary", name=None, **kwargs):
    palette = {
        "primary": (ACCENT, ON_ACCENT, ACCENT_HOVER, ACCENT),
        "secondary": (CARD, INK, SIDEBAR, RULE),
        "quiet": (parent.cget("bg"), INK, NAV_ACTIVE, parent.cget("bg")),
        "nav": (SIDEBAR, MUTED, NAV_ACTIVE, SIDEBAR),
        "nav_active": (NAV_ACTIVE, INK, NAV_ACTIVE, NAV_ACTIVE),
    }
    bg, fg, hover, border = palette[kind]
    style = ttk.Style(parent)
    style_name = "Lh" + kind.replace("_", "") + bg[1:] + str(font) + ".TButton"
    style.configure(style_name, background=bg, foreground=fg, font=font, borderwidth=1,
                    bordercolor=border, lightcolor=border if kind == "secondary" else bg,
                    darkcolor=border if kind == "secondary" else bg, focuscolor=fg,
                    relief="solid" if kind == "secondary" else "flat",
                    padding=(8, 4) if getattr(parent.winfo_toplevel(), "compact_ui", False) else (12, 7),
                    anchor="w" if kind.startswith("nav") else "center")
    style.map(style_name, background=[("pressed", hover), ("active", hover)],
              bordercolor=[("focus", fg), ("active", border)], lightcolor=[("active", hover)],
              darkcolor=[("active", hover)], foreground=[("disabled", MUTED)])
    return ttk.Button(parent, name=name, text=text, command=command, style=style_name,
                      takefocus=True, cursor="hand2", **kwargs)


def status(parent, value, fonts):
    title, fg, bg = STATUS.get(value, (value or "待核实", MUTED, PAPER))
    return tk.Label(parent, text=title, fg=fg, bg=bg, font=fonts(9), padx=7, pady=2)


class Scroller:
    def __init__(self, parent):
        self.canvas = tk.Canvas(parent, bg=PAPER, highlightthickness=0, bd=0, width=1, height=1)
        self.scrollbar = ttk.Scrollbar(parent, orient="vertical", command=self.canvas.yview)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = frame(self.canvas, bg=PAPER)
        self.item = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.canvas.configure(yscrollcommand=self.position)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.item, width=e.width))
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.lunheng_scroller = True
        root = self.canvas.nametowidget(".")
        if not getattr(root, "_lunheng_wheel_bound", False):
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                root.bind_all(sequence, self.wheel, add="+")
            root._lunheng_wheel_bound = True

    def position(self, first, last):
        self.scrollbar.set(first, last)

    @staticmethod
    def wheel(event):
        if isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Treeview)):
            return
        widget = event.widget
        while widget is not None and not getattr(widget, "lunheng_scroller", False):
            widget = getattr(widget, "master", None)
        if widget is None:
            return
        if getattr(event, "num", 0) in (4, 5):
            steps = -3 if event.num == 4 else 3
        else:
            delta = event.delta
            steps = -int(delta/120) if abs(delta) >= 120 else (-delta if sys.platform == "darwin" else (-1 if delta > 0 else 1))
        widget.yview_scroll(int(steps), "units")
