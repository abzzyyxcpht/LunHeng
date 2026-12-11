"""Native, searchable settings for the local agent workspace."""

import codecs
import json
import os
from pathlib import Path
import platform
from queue import Empty, Queue
from threading import Thread
import shutil
import sqlite3
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from . import desktop_integrations as integrations
from . import desktop_widgets as ui
from .desktop_tiles import tile
from .desktop_settings_store import (
    archive_settings,
    data_folder,
    delete_entry,
    import_settings,
    list_entries,
    load_settings,
    save_entry,
    save_settings,
)
from .key_store import key_is_configured


GROUPS = {
    "基础设置": (
        "常规",
        "外观与字号",
        "通知",
        "语音",
        "模型配置",
        "个性化",
        "迷你界面与智能伙伴",
        "快捷键",
    ),
    "Agent": (
        "行为与工具权限",
        "记忆",
        "子智能体",
        "插件",
        "MCP 服务",
        "技能",
        "自定义命令",
        "钩子",
    ),
    "数据与项目": ("项目管理", "归档与导入", "设备存储与数据管理", "使用统计"),
    "集成与开发": (
        "Git 与 Worktrees",
        "远程设备",
        "连接",
        "浏览器",
        "电脑控制",
        "云工作区",
        "代码审查",
    ),
}
RESOURCES = {
    "记忆": ("memory", "记录你希望助手在以后对话中沿用的偏好或背景。"),
    "子智能体": ("agent", "保存角色名称和职责说明，在助手中用 /子智能体 查阅。"),
    "项目管理": (
        "project",
        "保存常用项目的目录；可在文件管理器中打开并在 Git 面板检查。",
    ),
    "插件": ("plugin", "内置工具可在本机运行。下表可保存外部插件的说明或清单位置。"),
    "MCP 服务": (
        "mcp",
        "随包提供六个只读核查工具。可用稿例试运行，或复制启动配置给其他 MCP 客户端。",
    ),
    "技能": ("skill", "选择保存的任务步骤，在助手中打开并编辑。"),
    "自定义命令": ("command", "将常用任务保存为提示词，可一键填入助手输入框。"),
    "钩子": (
        "hook",
        "选定工作区事件并填写提醒。事件发生时，系统记录提醒、名称和时间。",
    ),
    "远程设备": ("remote", "登记已授权设备的 HTTPS 管理页面，可在系统浏览器打开。"),
    "云工作区": ("cloud", "登记云项目的 HTTPS 控制台地址，登录状态由系统浏览器管理。"),
    "连接": (
        "connection",
        "将工作区关联到服务的 HTTPS 页面。密钥使用专门的模型凭据设置。",
    ),
}
LABELS = {
    "theme": ("纸色", "浅色", "深色"),
    "output_language": ("简体中文", "English", "跟随提问"),
}


