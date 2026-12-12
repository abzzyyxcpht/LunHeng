"""Small native Tk primitives used by the manuscript workbench."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


THEMES = {
    # Page, surface, text, secondary text, divider, accent, navigation, selection.
    "light": ("#f6f8fa", "#ffffff", "#18262e", "#52636c", "#d8dfe3", "#116b68", "#edf2f4", "#dbe9e9"),
    # Existing saved preferences use this key for the softer background.
    "paper": ("#eef2f5", "#f8fafb", "#192930", "#4e6068", "#cdd8dd", "#116b68", "#e3e9ed", "#cddfdf"),
    "dark": ("#171e23", "#1f292f", "#eff4f5", "#b3c1c8", "#3c4850", "#8ed5ce", "#192329", "#30494a"),
}

def palette(theme):
    global PAPER, CARD, INK, MUTED, RULE, RED, SIDEBAR, NAV_ACTIVE, STATUS, ACCENT, ON_ACCENT, ACCENT_HOVER
    PAPER,CARD,INK,MUTED,RULE,RED,SIDEBAR,NAV_ACTIVE = THEMES.get(theme, THEMES["light"])
    ACCENT = RED
    dark = theme == "dark"
    ON_ACCENT, ACCENT_HOVER = ("#132a29", "#a6e0db") if dark else ("#ffffff", "#0d5655")
    STATUS = {"confirmed": ("已确认", "#ffa9a6" if dark else "#a33238", "#472e34" if dark else "#fbeef0"),
              "unverified": ("待核实", "#eac283" if dark else "#7d5415", "#40382b" if dark else "#fbf2e2"),
              "resolved": ("已解决", "#9dd4b7" if dark else "#34664c", "#273b32" if dark else "#e8f2ed")}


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
