"""Native manuscript library, illustrated cover, and workspace navigation."""

from __future__ import annotations

from queue import Empty, Queue
import sqlite3
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk

from . import desktop_widgets as ui
from .desktop_settings_store import data_folder


BOOKS = (
    ("word", "Word", "段落与原生表格"),
    ("latex", "LaTeX", "源码中的指标"),
    ("csv", "Markdown + CSV", "逐行预测记录"),
    ("json", "JSON", "结构化稿件"),
    ("source", "真实源稿", "多文件工程与证据"),
)
ICON_LINES = {
    "studio": [[(2, 3), (15, 3), (15, 14), (2, 14), (2, 3)], [(2, 6), (15, 6)]],
    "review": [
        [(3, 2), (11, 2), (14, 5), (14, 15), (3, 15), (3, 2)],
        [(10, 2), (10, 6), (14, 6)],
        [(6, 9), (11, 9)],
        [(6, 12), (10, 12)],
    ],
    "tasks": [
        [(4, 5), (2, 5), (2, 15), (14, 15), (14, 5), (12, 5)],
        [(5, 3), (11, 3), (11, 6), (5, 6), (5, 3)],
        [(5, 10), (7, 12), (11, 8)],
    ],
    "assistant": [
        [(8, 1), (10, 6), (15, 8), (10, 10), (8, 15), (6, 10), (1, 8), (6, 6), (8, 1)]
    ],
    "history": [
        [
            (2, 7),
            (3, 5),
            (5, 3),
            (8, 2),
            (11, 3),
            (14, 5),
            (15, 8),
            (14, 11),
            (12, 13),
            (9, 15),
            (6, 14),
            (3, 12),
        ],
        [(2, 3), (2, 7), (6, 7)],
        [(8, 5), (8, 9), (11, 10)],
    ],
    "settings": [
        [(2, 4), (8, 4)],
        [(11, 4), (15, 4)],
        [(9, 2), (11, 2), (11, 6), (9, 6), (9, 2)],
        [(2, 9), (4, 9)],
        [(7, 9), (15, 9)],
        [(4, 7), (6, 7), (6, 11), (4, 11), (4, 7)],
        [(2, 14), (10, 14)],
        [(13, 14), (15, 14)],
        [(10, 12), (12, 12), (12, 16), (10, 16), (10, 12)],
    ],
}


def style_button(
    parent,
    name,
    text,
    command,
    font,
    bg,
    fg,
    hover,
    *,
    padding,
    edge=None,
    anchor="center",
    icon=None,
):
    style = ttk.Style(parent)
    edge = edge or bg
    tag = (
        f"Folio{bg[1:]}{fg[1:]}{edge[1:]}{font}{padding[0]}{padding[1]}{anchor}.TButton"
    )
    style.configure(
        tag,
        font=font,
        background=bg,
        foreground=fg,
        focuscolor=fg,
        lightcolor=edge,
        darkcolor=edge,
        bordercolor=edge,
        relief="flat" if edge == bg else "solid",
        borderwidth=1,
        padding=padding,
        anchor=anchor,
        width=0,
    )
    style.map(
        tag,
        background=[("active", hover), ("pressed", hover)],
        foreground=[("active", fg)],
        lightcolor=[("active", hover)],
        darkcolor=[("active", hover)],
        bordercolor=[("focus", fg), ("active", hover)],
    )
    return ttk.Button(
        parent,
        name=name,
        text=text,
        command=command,
        style=tag,
        takefocus=True,
        image=icon or "",
        compound="left",
        cursor="hand2",
    )


