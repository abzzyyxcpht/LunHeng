"""Evidence and version views for the native manuscript workbench."""

from __future__ import annotations

import re
import sqlite3
import tkinter as tk
from tkinter import ttk
from queue import Queue, Empty
from threading import Thread

from . import desktop_widgets as ui


def evidence_pair(anchors, status):
    """Select actual quoted anchors. Resolved tickets carry before/after pairs."""
    points = [(i, a) for i, a in enumerate(anchors) if str(a.get("quote") or "").strip()]
    if status == "resolved":
        matches = [
            (a, b)
            for a, b in zip(points, points[1:])
            if b[0] == a[0] + 1
            and a[1]["label"].startswith("原稿 ·")
            and b[1]["label"].startswith("修订稿 ·")
            and a[1].get("context") == b[1].get("context")
        ]
        if matches:
            return next((p for p in matches if p[0][1]["quote"] != p[1][1]["quote"]), matches[0])
        return ()
    return points[:2] if len(points) >= 2 else ()


def source_title(anchor):
    pieces = [s.strip() for s in str(anchor.get("label") or "来源").split(" · ") if s.strip()]
    if not pieces:
        return "来源"
    if pieces[0] in ("原稿", "修订稿"):
        return pieces[0]
    # Keep accurate Word paragraph/table, PDF physical page and source-line labels.
    return pieces[0]


def lacks_paragraph_location(finding):
    """Whether an open ticket lacks a direct jump into the stored manuscript."""
    if finding.get("status") == "resolved":
        return False
    return not any(a.get("paragraph_id") for a in finding.get("anchors", []))


def manuscript_reader(app, host, snapshot, target_id):
    """Read the stored review input; a jump requires an exact paragraph identifier."""
    rows = snapshot["paragraphs"]
    width = 16
    query = tk.StringVar(host)
    position = tk.StringVar(host)
    bar = ui.frame(host)
    bar.pack(fill="x", padx=16, pady=(12, 6))
    ui.label(bar, f"核查稿 v{snapshot['version']}", app.fonts(11, bold=True)).pack(side="left", padx=(0, 10))
    entry = ttk.Entry(bar, textvariable=query, font=app.fonts(10), name="paragraph_query")
    entry.pack(side="left", fill="x", expand=True)
    frame = ui.frame(host, bg=ui.CARD)
    frame.pack(fill="both", expand=True, padx=16, pady=(0, 7))
    reader = tk.Text(frame, name="paragraphs", wrap="word", font=app.fonts(11), bg=ui.CARD, fg=ui.INK,
                     selectbackground=ui.NAV_ACTIVE, selectforeground=ui.INK, padx=18, pady=12,
                     bd=0, highlightthickness=1, highlightcolor=ui.ACCENT, highlightbackground=ui.RULE)
    scroll = ttk.Scrollbar(frame, command=reader.yview)
    reader.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    reader.pack(fill="both", expand=True)
    reader.tag_configure("location", font=app.fonts(9), foreground=ui.MUTED, spacing1=10, spacing3=3)
    reader.tag_configure("source", spacing2=3, spacing3=7)
    reader.tag_configure("target", background=ui.NAV_ACTIVE)
    footer = ui.frame(host)
    footer.pack(fill="x", padx=16, pady=(0, 10))
    indices = list(range(len(rows)))
    target = next((i for i, row in enumerate(rows) if row["id"] == target_id), None)
    page = target // width if target is not None else 0
    def render(select_target=False):
        reader.configure(state="normal")
        reader.delete("1.0", "end")
        first = page * width
        for i in indices[first:first + width]:
            row = rows[i]
            if i == target:
                reader.mark_set("source_target", "end-1c")
                reader.mark_gravity("source_target", "left")
            reader.insert("end", row["location"] + "\n", "location")
            reader.insert("end", row["text"] + "\n", ("source", "target") if i == target else "source")
        if not indices:
            reader.insert("end", "没有匹配的核查段落。" if query.get().strip() else "此版本未记录稿件段落。")
        reader.configure(state="disabled")
        reader.yview_moveto(0)
        if select_target and target is not None:
            reader.see("source_target")
        pos = f"{first + 1}–{min(first + width, len(indices))} / {len(indices)} 段" if indices else "0 段"
        position.set(pos)
        prior.state(["disabled"] if page == 0 else ["!disabled"])
        following.state(["disabled"] if first + width >= len(indices) else ["!disabled"])
    def move(step):
        nonlocal page
        page += step
        render()
    def search(_event=None):
        nonlocal page
        words = query.get().strip().casefold().split()
        indices[:] = [i for i, row in enumerate(rows) if all(
            word in (row["text"] + " " + row["location"]).casefold() for word in words)]
        page = 0
        render()
        return "break"
    ui.button(bar, "查找段落", search, app.fonts(10), width=0).pack(side="left", padx=(5, 0))
    prior = ui.button(footer, "上一页", lambda: move(-1), app.fonts(9), width=0)
    following = ui.button(footer, "下一页", lambda: move(1), app.fonts(9), width=0)
    following.pack(side="right")
    prior.pack(side="right", padx=5)
    ui.label(footer, "", app.fonts(9), color=ui.MUTED, textvariable=position).pack(side="left")
    entry.bind("<Return>", search)
    reader.bind("<Tab>", lambda event: (event.widget.tk_focusNext().focus_set(), "break")[1])
    for control in (entry, reader, prior, following):
        control.bind("<Escape>", lambda _: (app.close_sheet("sheet_reader"), "break")[1])
    render(select_target=True)
    entry.focus_set()


