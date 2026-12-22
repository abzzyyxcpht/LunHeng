"""Native desktop client for the LunHeng manuscript review workflow."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import re
import sqlite3
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .desktop_home import DesktopHome
from . import desktop_widgets as widgets
from .desktop_widgets import CARD, INK, MUTED, NAV_ACTIVE, PAPER, RED, RULE, SIDEBAR, STATUS
from .desktop_widgets import Scroller, Type, button, card, frame, label, line, status

if sys.platform == 'win32':
    import ctypes
    from ctypes import wintypes
    SendMessageW = ctypes.windll.user32.SendMessageW
    SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    SendMessageW.restype = wintypes.LPARAM
    RedrawWindow = ctypes.windll.user32.RedrawWindow
    RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    RedrawWindow.restype = wintypes.BOOL


SOURCE = Path(__file__).resolve().parents[1]
DATA = SOURCE / "prototype/data"
DRAFT = SOURCE / "examples/XNet_初稿.docx"
REVISION = SOURCE / "examples/XNet_修订稿.docx"
CASES = (
    ("Word", "XNet 在小尺寸图像分类中的表现", DRAFT, None, REVISION,
     "核对 Word 摘要与原生表格中报告的同一项指标。", "摘要", "测试准确率为 92.4%。", "表 1 · XNet 行", "测试准确率（%）为 91.4。"),
    ("LaTeX", "XNet 轻量注意力分类稿", DATA/"latex_showcase.tex", None, DATA/"latex_showcase_revised.tex",
     "从源码中的表格返回正文，核对模型报告的实验数值。", "原稿格式", "LaTeX 源码与 booktabs 表格", "配套材料", "原稿和修订稿各一份。"),
    ("Markdown + CSV", "先复算，再提出修改意见", DATA/"v4_showcase_manuscript.md", DATA/"v4_predictions.csv", DATA/"v4_showcase_corrected.md",
     "按照逐行预测复算测试准确率，再复核更正后的报告。", "原稿声明", "十二条记录中有十条预测正确。", "配套材料", "十二条测试记录、原稿和修订稿。"),
    ("结构化 JSON", "小样本二分类证据审计", DATA/"sample.json", None, DATA/"sample_revision.json",
     "沿用初赛合成稿例，检查数据重叠、指标复算与结论范围。", "原稿声明", "训练集和测试集各有八条记录。", "配套材料", "稿件内含结构化实验清单与引文。"),
    ("真实源稿", "QASPER · 多文件工程（含合成探针）",
     DATA/"real_sources/dev/2105-03011/mutated.zip", None, DATA/"real_sources/dev/2105-03011/repaired.zip",
     "读取开放许可真实论文工程，再核对明确加入的合成数值冲突。", "真实论文", "QASPER 源工程按引用读取；保留文件、行和单元格。",
     "合成探针", "AuditProbe 的表格 91.4 与正文 92.4；配套副本修复该探针。"),
)
MANUSCRIPTS = [("稿件", "*.docx *.tex *.md *.txt *.pdf *.json *.zip"), ("所有文件", "*")]
TASK_STATUS = {"awaiting_author": "等待作者回应", "completed": "复核完成", "running": "正在核查", "failed": "运行失败"}
VIEW_NAMES = {"review": "稿件核查", "revision": "修订复核", "report": "作者报告", "history": "复审记录", "tasks": "作者任务", "studio": "研究工作室"}


def local_time(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError, OverflowError):
        return str(value or "")


def event_title(entry):
    kind = entry.get("kind", "")
    if kind == "phase":
        return entry.get("phase") or "进入下一阶段"
    if kind == "log":
        try:
            detail = json.loads(entry.get("message", ""))
        except (TypeError, ValueError):
            detail = {}
        if isinstance(detail, dict) and detail.get("operation") == "tool_completed":
            roles = {"data": "数据划分", "statistics": "统计复算", "scope": "结论范围", "references": "引文支持", "ledger": "数值一致性"}
            role = detail.get("role", "")
            return "完成"+roles.get(role, role)+"核查"
        if isinstance(detail, dict) and detail.get("operation") == "targeted_recheck":
            return "定向复核完成，关闭 {} 项".format(len(detail.get("closed_ids", [])))
    names = {"workflow_started": "启动核查工作流", "workflow_completed": "作者任务完成", "workflow_paused": "等待作者补证",
             "agent_started": "进入作者回应环节", "agent_completed": "作者回应环节结束",
             "human_prompt": "发出作者补证请求", "human_replied": "已收到作者回应"}
    return names.get(kind) or str(entry.get("label") or entry.get("message") or kind or "工作流事件")[:160]


class Desktop:
    def __init__(self, root, data_dir=None, sample=False):
        self.root = root
        self.density = max(1.0, root.winfo_fpixels("1i") / 96) if sys.platform == "win32" else 1.0
        self.data_dir = str(Path(data_dir).resolve()) if data_dir else None
        from .desktop_web import DesktopStudio
        self.studio = DesktopStudio(self)
        from .desktop_settings_store import load_settings
        self.settings = load_settings(self.data_dir)
        self.theme = self.settings["theme"]
        self.apply_palette()
        self.root.compact_ui = self.settings["compact"]
        self.fonts = Type(root, self.settings["font_size"])
        self.view = "review"
        self.session = None
        self.finding = self.anchor = 0
        self.filter = "all"
        self.new_material = self.new_csv = ""
        self.rev_path = self.rev_csv = self.reply = ""
        self.task_path = self.task_csv = self.task_reply = ""
        self.task = None
        self.all_events = False
        self.history = []
        self.runs = []
        self.report_text = ""
        self.show_warnings = False
        self.query = tk.StringVar(root)
        self.page = 0
        self.pending = None
        self.results = Queue()
        self.reply_editor = None
        self.reply_owner = None
        self.compact = False
        self.status = tk.StringVar(root, value="就绪")
        self.nav = None
        self._chrome_key = None
        self._navigation_key = None
        self.new_form = False
        self.case = 0
        self.root.title("论衡 LunHeng · 科研稿件核查")
        default_geometry = "{}x{}".format(min(round(1160*self.density), root.winfo_screenwidth()-40),
                                          min(round(770*self.density), root.winfo_screenheight()-80))
        saved_geometry = self.saved_geometry(root, self.settings.get('window_geometry'))
        self.root.geometry(saved_geometry or default_geometry)
        if self.settings.get('window_zoomed'):
            self.root.state('zoomed')
        self.root.minsize(min(700, root.winfo_screenwidth()-20), min(510, root.winfo_screenheight()-80))
        self.root.configure(bg=PAPER)
        ttk.Style(root).theme_use("clam")
        widgets.theme_controls(root, self.fonts)
        self.seal = None
        try:
            original = tk.PhotoImage(file=str(SOURCE / "prototype/web/lunheng-seal.png"))
            self.seal = original.subsample(max(1, (original.width()+37)//38))
            root.iconphoto(True, self.seal)
        except tk.TclError:
            pass
        self.home = DesktopHome(self, CASES, VIEW_NAMES, local_time)
        self.shell = frame(root)
        self.shell.pack(fill="both", expand=True)
        self.sidebar = frame(self.shell, bg=SIDEBAR, width=181)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.workspace = frame(self.shell)
        self.workspace.pack(side="left", fill="both", expand=True)
        self.header = frame(self.workspace, bg=CARD)
        self.header.pack(fill="x")
        line(self.workspace).pack(fill="x")
        footer = frame(self.workspace, bg=CARD)
        footer.pack(side="bottom", fill="x")
        line(footer).pack(fill="x")
        self.activity = ttk.Progressbar(footer, mode="indeterminate", length=66)
        self.footer = footer
        self.receipt = None
        self.receipt_timer = None
        self.message = label(footer, "", self.fonts(9), color=MUTED, textvariable=self.status)
        self.message.pack(side="left", padx=18, pady=6)
        self.native_stage = frame(self.workspace)
        self.native_stage.pack(fill="both", expand=True)
        self.scroll = Scroller(self.native_stage)
        self.body = self.scroll.body
        self._open_sheets = set()
        self.root.bind("<Configure>", self.resize, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.bind_shortcuts()
        self.paint()
        if sample:
            self.root.after(80, self.check_sample)

    def resize(self, event):
        if event.widget is self.root:
            compact=event.width < 940*self.density
            if compact != self.compact or self.home.tight_for(event.width) != self.home.tight:
                self.compact = compact
                self.root.after_idle(self.paint)

    def apply_palette(self):
        global PAPER, CARD, INK, MUTED, RULE, RED, SIDEBAR, NAV_ACTIVE, STATUS
        widgets.palette(self.theme)
        PAPER, CARD, INK, MUTED = widgets.PAPER, widgets.CARD, widgets.INK, widgets.MUTED
        RULE, RED, SIDEBAR, NAV_ACTIVE, STATUS = widgets.RULE, widgets.RED, widgets.SIDEBAR, widgets.NAV_ACTIVE, widgets.STATUS

    def bind_shortcuts(self):
        mod = "Command" if sys.platform == "darwin" else "Control"
        for seq, action in ((mod+"-o", self.open_manuscript), (mod+"-n", self.new_review),
                            (mod+"-s", lambda: self.export("json")), (mod+"-h", lambda: self.navigate("history")),
                            (mod+"-comma", self.open_settings), (mod+"-k", self.open_commands),
                            (mod+"-Shift-S", self.toggle_studio), ("F6", self.toggle_studio),
                            (mod+"-equal", lambda:self.zoom(1)), (mod+"-plus", lambda:self.zoom(1)),
                            (mod+"-minus", lambda:self.zoom(-1)), (mod+"-0", lambda:self.zoom(0))):
            pattern = "<"+seq+">"
            self.root.unbind(pattern)
            if self.settings["shortcuts"]:
                def activate(event, fn=action, sequence=seq):
                    zoom_keys = (mod+"-equal", mod+"-plus", mod+"-minus", mod+"-0")
                    if sequence not in zoom_keys and isinstance(event.widget, (tk.Text, tk.Entry, ttk.Entry)):
                        return
                    fn()
                    return "break"
                self.root.bind(pattern, activate)

    def sheet(self, key, title):
        """在主窗口内打开一层工作页面，返回可放内容的容器。"""
        self._open_sheets.add(key)
        self.studio.set_overlay_paused(True)
        host = getattr(self, key, None)
        body_name = key + '_body'
        if host is not None and host.winfo_exists():
            body = getattr(self, body_name, None)
            if body is not None and body.winfo_exists():
                host.lift()
                return body
        host = tk.Frame(self.root, bg=PAPER, name=key)
        host.place(x=0, y=0, relwidth=1, relheight=1)
        host.lift()
        bar = frame(host, bg=CARD)
        bar.pack(fill='x')
        button(bar, '‹  返回工作台', lambda: self.close_sheet(key), self.fonts(10), kind='quiet', width=0).pack(side='left', padx=12, pady=8)
        label(bar, title, self.fonts(11, bold=True), color=INK).pack(side='left')
        body = tk.Frame(host, bg=PAPER, name=body_name)
        body.pack(fill='both', expand=True)
        host.bind('<Escape>', lambda _event: self.close_sheet(key))
        setattr(self, key, host)
        setattr(self, body_name, body)
        return body

    def close_sheet(self, key):
        host = getattr(self, key, None)
        self._open_sheets.discard(key)
        if not self._open_sheets:
            self.studio.set_overlay_paused(False)
        if host is None:
            return
        setattr(self, key, None)
        setattr(self, key + '_body', None)
        if host.winfo_exists():
            host.destroy()
        self.status.set('已返回工作台')

    def open_studio(self, tab=None):
        if self.pending:
            self.status.set('当前操作完成后可切换到内置研究工作室。')
            return
        for key in list(self._open_sheets):
            self.close_sheet(key)
        if self.view == "studio":
            self.studio.show(tab=tab)
            return
        self._last_native_view = self.view
        self.view = "studio"
        self.paint()
        if tab:
            self.studio.select_tab(tab)

    def toggle_studio(self):
        if self.view == "studio":
            target = getattr(self, "_last_native_view", "review")
            self.navigate("review" if target == "studio" else target)
        else:
            self.open_studio()

    def open_commands(self):
        if self.pending:
            self.status.set('当前操作完成后可搜索工作台。')
            return
        previous_focus = self.root.focus_get()
        def close():
            self.close_sheet('sheet_commands')
            if previous_focus is not None and previous_focus.winfo_exists():
                previous_focus.focus_set()
        from .desktop_commands import open_palette
        open_palette(self, host=self.sheet('sheet_commands', '工作台搜索'), on_close=close)

    def zoom(self,step):
        from .desktop_settings_store import save_settings
        current=self.settings['font_size']
        size=max(9,min(18,current+step)) if step else 11
        if size!=current:
            try:
                updated=save_settings(self.data_dir,{'font_size':size})
            except (OSError,sqlite3.Error) as exc:
                messagebox.showerror('无法保存字号',str(exc),parent=self.root)
                return
            self.settings_changed(updated)
            panel=getattr(self.root,'_lunheng_settings',None)
            if panel and panel.window.winfo_exists():
                panel.values=updated
                panel.fonts=Type(panel.window,size)
                panel.theme_styles()
                if panel.section=='外观与字号':
                    panel.show(panel.section)
        self.status.set(f'工作台字号　{size} pt')

    def open_settings(self):
        from .desktop_settings import open_settings
        return open_settings(self.root, self.data_dir, self.settings_changed,
                             host=self.sheet('sheet_settings', '工作区设置'),
                             on_close=lambda: self.close_sheet('sheet_settings'))

    def open_quality(self):
        from .desktop_quality import open_quality
        return open_quality(self, host=self.sheet('sheet_quality', '质量与证据'),
                            on_close=lambda: self.close_sheet('sheet_quality'))

    def open_assistant(self):
        if self.pending:
            self.status.set('请先等待当前核查或复核完成，再打开研究助手')
            return None
        from .desktop_assistant import open_assistant
        panel = open_assistant(self.root, self.data_dir, host=self.sheet('sheet_assistant', '研究助手'),
                              on_close=lambda: self.close_sheet('sheet_assistant'),
                              session_id=(self.session or {}).get('id'),
                              session_title=((self.session or {}).get('title') or '最近保存的稿件') +
                              (' · v' + str((self.session or {}).get('versions', 1)) if self.session else ''))
        self.assistant_panel = panel
        return panel

    def settings_changed(self, new):
        self.settings = new
        self.theme = new["theme"]
        self.root.compact_ui = new["compact"]
        self.apply_palette()
        self.fonts = Type(self.root, new["font_size"])
        widgets.theme_controls(self.root, self.fonts)
        self.bind_shortcuts()
        for w in (self.root, self.shell, self.workspace, self.native_stage, self.scroll.canvas, self.body):
            w.configure(bg=PAPER)
        self.studio.sync_theme(self.theme)
        for w in (self.header, self.footer):
            w.configure(bg=CARD)
        self.sidebar.configure(bg=SIDEBAR)
        self.message.configure(bg=CARD, fg=MUTED, font=self.fonts(9))
        for w in (*self.footer.winfo_children(), *self.workspace.winfo_children()):
            if isinstance(w, tk.Frame) and str(w.cget("height")) == "1" and not w.winfo_children():
                w.configure(bg=RULE)
        if self.receipt is not None:
            self.receipt.destroy()
            self.receipt = None
        self.paint()
        self.status.set("偏好设置已保存")

    def capture(self):
        if self.reply_editor is not None and self.reply_editor.winfo_exists():
            value = self.reply_editor.get("1.0", "end-1c")
            if self.reply_owner == "revision":
                self.reply = value
            elif self.reply_owner == "tasks":
                self.task_reply = value

    def clear(self, box):
        for item in box.winfo_children():
            item.destroy()

    @contextmanager
    def atomic_redraw(self):
        if sys.platform != 'win32':
            yield
            return
        # V6 root-cause fix: avoid sending WM_SETREDRAW(FALSE) + RDW_ERASE over a live
        # WebView2 child HWND, which triggers synchronous Win32 WM_ERASEBKGND window flash.
        studio_active = self.view == 'studio' or bool(getattr(getattr(self, 'studio', None), '_shown', False))
        depth = getattr(self, '_redraw_depth', 0)
        hwnd = self.root.winfo_id()
        use_lock = depth == 0 and not studio_active
        if use_lock:
            SendMessageW(hwnd, 0x000B, 0, 0)
        self._redraw_depth = depth + 1
        try:
            yield
        finally:
            self._redraw_depth -= 1
            if self._redraw_depth == 0:
                self.root.update_idletasks()
                if use_lock:
                    SendMessageW(hwnd, 0x000B, 1, 0)
                    # Native Tk views (without WebView2 visible) flush atomically in one frame.
                    RedrawWindow(hwnd, None, None, 0x0001 | 0x0004 | 0x0080 | 0x0100)

    def btn(self, parent, text, fn, kind="secondary", name=None, **pack):
        w = button(parent, text, fn, self.fonts(10), kind=kind, name=name)
        w.pack(**pack)
        return w

    def txt(self, parent, text, size=10, *, color=None, bold=False, serif=False, wrap=True, **pack):
        w = label(parent, text, self.fonts(size, bold=bold, family="serif" if serif else "sans"), color=color, wrap=wrap)
        w.pack(fill="x", **pack)
        return w

    def shell_chrome(self):
        key = (self.view, self.new_form, bool(self.session), self.compact, self.home.tight_for(self.root.winfo_width()),
               self.theme, self.settings["font_size"], self.settings["shortcuts"], self.root.compact_ui)
        if key == self._chrome_key:
            return
        self.home.chrome()
        self._chrome_key = key

    def paint(self):
        with self.atomic_redraw():
            self._paint()

    def _view_navigation_key(self, view):
        return (view, self.new_form, self.finding, self.anchor, self.filter, self.task is not None,
                self.reply, self.task_reply, self.new_material, self.new_csv)

    def _paint(self):
        if self.view == "studio":
            self.capture()
            self.reply_editor = None
            if self.native_stage.winfo_manager() == "pack":
                self.native_stage.pack_forget()
            self.studio.show()
            self.shell_chrome()
            self._navigation_key = self._view_navigation_key(self.view)
            return
        self.studio.hide()
        if self.native_stage.winfo_manager() != "pack":
            self.native_stage.pack(fill="both", expand=True)
        previous = getattr(self, 'content', None)
        previous_editor = self.reply_editor
        previous_owner = self.reply_owner
        self.capture()
        self.reply_editor = None
        self.content = frame(self.body)
        options = dict(fill="x", padx=14 if self.root.compact_ui else (16 if self.compact else 26),
                       pady=(9, 13) if self.root.compact_ui else (17, 24))
        self.content.pack(**options)
        self.content.pack_forget()
        try:
            if self.view == "history":
                self.history_view()
            elif self.view == "tasks":
                self.task_view()
            elif self.view == "revision":
                self.revision_view()
            elif self.view == "report":
                self.report_view()
            elif self.session and not self.new_form:
                self.review_view()
            else:
                self.welcome()
            self.shell_chrome()
        except Exception:
            self.content.destroy()
            self.content = previous
            self.reply_editor = previous_editor
            self.reply_owner = previous_owner
            self._navigation_key = None
            raise
        if previous is not None and previous.winfo_exists():
            self.content.pack(before=previous, **options)
            self.content.update_idletasks()
            previous.destroy()
        else:
            self.content.pack(**options)
        self._navigation_key = self._view_navigation_key(self.view)

    def navigate(self, view, force=False):
        if self.pending:
            return
        candidate = self._view_navigation_key(view)
        if candidate == self._navigation_key and not force:
            return
        previous_view = self.view
        previous_scroll = self.scroll.canvas.yview()
        self.view = view
        try:
            self.paint()
        except Exception:
            self.view = previous_view
            self._navigation_key = None
            self.scroll.canvas.yview_moveto(previous_scroll[0])
            raise
        self.scroll.canvas.yview_moveto(0)
        if view == "history":
            self.request("读取复审记录", {"op": "list"}, self.history_loaded)
        elif view == "report" and self.session:
            self.request("读取作者报告", {"op": "report", "id": self.session["id"]}, self.report_loaded)
        elif view == "tasks" and not self.task:
            self.load_tasks()

    def request(self, caption, request, success):
        if self.pending:
            return
        if self.data_dir:
            request["data_dir"] = self.data_dir
        self.pending = success
        self.notify_action = request["op"] in ("export", "check", "recheck", "workflow_start", "workflow_resume", "import_audit")
        self.status.set(caption+"…")
        self.activity.pack(side="right", padx=16)
        self.activity.start(14)
        def work():
            try:
                from .desktop_bridge import dispatch
                value = dispatch(request)
                event = {"check": "review.completed", "recheck": "revision.completed", "export": "export.completed"}.get(request["op"])
                if request["op"] == "workflow_resume" and value.get("status") == "completed":
                    event = "workflow.completed"
                notes = []
                if event:
                    from .desktop_integrations import emit_event
                    try:
                        notes = emit_event(self.data_dir, event)
                    except (OSError, sqlite3.Error) as exc:
                        notes = ["事件提醒未能写入："+str(exc)]
                self.results.put((True, (value, notes)))
            except Exception as exc:
                self.results.put((False, str(exc) or type(exc).__name__))
        Thread(target=work, name="lunheng-local-action", daemon=True).start()
        self.root.after(60, self.poll)

    def poll(self):
        try:
            ok, result = self.results.get_nowait()
        except Empty:
            self.root.after(70, self.poll)
            return
        success, self.pending = self.pending, None
        self.activity.stop()
        self.activity.pack_forget()
        if ok:
            result, notes = result
            self.status.set("操作完成")
            success(result)
            if notes:
                self.status.set(" · ".join(notes))
            if self.notify_action and self.settings["notifications"]:
                self.notify()
        else:
            self.status.set("操作未完成，请检查提示")
            messagebox.showerror("论衡 · 操作未完成", result, parent=self.root)

    def notify(self):
        if self.receipt_timer:
            self.root.after_cancel(self.receipt_timer)
        if self.receipt is not None:
            self.receipt.destroy()
        _, fg, bg = STATUS["resolved"]
        self.receipt = tk.Label(self.footer, text="✓  已完成", fg=fg, bg=bg, font=self.fonts(9), padx=8, pady=2)
        self.receipt.pack(side="right", padx=12)
        receipt = self.receipt

        def cancel_hide(_event=None):
            if self.receipt is receipt and self.receipt_timer is not None:
                self.root.after_cancel(self.receipt_timer)
                self.receipt_timer = None

        def hide():
            self.receipt_timer = None
            if self.receipt is not None:
                self.receipt.destroy()
                self.receipt = None

        receipt.bind('<Destroy>', cancel_hide)
        self.receipt_timer = self.root.after(3200, hide)

    def close(self):
        if self.pending:
            self.status.set("正在处理本机任务，结束后可关闭窗口")
        elif self.abandon():
            self.studio.close()
            self.remember_geometry()
            for ident in self.root.tk.call('after', 'info'):
                self.root.after_cancel(ident)
            self.root.destroy()

    def saved_geometry(self, root, value):
        """Restore a remembered window rectangle only when it still fits this screen."""
        if not isinstance(value, str):
            return ''
        match = re.fullmatch(r'(\d{3,4})x(\d{3,4})([+-]\d{1,5})([+-]\d{1,5})', value.strip())
        if not match:
            return ''
        width, height, x, y = (int(part) for part in match.groups())
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width = max(min(width, screen_w - 40), min(700, screen_w - 20))
        height = max(min(height, screen_h - 80), min(510, screen_h - 80))
        x = max(min(x, screen_w - width - 8), 0)
        y = max(min(y, screen_h - height - 40), 0)
        return f'{width}x{height}+{x}+{y}'

    def remember_geometry(self):
        try:
            from .desktop_settings_store import save_settings
            save_settings(self.data_dir, {'window_geometry': self.root.winfo_geometry(),
                                          'window_zoomed': self.root.state() == 'zoomed'})
        except (OSError, ValueError, tk.TclError):
            pass

    def abandon(self):
        self.capture()
        return not (self.reply.strip() or self.task_reply.strip() or self.rev_path or self.task_path or self.rev_csv or self.task_csv) or messagebox.askyesno(
            "离开当前编辑", "当前有尚未提交的修订材料或回应。继续离开？", parent=self.root)

    def new_review(self):
        if self.pending:
            return
        self.new_material = self.new_csv = ""
        self.new_form = True
        self.navigate("review", force=True)

    def open_manuscript(self):
        if self.pending:
            return
        path = filedialog.askopenfilename(parent=self.root, title="打开科研稿件", filetypes=MANUSCRIPTS)
        if path:
            self.new_csv = ""
            self.new_material = path
            self.new_form = True
            self.navigate("review")

    def check_sample(self):
        self.check_case(0)

    def check_case(self, index):
        if not self.pending:
            case = CASES[index]
            self.new_material, self.new_csv = str(case[2]), str(case[3] or "")
            self.initial_check()

    def initial_check(self):
        if self.new_material and not self.pending and self.abandon():
            self.request("正在核查稿件", {"op": "check", "path": self.new_material, "csv": self.new_csv}, self.accept_session)

    def accept_session(self, result):
        self.capture()
        self.home.recent_key = None
        self.reply_editor = None
        self.session, self.view = result, "review"
        assistant = getattr(self, 'assistant_panel', None)
        if assistant is not None:
            assistant.session_id = self.session['id']
            assistant.session_title = self.session['title'] + ' · v' + str(self.session.get('versions', 1))
            assistant.context_label.configure(text='当前稿件：' + assistant.session_title)
        for child in self.root.winfo_children():
            if child.winfo_name() == 'sheet_quality':
                self.open_quality()
        order = {"confirmed": 0, "resolved": 1, "unverified": 2}
        self.session["findings"] = sorted(self.session["findings"], key=lambda row: order.get(row["status"], 3))
        self.report_text = ""
        self.show_warnings = False
        self.finding = self.anchor = 0
        self.filter = "all"
        self.rev_path = self.rev_csv = self.reply = ""
        self.new_material = self.new_csv = ""
        self.new_form = False
        self.status.set("已保存至本机复审记录")
        self.scroll.canvas.yview_moveto(0)
        self.paint()

    def input_row(self, parent, attr, title, *, csv=False, sample=False):
        row = frame(parent)
        row.pack(fill="x", pady=5)
        path = getattr(self, attr)
        self.btn(row, "选择文件", lambda: self.pick(attr, csv), name=attr+"_browse", side="right")
        if path:
            self.btn(row, "清除", lambda: self.set_path(attr, ""), "quiet", side="right", padx=4)
        elif sample and Path(sample).is_file():
            self.btn(row, "用配套修订稿", lambda: self.set_path(attr, str(sample)), "quiet", name="sample_revision", side="right")
        left = frame(row)
        left.pack(side="left", fill="x", expand=True)
        self.txt(left, title, 10, bold=True)
        self.txt(left, Path(path).name if path else ("可选 · id, split, y_true, y_pred" if csv else "可沿用当前稿件"), 9, color=MUTED)

    def pick(self, attr, csv=False):
        if self.pending:
            return
        path = filedialog.askopenfilename(parent=self.root, title="选择实验 CSV" if csv else "选择稿件",
                                          filetypes=[("实验记录", "*.csv")] if csv else MANUSCRIPTS)
        if path:
            self.set_path(attr, path)

    def set_path(self, attr, value):
        if not self.pending:
            setattr(self, attr, value)
            self.paint()

    def welcome(self):
        self.home.render()

    def choose_case(self, case):
        self.home.select(CASES.index(case))

    def back_current(self):
        if not self.pending:
            self.new_form = False
            self.navigate("review", force=True)

    def doc_heading(self):
        from .desktop_evidence_ui import tab, wrap_actions
        p, doc = self.content, self.session
        head = frame(p)
        head.pack(fill="x")
        details = frame(head)
        details.pack(fill="x", expand=True, side="left")
        self.txt(details, doc["title"], 19 if self.compact else 21, bold=True)
        filename = doc.get("filename") or "审计包"
        self.txt(details, "{}  ·  已保存 {} 个版本  ·  {}".format(filename, doc["versions"], doc["summary"].get("decision", "已核查")),
                 10, color=MUTED, pady=(3, 9))
        tabs = frame(p)
        tabs.pack(fill="x", pady=(1, 9))
        for key, title in (("review", "核查工单"), ("revision", "修订复核"), ("report", "作者报告")):
            tab(self, tabs, key, title)
        self.btn(tabs, "证据夹", self.open_notebook, "quiet", name="open_notebook", side="right")
        self.btn(tabs, "读原稿", self.read_manuscript, "quiet", name="read_manuscript", side="right")
        wrap_actions(tabs)

    def review_view(self):
        from . import desktop_evidence_ui as evidence_ui
        self.doc_heading()
        p = self.content
        self.finding_rows = {}
        evidence_ui.stats_strip(p, self.session["summary"], self.fonts)
        panels = frame(p)
        panels.pack(fill="x", pady=2)
        panels.columnconfigure(0, weight=6, uniform="main")
        panels.columnconfigure(1, weight=3, uniform="main")
        ledger = card(panels)
        evidence = card(panels)
        self.evidence_panel = evidence
        if self.compact:
            ledger.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 9))
            evidence.grid(row=1, column=0, columnspan=2, sticky="ew")
        else:
            evidence.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
            ledger.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.txt(ledger, "核查工单", 14, bold=True, padx=13, pady=(12, 6))
        choices = {"全部状态": "all", **{v[0]: k for k, v in STATUS.items()}, "缺段落定位": "gaps"}
        chooser = ttk.Combobox(ledger, name="filter", values=tuple(choices), state="readonly", width=12, font=self.fonts(9))
        chooser.set(next((k for k, v in choices.items() if v == self.filter), "全部状态"))
        chooser.pack(anchor="w", padx=13, pady=(0, 8))
        chooser.bind("<<ComboboxSelected>>", lambda _: self.filter_by(choices[chooser.get()]))
        rows = self.session["findings"]
        visible = [(index, item) for index, item in enumerate(rows)
                   if self.filter in ("all", item["status"]) or
                   self.filter == "gaps" and evidence_ui.lacks_paragraph_location(item)]
        if visible and self.finding not in [i for i, _ in visible]:
            self.finding, self.anchor = visible[0][0], 0
        for index, finding in visible:
            line(ledger).pack(fill="x")
            selected = self.finding == index
            band = frame(ledger, bg=PAPER if selected else CARD)
            band.pack(fill="x")
            marker = frame(band, bg=RED if selected else CARD, width=3)
            marker.pack(side="left", fill="y")
            part = frame(band)
            part.pack(fill="x", expand=True, padx=10, pady=6)
            tag = evidence_ui.badge(part, finding["status"], self.fonts)
            tag.pack(anchor="w")
            title = self.txt(part, finding["title"], 10, bold=selected, pady=(3, 0))
            self.finding_rows[index] = (band, marker, part, title)
            for w in (band, marker, part, tag, title, *tag.winfo_children()):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda _, n=index: self.select(n))
            band.configure(takefocus=1, highlightthickness=1, highlightcolor=RED, highlightbackground=band.cget("bg"))
            def choose_row(_event, current=index):
                self.select(current)
                return "break"
            band.bind("<Return>", choose_row)
            band.bind("<space>", choose_row)
            if selected and getattr(self, "_restore_finding_focus", False):
                self._restore_finding_focus = False
                band.after_idle(lambda current=band: current.winfo_exists() and current.focus_set())
        if not visible:
            self.txt(ledger, "当前筛选没有工单。", color=MUTED, padx=13, pady=10)
            self.txt(evidence, "选择有记录的状态以查看原文。", color=MUTED, padx=14, pady=18)
        else:
            self.evidence_view(evidence, rows[self.finding])
        warnings = self.session.get("warnings") or []
        if warnings:
            self.btn(p, ("收起" if self.show_warnings else "查看")+"材料读取说明（{}）".format(len(warnings)),
                     self.toggle_warnings, "quiet", anchor="w", pady=(6, 0))
            if self.show_warnings:
                for warning in warnings:
                    self.txt(p, warning, 9, color=MUTED, pady=2)

    def toggle_warnings(self):
        self.show_warnings = not self.show_warnings
        self.paint()

    def filter_by(self, value):
        if value == self.filter:
            return
        self.filter, self.anchor = value, 0
        self.paint()

    def select(self, index):
        with self.atomic_redraw():
            self._select(index)

    def _select(self, index):
        if index == self.finding and self.anchor == 0:
            return
        self.finding, self.anchor = index, 0
        for current, (band, marker, part, title) in self.finding_rows.items():
            selected = current == index
            background = PAPER if selected else CARD
            band.configure(bg=background, highlightbackground=background)
            marker.configure(bg=RED if selected else CARD)
            part.configure(bg=background)
            title.configure(bg=background, font=self.fonts(10, bold=selected))
        self.refresh_evidence()
        row = self.finding_rows.get(index)
        if row:
            row[0].focus_set()
        self._navigation_key = self._view_navigation_key(self.view)

    def refresh_evidence(self):
        panel = getattr(self, 'evidence_panel', None)
        if panel is None or not panel.winfo_exists():
            self.paint()
            return
        previous = next(iter(panel.winfo_children()), None)
        replacement = frame(panel)
        self.evidence_view(replacement, self.session['findings'][self.finding])
        if previous is not None:
            replacement.pack(before=previous, fill="x")
            replacement.update_idletasks()
            previous.destroy()
        else:
            replacement.pack(fill="x")

    def refresh_anchor(self):
        from . import desktop_evidence_ui as evidence_ui
        view = getattr(self, 'anchor_view', None)
        if not view:
            self.refresh_evidence()
            return
        pair_panel, position, caption, excerpt_host, excerpt_view = view
        item = self.session['findings'][self.finding]
        anchors = item.get('anchors') or []
        anchor = anchors[self.anchor]
        pairs = evidence_ui.evidence_pair(anchors, item['status'])
        if pair_panel is not None:
            for number, _anchor in pairs:
                cell = pair_panel.nametowidget('source_pair_' + str(number))
                current = number == self.anchor
                cell.configure(highlightbackground=RED if current else RULE)
                for child in cell.winfo_children():
                    child.configure(fg=RED if current else INK)
        position.configure(text='证据  {} / {}'.format(self.anchor + 1, len(anchors)))
        caption.configure(text=anchor.get('label') or '材料定位')
        quote = str(anchor.get('quote') or '')
        passage = str(anchor.get('context') or '')
        historical = evidence_ui.source_title(anchor) in ('原稿', '修订稿')
        text = quote if historical or not passage else passage
        reading = evidence_ui.readings(pairs).get(self.anchor)
        if excerpt_view and text:
            quote_widget = excerpt_view['quote_widget']
            passage_widget = excerpt_view['passage_widget']
            same_structure = (excerpt_view['historical'] == historical
                              and bool(quote_widget) == bool(quote and not historical and quote not in text)
                              and bool(passage_widget) == bool(historical and passage != quote and passage))
            if same_structure:
                viewer = excerpt_view['viewer']
                viewer.configure(state='normal')
                viewer.replace('1.0', 'end', text)
                viewer.tag_remove('quoted', '1.0', 'end')
                highlight = reading if historical and reading and reading != text else quote
                if highlight and text.count(highlight) == 1 and (text != highlight or len(highlight) < 20):
                    offset = text.index(highlight)
                    viewer.tag_add('quoted', f'1.0 + {offset} chars', f'1.0 + {offset + len(highlight)} chars')
                    viewer.tag_configure('quoted', foreground=RED, underline=True)
                viewer.configure(state='disabled')
                if quote_widget is not None:
                    quote_widget.configure(text=quote)
                if passage_widget is not None:
                    passage_widget.configure(text=passage)
                excerpt_view['resize']()
                self._navigation_key = self._view_navigation_key(self.view)
                return
        previous = next(iter(excerpt_host.winfo_children()), None)
        replacement = frame(excerpt_host)
        excerpt_view = evidence_ui.excerpt(self, replacement, anchor, reading)
        self.anchor_view = (pair_panel, position, caption, excerpt_host, excerpt_view)
        if previous is not None:
            replacement.pack(before=previous)
            replacement.update_idletasks()
            previous.destroy()
        else:
            replacement.pack()
        self._navigation_key = self._view_navigation_key(self.view)

    def change_anchor(self, delta):
        points = self.session["findings"][self.finding]["anchors"]
        if points:
            with self.atomic_redraw():
                self.anchor = (self.anchor+delta) % len(points)
                self.refresh_anchor()

    def evidence_view(self, box, item):
        from . import desktop_evidence_ui as evidence_ui
        from .desktop_notebook import can_clip
        panel = frame(box)
        panel.pack(fill="x", padx=14, pady=12)
        anchors = item.get("anchors") or []
        pairs = evidence_ui.evidence_pair(anchors, item["status"])
        self.anchor_view = None
        self.txt(panel, "版本对照" if pairs and item["status"] == "resolved" else "原文对照" if pairs else "原文证据",
                 10, bold=True, color=MUTED)
        self.txt(panel, item["title"], 15, serif=True, bold=True, pady=(3, 2))
        if anchors:
            self.anchor = min(self.anchor, len(anchors)-1)
            anchor = anchors[self.anchor]
            pair_panel = evidence_ui.pair_cards(self, panel, pairs)
            controls = frame(panel)
            controls.pack(fill="x", pady=(3, 0))
            position = label(controls, "证据  {} / {}".format(self.anchor+1, len(anchors)), self.fonts(10, bold=True), color=RED)
            position.pack(side="left")
            if len(anchors) > 1:
                more = self.btn(controls, "下一处", lambda: self.change_anchor(1), "quiet", name="next_anchor", side="right")
                prior = self.btn(controls, "上一处", lambda: self.change_anchor(-1), "quiet", name="previous_anchor", side="right")
                evidence_ui.wrap_actions(controls, [position, prior, more])
            caption = self.txt(panel, anchor.get("label") or "材料定位", 9, color=MUTED, pady=(1, 2))
            excerpt_host = frame(panel)
            excerpt_host.pack(fill="x")
            excerpt_view = evidence_ui.excerpt(self, excerpt_host, anchor, evidence_ui.readings(pairs).get(self.anchor))
            self.anchor_view = (pair_panel, position, caption, excerpt_host, excerpt_view)
        else:
            self.txt(panel, "这项核查没有可定位的原文。", color=MUTED)
        save = self.btn(panel, "收藏当前证据", self.bookmark_evidence, "secondary", name="save_evidence",
                        anchor="w", pady=(6, 0))
        if not anchors or not can_clip(anchors[self.anchor]):
            save.state(["disabled"])
        if item.get("detail"):
            line(panel).pack(fill="x", pady=8)
            self.txt(panel, item["detail"], 10, color=MUTED)
        if item.get("action") and item["status"] != "resolved":
            self.txt(panel, "作者待办", 10, bold=True, pady=(12, 2))
            self.txt(panel, item["action"], 10)

    def open_notebook(self):
        from .desktop_notebook import open_notebook
        return open_notebook(self, host=self.sheet('sheet_notebook', '证据夹'),
                             on_close=lambda: self.close_sheet('sheet_notebook'))

    def read_manuscript(self):
        if not self.session or self.pending:
            return
        from .desktop_evidence_ui import manuscript_reader
        findings = self.session['findings']
        anchors = findings[self.finding].get('anchors', []) if 0 <= self.finding < len(findings) else []
        pid = anchors[self.anchor].get('paragraph_id') if 0 <= self.anchor < len(anchors) else None
        def show(payload):
            body = self.sheet('sheet_reader', '稿件原文')
            self.clear(body)
            manuscript_reader(self, body, payload, pid)
        self.request('读取核查版本的稿件文字', {'op': 'manuscript_text', 'id': self.session['id']}, show)

    def bookmark_evidence(self):
        from .desktop_notebook import bookmark
        bookmark(self)

    def response_input(self, parent, value):
        self.reply_owner = self.view
        self.txt(parent, "作者回应", 10, bold=True, pady=(9, 3))
        self.reply_editor = tk.Text(parent, name="author_response", font=self.fonts(10), height=4, wrap="word",
                                    bg=CARD, fg=INK, insertbackground=INK, padx=8, pady=6, bd=0, undo=True,
                                    highlightthickness=1, highlightbackground=RULE, highlightcolor=RED)
        self.reply_editor.pack(fill="x")
        self.reply_editor.insert("1.0", value)
        self.reply_editor.bind("<Tab>", lambda e: (e.widget.tk_focusNext().focus_set(), "break")[1])
        self.reply_editor.bind("<Shift-Tab>", lambda e: (e.widget.tk_focusPrev().focus_set(), "break")[1])

    def revision_view(self):
        from .desktop_evidence_ui import revision_trail
        self.doc_heading()
        revision_trail(self, self.content)
        panel = card(self.content)
        panel.pack(fill="x", pady=4)
        body = frame(panel)
        body.pack(fill="x", padx=17, pady=15)
        self.txt(body, "提交修订材料", 16, bold=True)
        self.txt(body, "复核会保留原稿。也可以只提交说明，查看原有工单是否仍需补证。", color=MUTED, pady=(4, 10))
        revision = next((c[4] for c in CASES if self.session.get("filename") in (c[2].name, c[4].name)), None)
        self.input_row(body, "rev_path", "修订稿", sample=revision)
        self.input_row(body, "rev_csv", "新的实验记录", csv=True)
        self.response_input(body, self.reply)
        self.btn(body, "从证据夹引用", self.open_notebook, "quiet", name="cite_notebook", anchor="w")
        self.btn(body, "提交修订复核", self.submit_revision, "primary", name="submit_revision", anchor="w", pady=(10, 0))

    def submit_revision(self):
        if self.pending:
            return
        self.capture()
        if not (self.reply.strip() or self.rev_path or self.rev_csv):
            self.status.set("请选择修订材料，或填写作者回应")
            self.paint()
            self.reply_editor.focus_set()
            return
        self.request("正在复核修订记录", {"op": "recheck", "id": self.session["id"], "path": self.rev_path,
                     "csv": self.rev_csv, "response": self.reply.strip()}, self.accept_session)

    def report_loaded(self, result):
        self.report_text = result["markdown"]
        self.paint()

    def report_view(self):
        from .desktop_evidence_ui import wrap_actions
        self.doc_heading()
        bar = frame(self.content)
        bar.pack(fill="x", pady=5)
        for key, name in (("html", "导出 HTML"), ("markdown", "导出 Markdown"), ("json", "导出审计包")):
            self.btn(bar, name, lambda fmt=key: self.export(fmt), "primary" if key == "html" else "secondary",
                     name="export_"+key, side="left", padx=(0, 6))
        wrap_actions(bar)
        doc = card(self.content)
        doc.pack(fill="x", pady=8)
        viewer = tk.Text(doc, name="report_text", bg=CARD, fg=INK, font=self.fonts(10), padx=14,
                         pady=12, wrap="word", bd=0, highlightthickness=0, height=17)
        scrollbar = ttk.Scrollbar(doc, orient="vertical", command=viewer.yview)
        scrollbar.pack(side="right", fill="y")
        viewer.configure(yscrollcommand=scrollbar.set)
        viewer.pack(fill="both", expand=True)
        viewer.tag_configure("title", font=self.fonts(18, bold=True, family="serif"), foreground=INK, spacing3=7)
        viewer.tag_configure("section", font=self.fonts(12, bold=True), foreground=RED, spacing1=7, spacing3=2)
        for paragraph in (self.report_text or "正在读取作者报告…").splitlines():
            if paragraph.startswith("# "):
                viewer.insert("end", paragraph[2:]+"\n", "title")
            elif paragraph.startswith(("## ", "### ", "#### ")):
                viewer.insert("end", paragraph.lstrip("# ").strip()+"\n", "section")
            else:
                viewer.insert("end", paragraph+"\n")
        viewer.configure(state="disabled")

    def export(self, fmt):
        if not self.session or self.pending:
            return
        ext, desc = {"json": ("json", "审计包"), "html": ("html", "作者报告"), "markdown": ("md", "作者报告")}[fmt]
        filename = filedialog.asksaveasfilename(parent=self.root, title="导出"+desc, defaultextension="."+ext,
                                               initialfile=desc+"-v"+str(self.session["versions"])+"."+ext,
                                               confirmoverwrite=True, filetypes=[(desc, "*."+ext)])
        if filename:
            self.request("正在导出"+desc, {"op": "export", "id": self.session["id"], "format": fmt,
                         "path": filename, "overwrite": Path(filename).exists()},
                         lambda value: self.status.set("已导出至 "+value["path"]))

    def import_audit(self):
        if self.pending or not self.abandon():
            return
        path = filedialog.askopenfilename(parent=self.root, title="导入审计包", filetypes=[("审计 JSON", "*.json")])
        if path:
            self.request("正在校验审计包", {"op": "import_audit", "path": path}, self.accept_session)

    def history_loaded(self, result):
        self.history = result["sessions"]
        self.paint()

    def history_view(self):
        p = self.content
        self.txt(p, "复审记录", 24, bold=True, serif=True)
        self.txt(p, "打开本机保存的核查版本，或导入从其他设备带来的审计包。", color=MUTED, pady=(3, 12))
        bar = frame(p)
        bar.pack(fill="x")
        search = ttk.Entry(bar, name="history_query", textvariable=self.query, font=self.fonts(10), width=18)
        search.pack(side="left", fill="x", expand=True, ipady=4)
        search.bind("<Return>", lambda _: self.search_history())
        self.btn(bar, "按稿名查找", self.search_history, name="search_history", side="left", padx=4)
        self.btn(bar, "导入审计包", self.import_audit, name="import_audit", side="right")
        rows = [r for r in self.history if self.query.get().strip().casefold() in str(r.get("title","")).casefold()]
        count = len(rows)
        self.page = min(self.page, max(0, (count-1)//8))
        self.txt(p, "{} 条记录".format(count), 9, color=MUTED, pady=(10, 5))
        if not count:
            self.empty(p, "没有找到复审记录" if self.query.get() else "尚未保存核查记录", "完成一次稿件核查后，这里会保存其版本、工单和原文。")
        for row in rows[self.page*8:(self.page+1)*8]:
            box = card(p)
            box.pack(fill="x", pady=(0, 4))
            group = frame(box)
            group.pack(side="right", padx=8, pady=7)
            self.btn(group, "打开", lambda r=row: self.open_saved(r), side="left")
            self.btn(group, "移除", lambda r=row: self.delete_saved(r), "quiet", side="left")
            info = frame(box)
            info.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            self.txt(info, row.get("title") or "未命名稿件", 11, bold=True)
            self.txt(info, "第 {} 版  ·  {}".format(row.get("version", 1), local_time(row.get("updated_at"))), 9, color=MUTED)
        if count > 8:
            pager = frame(p)
            pager.pack(fill="x", pady=6)
            if self.page:
                self.btn(pager, "上一页", lambda: self.turn_page(-1), side="left")
            label(pager, " {} / {} ".format(self.page+1, (count+7)//8), self.fonts(10), color=MUTED).pack(side="left")
            if (self.page+1)*8 < count:
                self.btn(pager, "下一页", lambda: self.turn_page(1), side="left")

    def search_history(self):
        self.page = 0
        self.paint()

    def turn_page(self, delta):
        self.page += delta
        self.paint()
        self.scroll.canvas.yview_moveto(0)

    def open_saved(self, row):
        if not self.pending and self.abandon():
            self.request("打开核查记录", {"op": "open", "id": row["id"]}, self.accept_session)

    def resume_queue(self, row, scope):
        if self.pending:
            return
        if self.session and self.session["id"] == row["id"]:
            self.filter = scope
            self.back_current()
            return
        if self.abandon():
            def restored(session):
                self.accept_session(session)
                self.filter_by(scope)
            self.request("恢复稿件工单", {"op": "open", "id": row["id"]}, restored)

    def delete_saved(self, row):
        if self.pending or not messagebox.askyesno("移除复审记录", "从本机移除这份记录？\n"+row.get("title",""), parent=self.root):
            return
        def deleted(_):
            if self.session and row["id"] == self.session["id"]:
                self.session = None
                self.rev_csv = self.rev_path = self.reply = ""
            self.navigate("history", force=True)
        self.request("移除记录", {"op": "delete", "id": row["id"]}, deleted)

    def empty(self, parent, title, text):
        empty = card(parent)
        empty.pack(fill="x", pady=7)
        self.txt(empty, title, 14, bold=True, padx=16, pady=(15, 4))
        self.txt(empty, text, 10, color=MUTED, padx=16, pady=(0, 16))

    def load_tasks(self):
        self.request("读取本机作者任务", {"op": "workflow_list"}, self.tasks_loaded)

    def tasks_loaded(self, result):
        self.runs = result["runs"]
        self.paint()

    def task_loaded(self, result):
        self.capture()
        self.reply_editor = None
        self.task = result
        self.all_events = False
        self.task_path = self.task_csv = self.task_reply = ""
        self.view = "tasks"
        self.status.set(TASK_STATUS.get(result["status"], result["status"]))
        self.scroll.canvas.yview_moveto(0)
        self.paint()

    def task_index(self):
        if self.pending:
            return
        self.capture()
        if (self.task_reply.strip() or self.task_path or self.task_csv) and not messagebox.askyesno(
                "离开当前任务", "尚有未提交的作者回应或材料。返回任务列表？", parent=self.root):
            return
        self.reply_editor = None
        self.task_reply = self.task_path = self.task_csv = ""
        self.task = None
        self.navigate("tasks")

    def start_task(self):
        if self.session:
            self.request("运行本机作者任务", {"op": "workflow_start", "id": self.session["id"]}, self.task_loaded)

    def task_view(self):
        p = self.content
        self.txt(p, "作者任务", 24, bold=True, serif=True)
        self.txt(p, "使用本机 SwarmFlow 保存等待点，在作者补证后恢复同一项任务。", color=MUTED, pady=(3, 12))
        if self.task:
            self.task_detail()
            return
        if self.session:
            current = card(p)
            current.pack(fill="x", pady=(0, 10))
            self.txt(current, "当前稿件", 9, color=MUTED, padx=14, pady=(12, 2))
            self.txt(current, self.session["title"], 15, bold=True, serif=True, padx=14)
            self.btn(current, "以当前材料开始任务", self.start_task, "primary", name="start_task", anchor="w", padx=14, pady=(8, 13))
        else:
            self.empty(p, "从已核查的稿件开始", "先在稿件核查中打开你的稿件，或在复审记录中打开已有版本。")
        head = frame(p)
        head.pack(fill="x", pady=(6, 5))
        label(head, "任务记录", self.fonts(13, bold=True)).pack(side="left")
        self.btn(head, "刷新", self.load_tasks, "quiet", side="right")
        if not self.runs:
            self.txt(p, "暂无可恢复的本机任务。", color=MUTED)
        for run in self.runs:
            box = card(p)
            box.pack(fill="x", pady=3)
            self.btn(box, "查看任务", lambda r=run: self.fetch_task(r["run_id"]), name="get_task", side="right", padx=12)
            info = frame(box)
            info.pack(fill="x", expand=True, padx=12, pady=8)
            self.txt(info, run.get("title") or run["run_id"], 11, bold=True)
            self.txt(info, "{}  ·  {}".format(TASK_STATUS.get(run["status"], run["status"]), local_time(run.get("updated_at"))), 9, color=MUTED)

    def fetch_task(self, run_id):
        self.request("恢复任务记录", {"op": "workflow_get", "run_id": run_id}, self.task_loaded)

    def task_detail(self):
        from . import desktop_evidence_ui as evidence_ui
        p, task = self.content, self.task
        head = frame(p)
        head.pack(fill="x")
        self.btn(head, "返回任务列表", self.task_index, "quiet", side="left")
        panel = card(p)
        panel.pack(fill="x", pady=(5, 10))
        body = frame(panel)
        body.pack(fill="x", padx=15, pady=13)
        self.txt(body, task.get("title") or "作者复核任务", 16, serif=True, bold=True)
        self.txt(body, TASK_STATUS.get(task["status"], task["status"])+"  ·  "+task["run_id"], 9, color=MUTED, pady=(2, 7))
        stats = task.get("summary") or {}
        evidence_ui.workflow_trail(self, body, task.get("events") or [])
        if stats:
            evidence_ui.stats_strip(body, stats, self.fonts)
        if task["status"] == "awaiting_author" and task.get("correlation_id"):
            line(body).pack(fill="x", pady=9)
            self.input_row(body, "task_path", "提交修订稿", sample=REVISION if task.get("title") == CASES[0][1] else None)
            self.input_row(body, "task_csv", "新的实验记录", csv=True)
            self.response_input(body, self.task_reply)
            self.btn(body, "提交回应并恢复任务", self.resume_task, "primary", name="resume_task", anchor="w", pady=(9, 0))
        for notice in task.get("warnings") or []:
            self.txt(body, notice, 9, color=MUTED, pady=(4, 0))
        events = task.get("events") or []
        self.txt(p, "任务事件（{}）".format(len(events)), 13, bold=True, pady=(4, 6))
        for entry in reversed(events if self.all_events else events[-6:]):
            name = event_title(entry)
            context = "  ·  ".join(str(t) for t in (entry.get("phase"), local_time(entry.get("timestamp") or entry.get("at"))) if t and t != name)
            row = frame(p)
            row.pack(fill="x")
            self.txt(row, str(name), 10, bold=True, pady=(4, 0))
            if context:
                self.txt(row, context, 9, color=MUTED, pady=(1, 2))
            line(row).pack(fill="x", pady=(2, 0))
        if len(events) > 6:
            self.btn(p, "只看最近事件" if self.all_events else "查看全部 {} 条事件".format(len(events)),
                     self.toggle_events, "quiet", anchor="w", pady=5)

    def toggle_events(self):
        self.all_events = not self.all_events
        self.paint()

    def resume_task(self):
        if self.pending:
            return
        self.capture()
        if not self.task_reply.strip():
            self.status.set("请填写作者回应，然后提交复核")
            self.paint()
            self.reply_editor.focus_set()
            return
        self.request("恢复原作者任务", {"op": "workflow_resume", "run_id": self.task["run_id"],
                     "correlation_id": self.task["correlation_id"], "response": self.task_reply.strip(),
                     "path": self.task_path, "csv": self.task_csv}, self.task_loaded)


def should_open_studio_on_launch(classic_home: bool = False) -> bool:
    return not bool(classic_home)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="本机复审记录与任务目录")
    parser.add_argument("--sample", action="store_true", help="启动后直接核查随包 Word 稿例")
    parser.add_argument("--studio", action="store_true", help="进入 V8 研究工作室（默认行为，保留参数兼容）")
    parser.add_argument("--classic-home", action="store_true", help="启动后停留在经典 Tk 稿件核查视图")
    options = parser.parse_args(argv)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    app = Desktop(root, options.data_dir, options.sample)
    if should_open_studio_on_launch(options.classic_home):
        root.after(100, lambda: app.open_studio(tab='workspace-v3'))
    root.mainloop()


if __name__ == "__main__":
    main()
