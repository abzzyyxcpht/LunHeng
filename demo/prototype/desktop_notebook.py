"""Local, immutable manuscript excerpts saved independently of the review library."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from . import desktop_widgets as ui
from .desktop_bridge import describe, load_session
from .desktop_evidence_ui import evidence_pair
from .desktop_settings_store import data_folder
from .session_store import SessionStore


def can_clip(anchor):
    if not isinstance(anchor, dict) or str(anchor.get("label", "")).startswith("历史位置 ·"):
        return False
    return any(str(anchor.get(k) or "").strip() not in ("", "[]", "{}", "null") for k in ("quote", "context"))


class Notebook:
    def __init__(self, directory):
        self.folder = data_folder(directory)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "evidence-notebook.sqlite3"
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS clips(
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL, finding_id TEXT NOT NULL,
                anchor_index INTEGER NOT NULL, saved_at TEXT NOT NULL, snapshot TEXT NOT NULL,
                UNIQUE(session_id, finding_id, anchor_index))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def save(self, sid, finding_id, index):
        saved = load_session(SessionStore(self.folder / "sessions.sqlite3"), sid)
        doc = describe(sid, saved)
        finding = next((f for f in doc["findings"] if f["id"] == finding_id), None)
        if not finding or type(index) is not int or not 0 <= index < len(finding["anchors"]):
            raise ValueError("该工单没有这处来源。")
        anchor = finding["anchors"][index]
        if not can_clip(anchor):
            raise ValueError("这处位置没有可保存的材料。")
        pair = evidence_pair(finding["anchors"], finding["status"])
        comparison = [a for _, a in pair]
        if anchor not in comparison:
            comparison.append(anchor)
        timestamp = datetime.now(timezone.utc).isoformat()
        ident = uuid4().hex
        item = {
            "title": doc["title"],
            "filename": doc["filename"],
            "version": saved["review"]["version"],
            "sid": sid,
            "finding_id": finding_id,
            "finding": finding["title"],
            "status": finding["status"],
            "anchor_index": index,
            "anchor": anchor,
            "comparison": comparison,
            "review_head": saved["review"]["integrity"]["chain_head"],
        }
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO clips VALUES(?,?,?,?,?,?)",
                (ident, sid, finding_id, index, timestamp, json.dumps(item, ensure_ascii=False)),
            )
            return db.execute(
                "SELECT id FROM clips WHERE session_id=? AND finding_id=? AND anchor_index=?",
                (sid, finding_id, index),
            ).fetchone()[0]

    def items(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,saved_at,snapshot FROM clips ORDER BY saved_at DESC, rowid DESC")
            return [{**json.loads(value), "id": ident, "saved_at": stamp} for ident, stamp, value in rows]

    def remove(self, ids):
        with closing(self.connect()) as db, db:
            db.executemany("DELETE FROM clips WHERE id=?", ((i,) for i in ids))


def source_text(anchor):
    quote = str(anchor.get("quote") or "")
    surrounding = str(anchor.get("context") or "")
    return "\n".join(dict.fromkeys(s for s in (quote, surrounding) if s))


def cite(item):
    a = item["anchor"]
    return f'《{item["title"]}》 · v{item["version"]} · {item["finding"]}\n{a["label"]}\n{source_text(a)}'


def append_evidence(draft, items):
    joined = "\n\n".join(cite(item) for item in items)
    return draft + ("\n\n" if draft and joined else "") + joined


def markdown(items):
    lines = ["# 论衡 · 证据夹", ""]
    for item in items:
        lines.extend(
            (
                f'## {item["finding"]}',
                "",
                f'稿件　{item["title"]} · v{item["version"]}',
                "",
                f'文件　{item["filename"] or "导入的审计记录"}',
                "",
                f'位置　{item["anchor"]["label"]}',
                "",
            )
        )
        lines.extend("> " + line for line in source_text(item["anchor"]).splitlines())
        lines.extend(("", f'工单　`{item["finding_id"]}`', ""))
    return "\n".join(lines) + "\n"


def write_markdown(path, items):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        stage = Path(temporary.name)
    try:
        stage.write_bytes(markdown(items).encode("utf-8"))
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)


def bookmark(app):
    if not app.session or app.pending:
        return
    finding = app.session["findings"][app.finding]
    try:
        ident = Notebook(app.data_dir).save(app.session["id"], finding["id"], app.anchor)
    except (ValueError, OSError, sqlite3.Error) as err:
        messagebox.showerror("未能收藏证据", str(err), parent=app.root)
        return
    app.status.set("已收藏到证据夹 · " + (finding["anchors"][app.anchor]["label"] or finding["title"]))
    existing = getattr(app, "_notebook_view", None)
    if existing and existing.window.winfo_exists():
        existing.refresh(ident)


class NotebookView:
    def __init__(self, app, host=None, on_close=None):
        self.app = app
        self.on_close = on_close
        self.store = Notebook(app.data_dir)
        if host is not None:
            self.window = host
            host.configure(bg=ui.PAPER)
        else:
            self.window = tk.Toplevel(app.root, bg=ui.PAPER)
            self.window.title("论衡 · 证据夹")
            self.window.transient(app.root)
            self.window.geometry(
                f"{min(850, self.window.winfo_screenwidth() - 28)}x{min(570, self.window.winfo_screenheight() - 65)}"
            )
            self.window.minsize(
                min(465, self.window.winfo_screenwidth() - 18), min(360, self.window.winfo_screenheight() - 60)
            )
        self.window.bind("<Escape>", lambda _: self.close())
        panel = ui.frame(self.window)
        panel.pack(fill="both", expand=True, padx=18, pady=15)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        panel.rowconfigure(2, weight=1)
        self.title = ui.label(panel, "证据夹", app.fonts(20, family="serif", bold=True))
        self.title.grid(row=0, column=0, sticky="w", pady=(0, 9))
        table = ui.frame(panel)
        table.grid(row=1, column=0, sticky="nsew")
        style = ttk.Style(self.window)
        style.configure("LunHengClip.Treeview", background=ui.CARD, fieldbackground=ui.CARD,
                        foreground=ui.INK, bordercolor=ui.RULE, font=app.fonts(10),
                        rowheight=app.fonts(10).metrics("linespace") + 9)
        style.configure("LunHengClip.Treeview.Heading", background=ui.PAPER, foreground=ui.MUTED,
                        font=app.fonts(9, bold=True), relief="flat", padding=(5, 3))
        style.map("LunHengClip.Treeview", background=[("selected", ui.NAV_ACTIVE)],
                  foreground=[("selected", ui.INK)])
        self.table = ttk.Treeview(
            table,
            name="clip_list",
            style="LunHengClip.Treeview",
            columns=("title", "finding", "location"),
            show="headings",
            selectmode="extended",
            height=6,
        )
        for key, label, width in (
            ("title", "稿件", 180),
            ("finding", "工单", 265),
            ("location", "来源与版本", 215),
        ):
            self.table.heading(key, text=label, anchor="w")
            self.table.column(key, width=width, minwidth=42, anchor="w")
        self.table.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(table, command=self.table.yview)
        sb.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=sb.set)
        self.table.bind("<<TreeviewSelect>>", lambda _: self.selection())
        self.table.bind("<Double-1>", lambda _: self.guarded(self.compare))
        self.table.bind("<Return>", lambda _: self.guarded(self.compare))
        self.preview = tk.Text(
            panel,
            name="clip_preview",
            height=5,
            bd=0,
            highlightthickness=1,
            highlightbackground=ui.RULE,
            highlightcolor=ui.RULE,
            wrap="word",
            bg=ui.CARD,
            fg=ui.INK,
            font=app.fonts(10),
            padx=8,
            pady=6,
        )
        self.preview.grid(row=2, column=0, sticky="nsew", pady=(7, 4))
        controls = ui.frame(panel)
        controls.grid(row=3, column=0, sticky="ew")
        self.selected_actions = []
        actions = (
            ("打开原文对照", self.compare, "open_comparison", 0, 0),
            ("复制摘录", self.copy, "copy_clip", 0, 1),
            ("导出 Markdown", self.export, "export_clips", 0, 2),
            ("引用到修订回应", self.append, "cite_clips", 1, 0),
            ("移除选中", self.remove, "remove_clips", 1, 1),
        )
        for name, fn, key, row, column in actions:
            action = ui.button(
                controls,
                name,
                lambda f=fn: self.guarded(f),
                app.fonts(9),
                name=key,
                kind="secondary" if key in ("open_comparison", "cite_clips") else "quiet",
            )
            controls.columnconfigure(column, weight=1, uniform="tool")
            action.grid(row=row, column=column, sticky="w", padx=(0, 4), pady=2)
            self.selected_actions.append(action)
        def fit_controls(event):
            if event.width <= 1:
                return
            preferred = max(w.winfo_reqwidth() for w in self.selected_actions) + 4
            columns = max(1, min(3, event.width // preferred))
            for idx, widget in enumerate(self.selected_actions):
                widget.grid_configure(row=idx // columns, column=idx % columns)
            for col in range(3):
                controls.columnconfigure(col, weight=int(col < columns), uniform="tool" if col < columns else "")
        controls.bind("<Configure>", fit_controls)
        self.message = tk.StringVar(self.window)
        ui.label(panel, "", app.fonts(9), color=ui.MUTED, textvariable=self.message, wrap=True).grid(
            row=4, column=0, sticky="ew", pady=(5, 0)
        )
        self.refresh()

    def guarded(self, action):
        try:
            action()
        except (ValueError, OSError, sqlite3.Error, tk.TclError) as exc:
            messagebox.showerror("证据夹", str(exc), parent=self.window)

    def close(self):
        if self.on_close:
            self.on_close()
        else:
            self.window.destroy()

    def refresh(self, ident=None):
        self.table.delete(*self.table.get_children())
        self.data = {item["id"]: item for item in self.store.items()}
        for item in self.data.values():
            where = f'v{item["version"]} · ' + item["anchor"]["label"].split(" · ")[0]
            self.table.insert("", "end", iid=item["id"], values=(item["title"], item["finding"], where))
        if self.data:
            self.table.selection_set(ident if ident in self.data else next(iter(self.data)))
        self.selection()

    def selected(self):
        return [self.data[i] for i in self.table.selection() if i in self.data]

    def selection(self):
        selected = self.selected()
        for action in self.selected_actions:
            action.state(["!disabled"] if selected else ["disabled"])
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        if selected:
            self.preview.insert("1.0", "\n\n".join(cite(row) for row in selected))
        else:
            self.preview.insert("1.0", "在稿件工单中选择一处来源，点击「收藏当前证据」。")
        self.preview.configure(state="disabled")
        self.message.set(f"共 {len(self.data)} 条收藏，已选 {len(selected)} 条。")

    def compare(self):
        rows = self.selected()
        if not rows:
            return
        window = tk.Toplevel(self.window, bg=ui.PAPER)
        window.transient(self.window)
        window.title("收藏时的原文对照")
        window.geometry(
            f"{min(740, window.winfo_screenwidth() - 28)}x{min(475, window.winfo_screenheight() - 80)}"
        )
        content = ui.frame(window)
        content.pack(fill="both", expand=True, padx=16, pady=13)
        ui.label(content, "收藏时的原文", self.app.fonts(16, bold=True, family="serif")).pack(anchor="w")
        wrapper = ui.frame(content)
        wrapper.pack(fill="both", expand=True, pady=(7, 0))
        text = tk.Text(
            wrapper,
            name="saved_comparison",
            wrap="word",
            bg=ui.CARD,
            fg=ui.INK,
            font=self.app.fonts(11),
            relief="solid",
            bd=1,
            padx=12,
            pady=9,
        )
        text.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(wrapper, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.tag_configure("title", font=self.app.fonts(12, bold=True), foreground=ui.INK)
        text.tag_configure("source", foreground=ui.RED)
        for row in rows:
            text.insert("end", f'{row["title"]} · v{row["version"]}\n{row["finding"]}\n\n', "title")
            for anchor in row["comparison"]:
                text.insert("end", anchor["label"] + "\n", "source")
                text.insert("end", source_text(anchor) + "\n\n")
        text.configure(state="disabled")

    def copy(self):
        content = "\n\n".join(cite(i) for i in self.selected())
        if content:
            self.window.clipboard_clear()
            self.window.clipboard_append(content)
            self.message.set("所选出处与摘录已复制。")

    def export(self):
        rows = self.selected()
        if not rows:
            return
        name = filedialog.asksaveasfilename(
            parent=self.window,
            title="导出所选证据",
            defaultextension=".md",
            initialfile="论衡-选中证据.md",
            filetypes=[("Markdown", "*.md")],
        )
        if name:
            write_markdown(Path(name), rows)
            self.message.set(f"已导出 {len(rows)} 条证据。")

    def remove(self):
        rows = self.selected()
        if rows and messagebox.askyesno(
            "移除收藏", f"从证据夹移除所选的 {len(rows)} 条摘录？", parent=self.window
        ):
            self.store.remove([i["id"] for i in rows])
            self.refresh()

    def append(self):
        app, rows = self.app, self.selected()
        if not rows or app.pending:
            return

        def apply():
            app.capture()
            app.reply_editor = None
            app.reply = append_evidence(app.reply, rows)
            app.new_form = False
            app.navigate("revision")
            self.close()
            app.status.set(f"已将 {len(rows)} 条证据追加到作者回应，草稿待提交。")

        if app.session:
            if any(r["sid"] != app.session["id"] for r in rows) and not messagebox.askyesno(
                "引用其他记录的证据",
                f'将这些证据追加到当前稿件《{app.session["title"]}》的回应？',
                parent=self.window,
            ):
                return
            apply()
        else:

            def restored(doc):
                app.accept_session(doc)
                apply()

            app.request("打开证据对应的稿件", {"op": "open", "id": rows[0]["sid"]}, restored)


def open_notebook(app, host=None, on_close=None):
    view = getattr(app, "_notebook_view", None)
    if view and view.window.winfo_exists():
        view.window.lift()
        view.window.focus_force()
        return view
    try:
        view = NotebookView(app, host=host, on_close=on_close)
    except (ValueError, OSError, sqlite3.Error) as exc:
        messagebox.showerror("证据夹", str(exc), parent=app.root)
        return None
    app._notebook_view = view
    return view
