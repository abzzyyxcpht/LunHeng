# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Native Windows Microsoft Edge WebView2 host for Tkinter frames.

Loads the small Apache-2.0 `webview2_host.dll` (built from
`prototype/native/webview2_host.cpp`) so all COM callbacks run in native C++
without ever re-entering the Python GIL from Win32/Edge IPC threads, while
binding directly to Windows' built-in Edge WebView2 Runtime
(`EmbeddedBrowserWebView.dll`).
"""
from __future__ import annotations

import ctypes
from ctypes import c_int, c_long, c_void_p, c_wchar_p
import os
from pathlib import Path
import sys

IS_WINDOWS = sys.platform == 'win32'
HOST_DLL = Path(__file__).resolve().parent / 'webview2_host.dll'

_HOST_LIB = None


def _parse_version(name: str) -> tuple[int, ...]:
    parts = []
    for piece in name.split('.'):
        if not piece.isdigit():
            return ()
        parts.append(int(piece))
    return tuple(parts)


def find_embedded_webview_dll() -> Path | None:
    """Locate Microsoft Edge WebView2 Runtime's EmbeddedBrowserWebView.dll on Windows."""
    if not IS_WINDOWS:
        return None
    arch_dir = 'x64' if ctypes.sizeof(c_void_p) == 8 else 'x86'
    roots = []
    for env_key in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
        base = os.environ.get(env_key)
        if base:
            roots.append(Path(base) / 'Microsoft' / 'EdgeWebView' / 'Application')
            roots.append(Path(base) / 'Microsoft' / 'Edge' / 'Application')
    candidates: list[tuple[tuple[int, ...], Path]] = []
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for entry in root.iterdir():
                if not entry.is_dir():
                    continue
                ver = _parse_version(entry.name)
                if not ver:
                    continue
                dll = entry / 'EBWebView' / arch_dir / 'EmbeddedBrowserWebView.dll'
                if dll.is_file():
                    candidates.append((ver, dll))
        except OSError:
            continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _load_host_lib():
    global _HOST_LIB
    if _HOST_LIB is not None:
        return _HOST_LIB
    if not IS_WINDOWS or not HOST_DLL.is_file():
        return None
    lib = ctypes.CDLL(str(HOST_DLL))
    lib.wv2_create.argtypes = [c_void_p, c_wchar_p, c_wchar_p, c_wchar_p]
    lib.wv2_create.restype = c_void_p
    lib.wv2_state.argtypes = [c_void_p]
    lib.wv2_state.restype = c_int
    lib.wv2_last_hr.argtypes = [c_void_p]
    lib.wv2_last_hr.restype = c_long
    lib.wv2_resize.argtypes = [c_void_p]
    lib.wv2_resize.restype = None
    lib.wv2_notify_moved.argtypes = [c_void_p]
    lib.wv2_notify_moved.restype = None
    lib.wv2_set_visible.argtypes = [c_void_p, c_int]
    lib.wv2_set_visible.restype = None
    lib.wv2_navigate.argtypes = [c_void_p, c_wchar_p]
    lib.wv2_navigate.restype = None
    lib.wv2_exec_js.argtypes = [c_void_p, c_wchar_p]
    lib.wv2_exec_js.restype = None
    lib.wv2_reload.argtypes = [c_void_p]
    lib.wv2_reload.restype = None
    lib.wv2_go_back.argtypes = [c_void_p]
    lib.wv2_go_back.restype = None
    lib.wv2_go_forward.argtypes = [c_void_p]
    lib.wv2_go_forward.restype = None
    lib.wv2_destroy.argtypes = [c_void_p]
    lib.wv2_destroy.restype = None
    _HOST_LIB = lib
    return lib


def webview2_available() -> bool:
    return IS_WINDOWS and HOST_DLL.is_file() and find_embedded_webview_dll() is not None


