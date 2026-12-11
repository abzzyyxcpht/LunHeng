"""Small native Tk primitives used by the manuscript workbench."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


THEMES = {
    # Page, surface, text, secondary text, divider, accent, navigation, selection.
    "paper": ("#f5f4f1","#fdfcf9","#24211f","#686159","#ddd9d1","#9d3b27","#eeede9","#e4e1db"),
    "light": ("#fafbfc","#ffffff","#27292b","#5e6267","#dce0e3","#87493f","#f1f3f5","#e3e6e9"),
    "dark": ("#212223","#282a2b","#ececeb","#b7bab7","#404343","#d6a298","#1c1d1e","#383b3c"),
}

def palette(theme):
    global PAPER, CARD, INK, MUTED, RULE, RED, SIDEBAR, NAV_ACTIVE, STATUS, ACCENT
    PAPER,CARD,INK,MUTED,RULE,RED,SIDEBAR,NAV_ACTIVE = THEMES.get(theme,THEMES["paper"])
    ACCENT = "#d3b4d9" if theme == "dark" else "#50344f"
    STATUS = {"confirmed": ("已确认", RED, "#382f2d" if theme=="dark" else "#f4ebe8"),
              "unverified": ("待核实", "#d6a298" if theme=="dark" else "#7b5a20",
                             "#383b3c" if theme=="dark" else "#f3ecdc"),
              "resolved": ("已解决", "#9fc5ae" if theme=="dark" else "#38654e",
                           "#383b3c" if theme=="dark" else "#e5eee8")}


palette("paper")


class Type:
    def __init__(self, root, base_size=10):
        available = {name.casefold(): name for name in tkfont.families(root)}

        def pick(candidates, fallback):
            return next((available[n.casefold()] for n in candidates if n.casefold() in available), fallback)

        default = tkfont.nametofont("TkDefaultFont").actual("family")
        self.sans = pick(("Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "Microsoft YaHei"), default)
        self.serif = pick(("Songti SC", "Noto Serif CJK SC", "SimSun", "STSong"), self.sans)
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
    dark = PAPER == THEMES["dark"][0]
    palette = {
        "primary": (ACCENT, "#242120" if dark else "#ffffff", "#b594bd" if dark else "#3f283e", ACCENT),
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
        self.canvas.bind_all("<MouseWheel>", self.wheel, add="+")
        self.canvas.bind_all("<Button-4>", self.wheel, add="+")
        self.canvas.bind_all("<Button-5>", self.wheel, add="+")

    def position(self, first, last):
        self.scrollbar.set(first, last)

    def wheel(self, event):
        if isinstance(event.widget, (tk.Text, tk.Listbox)):
            return
        widget = event.widget
        while widget is not None and widget not in (self.body, self.canvas):
            widget = getattr(widget, "master", None)
        if widget is None:
            return
        if getattr(event, "num", 0) in (4, 5):
            steps = -3 if event.num == 4 else 3
        else:
            delta = event.delta
            steps = -int(delta/120) if abs(delta) >= 120 else (-delta if sys.platform == "darwin" else (-1 if delta > 0 else 1))
        self.canvas.yview_scroll(int(steps), "units")
