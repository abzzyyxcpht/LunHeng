"""Searchable actions and evidence jumps for the Windows workbench."""
from dataclasses import dataclass
from functools import partial
from queue import Empty, Queue
import sqlite3
from threading import Thread
import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import desktop_widgets as ui


@dataclass(frozen=True)
class Action:
    title: str
    group: str
    aliases: str
    run: Callable
    detail: str=''


def actions(app):
    from .desktop_app import CASES
    rows = [
        Action('打开稿件', '工作台', '导入 Word PDF LaTeX Markdown TXT Ctrl O', app.open_manuscript),
        Action('切换到研究工作室（内置）', '工作台', '研究工作室 studio 证据调查 双轨蜂群 经验中心 模型设置 Ctrl Shift S F6', app.open_studio),
        Action('内置双轨协同蜂群（WorkSwarm）', '工作台', '蜂群 swarm 一票否决 WAL', partial(app.open_studio, 'workflow')),
        Action('内置 openJiuwen 生态与护栏沙盒', '工作台', '生态 ecosystem rail 沙盒 护栏 Hub PR', partial(app.open_studio, 'ecosystem')),
        Action('查看复审记录', '工作台', '历史 稿件 恢复', partial(app.navigate,'history')),
        Action('打开证据夹', '工作台', '收藏 摘录 笔记 回应', app.open_notebook),
        Action('打开智能助手', '工作台', '对话 查询 手册', app.open_assistant),
        Action('打开质量与证据', '工作台', '总览 覆盖 清单 证据链 复核', app.open_quality),
        Action('进入作者任务', '工作台', 'SwarmFlow 等待 恢复', partial(app.navigate,'tasks')),
        Action('导入审计包', '工作台', 'JSON 审计 历史', app.import_audit),
        Action('打开工作区设置', '偏好', '外观 主题 字号 模型 权限', app.open_settings),
        Action('放大工作台字号','显示','字体 放大 Ctrl +',partial(app.zoom,1)),
        Action('缩小工作台字号','显示','字体 缩小 Ctrl -',partial(app.zoom,-1)),
        Action('恢复默认字号','显示','字体 重置 Ctrl 0',partial(app.zoom,0)),
    ]
    if app.session:
        rows[1:1] = [
            Action('查看工单', '当前稿件', '原文 证据', partial(app.navigate,'review')),
            Action('阅读核查原稿', '当前稿件', '稿件全文 段落 定位', app.read_manuscript),
            Action('填写修订回应', '当前稿件', '作者 修订 复核',partial(app.navigate,'revision')),
            Action('打开作者报告', '当前稿件', '报告 预览',partial(app.navigate,'report')),
            Action('导出审计 JSON', '当前稿件', '保存 下载',partial(app.export,'json')),
            Action('导出 Markdown 报告', '当前稿件', '导出 md',partial(app.export,'markdown')),
            Action('导出 HTML 报告', '当前稿件', '导出 html',partial(app.export,'html')),
        ]
        for i, finding in enumerate(app.session['findings']):
            detail = finding.get('detail') or finding.get('action', '')
            terms = ' '.join((finding['id'], detail, finding.get('severity', ''), finding.get('action', '')))
            rows.append(Action(finding['title'], '定位工单', terms, partial(open_finding, app, i), detail[:175]))
            for n, anchor in enumerate(finding.get('anchors', [])):
                quote = anchor.get('quote') or ''
                context = anchor.get('context') or ''
                location = anchor.get('label') or '位置未记录'
                rows.append(Action(f'证据 {n + 1} · {location.split(" · ")[0]}', '原文证据',
                                   ' '.join((finding['id'], location, quote, context)),
                                   partial(open_finding, app, i, n),
                                   f'{finding["title"]} · {location}\n{(quote or context)[:120]}'))
    for i,case in enumerate(CASES):
        rows.append(Action('核查 '+case[0]+' 稿例','稿例',case[1],partial(app.check_case,i)))
    return rows


def open_finding(app,index,anchor=0):
    app.capture()
    app.new_form=False
    app.filter='all'
    app.finding=index
    app.anchor=anchor
    app.navigate('review')
    if app.compact:
        def reveal():
            if app.view != 'review' or not app.evidence_panel.winfo_exists():
                return
            canvas = app.scroll.canvas
            top = canvas.canvasy(0) + app.evidence_panel.winfo_rooty() - canvas.winfo_rooty()
            canvas.yview_moveto(max(0, top - 8) / max(1, app.body.winfo_height()))
        app.root.after_idle(reveal)


def matches(rows,query):
    words=query.casefold().split()
    return [r for r in rows if all(w in ' '.join((r.title,r.group,r.aliases)).casefold() for w in words)]


def saved_manuscripts(app, rows):
    from .desktop_app import local_time
    def restore(row):
        if app.session and app.session['id'] == row['id']:
            app.back_current()
        else:
            app.open_saved(row)
    return [Action(row['title'], '已存稿件', row['id'], partial(restore, row),
                   f'审查 v{row["version"]} · {local_time(row["saved_at"])}') for row in rows]