class CaseShelf(tk.Frame):
    """Four visible, keyboard-selectable books with a Combobox-compatible index."""

    def __init__(self, parent, home, choices):
        super().__init__(
            parent,
            name="case_selector",
            bg=parent.cget("bg"),
            bd=0,
            highlightthickness=0,
        )
        self.home, self.choices = home, choices
        self.selected = home.app.case
        self.buttons = {}
        self.bind("<<ComboboxSelected>>", lambda _: self.home.select(self.selected))
        self.redraw()

    def current(self, index=None):
        if index is None:
            return self.choices.index(self.selected)
        self.home.select(self.choices[index])

    def get(self):
        return self.home.cases[self.selected][0]

    def set(self, value):
        for n in self.choices:
            if self.home.cases[n][0] == value:
                self.home.select(n)
                return

    def move(self, origin, delta):
        self.home.select(
            self.choices[(self.choices.index(origin) + delta) % len(self.choices)],
            keyboard=True,
        )
        return "break"

    def redraw(self):
        app = self.home.app
        for item in self.winfo_children():
            item.destroy()
        self.buttons.clear()
        compact = app.compact or app.settings["font_size"] >= 15
        cols = 2 if compact and not self.home.tight else 1
        for pos, idx in enumerate(self.choices):
            key, title, description = BOOKS[idx]
            selected = idx == self.selected
            bg = ui.NAV_ACTIVE if selected else ui.CARD
            self.columnconfigure(pos % cols, weight=1, uniform="formats")
            tile = ui.frame(self, bg=bg)
            tile.grid(
                row=pos // cols,
                column=pos % cols,
                sticky="nsew",
                padx=(0, 2 if compact else 0),
                pady=(0, 2),
            )
            stripe = tk.Frame(tile, bg=ui.RED if selected else bg, width=2, bd=0)
            stripe.pack(side="left", fill="y")
            cell = ui.frame(tile, bg=bg)
            cell.pack(fill="both", expand=True)

            def select(i=idx):
                self.home.select(i, keyboard=True)

            head = ui.frame(cell)
            head.pack(fill="x", pady=(4, 0))
            # The contextual action is shown only when the pointer or keyboard
            # enters this row. Enter on the format selects it, Ctrl+Enter runs it.
            run = style_button(
                head,
                "case_run_" + key,
                "核查",
                lambda i=idx: app.check_case(i),
                app.fonts(9),
                bg,
                ui.RED,
                ui.NAV_ACTIVE,
                padding=(3, 1),
            )
            btn = style_button(
                head,
                "case_" + key,
                title,
                select,
                app.fonts(10 if compact else 11, bold=selected),
                bg,
                ui.INK,
                ui.NAV_ACTIVE,
                padding=(7, 3),
                anchor="w",
            )
            btn.pack(side="left", fill="x", expand=True)
            self.buttons[idx] = btn
            sub = ui.label(cell, description, app.fonts(9), color=ui.MUTED)
            if not compact:
                sub.pack(anchor="w", padx=10, pady=(0, 8))

            def show(_=None, button=run):
                button.pack(side="right", padx=2)

            def hide(_=None, button=run, box=tile):
                def after_move():
                    if not box.winfo_exists():
                        return
                    x, y = box.winfo_pointerxy()
                    pointer = box.winfo_containing(x, y)
                    focus = box.focus_get()
                    prefix = str(box) + "."
                    if not (
                        str(pointer).startswith(prefix) or str(focus).startswith(prefix)
                    ):
                        button.pack_forget()

                box.after_idle(after_move)

            for widget in (tile, cell, head, sub, btn, run):
                widget.bind("<Enter>", show, add="+")
                widget.bind("<Leave>", hide, add="+")
                widget.bind("<FocusIn>", show, add="+")
                widget.bind("<FocusOut>", hide, add="+")
            for widget in (tile, cell, sub, stripe):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _, fn=select: fn())
            btn.bind("<Right>", lambda _, origin=idx: self.move(origin, 1))
            btn.bind("<Left>", lambda _, origin=idx: self.move(origin, -1))
            btn.bind("<Down>", lambda _, origin=idx: self.move(origin, 1))
            btn.bind("<Up>", lambda _, origin=idx: self.move(origin, -1))
            btn.bind(
                "<Control-Return>", lambda _, i=idx: (app.check_case(i), "break")[1]
            )