def display_quote(anchor):
    quote = str(anchor.get("quote") or "").strip()
    context = str(anchor.get("context") or "")
    location = str(anchor.get("label") or "")
    if re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", quote):
        percent = re.search(r"(?<![\d.])" + re.escape(quote) + r"\s*[%％]", context)
        if percent or re.search(r"[（(]\s*[%％]\s*[)）]", location):
            return quote + "%"
    return quote


def readings(pairs):
    values = {number: display_quote(anchor) for number, anchor in pairs}
    if len(pairs) != 2 or source_title(pairs[0][1]) != "原稿" or source_title(pairs[1][1]) != "修订稿":
        return values
    # When the two otherwise identical passages differ by exactly one number,
    # show that literal change. The full source stays immediately below it.
    numeric = re.compile(r"(?<![A-Za-z0-9_.])[-+−]?\d+(?:[.,]\d+)*(?:\s*[%％])?")
    before, after = values.values()
    if numeric.sub("№", before) == numeric.sub("№", after):
        changes = [(a,b) for a,b in zip(numeric.findall(before),numeric.findall(after)) if a != b]
        if len(changes) == 1:
            return dict(zip(values, changes[0]))
    return values


def tab(app, parent, key, title):
    active = app.view == key
    column = ui.frame(parent)
    column.pack(side="left", padx=(0, 13))
    style = "LhDocument" + ("Active" if active else "Tab") + ".TButton"
    theme = ttk.Style(parent)
    theme.configure(style,font=app.fonts(10,bold=active),background=ui.PAPER,foreground=ui.INK if active else ui.MUTED,
                    borderwidth=0,relief="flat",padding=(5,5),focuscolor=ui.RULE)
    theme.map(style,background=[("active",ui.CARD)],foreground=[("active",ui.INK)])
    button = ttk.Button(column,name="tab_"+key,text=title,style=style,command=lambda:app.navigate(key),
                        cursor="hand2",takefocus=True)
    button.pack(fill="x")
    ui.frame(column,bg=ui.RED if active else ui.RULE,height=2 if active else 1).pack(fill="x")