def open_palette(app, host=None, on_close=None):
    existing=getattr(app,'command_palette',None)
    if existing and existing.winfo_exists():
        existing.lift()
        return
    if app.pending:
        app.status.set('当前操作完成后可搜索工作台命令。')
        return
    def close():
        if on_close:
            on_close()
        else:
            win.destroy()
    if host is not None:
        win=tk.Frame(host,bg=ui.CARD,padx=17,pady=14,name='command_palette')
        win.place(relx=.5,rely=.46,anchor='center',relwidth=.96,relheight=.84)
    else:
        win=tk.Toplevel(app.root,name='command_palette')
        win.title('搜索工作台操作')
        win.transient(app.root)
        win.configure(bg=ui.CARD,padx=17,pady=14)
        width=min(round(620*app.density),app.root.winfo_width()-24,win.winfo_screenwidth()-30)
        height=min(round(440*app.density),app.root.winfo_height()-34,win.winfo_screenheight()-65)
        win.geometry(f'{width}x{height}+{max(0,app.root.winfo_rootx()+(app.root.winfo_width()-width)//2)}+{max(0,app.root.winfo_rooty()+45)}')
        win.minsize(min(width,380),min(height,250))
    app.command_palette=win
    win.columnconfigure(0,weight=1)
    win.rowconfigure(3,weight=1)
    ui.label(win,'搜索工作台',app.fonts(16,bold=True)).grid(row=0,column=0,sticky='w')
    ui.label(win,'本机稿件、当前工单与原文证据、工作台操作',app.fonts(9),color=ui.MUTED).grid(row=1,column=0,sticky='ew',pady=(3,7))
    query=tk.StringVar(win)
    entry=ttk.Entry(win,name='query',textvariable=query,font=app.fonts(12))
    entry.grid(row=2,column=0,sticky='ew',ipady=3)
    style=ttk.Style(win)
    style.configure('LhCommand.Treeview',background=ui.CARD,fieldbackground=ui.CARD,foreground=ui.INK,
                    borderwidth=0,rowheight=app.fonts(10).metrics('linespace')+10,font=app.fonts(10))
    style.map('LhCommand.Treeview',background=[('selected',ui.NAV_ACTIVE)],foreground=[('selected',ui.INK)])
    table=ttk.Treeview(win,name='results',height=3,columns=('title','group'),show='headings',selectmode='browse',style='LhCommand.Treeview')
    table.heading('title',text='匹配结果',anchor='w')
    table.heading('group',text='位置',anchor='w')
    table.column('title',width=330,minwidth=130)
    table.column('group',width=app.fonts(10).measure('定位工单')+18,minwidth=64,stretch=False)
    table.grid(row=3,column=0,sticky='nsew',pady=9)
    detail=tk.StringVar(win)
    preview=ui.label(win,'',app.fonts(9),color=ui.MUTED,textvariable=detail,wrap=True,height=2)
    preview.grid(row=4,column=0,sticky='ew',pady=(0,5))
    footer=ui.frame(win)
    footer.grid(row=5,column=0,sticky='ew')
    hint=tk.StringVar(win)
    ui.label(footer,'',app.fonts(9),textvariable=hint,color=ui.MUTED).pack(side='left')
    rows=actions(app)
    filtered=[]
    saved_error=''
    def describe(_=None):
        chosen=table.selection()
        row=filtered[int(chosen[0])] if chosen else None
        detail.set(row.detail if row else '')
    table.bind('<<TreeviewSelect>>',describe)
    def invoke(_event=None):
        chosen=table.selection()
        if chosen:
            selected=filtered[int(chosen[0])]
            close()
            app.root.after_idle(selected.run)
        return 'break'
    go=ui.button(footer,'执行',invoke,app.fonts(10),kind='primary',name='execute')
    go.pack(side='right')
    def redraw(*_):
        previous = table.selection()
        active = filtered[int(previous[0])] if previous and int(previous[0]) < len(filtered) else None
        found = matches(rows, query.get())
        filtered[:] = found[:80]
        table.delete(*table.get_children())
        for idx,row in enumerate(filtered):
            table.insert('','end',iid=str(idx),values=(row.title,row.group))
        if filtered:
            pos = str(filtered.index(active)) if active in filtered else '0'
            table.selection_set(pos)
            table.focus(pos)
            table.see(pos)
        go.configure(state='normal' if filtered else 'disabled')
        describe()
        total = f'显示前 80 / {len(found)} 项' if len(found) > 80 else f'{len(found)} 项'
        hint.set(saved_error or (f'{total}  ·  ↑↓ 选择，Enter 打开' if filtered else '没有匹配结果，请更换关键词。'))
    def move(step):
        if filtered:
            selection=table.selection()
            idx=min(max((int(selection[0]) if selection else 0)+step,0),len(filtered)-1)
            table.selection_set(str(idx))
            table.focus(str(idx))
            table.see(str(idx))
        return 'break'
    query.trace_add('write',redraw)
    redraw()
    entry.bind('<Down>',lambda _:move(1))
    entry.bind('<Up>',lambda _:move(-1))
    entry.bind('<Return>',invoke)
    table.bind('<Return>',invoke)
    table.bind('<Double-1>',lambda e:invoke() if table.identify_row(e.y) else 'break')
    for control in (win, entry, table, go):
        control.bind('<Escape>',lambda _:(close(), 'break')[1])
    if host is None:
        win.grab_set()
    entry.focus_set()
    from .desktop_settings_store import data_folder
    from .session_store import SessionStore
    db = data_folder(app.data_dir) / 'sessions.sqlite3'
    if db.is_file():
        result = Queue()
        def read():
            try:
                result.put(SessionStore(db).list())
            except (ValueError, OSError, sqlite3.Error):
                result.put(None)
        def loaded():
            nonlocal saved_error
            if not win.winfo_exists():
                return
            try:
                manuscripts = result.get_nowait()
            except Empty:
                app.root.after(40, loaded)
                return
            if manuscripts is None:
                saved_error = '已存稿件读取失败，可重新打开搜索。'
            else:
                rows.extend(saved_manuscripts(app, manuscripts))
            redraw()
        Thread(target=read, daemon=True).start()
        app.root.after(20, loaded)

