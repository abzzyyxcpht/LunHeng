"""Measure native Windows controls from a fresh extraction of a portable release.

Each DPI and font-size combination gets its own Tk process and desktop.
The JSON records geometry in physical pixels. Intentional scrolling is allowed.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


def probe(dpi, size, stress):
    import time
    import ctypes as C
    import ctypes.wintypes as W
    from tkinter import Tk, Toplevel, Canvas, ttk
    from prototype.desktop_app import Desktop, CASES
    from prototype.desktop_bridge import dispatch
    from prototype.desktop_settings_store import save_settings, load_settings
    from prototype.desktop_settings import open_settings
    from prototype.desktop_assistant import open_assistant

    runtime = Path(sys.executable).resolve().parent
    assert (
        Path(__import__('prototype.desktop_app', fromlist=['']).__file__)
        .resolve()
        .is_relative_to(runtime.parent / 'source')
    )
    user = C.windll.user32
    user.SetProcessDPIAware()
    user.CreateDesktopW.argtypes = [W.LPCWSTR, W.LPCWSTR, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
    user.CreateDesktopW.restype = W.HANDLE
    user.SetThreadDesktop.argtypes = [W.HANDLE]
    desk = user.CreateDesktopW('LunHengDpi' + str(os.getpid()), None, None, 0, 0x1FF, None)
    assert desk and user.SetThreadDesktop(desk)
    root = Tk()
    root.tk.call('tk', 'scaling', dpi / 72)
    log = {
        'dpi_requested': dpi,
        'font_pt': size,
        'stress': stress,
        'tcl_patch': str(root.tk.call('info', 'patchlevel')),
        'tk_dpi_actual': round(root.winfo_fpixels('1i'), 2),
        'views': {},
        'problems': [],
        'callbacks': [],
    }
    root.report_callback_exception = lambda cls, err, tb: log['callbacks'].append(repr(err))

    def descendants(top):
        for w in top.winfo_children():
            if isinstance(w, Toplevel):
                continue
            yield w
            yield from descendants(w)

    def flush(for_sec=0.09):
        end = time.monotonic() + for_sec
        while time.monotonic() < end:
            root.update()
            time.sleep(0.006)

    def pad_pair(w, value):
        ar = w.tk.splitlist(value) if value else ()
        px = [w.winfo_pixels(n) for n in ar]
        return (px[0] + (px[2] if len(px) > 2 else px[0])) if px else 0

    def bounds(w, top):
        width, height = w.winfo_width(), w.winfo_height()
        x, y = w.winfo_rootx() - top.winfo_rootx(), w.winfo_rooty() - top.winfo_rooty()
        return [x, y, width, height]

    def issue(view, label, reason, actual, need):
        log['problems'].append([view, label, reason, actual, need])

    def measure(view, top):
        flush()
        rows = []
        records = {'window': [top.winfo_width(), top.winfo_height()], 'buttons': rows, 'columns': []}
        log['views'][view] = records
        sty = ttk.Style(top)
        for w in descendants(top):
            if w.winfo_class() not in ('TButton', 'TMenubutton', 'TCheckbutton', 'Button'):
                continue
            text = str(w.cget('text')).strip()
            if not text:
                continue
            x, y, ww, hh = bounds(w, top)
            if not w.winfo_ismapped():
                if w.winfo_manager() and text not in ('当前稿件', '复核手册', '文献检索', '角色协作'):
                    issue(view, text, 'not_mapped', ww, 0)
                continue
            style = str(w.cget('style')) or w.winfo_class()
            font = sty.lookup(style, 'font') or 'TkDefaultFont'
            text_w = max(int(w.tk.call('font', 'measure', font, t)) for t in text.splitlines())
            text_h = int(w.tk.call('font', 'metrics', font, '-linespace'))
            center = hh // 2
            labelarea = [i for i in range(ww) if str(w.identify(i, center)).endswith('label')]
            available = len(labelarea) if labelarea else ww - pad_pair(w, sty.lookup(style, 'padding'))
            img = 0
            if 'image' in w.keys() and w.cget('image'):
                image = w.tk.splitlist(w.cget('image'))[0]
                if str(w.cget('compound')) in ('left', 'right'):
                    img = int(w.tk.call('image', 'width', image))
            available = max(0, available - img)
            rows.append([text, x, y, ww, hh, text_w, available])
            if available + 2 < text_w:
                issue(view, text, 'text_width', available, text_w)
            if hh + 1 < text_h:
                issue(view, text, 'font_height', hh, text_h)
            if x < -1 or x + ww > top.winfo_width() + 1:
                issue(view, text, 'outside_window_x', x + ww, top.winfo_width())
            parent = w.master
            scroll = False
            while parent is not top:
                if isinstance(parent, Canvas):
                    scroll = True
                    break
                parent = parent.master
            if not scroll and (y < -1 or y + hh > top.winfo_height() + 1):
                issue(view, text, 'outside_window_y', y + hh, top.winfo_height())
        records['evidence_buttons'] = []
        for w in descendants(top):
            if not w.winfo_name().startswith('source_pair_'):
                continue
            clip = []
            for child in w.winfo_children():
                if child.winfo_class() != 'Label':
                    continue
                value = str(child.cget('text'))
                f = child.cget('font')
                need = int(w.tk.call('font', 'measure', f, value))
                available = child.winfo_width()
                clip.append([value, need, available])
                if need > available + 2 and child.winfo_reqheight() > child.winfo_height() + 2:
                    issue(view, value, 'wrapped_label_height', child.winfo_height(), child.winfo_reqheight())
            records['evidence_buttons'].append([w.winfo_name(), bounds(w, top), clip])
        for w in descendants(top):
            if not isinstance(w, ttk.Treeview) or not w.winfo_ismapped():
                continue
            columns = w.tk.splitlist(w.cget('columns'))
            font = sty.lookup(str(w.cget('style')) or 'Treeview', 'font') or 'TkDefaultFont'
            if view == 'palette':
                for i in w.get_children()[:3]:
                    for k, txt in zip(columns, w.item(i)['values']):
                        box = w.bbox(i, k)
                        if box:
                            need = int(w.tk.call('font', 'measure', font, str(txt)))
                            records['columns'].append([str(txt), box[2], need])
                            if box[2] + 2 < need:
                                issue(view, str(txt), 'column_width', box[2], need)

    def use_in_scroll_area(app, name):
        """Bring the target into the real scroll viewport before invoking its command."""
        widget = next(w for w in descendants(root) if w.winfo_name() == name)
        canvas = app.scroll.canvas
        region = canvas.bbox('all')
        if region and region[3] > region[1] and widget.winfo_ismapped():
            top = canvas.canvasy(0) + widget.winfo_rooty() - canvas.winfo_rooty()
            centered = top + (widget.winfo_height() - canvas.winfo_height()) / 2
            canvas.yview_moveto(max(0, (centered - region[1]) / (region[3] - region[1])))
            flush(0.025)
        x = widget.winfo_rootx() - canvas.winfo_rootx()
        y = widget.winfo_rooty() - canvas.winfo_rooty()
        width, height = widget.winfo_width(), widget.winfo_height()
        visible = (
            widget.winfo_ismapped()
            and 0 <= x
            and x + width <= canvas.winfo_width() + 1
            and 0 <= y
            and y + height <= canvas.winfo_height() + 1
            and 'disabled' not in widget.state()
        )
        log.setdefault('scroll_reach', {})[name] = bool(visible)
        if visible:
            widget.invoke()
            flush()
        else:
            issue(
                'scroll_reach',
                name,
                'unreachable',
                [x, y, width, height],
                [canvas.winfo_width(), canvas.winfo_height()],
            )
        return visible

    with tempfile.TemporaryDirectory() as d:
        save_settings(d, {'font_size': size})
        app = Desktop(root, d)
        if stress:
            root.geometry('880x640')
        flush(0.25)
        measure('home', root)
        first = dispatch({'op': 'check', 'data_dir': d, 'path': str(CASES[0][2])})
        app.accept_session(first)
        measure('work_orders', root)
        app.open_commands()
        flush()
        p = app.command_palette
        results = next(w for w in descendants(p) if isinstance(w, ttk.Treeview))
        query = next(w for w in descendants(p) if isinstance(w, ttk.Entry))
        query.insert(0, '91.4')
        flush()
        assert results.get_children(), 'search result missing'
        measure('palette', p)
        p.grab_release()
        p.destroy()
        flush()
        s = open_settings(root, d, app.settings_changed)
        measure('settings_general', s.window)
        s.tree.selection_set('外观与字号')
        measure('settings_display', s.window)
        s.window.destroy()
        flush()
        chat = open_assistant(root, d)
        measure('assistant', chat.window)
        chat.window.destroy()
        flush()
        if use_in_scroll_area(app, 'next_anchor'):
            assert app.anchor == 1
        if use_in_scroll_area(app, 'previous_anchor'):
            assert app.anchor == 0
        use_in_scroll_area(app, 'save_evidence')
        if use_in_scroll_area(app, 'tab_report'):
            deadline = time.monotonic() + 15
            while app.pending and time.monotonic() < deadline:
                flush()
            assert app.view == 'report' and app.report_text
            measure('report', root)
        if not use_in_scroll_area(app, 'open_notebook'):
            app.open_notebook()
        flush()
        notebook = app._notebook_view
        measure('notebook', notebook.window)
        log['saved_clip_available'] = bool(notebook.data)
        notebook.window.destroy()
        flush()
        app.navigate('revision')
        flush()
        measure('revision', root)
        draft = '保留这里的作者回应。\n第二行。'
        app.reply_editor.insert('1.0', draft)
        keys = []
        for key in ('equal', 'minus', 'plus', 'minus', '0'):
            before = app.settings['font_size']
            # Each event is sent from the proper focused editor, through its widget,
            # class and Tk toplevel binding chain, not a direct call to Desktop.zoom.
            app.reply_editor.focus_force()
            flush(0.02)
            app.reply_editor.event_generate('<KeyPress>', keysym=key, state=5 if key == 'plus' else 4)
            flush(0.13)
            got = app.settings['font_size']
            want = (
                min(18, before + 1)
                if key in ('equal', 'plus')
                else max(9, before - 1)
                if key == 'minus'
                else 11
            )
            kept = app.reply_editor.get('1.0', 'end-1c') == draft
            persisted = load_settings(d)['font_size']
            keys.append([key, before, got, persisted, kept, got == want and got == persisted and kept])
        log['draft_and_shortcuts'] = keys
        root.destroy()
    return log


def verify(archive, output):
    archive = archive.resolve()
    with archive.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    matrix = [(96, 10, False), (96, 14, False), (120, 14, False), (144, 10, False), (144, 14, False), (144, 18, True)]
    with tempfile.TemporaryDirectory(prefix='LunHeng DPI ') as directory:
        app = Path(directory) / 'app'
        with zipfile.ZipFile(archive) as z:
            if z.testzip():
                raise ValueError('Portable ZIP failed CRC validation.')
            z.extractall(app)
        children = [item for item in app.iterdir() if item.is_dir()]
        if len(children) == 1 and not (app / 'runtime').exists():
            app = children[0]
        runtime = app / 'runtime'
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(('PYTHON', 'LUNHENG_', 'CONDA_', 'VIRTUAL_ENV'))
            and not k.endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN'))
        }
        env.update(
            TCL_LIBRARY=str(runtime / 'tcl/tcl8.6'),
            TK_LIBRARY=str(runtime / 'tcl/tk8.6'),
            LUNHENG_WORKSWARM_PYTHON=str(runtime / 'python.exe'),
            LOCALAPPDATA=str(Path(directory) / 'profile'),
        )

        def run_case(row):
            dpi, size, stress = row
            cmd = [
                str(runtime / 'python.exe'),
                '-B',
                '-X',
                'utf8',
                str(Path(__file__).resolve()),
                '--probe',
                str(dpi),
                str(size),
                str(int(stress)),
            ]
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding='utf-8', cwd=app, env=env, timeout=180
            )
            if proc.returncode:
                raise RuntimeError(f'DPI measurement {row} failed:\n' + proc.stderr[-1800:])
            return json.loads(proc.stdout)

        with ThreadPoolExecutor(max_workers=3) as pool:
            cases = list(pool.map(run_case, matrix))
    report = {
        'checked_utc': datetime.now(timezone.utc).isoformat(),
        'portable_sha256': digest,
        'bytes': archive.stat().st_size,
        'portable': archive.name,
        'runtime': 'Freshly extracted runtime/python.exe with bundled Tcl/Tk; separate Windows desktop process per DPI and font.',
        'measurement': 'Button tuple: label, x, y, width, height, text width, available label width in pixels; two-pixel tolerance. Vertical scrolling in main content is permitted. DPI emulated via tk scaling. Default startup geometry except last 880x640 stress.',
        'shortcut_tuple': 'keysym, initial font, resulting size, persisted size, unchanged draft, pass',
        'passed_regular': all(
            not c['problems'] and not c['callbacks'] and all(k[-1] for k in c['draft_and_shortcuts'])
            for c in cases
            if not c['stress']
        ),
        'passed_all_cases': all(
            not c['problems']
            and not c['callbacks']
            and c['saved_clip_available']
            and all(k[-1] for k in c['draft_and_shortcuts'])
            for c in cases
        ),
        'cases': cases,
    }
    output.write_text(json.dumps(report, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    for c in cases:
        print(c['dpi_requested'], c['font_pt'], c['stress'], c['problems'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--portable', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--probe', type=int, nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        dpi, size, stress = args.probe
        print(json.dumps(probe(dpi, size, bool(stress)), ensure_ascii=False))
    else:
        if not args.portable or not args.output:
            parser.error('--portable and --output are required')
        verify(args.portable, args.output)
