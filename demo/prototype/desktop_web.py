"""Loopback research studio owned by the native desktop instance."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
import time
import webbrowser


SOURCE = Path(__file__).resolve().parents[1]
RUNTIME = SOURCE.parent / 'runtime'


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
    from prototype.server import create_server
    server = create_server(0, 'offline-rules', host='127.0.0.1', db_path=profile / 'sessions.sqlite3')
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
    def __init__(self, app):
        self.app = app
        self.process = None
        self.url = ''

    def open(self):
        if self.process is not None and self.process.poll() is None:
            if self.url:
                self.open_browser()
            return
        from .desktop_settings_store import data_folder
        profile = data_folder(self.app.data_dir)
        profile.mkdir(parents=True, exist_ok=True)
        embedded = (RUNTIME / 'portable-runtime.json').is_file()
        interpreter = RUNTIME / 'python.exe' if embedded else sys.executable
        self.url = ''
        try:
            process = subprocess.Popen(
                [str(interpreter), '-B', '-X', 'utf8', '-m', 'prototype.desktop_web', str(profile)],
                cwd=profile if embedded else SOURCE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError:
            self.app.status.set('工作室启动失败，请检查是否已完整解压运行环境。')
            return
        self.process = process
        self.app.status.set('正在打开本机研究工作室…')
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
                self.open_browser()
            else:
                self.close()
                self.app.status.set('工作室未能启动，请检查解压文件与本机数据目录后重试。')
        self.app.root.after(75, poll)

    def open_browser(self):
        try:
            opened = webbrowser.open_new_tab(self.url)
        except (webbrowser.Error, OSError):
            opened = False
        self.app.status.set(('研究工作室  ' if opened else '请在浏览器打开  ') + self.url +
                            '   ·   关闭桌面窗口将停止本机工作室')

    def close(self):
        process, self.process, self.url = self.process, None, ''
        if process is not None and process.stdin:
            process.stdin.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('profile', type=Path)
    serve(parser.parse_args().profile)