def wrap_actions(bar, order=None):
    """Preserve the normal toolbar; use extra rows when its controls no longer fit."""
    original = [(w, w.pack_info()) for w in bar.winfo_children()]
    if not original:
        return
    controls = order or [widget for widget, _ in original]
    wide = None
    def reflow(event):
        nonlocal wide
        widths = [widget.winfo_reqwidth() + 12 for widget in controls]
        available = event.width
        if available <= 1:
            return
        if sum(widths) <= available:
            if wide is not False:
                wide = True
                return
            for widget, _ in original:
                widget.grid_forget()
            for widget, options in original:
                widget.pack(**options)
            wide = True
            return
        cols = max(1, min(len(controls), available // max(widths)))
        if wide is not False:
            for widget, _ in original:
                widget.pack_forget()
        for index, widget in enumerate(controls):
            widget.grid(row=index // cols, column=index % cols, sticky="w", padx=(0, 5), pady=2)
        wide = False
    bar.bind("<Configure>", reflow, add="+")


def badge(parent, key, fonts):
    title, fg, bg = ui.STATUS.get(key, (key, ui.MUTED, parent.cget("bg")))
    box = ui.frame(parent, bg=bg)
    icon = tk.Canvas(box, width=14, height=15, bd=0, highlightthickness=0, bg=bg)
    icon.pack(side="left", padx=(0, 1))
    if key == "confirmed":
        icon.create_polygon(7, 2, 13, 8, 7, 14, 1, 8, fill=fg, outline="")
    elif key == "resolved":
        icon.create_oval(1, 2, 13, 14, fill=fg, outline="")
        icon.create_line(4, 8, 6, 10, 10, 6, fill=bg, width=2)
    else:
        icon.create_oval(2, 3, 12, 13, outline=fg, width=2)
    ui.label(box, title, fonts(9), color=fg).pack(side="left", padx=(2, 6), pady=2)
    return box


def stats_strip(parent, summary, fonts):
    bar = ui.frame(parent)
    bar.pack(fill="x", pady=(3, 11))
    for i, key in enumerate(("confirmed", "unverified", "resolved")):
        count = summary.get(key, 0)
        color = ui.RED if count and key == "confirmed" else ui.INK
        if i:
            ui.frame(bar, bg=ui.RULE, width=1).pack(side="left", fill="y", padx=9, pady=3)
        box = ui.frame(bar)
        box.pack(side="left")
        ui.label(box, str(summary.get(key, 0)), fonts(16, family="serif", bold=True), color=color).pack(
            side="left"
        )
        ui.label(box,ui.STATUS[key][0],fonts(9),color=ui.MUTED).pack(side="left",padx=(5,0))


def bind_card(box, children, command):
    def activate(_event):
        command()
        return "break"

    for child in [box, *children]:
        child.configure(cursor="hand2")
        child.bind("<Button-1>", activate)
    box.bind("<Return>", activate)
    box.bind("<space>", activate)


def pair_cards(app, parent, pairs):
    if not pairs:
        return
    panel = ui.frame(parent)
    panel.pack(fill="x", pady=(7, 6))
    values = readings(pairs)
    for col, (number, anchor) in enumerate(pairs):
        current = app.anchor == number
        foreground = ui.RED if current else ui.INK
        bg = ui.CARD
        cell = tk.Frame(
            panel,
            name="source_pair_" + str(number),
            bg=bg,
            bd=0,
            highlightthickness=1,
            highlightbackground=ui.RED if current else ui.RULE,
            highlightcolor=ui.RED,
            takefocus=1,
        )
        panel.columnconfigure(col, weight=1, uniform="source_pair")
        cell.grid(row=0, column=col, sticky="nsew", padx=(0, 3) if col == 0 else (3, 0))
        head = ui.label(cell, source_title(anchor), app.fonts(9, bold=True), color=foreground, wrap=True)
        head.pack(fill="x", padx=9, pady=(6, 1))
        text = values[number]
        number_like = bool(re.fullmatch(r"[−+\-]?\d[\d.,]*\s*(?:[%％]|[A-Za-z]+)?", text))
        short = text if len(text) <= 44 else text[:43] + "…"
        value = ui.label(
            cell,
            short,
            app.fonts(19 if number_like else 10, family="serif", bold=True),
            color=foreground,
            wrap=True,
        )
        value.pack(fill="x", padx=9, pady=(0, 6))

        def pick(index=number, focus_name=cell.winfo_name()):
            app.change_anchor(index - app.anchor)
            # Repainting replaces cards. Return keyboard focus to this source.
            app.root.after_idle(lambda: focus_named(app, focus_name))

        bind_card(cell, (head, value), pick)
    return panel


def focus_named(app, name):
    def descend(w):
        if w.winfo_name() == name:
            return w
        for child in w.winfo_children():
            match = descend(child)
            if match is not None:
                return match

    match = descend(app.content)
    if match is not None:
        match.focus_set()


def excerpt(app, parent, anchor, reading=None):
    quote = str(anchor.get("quote") or "")
    passage = str(anchor.get("context") or "")
    historical = source_title(anchor) in ("原稿", "修订稿")
    text = quote if historical or not passage else passage
    if not text:
        app.txt(parent, "材料中未提供这处原文。", 10, color=ui.MUTED)
        return None
    block = ui.frame(parent, bg=ui.PAPER)
    block.pack(fill="x", pady=(4, 0))
    ui.frame(block, bg=ui.RED, width=3).pack(side="left", fill="y")
    content = ui.frame(block)
    content.pack(fill="x", padx=9, pady=(7, 8))
    quote_widget = None
    if quote and not historical and quote not in text:
        quote_widget = app.txt(content, quote, 11, serif=True, bold=True, color=ui.RED, pady=(0, 4))
    viewer = tk.Text(
        content,
        name="source_text",
        height=2,
        wrap="word",
        bd=0,
        highlightthickness=0,
        font=app.fonts(11, family="serif"),
        bg=ui.PAPER,
        fg=ui.INK,
        takefocus=1,
        padx=0,
        pady=0,
        selectbackground=ui.NAV_ACTIVE,
        selectforeground=ui.INK,
        inactiveselectbackground=ui.NAV_ACTIVE,
    )
    viewer.pack(fill="x")
    viewer.insert("1.0", text)
    highlight = reading if historical and reading and reading != text else quote
    if highlight and text.count(highlight) == 1 and (text != highlight or len(highlight) < 20):
        offset = text.index(highlight)
        viewer.tag_add("quoted", f"1.0 + {offset} chars", f"1.0 + {offset + len(highlight)} chars")
        viewer.tag_configure("quoted", foreground=ui.RED, underline=True)
    viewer.configure(state="disabled")

    def resize(_event=None):
        count = viewer.count("1.0", "end", "displaylines")
        height = max(1, min(7, int(count[0]) if count else 1))
        if int(viewer.cget("height")) != height:
            viewer.configure(height=height)

    viewer.bind("<Configure>", resize)
    viewer.bind("<Tab>", lambda e: (e.widget.tk_focusNext().focus_set(), "break")[1])
    passage_widget = None
    if historical and passage != quote and passage:
        passage_widget = app.txt(content, passage, 9, color=ui.MUTED, pady=(3, 0))
    return {'viewer': viewer, 'quote_widget': quote_widget, 'passage_widget': passage_widget,
            'historical': historical, 'resize': resize}


def revision_trail(app, parent):
    panel = ui.card(parent)
    panel.pack(fill="x", pady=(4, 8))
    body = ui.frame(panel)
    body.pack(fill="x", padx=14, pady=9)
    app.txt(body, "版本记录", 12, bold=True, serif=True)
    rows = ui.frame(body)
    rows.pack(fill="x", pady=(4, 0))
    current = app.session
    sid = current["id"]

    def render(versions):
        for child in rows.winfo_children():
            child.destroy()
        shown = versions[-3:]
        if len(versions) > len(shown):
            app.txt(rows, f"显示最近 3 个保存版本，共 {len(versions)} 个。", 9, color=ui.MUTED)
        for index, (version, kind, info) in enumerate(shown):
            row = ui.frame(rows)
            row.pack(fill="x", pady=2)
            last = index == len(shown) - 1
            dot = tk.Canvas(row, width=13, height=16, bg=row.cget("bg"), highlightthickness=0, bd=0)
            dot.pack(side="left", padx=(0, 6))
            color = ui.RED if last else ui.MUTED
            dot.create_oval(2, 4, 11, 13, outline=color, fill=color if last else row.cget("bg"), width=2)
            text = f"v{version}  {kind}   ·   已确认 {info.get('confirmed', 0)}   待核实 {info.get('unverified', 0)}   已解决 {info.get('resolved', 0)}"
            app.txt(row, text, 9, color=ui.INK if last else ui.MUTED)

    known = getattr(app, "_version_series", None)
    if known and known[0] == (sid, current['versions']):
        render(known[1])
        return
    placeholder = app.txt(rows, f"已保存 {current['versions']} 个版本。", 9, color=ui.MUTED)
    results = Queue()

    def read():
        from .desktop_settings_store import data_folder
        from .session_store import SessionStore

        try:
            saved = SessionStore(data_folder(app.data_dir) / "sessions.sqlite3").get(sid)
            versions = (
                [
                    (r['version'], '修订复核' if r.get('rebuttal') else '初审', r['summary'])
                    for r in saved['history']
                ]
                if saved
                else []
            )
        except (ValueError, OSError, RuntimeError, sqlite3.Error):
            versions = []
        results.put(versions)

    Thread(target=read, daemon=True, name="lunheng-history-read").start()

    def display():
        rows._version_history_after = None
        if not rows.winfo_exists():
            return
        try:
            versions = results.get_nowait()
        except Empty:
            rows._version_history_after = rows.after(65, display)
            return
        if versions:
            app._version_series = ((sid, current['versions']), versions)
            render(versions)
        else:
            placeholder.configure(text="暂时无法读取历史版本。")

    def cancel_display(_event=None):
        ident = getattr(rows, '_version_history_after', None)
        if ident is not None:
            rows.after_cancel(ident)
            rows._version_history_after = None

    rows.bind('<Destroy>', cancel_display)
    rows._version_history_after = rows.after(20, display)


def workflow_trail(app, parent, events):
    names = {
        "workflow_started": "启动核查",
        "human_prompt": "等待回应",
        "human_replied": "收到回应",
        "workflow_completed": "复核完成",
    }
    milestones = []
    for event in events:
        kind = event.get("kind")
        if kind in names and kind not in milestones:
            milestones.append(kind)
    if not milestones:
        return
    rail = ui.frame(parent)
    rail.pack(fill="x", pady=(5, 5))
    for index, kind in enumerate(milestones):
        final = index == len(milestones) - 1
        tone = ui.INK if kind == "workflow_completed" else ui.RED if final else ui.MUTED
        if index:
            ui.frame(rail, bg=ui.RULE, width=12, height=1).pack(side="left", padx=3)
        symbol = tk.Canvas(rail, width=10, height=14, bg=rail.cget("bg"), bd=0, highlightthickness=0)
        symbol.pack(side="left")
        symbol.create_oval(1, 3, 9, 11, fill=tone if final else rail.cget("bg"), outline=tone, width=2)
        ui.label(rail, names[kind], app.fonts(9, bold=final), color=tone).pack(side="left", padx=(3, 0))