def system_open(path):
    if not Path(path).is_dir():
        raise ValueError("目录已移动或不存在，请重新选择本机项目目录。")
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def git_report(directory, operation):
    options = {
        "状态": ["status", "--short", "--branch"],
        "工作树": ["worktree", "list"],
        "改动清单": ["diff", "--no-ext-diff", "--no-textconv", "--stat"],
        "检查改动格式": ["diff", "--no-ext-diff", "--no-textconv", "--check"],
        "未暂存差异": [
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--unified=2",
        ],
        "已暂存差异": [
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--cached",
            "--unified=2",
        ],
    }
    exe = shutil.which("git")
    if not exe:
        raise ValueError("本机未找到 Git，请安装后重新打开设置。")
    cmd = [
        exe,
        "--no-pager",
        "--no-optional-locks",
        "-c",
        "core.fsmonitor=false",
        "-C",
        directory,
        *options[operation],
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode and not result.stdout:
        raise ValueError(result.stderr.strip()[:700] or "Git 未能读取选定项目。")
    text = result.stdout.strip() or "未发现待报告的改动。"
    return text[:32000] + ("\n（仅展示前 32,000 个字符）" if len(text) > 32000 else "")


class SettingsWindow:
    def __init__(self, root, data_dir, on_change, host=None, on_close=None):
        self.on_close = on_close
        self.directory = data_folder(data_dir)
        self.on_change = on_change
        self.values = load_settings(self.directory)
        if host is not None:
            self.window = host
            host.configure(bg=ui.PAPER)
        else:
            self.window = tk.Toplevel(root)
            self.window.title("论衡 · 设置")
            self.window.geometry(
                f"{min(root.winfo_screenwidth() - 18, 980)}x{min(root.winfo_screenheight() - 65, 700)}"
            )
            self.window.minsize(
                min(635, root.winfo_screenwidth() - 18),
                min(455, root.winfo_screenheight() - 65),
            )
            self.window.transient(root)
        self.window.bind("<Escape>", lambda _: self.close())
        self.section = "常规"
        self.status_text = tk.StringVar(self.window)
        self.window.columnconfigure(1, weight=1)
        self.window.rowconfigure(0, weight=1)
        self.fonts=ui.Type(self.window,self.values['font_size'])
        self.theme_styles()
        side = ttk.Frame(self.window, padding=(14, 14),style='LhIndex.TFrame')
        side.grid(row=0, column=0, sticky="nsew")
        side.rowconfigure(3, weight=1)
        ttk.Button(side, text="‹  返回工作区", command=self.close,style='LhForm.TButton').grid(
            row=0, column=0, sticky="w", pady=(0, 12))
        ttk.Label(side,text="工作区设置",style='LhIndexTitle.TLabel').grid(row=1,column=0,sticky='w',pady=(0,8))
        self.search = tk.StringVar(self.window)
        search = ttk.Entry(side, textvariable=self.search, width=21)
        search.grid(row=2, column=0, sticky="ew", pady=(0, 7))
        self.search_box=search
        search.configure(style='LhForm.TEntry')
        self.tree = ttk.Treeview(side, show="tree", selectmode="browse", height=15,style='LhIndex.Treeview')
        self.tree.column("#0", width=200, minwidth=150, stretch=True)
        side.columnconfigure(0,weight=1)
        self.tree.grid(row=3, column=0, sticky="nsew")
        sb = ttk.Scrollbar(side, command=self.tree.yview)
        sb.grid(row=3, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.search.trace_add("write", lambda *_: self.fill_tree())
        self.window.bind("<Control-f>", lambda _: search.focus_set())
        if sys.platform == "darwin":
            self.window.bind("<Command-f>", lambda _: search.focus_set())
        right = ttk.Frame(self.window, padding=(18, 17),style='LhIndex.TFrame')
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        self.group_label=ttk.Label(right,style='LhGroup.TLabel')
        self.group_label.grid(row=0,column=0,sticky='w',pady=(2,2))
        self.heading = ttk.Label(right, text="", style='LhIndexTitle.TLabel')
        self.heading.grid(row=1, column=0, sticky="w", pady=(0, 12))
        viewport=ttk.Frame(right,style='LhForm.TFrame')
        viewport.grid(row=2,column=0,sticky='nsew')
        viewport.rowconfigure(0,weight=1)
        viewport.columnconfigure(0,weight=1)
        self.page_canvas=tk.Canvas(viewport,width=1,height=1,bg=ui.CARD,highlightthickness=0,bd=0)
        self.page_canvas.grid(row=0,column=0,sticky='nsew')
        bar=ttk.Scrollbar(viewport,orient='vertical',command=self.page_canvas.yview)
        bar.grid(row=0,column=1,sticky='ns')
        def position(first,last):
            bar.set(first,last)
            if float(first)<=0 and float(last)>=1:
                bar.grid_remove()
            else:
                bar.grid()
        self.page_canvas.configure(yscrollcommand=position)
        self.body = ttk.Frame(self.page_canvas,padding=14,style='LhForm.TFrame')
        page_item=self.page_canvas.create_window(0,0,anchor='nw',window=self.body)
        def resize_page(_event):
            width=max(1,self.page_canvas.winfo_width())
            height=max(self.page_canvas.winfo_height(),self.body.winfo_reqheight())
            self.page_canvas.itemconfigure(page_item,width=width,height=height)
            self.page_canvas.configure(scrollregion=(0,0,width,height))
        self.body.bind('<Configure>',resize_page)
        self.page_canvas.bind('<Configure>',resize_page)
        self.window.bind('<MouseWheel>',self.scroll_page,add='+')
        self.window.bind('<FocusIn>',self.reveal_control,add='+')
        self.resize_page=resize_page
        ttk.Label(right, textvariable=self.status_text,wraplength=490,style='LhGroup.TLabel').grid(
            row=3, column=0, sticky="ew", pady=(8, 0))
        self.fill_tree()
        self.show("常规")

    def in_page(self,widget):
        while widget is not None:
            if widget is self.body or widget is self.page_canvas:
                return True
            widget=getattr(widget,'master',None)
        return False

    def scroll_page(self,event):
        if self.in_page(event.widget) and not isinstance(event.widget,(tk.Text,ttk.Treeview,ttk.Combobox)):
            self.page_canvas.yview_scroll(-1 if event.delta>0 else 1,'units')

    def reveal_control(self,event):
        if not self.in_page(event.widget):
            return
        canvas=self.page_canvas
        top=event.widget.winfo_rooty()-canvas.winfo_rooty()
        if top<0 or top+event.widget.winfo_height()>canvas.winfo_height():
            y=canvas.canvasy(top)
            canvas.yview_moveto(max(0,y-8)/max(1,self.body.winfo_height()))

    def theme_styles(self):
        style=ttk.Style(self.window)
        colors={'background':ui.CARD,'foreground':ui.INK,'font':self.fonts(10)}
        style.configure('LhIndex.TFrame',background=ui.PAPER)
        style.configure('LhIndexTitle.TLabel',background=ui.PAPER,foreground=ui.INK,font=self.fonts(20,bold=True,family='serif'))
        style.configure('LhGroup.TLabel',background=ui.PAPER,foreground=ui.MUTED,font=self.fonts(9))
        style.configure('LhForm.TFrame',background=ui.CARD)
        style.configure('LhForm.TLabel',**colors)
        style.configure('LhForm.TCheckbutton',**colors)
        style.map('LhForm.TCheckbutton',background=[('active',ui.PAPER)],foreground=[('active',ui.INK)])
        style.configure('LhForm.TButton',padding=(8,5),**colors)
        style.map('LhForm.TButton',background=[('active',ui.PAPER)],foreground=[('active',ui.RED)])
        for key in ('TEntry','TCombobox'):
            name='LhForm.'+key
            style.configure(name,fieldbackground=ui.PAPER,insertcolor=ui.INK,**colors)
            style.map(name,fieldbackground=[('readonly',ui.PAPER)],foreground=[('readonly',ui.INK)])
        for name,bg in [('LhIndex.Treeview',ui.PAPER),('LhForm.Treeview',ui.CARD)]:
            style.configure(name,background=bg,fieldbackground=bg,foreground=ui.INK,font=self.fonts(10),
                            borderwidth=0,rowheight=self.fonts(10).metrics('linespace')+9)
            style.map(name,background=[('selected',ui.NAV_ACTIVE)],foreground=[('selected',ui.INK)])

    def style_controls(self):
        if not self.window.winfo_exists():
            return
        def walk(parent):
            for child in parent.winfo_children():
                if isinstance(child,ttk.Widget):
                    typ=child.winfo_class()
                    if not child.cget('style') and typ in {'TFrame','TLabel','TButton','TEntry','TCombobox','TCheckbutton','Treeview'}:
                        child.configure(style='LhForm.'+typ)
                elif isinstance(child,tk.Text):
                    child.configure(bg=ui.PAPER,fg=ui.INK,insertbackground=ui.INK,selectbackground=ui.NAV_ACTIVE,
                                    selectforeground=ui.INK,font=self.fonts(10))
                walk(child)
        walk(self.body)

    def jump(self,title):
        self.search.set('')
        self.tree.selection_set(title)
        self.tree.see(title)
        self.show(title)

    def fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        q = self.search.get().strip().casefold()
        items = []
        for group, names in GROUPS.items():
            match = [
                n
                for n in names
                if q in (group + n + RESOURCES.get(n, ("", ""))[0]).casefold()
            ]
            if match:
                self.tree.insert("", "end", iid=group, text=group, open=True,tags=('group',))
                for name in match:
                    self.tree.insert(group, "end", iid=name, text=name)
                    items.append(name)
        if items:
            self.tree.tag_configure('group',foreground=ui.RED,font=self.fonts(10,bold=True))
            self.tree.selection_set(self.section if self.section in items else items[0])
        elif q:
            self.status_text.set("没有找到匹配的设置项。")

    def close(self):
        if self.on_close:
            self.on_close()
        else:
            self.window.destroy()

    def select(self, _event):
        row = self.tree.selection()
        if row and row[0] not in GROUPS and row[0] != self.section:
            self.show(row[0])

    def guard(self, action):
        try:
            return action()
        except (
            ValueError,
            OSError,
            RuntimeError,
            sqlite3.Error,
            subprocess.SubprocessError,
            tk.TclError,
        ) as error:
            messagebox.showerror("未能完成操作", str(error), parent=self.window)

    def action(self, parent, text, action):
        w = ttk.Button(parent, text=text, width=0, command=lambda: self.guard(action))
        w.pack(side="left", padx=(0, 5), pady=3)
        return w

    def row(self):
        r = ttk.Frame(self.body)
        r.pack(fill="x", pady=(4, 6))
        return r

    def note(self, text):
        w = ttk.Label(self.body, text=text, justify="left", wraplength=450)
        w.pack(fill="x", anchor="w", pady=(0, 9))
        w.bind("<Configure>", lambda e: w.configure(wraplength=max(180, e.width - 8)))

    def saved(self, changes):
        self.values = save_settings(self.directory, changes)
        if self.on_change:
            self.on_change(dict(self.values))
        if {'font_size','theme'}.intersection(changes):
            self.fonts=ui.Type(self.window,self.values['font_size'])
            ui.palette(self.values['theme'])
            self.theme_styles()
            self.show(self.section)
        self.status_text.set("已保存。")

    def switch(self, key, title):
        v = tk.BooleanVar(self.window, value=self.values[key])
        ttk.Checkbutton(
            self.body,
            text=title,
            variable=v,
            command=lambda: self.guard(lambda: self.saved({key: v.get()})),
        ).pack(anchor="w", pady=5)

    def choice(self, key, title, values, labels=None):
        row = self.row()
        ttk.Label(row, text=title, width=14).pack(side="left")
        labels = labels or tuple(str(v) for v in values)
        var = tk.StringVar(self.window, value=labels[values.index(self.values[key])])
        combo = ttk.Combobox(
            row, values=labels, textvariable=var, state="readonly", width=19
        )
        combo.pack(side="left")
        combo.bind(
            "<<ComboboxSelected>>",
            lambda _: self.guard(
                lambda: self.saved({key: values[labels.index(var.get())]})
            ),
        )

    def theme_picker(self):
        grid=ttk.Frame(self.body)
        grid.pack(fill='x',pady=(0,14))
        grid.columnconfigure((0,1,2),weight=1,uniform='themes')
        for i,(key,title) in enumerate(zip(('paper','light','dark'),LABELS['theme'])):
            bg,paper,_,_,_,accent,side,_=ui.THEMES[key]
            selected=self.values['theme']==key
            sample=tk.Frame(grid,bg=ui.CARD,highlightthickness=2,highlightbackground=ui.RED if selected else ui.RULE)
            sample.grid(row=0,column=i,sticky='ew',padx=3)
            plate=tk.Canvas(sample,width=75,height=65,bg=bg,highlightthickness=0,bd=0,cursor='hand2')
            plate.pack(fill='x',padx=5,pady=(5,0))
            def draw(event,c=plate,p=paper,s=side,a=accent):
                width=event.width
                c.delete('all')
                left=width*.27
                c.create_rectangle(0,0,left,65,fill=s,outline='')
                c.create_line(5,13,max(6,left-5),13,fill=a,width=3)
                c.create_line(5,23,max(6,left-8),23,fill='#a4a99f')
                c.create_rectangle(left+5,10,width-5,28,fill=p,outline='')
                c.create_line(left+9,19,width-12,19,fill=a,width=2)
                c.create_rectangle(left+5,33,width-5,56,fill=p,outline='')
                c.create_line(left+9,41,width-16,41,fill='#919488')
            plate.bind('<Configure>',draw)
            choose=lambda k=key:self.guard(lambda:self.saved({'theme':k}))
            plate.bind('<Button-1>',lambda _,fn=choose:fn())
            ttk.Button(sample,text=title+('  ✓' if selected else ''),command=choose,
                       style='LhForm.TButton',takefocus=True).pack(fill='x',padx=4,pady=4)

    def editor(self, initial="", height=5):
        box = ttk.Frame(self.body)
        box.pack(fill="both", expand=True, pady=(2, 4))
        txt = tk.Text(
            box,
            wrap="word",
            height=height,
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=7,
            undo=True,
        )
        txt.insert("1.0", initial)
        txt.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(box, command=txt.yview)
        scroll.pack(side="right", fill="y")
        txt.configure(yscrollcommand=scroll.set)
        return txt

    def field(self, title, value, mask=False):
        row = self.row()
        ttk.Label(row, text=title, width=12).pack(side="left")
        v = tk.StringVar(self.window, value=str(value))
        e = ttk.Entry(row, textvariable=v, show="•" if mask else "")
        e.pack(side="left", fill="x", expand=True)
        return v

    def show(self, title):
        self.section = title
        self.page_canvas.yview_moveto(0)
        self.heading.configure(text=title)
        self.group_label.configure(text=next((k for k,v in GROUPS.items() if title in v),''))
        self.window.after_idle(self.style_controls)
        self.window.after_idle(lambda:self.resize_page(None))
        self.status_text.set("")
        for w in self.body.winfo_children():
            w.destroy()
        if title in RESOURCES:
            self.registry(*RESOURCES[title])
        elif title == "常规":
            grid=ttk.Frame(self.body)
            grid.pack(fill='x',pady=(0,14))
            grid.columnconfigure((0,1),weight=1,uniform='shortcuts')
            for index,(name,detail,symbol) in enumerate([
                ('外观与字号','预览配色与阅读字号','tune'),('模型配置','配置助手所用模型','branch'),
                ('记忆','管理长期记忆条目','book'),('MCP 服务','试运行本地核查工具','sheets')]):
                tile(grid,name,detail,symbol,lambda n=name:self.jump(n),self.fonts).grid(
                    row=index//2,column=index%2,sticky='ew',padx=3,pady=3)
            self.choice(
                "output_language",
                "助手回复语言",
                ("zh-CN", "en", "auto"),
                LABELS["output_language"],
            )
            self.note(f"本机工作区\n{self.directory}")
            self.action(self.row(), "打开数据目录", lambda: system_open(self.directory))
        elif title == "外观与字号":
            self.theme_picker()
            self.choice("font_size", "界面字号", tuple(range(9, 19)))
            preview=tk.Frame(self.body,bg=ui.PAPER,highlightbackground=ui.RULE,highlightthickness=1)
            preview.pack(fill='x',pady=(14,6))
            ui.label(preview,'阅读预览',self.fonts(9),color=ui.MUTED).pack(anchor='w',padx=14,pady=(9,0))
            ui.label(preview,'XNet · 数值核对',self.fonts(15,bold=True,family='serif')).pack(anchor='w',padx=14,pady=3)
            ui.label(preview,'同一测试集，摘要报告 92.4%，结果表记录 91.4%。',self.fonts(10),
                     wrap=True).pack(fill='x',padx=14,pady=(0,12))
            changes=self.row()
            size=self.values['font_size']
            controls=[
                self.action(changes,'缩小字号',lambda:self.saved({'font_size':max(9,size-1)})),
                self.action(changes,'放大字号',lambda:self.saved({'font_size':min(18,size+1)})),
                self.action(changes,'恢复默认外观',lambda:self.saved({'font_size':10,'theme':'paper'}))]
            controls[0].state(['disabled'] if size==9 else ['!disabled'])
            controls[1].state(['disabled'] if size==18 else ['!disabled'])
            for btn in controls:
                btn.pack_forget()
            def wrap_actions(event):
                col=row=used=0
                for control in controls:
                    width=control.winfo_reqwidth()+6
                    if col and used+width>event.width:
                        col=used=0
                        row+=1
                    control.grid(row=row,column=col,sticky='w',padx=(0,5),pady=2)
                    col+=1
                    used+=width
            changes.bind('<Configure>',wrap_actions)
            for i,control in enumerate(controls):
                control.grid(row=i,column=0,sticky='w')
        elif title == "通知":
            self.switch("notifications", "任务完成时提醒")
            self.action(self.row(), "试听系统提示", self.window.bell)
        elif title == "语音":
            self.note("使用系统安装的语音朗读输入的文字。")
            words = self.editor("你好，这里是论衡工作台。", height=4)
            self.action(
                self.row(), "朗读文字", lambda: self.speak(words.get("1.0", "end-1c"))
            )
        elif title == "个性化":
            name = self.field("助手名称", self.values["assistant_name"])
            self.note("自定义指令将用于助手回复。")
            text = self.editor(self.values["instructions"])
            self.action(
                self.row(),
                "保存个性化设置",
                lambda: self.saved(
                    {
                        "assistant_name": name.get(),
                        "instructions": text.get("1.0", "end-1c"),
                    }
                ),
            )
        elif title == "迷你界面与智能伙伴":
            self.switch("compact", "使用紧凑布局")
            self.note("助手名称与协作偏好在「个性化」中编辑。")
            self.action(
                self.row(), "编辑助手", lambda: self.tree.selection_set("个性化")
            )
        elif title == "快捷键":
            self.switch("shortcuts", "启用工作区快捷键")
            mod = "⌘" if sys.platform == "darwin" else "Ctrl"
            self.note(
                "\n\n".join(
                    f"{mod} + {key}     {name}"
                    for key, name in [
                        ("O", "打开稿件"),
                        ("N", "新建核查"),
                        ("S", "导出审计记录"),
                        ("H", "复审记录"),
                        ("K", "搜索并执行工作台操作"),
                        ("+ / −", "放大或缩小工作台字号"),
                        ("0", "恢复默认工作台字号"),
                    ]
                )
            )
        elif title == "行为与工具权限":
            self.switch("tools_enabled", "允许助手使用本地工具")
            self.switch("network_enabled", "允许请求已配置的在线模型")
            self.note("在线模型与本地工具可分别控制。稿件核查和审计回放可离线运行。")
        elif title == "模型配置":
            self.model_form()
        elif title == "归档与导入":
            self.note(
                "设置归档包含偏好、记忆及自定义条目。合并导入会更新同标识条目；模型密钥由系统凭据单独保管。稿件审计记录请从复审记录中导出。"
            )
            row = self.row()
            self.action(row, "导出设置归档", self.export_archive)
            self.action(row, "导入设置归档", self.restore)
            self.action(self.row(), "查看已归档的对话", self.open_archived)
        elif title in ("设备存储与数据管理", "使用统计"):
            self.stats()
        elif title in ("Git 与 Worktrees", "代码审查"):
            self.repo_panel(title)
        elif title == "浏览器":
            self.note("用系统浏览器打开已核对的 HTTPS 地址，登录沿用该浏览器的账号。")
            address = self.field("HTTPS 地址", "https://openjiuwen.com/")
            self.action(
                self.row(), "在浏览器打开", lambda: self.open_link(address.get())
            )
        elif title == "电脑控制":
            self.computer_panel()

    def registry(self, kind, explanation):
        if kind == "memory":
            self.switch("memory_enabled", "在助手对话中使用已保存的记忆")
        self.note(explanation)
        if kind in ("plugin", "mcp"):
            installed = self.row()
            self.action(installed, "打开稿件核查工具", self.mcp_lab)
            if kind == "plugin":
                self.action(
                    installed,
                    "Git 变更审查",
                    lambda: self.tree.selection_set("代码审查"),
                )
                self.action(
                    installed,
                    "本地文本摘录",
                    lambda: self.tree.selection_set("电脑控制"),
                )
        if kind in ("skill", "command"):
            prompt = (
                "逐项检查这篇稿件的报告值、原文证据和仍缺少的独立验证。"
                if kind == "skill"
                else "帮我把这段材料整理成可执行的复核清单。"
            )
            self.action(self.row(), "试用稿件复核提示词", lambda: self.prompt(prompt))
        if kind == "hook":
            self.action(self.row(), "查看事件记录", self.show_hooks)
        rows = list_entries(self.directory, kind)
        table = ttk.Treeview(
            self.body,
            columns=("name", "value"),
            show="headings",
            height=5,
            selectmode="browse",
        )
        table.heading("name", text="名称")
        table.heading("value", text="内容")
        table.column("name", width=115, minwidth=65)
        table.column("value", width=230, minwidth=95)
        table.pack(fill="both", expand=True)
        for row in rows:
            table.insert(
                "",
                "end",
                iid=row["id"],
                values=(row["name"], row["value"].replace("\n", " ")[:150]),
            )
        if not rows:
            self.status_text.set("尚未添加条目。")

        def selected():
            if not table.selection():
                raise ValueError("请选择一项。")
            return next(r for r in rows if r["id"] == table.selection()[0])

        def edit(item=None):
            self.entry_dialog(kind, item)

        def remove():
            item = selected()
            if messagebox.askyesno(
                "移除条目", f"移除「{item['name']}」？", parent=self.window
            ):
                delete_entry(self.directory, kind, item["id"])
                self.show(self.section)

        actions = self.row()
        self.action(actions, "添加", edit)
        self.action(actions, "编辑", lambda: edit(selected()))
        self.action(actions, "复制内容", lambda: self.copy(selected()["value"]))
        self.action(actions, "移除", remove)
        if kind in ("remote", "cloud", "connection"):
            self.action(
                self.row(), "打开管理页面", lambda: self.open_link(selected()["value"])
            )
        elif kind == "project":
            self.action(
                self.row(),
                "打开项目目录",
                lambda: system_open(Path(selected()["value"])),
            )
        elif kind == "mcp":
            self.action(self.row(), "复制内置 MCP 启动配置", self.copy_mcp)
        elif kind in ("skill", "command", "agent"):
            self.action(
                self.row(), "在助手中使用", lambda: self.prompt(selected()["value"])
            )
        table.bind("<Double-1>", lambda _: self.guard(lambda: edit(selected())))

    def copy(self, text):
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        self.status_text.set("已复制。")

    def copy_mcp(self):
        cmd = integrations.mcp_command(self.directory)
        config = {"mcpServers": {"lunheng": {"command": cmd[0], "args": cmd[1:]}}}
        self.copy(json.dumps(config, ensure_ascii=False, indent=2))
        self.status_text.set("已复制随包 stdio 服务的绝对启动路径和参数。")

    def prompt(self, value):
        from .desktop_assistant import open_assistant

        assistant = open_assistant(self.window.master, self.directory)
        assistant.fill(value)

    def show_hooks(self):
        rows = integrations.hook_log(self.directory)
        text = "\n\n".join(
            f"{stamp}   {integrations.EVENTS.get(event, event)}\n{name} · {message}"
            for stamp, event, name, message in rows
        )
        dialog = tk.Toplevel(self.window.winfo_toplevel())
        dialog.title("工作区事件记录")
        dialog.geometry("660x430")
        box = tk.Text(dialog, wrap="word", padx=10, pady=8)
        scroll = ttk.Scrollbar(dialog, command=box.yview)
        scroll.pack(side="right", fill="y")
        box.configure(yscrollcommand=scroll.set)
        box.pack(fill="both", expand=True)
        box.insert("1.0", text or "尚未触发已配置的事件提醒。")
        box.configure(state="disabled")

    def mcp_lab(self):
        integrations.require_tools(self.directory)
        dialog = tk.Toplevel(self.window.winfo_toplevel())
        dialog.title("论衡 · 本地 MCP 工具")
        dialog.geometry("720x500")
        pane = ttk.Frame(dialog, padding=15)
        pane.pack(fill="both", expand=True)
        choice = ttk.Combobox(pane, state="readonly")
        choice.pack(fill="x")
        info = tk.StringVar(dialog, value="正在连接随包 stdio 服务…")
        ttk.Label(pane, textvariable=info, wraplength=620).pack(fill="x", pady=8)
        actions = ttk.Frame(pane)
        actions.pack(fill="x", pady=(0, 6))
        output = tk.Text(pane, wrap="word", padx=8, pady=7, state="disabled")
        scrollbar = ttk.Scrollbar(pane, command=output.yview)
        scrollbar.pack(side="right", fill="y")
        output.configure(yscrollcommand=scrollbar.set)
        output.pack(fill="both", expand=True)
        tools = []
        running = False

        def act(method, params, done):
            nonlocal running
            if running:
                return
            running = True
            info.set("正在执行本机 MCP 请求…")
            result = Queue()

            def run():
                try:
                    result.put(
                        (True, integrations.run_client(self.directory, method, params))
                    )
                except (
                    OSError,
                    ValueError,
                    RuntimeError,
                    sqlite3.Error,
                    subprocess.SubprocessError,
                ) as exc:
                    result.put((False, str(exc)))

            def poll():
                nonlocal running
                if not dialog.winfo_exists():
                    return
                try:
                    ok, value = result.get_nowait()
                except Empty:
                    dialog.after(60, poll)
                    return
                running = False
                if ok:
                    done(value)
                else:
                    info.set(value)

            Thread(target=run, daemon=True).start()
            dialog.after(50, poll)

        def manifest(data):
            tools[:] = data["tools"]
            choice.configure(values=[t.get("title", t["name"]) for t in tools])
            if tools:
                choice.current(0)
            info.set(f"已通过 stdio 枚举 {len(tools)} 个本地只读工具。")

        def received(data):
            payload = json.dumps(
                data["structuredContent"], ensure_ascii=False, indent=2
            )
            output.configure(state="normal")
            output.delete("1.0", "end")
            output.insert(
                "1.0",
                payload[:64000]
                + ("\n（显示前 64,000 个字符）" if len(payload) > 64000 else ""),
            )
            output.configure(state="disabled")
            info.set("工具已执行。可选择和复制下方返回值。")

        def invoke(example):
            if running or not tools:
                return
            integrations.require_tools(self.directory)
            path = (
                Path(__file__).parent / "data/sample.json"
                if example
                else filedialog.askopenfilename(
                    parent=dialog,
                    title="选择结构化稿件",
                    filetypes=[("稿件 JSON", "*.json")],
                )
            )
            if not path:
                return
            from .desktop_bridge import read_file

            document = json.loads(read_file(str(path)).decode("utf-8-sig"))
            act(
                "tools/call",
                {
                    "name": tools[choice.current()]["name"],
                    "arguments": {"input": document},
                },
                received,
            )

        self.action(actions, "用合成稿例试运行", lambda: invoke(True))
        self.action(actions, "选择稿件 JSON…", lambda: invoke(False))
        self.action(actions, "重新枚举", lambda: act("tools/list", {}, manifest))
        act("tools/list", {}, manifest)

    def computer_panel(self):
        self.note(
            "选择文件、读取剪贴板或复制编辑后的文字。点击「填入助手」后，可在新窗口核对并发送。"
        )
        row = self.row()
        text = self.editor("", height=6)

        def replace(value):
            text.delete("1.0", "end")
            text.insert("1.0", value)

        def clipboard():
            integrations.require_tools(self.directory)
            try:
                value = self.window.clipboard_get()
            except tk.TclError:
                raise ValueError("剪贴板中没有可读取的文本。") from None
            replace(value[:64000])
            self.status_text.set(
                "已读取剪贴板文字。"
                if len(value) <= 64000
                else "已读取前 64,000 个字符。"
            )

        def load():
            integrations.require_tools(self.directory)
            path = filedialog.askopenfilename(
                parent=self.window,
                title="打开文本文件",
                filetypes=[("文本文件", "*.txt *.md *.json *.csv *.tex *.py *.log")],
            )
            if not path:
                return
            with Path(path).open("rb") as source:
                data = source.read(131073)
            try:
                decoder = codecs.getincrementaldecoder("utf-8-sig")()
                value = decoder.decode(data[:131072], final=len(data) <= 131072)
            except UnicodeDecodeError:
                raise ValueError("请选择 UTF-8 文本文件。") from None
            replace(value)
            self.status_text.set(
                Path(path).name + ("（显示前 128 KiB）" if len(data) > 131072 else "")
            )

        def copy():
            integrations.require_tools(self.directory)
            self.copy(text.get("1.0", "end-1c"))

        self.action(row, "打开文本文件…", load)
        self.action(row, "读取剪贴板", clipboard)
        self.action(row, "复制文字", copy)
        self.action(row, "填入助手", lambda: self.prompt(text.get("1.0", "end-1c")))

    def entry_dialog(self, kind, item):
        dialog = tk.Toplevel(self.window.winfo_toplevel())
        dialog.transient(self.window.winfo_toplevel())
        dialog.title("编辑" + self.section if item else "添加" + self.section)
        dialog.geometry("510x330")
        page = ttk.Frame(dialog, padding=14)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="名称").pack(anchor="w")
        name = tk.StringVar(dialog, value=item["name"] if item else "")
        entry = ttk.Entry(page, textvariable=name)
        entry.pack(fill="x", pady=(3, 8))
        entry.focus_set()
        ttk.Label(
            page,
            text={
                "project": "本机目录",
                "remote": "HTTPS 管理地址",
                "cloud": "HTTPS 工作区地址",
                "connection": "HTTPS 连接地址",
            }.get(kind, "内容"),
        ).pack(anchor="w")
        saved_hook = (
            integrations.parse_hook(item["value"]) if item and kind == "hook" else None
        )
        event = None
        if kind == "hook":
            event = ttk.Combobox(
                page, values=list(integrations.EVENTS.values()), state="readonly"
            )
            event.set(
                integrations.EVENTS[saved_hook["event"]]
                if saved_hook
                else next(iter(integrations.EVENTS.values()))
            )
            event.pack(fill="x", pady=3)
            ttk.Label(page, text="事件触发后显示的提醒（最多 200 字）").pack(anchor="w")
        field = tk.Text(page, height=5, wrap="word", borderwidth=1, relief="solid")
        field.insert(
            "1.0",
            saved_hook["message"] if saved_hook else (item["value"] if item else ""),
        )
        field.pack(fill="both", expand=True, pady=4)
        actions = ttk.Frame(page)
        actions.pack(fill="x")

        def choose():
            target = filedialog.askdirectory(parent=dialog)
            if target:
                field.delete("1.0", "end")
                field.insert("1.0", target)
                if not name.get():
                    name.set(Path(target).name)

        def save():
            value = field.get("1.0", "end-1c").strip()
            if kind == "hook":
                if not 1 <= len(value) <= 200:
                    raise ValueError("提醒须为 1 至 200 字。")
                key = next(
                    k for k, v in integrations.EVENTS.items() if v == event.get()
                )
                value = json.dumps({"event": key, "message": value}, ensure_ascii=False)
            if kind == "project" and not Path(value).is_dir():
                raise ValueError("请选择存在的本机目录。")
            save_entry(
                self.directory, kind, name.get(), value, item["id"] if item else None
            )
            dialog.destroy()
            self.show(self.section)
            if self.on_change:
                self.on_change(dict(self.values))

        if kind == "project":
            self.action(actions, "选择目录…", choose)
        self.action(actions, "保存", save)
        self.action(actions, "取消", dialog.destroy)
        dialog.grab_set()

    def model_form(self):
        from .model_adapter import Anthropic

        c = self.values["model_config"]
        self.note(
            f"MiniMax · Anthropic 协议　｜　SDK {'已安装' if Anthropic else '待安装'}　｜　凭据{'已配置' if key_is_configured() else '待配置'}"
        )
        model = self.field("模型名称", c["model"])
        url = self.field("服务地址", c["base_url"])
        tokens = self.field("输出预算", c["max_tokens"])
        timeout = self.field("超时（秒）", c["timeout_seconds"])
        key = self.field("临时密钥", "", mask=True)

        def persist():
            config = dict(
                c,
                model=model.get().strip(),
                base_url=url.get().strip(),
                max_tokens=int(tokens.get()),
                timeout_seconds=float(timeout.get()),
            )
            self.saved({"model_config": config})
            if key.get():
                os.environ["LUNHENG_API_KEY"] = key.get().strip()
                key.set("")
                self.status_text.set("模型配置已保存；临时密钥仅在本次启动有效。")

        self.action(self.row(), "保存模型配置", persist)
        self.note(
            "临时密钥随本次工作区进程结束而失效。持久凭据沿用 LUNHENG_API_KEY 或 Windows 用户 DPAPI 存储。"
        )

    def export_archive(self):
        filename = filedialog.asksaveasfilename(
            parent=self.window,
            title="导出设置归档",
            defaultextension=".json",
            initialfile="论衡-设置归档.json",
            filetypes=[("JSON", "*.json")],
        )
        if not filename:
            return
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=Path(filename).parent, delete=False
        ) as f:
            temp = Path(f.name)
            try:
                json.dump(
                    archive_settings(self.directory), f, ensure_ascii=False, indent=2
                )
            except Exception:
                f.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, filename)
        finally:
            temp.unlink(missing_ok=True)
        self.status_text.set("已导出 " + Path(filename).name)

    def restore(self):
        filename = filedialog.askopenfilename(
            parent=self.window, title="导入设置归档", filetypes=[("JSON", "*.json")]
        )
        if not filename:
            return
        with open(filename, "rb") as f:
            data = f.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
            raise ValueError("设置归档超过 32 MiB。")
        blob = json.loads(data.decode("utf-8-sig"))
        if messagebox.askyesno(
            "导入设置",
            "将合并归档中的条目及设置，包括工具与网络偏好。继续？",
            parent=self.window,
        ):
            import_settings(self.directory, blob)
            self.values = load_settings(self.directory)
            if self.on_change:
                self.on_change(dict(self.values))
            self.status_text.set("设置已导入。")

    def stats(self):
        from .session_store import SessionStore

        db = self.directory / "sessions.sqlite3"
        sessions = SessionStore(db).list() if db.exists() else []
        types = {}
        for row in archive_settings(self.directory)["entries"]:
            types[row["kind"]] = types.get(row["kind"], 0) + 1
        runs = self.directory / "workswarm"
        tasks = sum(1 for p in runs.glob("lh_*/state.json") if p.is_file())
        size = sum(p.stat().st_size for p in self.directory.iterdir() if p.is_file())
        history = self.directory / "assistant.sqlite3"
        chats = archived = messages = 0
        if history.exists():
            connection = sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)
            try:
                chats, archived = connection.execute(
                    "SELECT count(*),coalesce(sum(archived),0) FROM chats"
                ).fetchone()
                messages = connection.execute(
                    "SELECT count(*) FROM messages"
                ).fetchone()[0]
            finally:
                connection.close()
        for text in (
            f"数据目录　{self.directory}",
            f"操作系统　{platform.system()} {platform.machine()}",
            f"本机保存的复审记录　{len(sessions)}",
            f"已保存作者任务　{tasks}",
            f"助手对话　{chats} 次，其中已归档 {archived} 次，共 {messages} 条消息",
            f"偏好与资源条目　{sum(types.values())}　其中记忆 {types.get('memory', 0)} 条",
            f"数据目录顶层文件占用　{size / 1024:.1f} KiB",
        ):
            self.note(text)
        self.action(self.row(), "打开存储目录", lambda: system_open(self.directory))

    def open_archived(self):
        from .desktop_assistant import open_assistant

        open_assistant(self.window.master, self.directory, archived=True)

    def repo_panel(self, title):
        self.note("选择已登记的项目或本机目录，读取 Git 的实际输出。")
        items = list_entries(self.directory, "project")
        value = tk.StringVar(self.window, value=items[0]["value"] if items else "")
        row = self.row()
        ttk.Combobox(row, textvariable=value, values=[r["value"] for r in items]).pack(
            side="left", fill="x", expand=True
        )

        def pick():
            path = filedialog.askdirectory(parent=self.window)
            if path:
                value.set(path)

        self.action(row, "选择目录", pick)
        actions = self.row()
        out = self.editor("", height=6)

        def read(op):
            integrations.require_tools(self.directory)
            path = value.get().strip()
            if not path or not Path(path).is_dir():
                raise ValueError("请先选择项目目录。")
            result = git_report(path, op)
            out.configure(state="normal")
            out.delete("1.0", "end")
            out.insert("1.0", result)
            out.configure(state="disabled")

        for op in (
            ("改动清单", "未暂存差异", "已暂存差异", "检查改动格式")
            if title == "代码审查"
            else ("状态", "工作树")
        ):
            self.action(actions, op, lambda key=op: read(key))
        out.configure(state="disabled")

    def open_link(self, url):
        if not webbrowser.open(integrations.https_address(url)):
            raise ValueError("系统未返回可用的浏览器。")
        self.status_text.set("已交给系统浏览器。")

    def speak(self, words):
        if not 1 <= len(words.strip()) <= 400:
            raise ValueError("请输入 1 至 400 字。")
        if sys.platform == "win32":
            executable = (
                Path(os.environ.get("SystemRoot", r"C:\Windows"))
                / "System32/WindowsPowerShell/v1.0/powershell.exe"
            )
            command = [
                str(executable),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "[Console]::InputEncoding=New-Object Text.UTF8Encoding($false);Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;$s.Speak([Console]::In.ReadToEnd());$s.Dispose()",
            ]
        elif sys.platform == "darwin":
            command = ["/usr/bin/say", "-f", "-"]
        else:
            program = shutil.which("espeak-ng") or shutil.which("espeak")
            if not program:
                raise ValueError("本机未找到 espeak-ng 或 espeak。")
            command = [program, "--stdin"]
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        proc.stdin.write(words.encode("utf-8"))
        proc.stdin.close()
        self.status_text.set("正在朗读。")

        def check():
            if not self.window.winfo_exists():
                return
            rc = proc.poll()
            if rc is None:
                self.window.after(250, check)
            else:
                self.status_text.set(
                    "朗读结束。" if rc == 0 else "系统朗读失败，请检查语音组件。"
                )

        self.window.after(250, check)


def open_settings(root, data_dir=None, on_change=None, host=None, on_close=None):
    existing = getattr(root, "_lunheng_settings", None)
    if existing and existing.window.winfo_exists():
        existing.window.lift()
        existing.window.focus_force()
        return existing
    settings = SettingsWindow(root, data_dir, on_change, host=host, on_close=on_close)
    root._lunheng_settings = settings
    return settings
