"""Loopback research studio owned and embedded inside the native desktop window."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import time
import tkinter as tk
from tkinter import ttk
from urllib.parse import urlencode
import webbrowser

from . import desktop_widgets as ui
from .desktop_webview2 import EmbeddedWebView2, webview2_available


SOURCE = Path(__file__).resolve().parents[1]
RUNTIME = SOURCE.parent / 'runtime'

STUDIO_SERVER_ENGINE = 'openjiuwen-workflow'

STUDIO_TABS = (
    ('workspace-v3', 'V8 研究工作台'),
    ('review', '证据预审'),
    ('workflow', '双轨蜂群'),
    ('ecosystem', '生态沙盒'),
    ('overview', '质量总览'),
    ('graph', '证据图谱'),
    ('settings', '模型与演进'),
)


def serve(profile):
    # Native numeric/SDK imports inspect standard input. A blocking read on
    # sys.stdin.buffer holds the CRT stream lock and can deadlock those imports.
    # Give the parent-lifetime signal its own descriptor and SDKs an inert stdin.
    desktop_pipe = os.dup(sys.stdin.fileno())
    with open(os.devnull, 'rb') as empty:
        os.dup2(empty.fileno(), sys.stdin.fileno())
    # The front-end uses Core post2. WorkSwarm workers still start separately
    # with their own original embedded interpreter path and v0.1.19 engine.
    if (RUNTIME / 'portable-runtime.json').is_file():
        sdk = RUNTIME / 'studio-sdk'
        if not (sdk / 'lunheng-sdk.json').is_file():
            raise RuntimeError('研究工作室运行环境不完整')
        sys.path.insert(0, str(sdk))
        os.environ['LUNHENG_WORKSWARM_PYTHON'] = str(RUNTIME / 'python.exe')
    from prototype.server import create_server, start_background_prewarm
    server = create_server(0, STUDIO_SERVER_ENGINE, host='127.0.0.1', db_path=profile / 'sessions.sqlite3')
    start_background_prewarm()
    print(server.server_port, flush=True)
    sys.stdout = sys.stderr  # stdout is reserved for the startup handshake.

    def watch_desktop():
        try:
            os.read(desktop_pipe, 1)
        except OSError:
            pass
        finally:
            os.close(desktop_pipe)
            server.shutdown()

    Thread(target=watch_desktop, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()


class DesktopStudio:
    """Manages the local Studio server and hosts it natively inside the desktop workspace."""

    def __init__(self, app):
        self.app = app
        self.process = None
        self.url = ''
        self.container: tk.Frame | None = None
        self.toolbar: tk.Frame | None = None
        self.toolbar_rule: tk.Frame | None = None
        self.viewport: tk.Frame | None = None
        self.status_badge: tk.Label | None = None
        self.fallback_box: tk.Frame | None = None
        self.tab_buttons: dict[str, ttk.Button] = {}
        self.sync_btn: ttk.Button | None = None
        self.webview: EmbeddedWebView2 | None = None
        self.active_tab = 'workspace-v3'
        self._shown = False
        self._overlay_paused = False
        self._embed_error = ''
        self._bound_root = False
        self._pending_tab: str | None = None
        self._external_opened = False
        self._toolbar_key = None
        self._toolbar_visual_key = None
        self._tab_styles: dict[str, str] = {}

    def _profile_dir(self) -> Path:
        from .desktop_settings_store import data_folder
        profile = data_folder(self.app.data_dir)
        profile.mkdir(parents=True, exist_ok=True)
        return profile

    def _studio_theme(self) -> str:
        return 'dark' if getattr(self.app, 'theme', 'light') == 'dark' else 'light'

    def _build_embed_url(self, *, session_id: str | None = None, tab: str | None = None) -> str:
        if not self.url:
            return ''
        params = {'embed': '1', 'theme': self._studio_theme()}
        if session_id:
            params['session'] = session_id
        if tab and tab != 'review':
            params['tab'] = tab
        return self.url + '?' + urlencode(params)

    def _ensure_container(self) -> None:
        if self.container is not None and self.container.winfo_exists():
            return
        self.container = tk.Frame(self.app.workspace, name='studio_host', bg=ui.PAPER, bd=0, highlightthickness=0)
        self.toolbar = tk.Frame(self.container, name='studio_toolbar', bg=ui.CARD, bd=0, highlightthickness=0)
        self.toolbar.pack(fill='x')
        self.toolbar_rule = tk.Frame(self.container, bg=ui.RULE, height=1, bd=0)
        self.toolbar_rule.pack(fill='x')
        self.viewport = tk.Frame(self.container, name='studio_viewport', bg=ui.PAPER, bd=0, highlightthickness=0)
        self.viewport.pack(fill='both', expand=True)
        self.viewport.bind('<Configure>', self._on_viewport_configure, add='+')
        if not self._bound_root:
            self.app.root.bind('<Configure>', self._on_root_configure, add='+')
            self._bound_root = True
        self._rebuild_toolbar()
        self._render_placeholder('正在准备内置研究工作室…', '本机回环引擎启动后将直接嵌入此工作区，随时可与原生视图切换。')

    def _ensure_tab_styles(self) -> None:
        """Pre-register reusable ttk styles for toolbar tabs so tab clicks never destroy widgets."""
        if self.toolbar is None or not self.toolbar.winfo_exists():
            return
        style = ttk.Style(self.toolbar)
        for is_on in (False, True):
            kind = 'nav_active' if is_on else 'quiet'
            font = self.app.fonts(9, bold=is_on)
            bg = ui.NAV_ACTIVE if is_on else ui.CARD
            fg = ui.INK
            hover = ui.NAV_ACTIVE
            border = bg
            sname = f'LhStudioTab{"Active" if is_on else "Quiet"}{bg[1:]}{font}.TButton'
            style.configure(
                sname,
                background=bg,
                foreground=fg,
                font=font,
                borderwidth=1,
                bordercolor=border,
                lightcolor=bg,
                darkcolor=bg,
                focuscolor=fg,
                relief='flat',
                padding=(8, 4) if getattr(self.app.root, 'compact_ui', False) else (10, 6),
                anchor='center',
            )
            style.map(
                sname,
                background=[('pressed', hover), ('active', hover)],
                bordercolor=[('focus', fg), ('active', border)],
                lightcolor=[('active', hover)],
                darkcolor=[('active', hover)],
                foreground=[('disabled', ui.MUTED)],
            )
            self._tab_styles[kind] = sname

    def _update_toolbar_state(self) -> None:
        """Update active tab styling and session button visibility in-place (zero widget teardown/flicker)."""
        if self.toolbar is None or not self.toolbar.winfo_exists():
            return
        self._ensure_tab_styles()
        for tab_key, btn in self.tab_buttons.items():
            if not btn.winfo_exists():
                continue
            target_style = self._tab_styles.get('nav_active' if self.active_tab == tab_key else 'quiet')
            if target_style and str(btn.cget('style')) != target_style:
                btn.configure(style=target_style)
        if self.sync_btn is not None and self.sync_btn.winfo_exists():
            has_session = bool(getattr(self.app, 'session', None))
            packed = self.sync_btn.winfo_manager() == 'pack'
            if has_session and not packed:
                popout = getattr(self, '_popout_btn', None)
                if popout is not None and popout.winfo_exists():
                    self.sync_btn.pack(side='left', padx=(0, 4), before=popout)
                else:
                    self.sync_btn.pack(side='left', padx=(0, 4))
            elif not has_session and packed:
                self.sync_btn.pack_forget()

    def _rebuild_toolbar(self, force: bool = False) -> None:
        if self.toolbar is None or not self.toolbar.winfo_exists():
            return
        visual_key = (
            getattr(self.app, 'theme', 'light'),
            self.app.settings.get('font_size', 11),
            bool(getattr(self.app.root, 'compact_ui', False)),
        )
        # V6 root-cause fix: when theme/font haven't changed and toolbar widgets already exist,
        # update active tab styles & sync button visibility IN PLACE instead of destroying widgets!
        if not force and visual_key == self._toolbar_visual_key and self.tab_buttons:
            self._update_toolbar_state()
            self._toolbar_key = (self.active_tab, *visual_key, bool(getattr(self.app, 'session', None)))
            return
        self._toolbar_visual_key = visual_key
        self._toolbar_key = (self.active_tab, *visual_key, bool(getattr(self.app, 'session', None)))
        for child in self.toolbar.winfo_children():
            child.destroy()
        self.tab_buttons.clear()
        self.toolbar.configure(bg=ui.CARD)
        if self.toolbar_rule is not None and self.toolbar_rule.winfo_exists():
            self.toolbar_rule.configure(bg=ui.RULE)
        if self.container is not None and self.container.winfo_exists():
            self.container.configure(bg=ui.PAPER)
        if self.viewport is not None and self.viewport.winfo_exists():
            self.viewport.configure(bg=ui.PAPER)

        self._ensure_tab_styles()
        left = tk.Frame(self.toolbar, bg=ui.CARD, bd=0)
        left.pack(side='left', padx=(12, 8), pady=5)
        for text, fn, name in (
            ('←', self.go_back, 'studio_back'),
            ('→', self.go_forward, 'studio_forward'),
            ('⟳', self.reload, 'studio_reload'),
        ):
            ui.button(left, text, fn, self.app.fonts(9), kind='quiet', name=name, width=0).pack(side='left', padx=1)

        tabs = tk.Frame(self.toolbar, bg=ui.CARD, bd=0)
        tabs.pack(side='left', padx=4, pady=5)
        for key, title in STUDIO_TABS:
            is_on = self.active_tab == key
            btn = ttk.Button(
                tabs,
                name='studio_tab_' + key,
                text=title,
                command=lambda k=key: self.select_tab(k),
                style=self._tab_styles['nav_active' if is_on else 'quiet'],
                takefocus=False,
                cursor='hand2',
                width=0,
            )
            btn.pack(side='left', padx=2)
            self.tab_buttons[key] = btn

        right = tk.Frame(self.toolbar, bg=ui.CARD, bd=0)
        right.pack(side='right', padx=(6, 12), pady=5)
        ui.button(
            right,
            '回复信',
            self.open_rebuttal_studio,
            self.app.fonts(9),
            kind='quiet',
            name='studio_rebuttal_btn',
            width=0,
        ).pack(side='left', padx=(0, 4))
        self.sync_btn = ui.button(
            right,
            '载入桌面稿件',
            self.sync_desktop_session,
            self.app.fonts(9),
            kind='quiet',
            name='studio_sync_session',
            width=0,
        )
        self._popout_btn = ui.button(
            right,
            '浏览器 ↗',
            self.open_browser,
            self.app.fonts(9),
            kind='secondary',
            name='studio_popout',
            width=0,
        )
        if getattr(self.app, 'session', None):
            self.sync_btn.pack(side='left', padx=(0, 4))
        self._popout_btn.pack(side='left')
        self.status_badge = None

    def _render_placeholder(self, heading: str, detail: str, *, show_actions: bool = False) -> None:
        if self.viewport is None or not self.viewport.winfo_exists():
            return
        if self.fallback_box is not None and self.fallback_box.winfo_exists():
            self.fallback_box.destroy()
        box = tk.Frame(self.viewport, bg=ui.PAPER, bd=0)
        box.place(relx=0.5, rely=0.46, anchor='center')
        panel = ui.card(box)
        panel.pack(padx=24, pady=24)
        inner = ui.frame(panel, bg=ui.CARD)
        inner.pack(padx=28, pady=22)
        ui.label(inner, heading, self.app.fonts(14, bold=True), color=ui.INK).pack(anchor='w')
        ui.label(inner, detail, self.app.fonts(10), color=ui.MUTED, wrap=True).pack(anchor='w', pady=(6, 12))
        if self.url:
            ui.label(inner, '本机回环地址：' + self.url, self.app.fonts(9, family='mono'), color=ui.INK).pack(anchor='w', pady=(0, 10))
        if show_actions:
            row = ui.frame(inner, bg=ui.CARD)
            row.pack(anchor='w')
            if self.url:
                ui.button(row, '在外部浏览器中打开 ↗', self.open_browser, self.app.fonts(10), kind='primary').pack(side='left', padx=(0, 8))
            ui.button(row, '重试内置加载', self._retry_embed, self.app.fonts(10), kind='secondary').pack(side='left')
        self.fallback_box = box

    def _clear_placeholder(self) -> None:
        if self.fallback_box is not None and self.fallback_box.winfo_exists():
            self.fallback_box.destroy()
        self.fallback_box = None

    def _on_viewport_configure(self, _event=None) -> None:
        if self.webview is not None and self._shown and not self._overlay_paused:
            self.webview.sync_bounds()

    def _on_root_configure(self, _event=None) -> None:
        if self.webview is not None and self._shown and not self._overlay_paused:
            self.webview.notify_window_moved()

    def _update_badge(self) -> None:
        if self.status_badge is None or not self.status_badge.winfo_exists():
            return
        if self.webview and self.webview.ready:
            self.status_badge.configure(text='● 内置引擎已就绪', fg=ui.ACCENT)
        elif self._embed_error:
            self.status_badge.configure(text='● 浏览器模式', fg=ui.MUTED)
        elif self.url:
            self.status_badge.configure(text='● 正在挂载视图…', fg=ui.MUTED)
        else:
            self.status_badge.configure(text='○ 启动服务中…', fg=ui.MUTED)

    def _ensure_server(self) -> None:
        if self.process is not None and self.process.poll() is None:
            if self.url:
                self._on_server_ready()
            return
        profile = self._profile_dir()
        embedded = (RUNTIME / 'portable-runtime.json').is_file()
        interpreter = RUNTIME / 'python.exe' if embedded else sys.executable
        self.url = ''
        self._external_opened = False
        try:
            process = subprocess.Popen(
                [str(interpreter), '-B', '-X', 'utf8', '-m', 'prototype.desktop_web', str(profile)],
                cwd=profile if embedded else SOURCE,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except OSError:
            self.app.status.set('工作室启动失败，请检查是否已完整解压运行环境。')
            self._render_placeholder('内置研究工作室启动失败', '请检查本地 Python 运行环境是否完整。', show_actions=True)
            return
        self.process = process
        self.app.status.set('正在启动本机研究工作室…')
        self._update_badge()
        ready = Queue()

        def read_port():
            with process.stdout as stream:
                ready.put(stream.readline(32).strip())

        Thread(target=read_port, daemon=True).start()
        deadline = time.monotonic() + 30

        def poll():
            if self.process is not process:
                return
            try:
                value = ready.get_nowait()
            except Empty:
                if process.poll() is None and time.monotonic() < deadline:
                    self.app.root.after(75, poll)
                    return
                value = b''
            if value.isdigit() and 0 < int(value) <= 65535 and process.poll() is None:
                self.url = f'http://127.0.0.1:{int(value)}/'
                self._on_server_ready()
            else:
                self.close()
                self.app.status.set('工作室未能启动，请检查解压文件与本机数据目录后重试。')
                self._render_placeholder('研究工作室未能启动', '请检查本机数据目录与运行环境后重试。', show_actions=True)

        self.app.root.after(75, poll)

    def _on_server_ready(self) -> None:
        self._update_badge()
        # Preserve automated capture-harness compatibility when BROWSER is explicitly configured
        if os.environ.get('BROWSER') and not self._external_opened:
            self._external_opened = True
            self.open_browser()
        if not self._shown:
            return
        self._mount_webview()

    def _mount_webview(self) -> None:
        if self.viewport is None or not self.viewport.winfo_exists() or not self.url:
            return
        if self.webview is not None:
            self.webview.set_visible(self._shown and not self._overlay_paused)
            if self._pending_tab:
                tab, self._pending_tab = self._pending_tab, None
                self.select_tab(tab)
            return
        if os.environ.get('LUNHENG_DISABLE_EMBEDDED_WEBVIEW') == '1' or not webview2_available():
            self._embed_error = '本机未检测到 Microsoft Edge WebView2 运行时，已切换为浏览器模式。'
            self._update_badge()
            self._render_placeholder('内置 WebView2 不可用', self._embed_error, show_actions=True)
            if not self._external_opened:
                self._external_opened = True
                self.open_browser()
            return

        self.app.root.update_idletasks()
        sid = (self.app.session or {}).get('id') if getattr(self.app, 'session', None) else None
        target_url = self._build_embed_url(session_id=sid, tab=self._pending_tab or self.active_tab)
        self._pending_tab = None
        udata = self._profile_dir() / 'webview2-studio'

        def on_ready():
            if not self.app.root.winfo_exists():
                return
            self.app.root.after(0, self._handle_webview_ready)

        def on_error(msg: str):
            if not self.app.root.winfo_exists():
                return
            self.app.root.after(0, lambda m=msg: self._handle_webview_error(m))

        try:
            self._embed_error = ''
            self.webview = EmbeddedWebView2(
                self.viewport,
                udata,
                target_url,
                on_ready=on_ready,
                on_error=on_error,
            )
            self.webview.set_visible(self._shown and not self._overlay_paused)
        except Exception as exc:
            self._handle_webview_error(str(exc))

    def _handle_webview_ready(self) -> None:
        self._clear_placeholder()
        self._update_badge()
        if self.webview is not None:
            self.webview.set_visible(self._shown and not self._overlay_paused)
            self.webview.sync_bounds()
        self.app.status.set('内置研究工作室已就绪  ·  随时点击左侧栏或 Ctrl+Shift+S 切换视图')

    def _handle_webview_error(self, msg: str) -> None:
        self._embed_error = msg
        self._destroy_webview()
        self._update_badge()
        self._render_placeholder('内置视图挂载失败', msg + ' 仍可在外部浏览器完整使用研究工作室。', show_actions=True)
        self.app.status.set('内置研究工作室回退到外部浏览器：' + (self.url or msg))

    def _retry_embed(self) -> None:
        self._embed_error = ''
        self._destroy_webview()
        self._render_placeholder('正在重新挂载内置研究工作室…', '连接本机 Edge WebView2 运行时…')
        self._ensure_server()

    def open(self, tab: str | None = None) -> None:
        """Open Research Studio built right into the desktop window."""
        if tab:
            self.active_tab = tab
            self._pending_tab = tab
        if hasattr(self.app, 'open_studio'):
            self.app.open_studio(tab=tab)
        else:
            self.show(tab=tab)

    def show(self, tab: str | None = None) -> None:
        self._ensure_container()
        self._shown = True
        if tab:
            self.active_tab = tab
            self._pending_tab = tab
        self._rebuild_toolbar()
        if self.container.winfo_manager() != 'pack':
            self.container.pack(fill='both', expand=True)
        self.app.root.update_idletasks()
        self._ensure_server()
        if self.webview is not None:
            self.webview.set_visible(not self._overlay_paused)
            if tab:
                self.select_tab(tab)
            if self.webview.ready:
                self.app.status.set('内置研究工作室  ·  ' + self.url)

    def hide(self) -> None:
        self._shown = False
        if self.webview is not None:
            self.webview.set_visible(False)
        if self.container is not None and self.container.winfo_exists() and self.container.winfo_manager() == 'pack':
            self.container.pack_forget()

    def set_overlay_paused(self, paused: bool) -> None:
        """Hide/show native WebView2 HWND so Tk sheet overlays stay on top cleanly."""
        self._overlay_paused = bool(paused)
        if self.webview is not None:
            self.webview.set_visible(self._shown and not self._overlay_paused)

    def select_tab(self, tab: str) -> None:
        self.active_tab = tab
        self._rebuild_toolbar()
        if self.webview is not None and self.webview.ready:
            self.webview.execute_script(
                f'window.lunhengEmbedded?.openTab({json.dumps(tab)}) || window.lunhengApp?.showTab({json.dumps(tab)});'
            )
        else:
            self._pending_tab = tab

    def open_rebuttal_studio(self) -> None:
        self.active_tab = 'review'
        self._rebuild_toolbar()
        if self.webview is not None and self.webview.ready:
            self.webview.execute_script('window.lunhengEmbedded?.openRebuttalStudio();')

    def sync_desktop_session(self) -> None:
        sid = (self.app.session or {}).get('id') if getattr(self.app, 'session', None) else None
        if not sid or not self.url:
            return
        url = self._build_embed_url(session_id=sid, tab=self.active_tab)
        if self.webview is not None:
            self.webview.navigate(url)
            self.app.status.set('已将当前桌面稿件同步到内置研究工作室')

    def sync_theme(self, theme_name: str) -> None:
        mode = 'dark' if theme_name == 'dark' else 'light'
        if self.container is not None and self.container.winfo_exists():
            self._rebuild_toolbar(force=True)
        if self.webview is not None and self.webview.ready:
            self.webview.execute_script(f'window.lunhengEmbedded?.setTheme({json.dumps(mode)});')

    def reload(self) -> None:
        if self.webview is not None and self.webview.ready:
            self.webview.reload()
        else:
            self._retry_embed()

    def go_back(self) -> None:
        if self.webview is not None and self.webview.ready:
            self.webview.go_back()

    def go_forward(self) -> None:
        if self.webview is not None and self.webview.ready:
            self.webview.go_forward()

    def open_browser(self) -> None:
        if not self.url:
            self._ensure_server()
            return
        try:
            opened = webbrowser.open_new_tab(self.url)
        except (webbrowser.Error, OSError):
            opened = False
        self.app.status.set(
            ('外部浏览器已打开研究工作室  ' if opened else '请在浏览器打开  ')
            + self.url
            + '   ·   关闭桌面窗口将停止本机工作室'
        )

    def _destroy_webview(self) -> None:
        wv, self.webview = self.webview, None
        if wv is not None:
            wv.destroy()

    def close(self) -> None:
        self._shown = False
        self._destroy_webview()
        process, self.process, self.url = self.process, None, ''
        if process is not None and process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('profile', type=Path)
    serve(parser.parse_args().profile)
