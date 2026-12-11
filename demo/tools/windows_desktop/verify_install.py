"""Exercise both Windows distributions in isolated directories on a Windows desktop."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import winreg
import zipfile

import win32con
import win32gui
import win32process
from win32com.client import Dispatch


KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\LunHeng.Desktop'
TITLE = '论衡 LunHeng · 科研稿件核查'
INSTALLER = '论衡安装程序.exe'
PORTABLE = '论衡-Windows-x64-免安装.zip'


def require(test, msg):
    if not test:
        raise RuntimeError(msg)


def installed():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return Path(winreg.QueryValueEx(key, 'InstallLocation')[0])
    except FileNotFoundError:
        return None


def sha(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def bridge(app, db, op, env, **fields):
    query = json.dumps({'op': op, 'data_dir': str(db), **fields}, ensure_ascii=False).encode()
    reply = subprocess.run([str(app / 'runtime/python.exe'), '-B', '-X', 'utf8', '-m', 'prototype.desktop_bridge'],
                           cwd=db.parent, env=env, input=query, capture_output=True, timeout=60, check=True)
    result = json.loads(reply.stdout)
    require(result.get('ok'), result)
    return result['result']


def gui_sample(app, db):
    # No machine-wide Python installation, Tcl library, or existing session store may be used.
    env = dict(os.environ, PATH=os.path.join(os.environ['WINDIR'], 'System32'),
               TCL_LIBRARY='Z:/not-present', TK_LIBRARY='Z:/not-present', LOCALAPPDATA=str(db.parent / 'profile'))
    exe = app / '论衡.exe'
    process = subprocess.Popen([str(exe), '--sample', '--data-dir', str(db)], env=env, cwd=db.parent)
    window = []
    def match(hwnd, _):
        if (win32process.GetWindowThreadProcessId(hwnd)[1] == process.pid and
                win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == TITLE):
            window.append(hwnd)
    try:
        start = time.monotonic()
        saved = []
        while time.monotonic() - start < 40:
            require(process.poll() is None, 'Native process exited before the sample completed')
            if not window:
                win32gui.EnumWindows(match, None)
            if window and (db / 'sessions.sqlite3').is_file():
                try:
                    saved = bridge(app, db, 'list', env)['sessions']
                except (ValueError, sqlite3.Error):
                    saved = []
                if saved:
                    break
            time.sleep(.2)
        require(window and saved, 'Could not find the native Word session and its top-level window')
        current = bridge(app, db, 'open', env, id=saved[0]['id'])
        require(current['summary']['confirmed'] == 1 and current['summary']['unverified'] == 3, current)
        window_class = win32gui.GetClassName(window[0])
        win32gui.PostMessage(window[0], win32con.WM_CLOSE, 0, 0)
        require(process.wait(timeout=15) == 0, 'Native app failed to close normally')
        penv = dict(env, TCL_LIBRARY=str(app / 'runtime/tcl/tcl8.6'), TK_LIBRARY=str(app / 'runtime/tcl/tk8.6'))
        panels = subprocess.run([str(app / 'runtime/python.exe'), '-B', '-X', 'utf8',
                                 str(Path(__file__).with_name('verify_panels.py').resolve()), str(db)],
                                env=penv, cwd=db.parent, capture_output=True, check=True, timeout=25)
        return {'title': TITLE, 'window_class': window_class, 'confirmed': 1, 'unverified': 3,
                'panels': json.loads(panels.stdout)}
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def install_with_wizard(setup, target):
    proc = subprocess.Popen(f'"{setup}" /D={target}')
    pages = []
    deadline = time.monotonic() + 150
    try:
        while time.monotonic() < deadline and proc.poll() is None:
            dialogs = []
            def collect(hwnd, _):
                if (win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
                        and win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == '#32770'):
                    dialogs.append(hwnd)
            win32gui.EnumWindows(collect, None)
            for dialog in dialogs:
                controls = []
                def child(hwnd, _):
                    if win32gui.IsWindowVisible(hwnd):
                        caption = ctypes.create_unicode_buffer(2048)
                        ctypes.windll.user32.SendMessageW(hwnd, win32con.WM_GETTEXT, 2048, ctypes.byref(caption))
                        controls.append((hwnd, win32gui.GetClassName(hwnd), caption.value))
                win32gui.EnumChildWindows(dialog, child, None)
                captions = [text for _, _, text in controls]
                next_buttons = [h for h, typ, _ in controls if typ == 'Button' and win32gui.GetDlgCtrlID(h) == 1]
                if not next_buttons or not win32gui.IsWindowEnabled(next_buttons[0]):
                    continue
                if not pages and any('安装论衡桌面工作台' in s for s in captions):
                    pages.append('中文欢迎页')
                elif pages == ['中文欢迎页'] and any(str(target) == s for s in captions):
                    pages.append('安装目录')
                elif pages == ['中文欢迎页', '安装目录']:
                    launch = [h for h, typ, caption in controls if typ == 'Button' and '打开论衡工作台' in caption]
                    if not launch:
                        continue
                    if win32gui.SendMessage(launch[0], win32con.BM_GETCHECK, 0, 0):
                        win32gui.SendMessage(launch[0], win32con.BM_CLICK, 0, 0)
                    pages.append('安装完成')
                else:
                    continue
                win32gui.PostMessage(next_buttons[0], win32con.BM_CLICK, 0, 0)
            time.sleep(.15)
        require(proc.poll() == 0 and len(pages) == 3, 'Wizard did not finish: ' + repr(pages))
        return pages
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def run(out):
    shell = Dispatch('WScript.Shell')
    desktop = Path(shell.SpecialFolders('Desktop'))
    programs = Path(shell.SpecialFolders('Programs'))
    shortcuts = {desktop / '论衡工作台.lnk': '论衡.exe', programs / '论衡工作台/论衡.lnk': '论衡.exe',
                 programs / '论衡工作台/卸载论衡.lnk': '卸载论衡.exe'}
    require(installed() is None and not any(p.exists() for p in shortcuts)
            and not (programs / '论衡工作台').exists(), 'Existing user installation or shortcuts; use a clean user profile.')
    record = {'artifacts': {n: {'bytes': (out / n).stat().st_size, 'sha256': sha(out / n)} for n in (PORTABLE, INSTALLER)}}
    with tempfile.TemporaryDirectory(prefix='论衡 安装验收 ') as folder:
        temp = Path(folder)
        portable, target, user_data = temp / '免安装', temp / '应用目录', temp / '安装会话'
        with zipfile.ZipFile(out / PORTABLE) as bundle:
            require(bundle.testzip() is None, 'Portable ZIP has damaged files')
            bundle.extractall(portable)
        # 发行包可能带一层顶层目录（如 LunHeng-Portable/），解压后自动下探到应用根。
        children = [item for item in portable.iterdir() if item.is_dir()]
        if len(children) == 1 and not (portable / 'source').exists():
            portable = children[0]
        source = portable / 'source'
        repository = Path(__file__).resolve().parents[2]
        source_paths = sorted(p.relative_to(source) for p in source.rglob('*') if p.is_file())
        differences = [str(p) for p in source_paths
                       if not (repository / p).is_file() or (repository / p).read_bytes() != (source / p).read_bytes()]
        require(not differences, 'Portable source differs from the working release: ' + ', '.join(differences))
        record['source_files_compared_with_workspace'] = len(source_paths)
        record['third_party_sha256'] = sha(source / 'THIRD_PARTY.md')
        interface = sorted((source / 'prototype').glob('desktop*.py'))
        interface += sorted((source / 'prototype/data').glob('desktop*.png'))
        record['desktop_source_sha256'] = {p.relative_to(source).as_posix(): sha(p) for p in interface}
        record['portable'] = gui_sample(portable, temp / '免安装会话')
        # NSIS treats /D as the complete unquoted suffix of its command line, including any spaces.
        command = f'"{out / INSTALLER}" /S /D={target}'
        target.mkdir()
        foreign = target / '已存在的稿件.txt'
        foreign.write_text('保留', encoding='utf-8')
        refused = subprocess.run(command, timeout=60)
        require(refused.returncode != 0 and foreign.read_text(encoding='utf-8') == '保留'
                and installed() is None and list(target.iterdir()) == [foreign], 'Installer wrote to occupied target')
        foreign.unlink()
        try:
            record['installer_pages'] = install_with_wizard(out / INSTALLER, target)
            require(installed() == target, 'Missing uninstall registration')
            for shortcut, filename in shortcuts.items():
                require(shortcut.is_file() and Path(shell.CreateShortcut(str(shortcut)).TargetPath) == target / filename,
                        'Shortcut target mismatch: ' + str(shortcut))
            files = [f.relative_to(portable) for f in portable.rglob('*') if f.is_file()]
            require(all((target / p).is_file() and sha(target / p) == sha(portable / p) for p in files),
                    'Installed payload differs from the portable ZIP')
            record['installed'] = gui_sample(target, user_data)
            keep = target / 'source/我的稿件.txt'
            keep.write_text('留存', encoding='utf-8')
            database = user_data / 'sessions.sqlite3'
            database_sha = sha(database)
        finally:
            if installed() == target and (target / '卸载论衡.exe').is_file():
                # _?= waits for the real uninstaller instead of the default temporary relaunch.
                subprocess.run(f'"{target / "卸载论衡.exe"}" /S _?={target}', check=True, timeout=180)
        require(installed() is None and not any(p.exists() for p in shortcuts), 'Uninstall did not remove registration')
        require(not (target / '论衡.exe').exists() and not (target / 'runtime').exists(),
                'Uninstall left application payload behind')
        require(keep.read_text(encoding='utf-8') == '留存' and sha(database) == database_sha,
                'Uninstall altered the user manuscript or session database')
        record.update({'installed_files_verified': len(files), 'shortcuts_verified': len(shortcuts),
                       'occupied_target_refused': True, 'uninstalled': True,
                       'user_manuscript_and_database_preserved': True})
    (out / 'windows-validation.json').write_text(json.dumps(record, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(record, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    run(parser.parse_args().out.resolve())