class EmbeddedWebView2:
    """GIL-safe embedded Microsoft Edge WebView2 Chromium control inside a Tkinter widget."""

    def __init__(
        self,
        parent_widget,
        user_data_dir: Path,
        initial_url: str,
        *,
        on_ready=None,
        on_error=None,
    ):
        self.parent = parent_widget
        self.user_data_dir = Path(user_data_dir).resolve()
        self.initial_url = initial_url
        self._on_ready = on_ready
        self._on_error = on_error
        self._lib = _load_host_lib()
        self._handle = 0
        self._ready = False
        self._destroyed = False
        self._visible = True
        self._pending_scripts: list[str] = []
        self._poll_id = None

        if self._lib is None:
            raise RuntimeError('缺少内置 WebView2 宿主模块（webview2_host.dll）。')
        dll_path = find_embedded_webview_dll()
        if dll_path is None:
            raise RuntimeError('本机未检测到 Microsoft Edge WebView2 运行时。')
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        parent_hwnd = int(parent_widget.winfo_id())
        self._apply_clip_children(parent_hwnd)
        self._last_size: tuple[int, int] | None = None
        handle = self._lib.wv2_create(parent_hwnd, str(dll_path), str(self.user_data_dir), str(initial_url))
        if not handle:
            raise RuntimeError('创建内置 Edge WebView2 宿主实例失败。')
        self._handle = int(handle)
        self._schedule_poll()

    @staticmethod
    def _apply_clip_children(hwnd: int) -> None:
        """Ensure the Tk host HWND clips child WebView2 regions to prevent Win32 WM_ERASEBKGND flicker."""
        if not IS_WINDOWS or not hwnd:
            return
        try:
            user32 = ctypes.windll.user32
            GWL_STYLE = -16
            WS_CLIPCHILDREN = 0x02000000
            WS_CLIPSIBLINGS = 0x04000000
            getter = getattr(user32, 'GetWindowLongPtrW', user32.GetWindowLongW)
            setter = getattr(user32, 'SetWindowLongPtrW', user32.SetWindowLongW)
            getter.argtypes = [c_void_p, c_int]
            getter.restype = c_void_p
            setter.argtypes = [c_void_p, c_int, c_void_p]
            setter.restype = c_void_p
            style = int(getter(c_void_p(hwnd), GWL_STYLE) or 0)
            needed = WS_CLIPCHILDREN | WS_CLIPSIBLINGS
            if (style & needed) != needed:
                setter(c_void_p(hwnd), GWL_STYLE, c_void_p(style | needed))
        except Exception:
            pass

    @property
    def ready(self) -> bool:
        return self._ready and not self._destroyed and bool(self._handle)

    def _schedule_poll(self) -> None:
        if self._destroyed or not self._handle:
            return
        try:
            if not self.parent.winfo_exists():
                return
            self._poll_id = self.parent.after(50, self._poll_ready)
        except Exception:
            pass

    def _poll_ready(self) -> None:
        self._poll_id = None
        if self._destroyed or not self._handle:
            return
        st = self._lib.wv2_state(self._handle)
        if st == 1:
            self._ready = True
            self._lib.wv2_set_visible(self._handle, 1 if self._visible else 0)
            self._lib.wv2_resize(self._handle)
            if self._pending_scripts:
                scripts, self._pending_scripts = list(self._pending_scripts), []
                for script in scripts:
                    self._lib.wv2_exec_js(self._handle, script)
            if self._on_ready:
                try:
                    self._on_ready()
                except Exception:
                    pass
            return
        if st < 0:
            hr = self._lib.wv2_last_hr(self._handle) & 0xFFFFFFFF
            if self._on_error:
                try:
                    self._on_error(f'内置 Edge WebView2 初始化失败（HRESULT=0x{hr:08X}）。')
                except Exception:
                    pass
            return
        self._schedule_poll()

    def sync_bounds(self, *, force: bool = False) -> None:
        if self._destroyed or not self._handle:
            return
        try:
            size = (int(self.parent.winfo_width()), int(self.parent.winfo_height()))
        except Exception:
            size = None
        if not force and size is not None and size == self._last_size:
            return
        self._last_size = size
        self._lib.wv2_resize(self._handle)

    def notify_window_moved(self) -> None:
        if not self._destroyed and self._handle:
            self._lib.wv2_notify_moved(self._handle)

    def set_visible(self, visible: bool) -> None:
        self._visible = bool(visible)
        if not self._destroyed and self._handle:
            self._lib.wv2_set_visible(self._handle, 1 if self._visible else 0)

    def navigate(self, url: str) -> None:
        if not self._destroyed and self._handle:
            self._lib.wv2_navigate(self._handle, str(url))

    def execute_script(self, script: str) -> None:
        if self._destroyed or not self._handle:
            return
        if not self._ready:
            self._pending_scripts.append(script)
            return
        self._lib.wv2_exec_js(self._handle, str(script))

    def reload(self) -> None:
        if not self._destroyed and self._handle:
            self._lib.wv2_reload(self._handle)

    def go_back(self) -> None:
        if not self._destroyed and self._handle:
            self._lib.wv2_go_back(self._handle)

    def go_forward(self) -> None:
        if not self._destroyed and self._handle:
            self._lib.wv2_go_forward(self._handle)

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        self._ready = False
        if self._poll_id is not None:
            try:
                self.parent.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        handle, self._handle = self._handle, 0
        if handle and self._lib is not None:
            self._lib.wv2_destroy(handle)