class DesktopHome:
    def __init__(self, app, cases, names, local_time):
        self.app, self.cases, self.names, self.local_time = (
            app,
            cases,
            names,
            local_time,
        )
        self.icons = {}
        self.shelf = self.preview = self.recent = None
        self.recent_key = self.reading = None
        self.recents = []
        self.tight = False

    def tight_for(self, width):
        # At large text sizes Windows' logical character cell can be more
        # than twice the width of the default. Reserve space for real text.
        return self.app.settings["font_size"] >= 15 and width < 740*self.app.density

    def icon(self, name, color):
        size = max(17, round(18 * self.app.density))
        cache_key = name, color, size
        if cache_key in self.icons:
            return self.icons[cache_key]
        photo = tk.PhotoImage(master=self.app.root, width=size, height=size)
        lines = ICON_LINES[name]
        scale = (size - 2) / 17
        for path in lines:
            for (x, y), (u, v) in zip(path, path[1:]):
                steps = max(1, int(2 * max(abs(u - x), abs(v - y)) * scale))
                for i in range(steps + 1):
                    px = round(1 + (x + (u - x) * i / steps) * scale)
                    py = round(1 + (y + (v - y) * i / steps) * scale)
                    stroke = max(1, round(size / 20))
                    photo.put(
                        color,
                        to=(px, py, min(size, px + stroke), min(size, py + stroke)),
                    )
        self.icons[cache_key] = photo
        return photo

    def chrome(self):
        app = self.app
        self.tight = self.tight_for(app.root.winfo_width())
        app.clear(app.sidebar)
        app.clear(app.header)
        rail, active, soft = ui.SIDEBAR, ui.NAV_ACTIVE, ui.MUTED
        nav_width = (
            app.fonts(10, bold=True).measure("  研究工作室")
            + round(22 * app.density)
            + 44
        )
        logo_width = (
            app.fonts(8, family="mono").measure("LUNHENG")
            + (app.seal.width() if app.seal else 0)
            + 44
        )
        compact_width = max(app.fonts(10,bold=True).measure("  工作室")+round(18*app.density)+33,97)
        app.sidebar.configure(
            bg=rail,
            width=compact_width if self.tight else max(
                round((133 if app.compact else 178) * app.density),
                nav_width,
                logo_width,
            ),
        )
        brand = ui.frame(app.sidebar, bg=rail)
        brand.pack(fill="x", padx=13 if app.compact else 17, pady=(19, 18))
        if app.seal is not None and not self.tight:
            tk.Label(brand, image=app.seal, bg=ui.CARD, bd=0).pack(
                side="left", padx=(0, 8)
            )
        wordmark = ui.frame(brand)
        wordmark.pack(side="left")
        ui.label(
            wordmark, "论衡", app.fonts(18, bold=True, family="serif"), color=ui.INK
        ).pack(anchor="w")
        ui.line(app.sidebar, color=ui.RULE).pack(fill="x", padx=13)

        def nav(box, key, text, action, on=False):
            if self.tight:
                text = {"review":"稿件","tasks":"任务","assistant":"助手","history":"历史","settings":"设置","studio":"工作室"}[key]
            bg = active if on else rail
            row = ui.frame(box, bg=bg)
            row.pack(fill="x", padx=8, pady=2)
            tk.Frame(row, bg=ui.RED if on else rail, width=3, bd=0).pack(
                side="left", fill="y"
            )
            fg = ui.INK
            btn = style_button(
                row,
                "settings" if key == "settings" else "nav_" + key,
                "  " + text,
                action,
                app.fonts(10, bold=on),
                bg,
                fg,
                active,
                padding=(7, 7),
                anchor="w",
                icon=self.icon(key, ui.RED if on else ui.MUTED),
            )
            btn.pack(fill="x")

        if not self.tight:
            ui.label(app.sidebar, "工作台", app.fonts(9), color=soft).pack(
                anchor="w", padx=18, pady=(17, 4)
            )
        nav(
            app.sidebar,
            "review",
            "稿件核查",
            lambda: app.navigate("review"),
            app.view in ("review", "revision", "report"),
        )
        nav(
            app.sidebar,
            "tasks",
            "作者任务",
            lambda: app.navigate("tasks"),
            app.view == "tasks",
        )
        nav(app.sidebar, "assistant", "智能助手", app.open_assistant)
        nav(app.sidebar, "studio", "研究工作室", lambda: app.open_studio(), app.view == "studio")
        if not self.tight:
            ui.label(app.sidebar, "资料库", app.fonts(9), color=soft).pack(
                anchor="w", padx=18, pady=(15, 4)
            )
        nav(
            app.sidebar,
            "history",
            "复审记录",
            lambda: app.navigate("history"),
            app.view == "history",
        )
        bottom = ui.frame(app.sidebar)
        bottom.pack(side="bottom", fill="x", pady=(0, 12))
        ui.line(bottom, color=ui.RULE).pack(fill="x", padx=13, pady=(0, 5))
        nav(bottom, "settings", "设置", app.open_settings)
        ui.label(bottom, "本机" if self.tight else "●  本机工作区", app.fonts(9), color=soft).pack(
            anchor="w", padx=16, pady=(5, 1)
        )
        top = ui.frame(app.header)
        top.pack(fill="x", padx=16 if app.compact else 24, pady=6)
        large = app.settings["font_size"] >= 14
        hotkey = "⌘K" if sys.platform == "darwin" else "Ctrl+K"
        search = "搜索" + (
            "  " + hotkey if app.settings["shortcuts"] and not app.compact else ""
        )
        for key, text, fn in (
            ("open_file", "打开稿件", app.open_manuscript),
            ("new_review", "新建" if app.compact else "新建核查", app.new_review),
            ("quality_overview", "质量与证据", app.open_quality),
            ("search_commands", search, lambda: app.open_commands()),
        ):
            b = style_button(
                top,
                key,
                text,
                fn,
                app.fonts(10),
                ui.CARD,
                ui.INK,
                ui.PAPER,
                padding=(7 if app.compact else 11, 5),
                edge=ui.RULE if key != "new_review" else None,
            )
            at_home = app.view == "review" and (not app.session or app.new_form)
            if key == "search_commands" or not at_home:
                b.pack(side="right", padx=(3, 0))
        if not (app.compact and large):
            ui.label(top, "工作台   /   ", app.fonts(9), color=ui.MUTED).pack(
                side="left"
            )
        if not self.tight or app.view == "review" and (not app.session or app.new_form):
            ui.label(top, self.names[app.view], app.fonts(10, bold=True)).pack(side="left")

    def render(self):
        app, parent = self.app, self.app.content
        app.txt(parent, "稿件工作台", 21, bold=True, pady=(1, 3))
        app.txt(
            parent, "继续处理已保存的稿件，或导入原稿开始核查。", 10, color=ui.MUTED
        )
        self.recent = ui.frame(parent)
        self.recent.pack(fill="x", pady=(9, 1))
        self.recent_rows()
        self.refresh_recent()
        actions = ui.frame(parent)
        actions.pack(fill="x", pady=(9, 10))
        app.btn(
            actions,
            "选择稿件…",
            app.open_manuscript,
            "secondary" if self.recents else "primary",
            name="browse",
            side="left",
        )
        app.btn(
            actions,
            "导入审计包",
            app.import_audit,
            name="import_audit",
            side="left",
            padx=6,
        )
        app.btn(
            actions, "向助手提问", app.open_assistant, "quiet", name="ask", side="left"
        )
        if self.tight:
            buttons=actions.winfo_children()
            for control in buttons:
                control.pack_forget()
                control.configure(width=0)
            def wrap_actions(event):
                if event.width<=1:return
                x=y=row_height=0
                for control in buttons:
                    width,height=control.winfo_reqwidth(),control.winfo_reqheight()
                    if x and x+width>event.width:
                        x=0
                        y+=row_height+4
                        row_height=0
                    control.place(x=x,y=y,width=width,height=height)
                    x+=width+6
                    row_height=max(row_height,height)
                if int(actions.cget("height"))!=y+row_height:
                    actions.configure(height=y+row_height)
            actions.bind("<Configure>",wrap_actions)
        if app.new_material:
            inside = ui.card(parent)
            inside.pack(fill="x", pady=(0, 8))
            fields = ui.frame(inside)
            fields.pack(fill="x", padx=12, pady=9)
            app.txt(fields, "待核查材料", 12, bold=True)
            app.input_row(fields, "new_material", "科研稿件")
            app.input_row(fields, "new_csv", "实验记录", csv=True)
            app.btn(
                fields,
                "开始本机核查",
                app.initial_check,
                "primary",
                name="check",
                anchor="w",
                pady=(5, 0),
            )
        ui.line(parent).pack(fill="x", pady=(2, 10))
        choices = [
            i
            for i, c in enumerate(self.cases)
            if c[2].is_file() and (not c[3] or c[3].is_file())
        ]
        if not choices:
            return
        app.txt(parent, "示例稿件", 14, bold=True, pady=(0, 7))
        if app.case not in choices:
            app.case = choices[0]
        body = ui.card(parent)
        body.pack(fill="x")
        self.shelf = CaseShelf(body, self, choices)
        self.preview = ui.frame(body, bg=ui.CARD)
        if app.compact or app.settings["font_size"] >= 15:
            self.shelf.pack(fill="x", padx=5, pady=(5, 3))
            ui.line(body).pack(fill="x")
            self.preview.pack(fill="x", padx=9, pady=(4, 8))
        else:
            body.columnconfigure(0, weight=3, uniform="panes")
            body.columnconfigure(2, weight=7, uniform="panes")
            self.shelf.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
            tk.Frame(body, bg=ui.RULE, width=1, bd=0).grid(row=0, column=1, sticky="ns")
            self.preview.grid(row=0, column=2, sticky="nsew", padx=14, pady=8)
        self.case_preview()

    def select(self, index, keyboard=False):
        with self.app.atomic_redraw():
            self._select(index, keyboard)

    def _select(self, index, keyboard=False):
        self.app.case = index
        if self.shelf is None or not self.shelf.winfo_exists():
            return
        if index == self.shelf.selected:
            if keyboard:
                self.shelf.buttons[index].focus_set()
            return
        self.shelf.selected = index
        self.shelf.redraw()
        self.case_preview()
        if keyboard:
            self.shelf.buttons[index].focus_set()

    def case_preview(self):
        app = self.app
        app.clear(self.preview)
        case = self.cases[app.case]
        app.txt(self.preview, case[1], 14, bold=True, pady=(3, 2))
        app.txt(self.preview, case[5], 10, color=ui.MUTED, pady=(0, 9))
        for field, value in (
            (case[6], case[7]),
            (case[8], case[9]),
            ("稿件", case[2].name),
            ("修订稿", case[4].name),
        ):
            ui.line(self.preview).pack(fill="x")
            row = ui.frame(self.preview)
            row.pack(fill="x", pady=5)
            row.columnconfigure(
                0, minsize=round((100 if not app.compact else 83) * app.density)
            )
            row.columnconfigure(1, weight=1)
            ui.label(row, field, app.fonts(9), color=ui.MUTED).grid(
                row=0, column=0, sticky="nw"
            )
            ui.label(row, value, app.fonts(10), wrap=True).grid(
                row=0, column=1, sticky="ew"
            )
        app.btn(
            self.preview,
            "核查 " + case[0] + " 稿例",
            lambda: app.check_case(app.case),
            name="sample",
            anchor="w",
            pady=(6, 1),
        )

    def refresh_recent(self):
        db = data_folder(self.app.data_dir) / "sessions.sqlite3"
        if not db.is_file():
            self.recents = []
            self.recent_key = None
            return
        try:
            stamp = (str(db), db.stat().st_mtime_ns)
        except OSError:
            return
        if self.recents:
            self.recent_rows()
        if self.recent_key == stamp or self.reading == stamp:
            return
        self.reading = stamp
        result = Queue()

        def fetch():
            try:
                from .session_store import SessionStore

                store = SessionStore(db)
                rows = store.list()[:3]
                if rows:
                    payload = store.get(rows[0]["id"])
                    if payload:
                        rows[0]["summary"] = payload["review"]["summary"]
                result.put(rows)
            except (sqlite3.Error, OSError, ValueError):
                result.put(None)

        Thread(target=fetch, daemon=True).start()

        def finish():
            try:
                rows = result.get_nowait()
            except Empty:
                self.app.root.after(80, finish)
                return
            if self.reading != stamp:
                return
            self.reading = None
            if rows is not None:
                self.recents = rows
                self.recent_key = stamp
                self.recent_rows()

        self.app.root.after(40, finish)

    def recent_rows(self):
        if self.recent is None or not self.recent.winfo_exists():
            return
        app = self.app
        app.clear(self.recent)
        if not self.recents:
            return
        latest = self.recents[0]
        block = ui.frame(self.recent, bg=ui.CARD)
        block.pack(fill="x")
        ui.frame(block, bg=ui.ACCENT, width=3).pack(side="left", fill="y")
        body = ui.frame(block)
        body.pack(fill="x", padx=16, pady=12)
        stamp = self.local_time(latest.get("saved_at"))
        app.txt(body, f"最近核查  ·  v{latest['version']}  ·  {stamp}", 9, color=ui.MUTED)
        app.txt(body, latest["title"], 15, bold=True, pady=(3, 4))
        summary = latest.get("summary", {})
        confirmed, unverified = summary.get("confirmed", 0), summary.get("unverified", 0)
        scope = "confirmed" if confirmed else "unverified" if unverified else "all"
        if summary:
            app.txt(body, f"已确认问题 {confirmed} 项    待作者核实 {unverified} 项    已解决 {summary.get('resolved', 0)} 项",
                    10, color=ui.MUTED, pady=(0, 5))
        caption = {"confirmed": "处理已确认问题", "unverified": "查看待核实工单", "all": "继续工作"}[scope]
        ui.button(body, caption, lambda: app.resume_queue(latest, scope), app.fonts(10), kind="primary",
                  name="recent_0").pack(anchor="w")
        if len(self.recents) > 1:
            history = ui.frame(self.recent)
            history.pack(fill="x", pady=(5, 0))
            for idx, row in enumerate(self.recents[1:], 1):
                text = row["title"][:(15 if app.compact else 38)]
                ui.button(history, text, lambda r=row: app.open_saved(r), app.fonts(9), kind="quiet",
                          width=0, name="recent_" + str(idx)).pack(anchor="w")
