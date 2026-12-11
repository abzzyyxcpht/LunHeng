"""在独立进程中真实验收原生质量/证据窗口，避免多 Tk root 互相影响。"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from prototype.desktop_app import Desktop
from prototype.desktop_bridge import dispatch


def drain(root, app, seconds=2):
    deadline = time.monotonic() + seconds
    while app.home.reading is not None and time.monotonic() < deadline:
        root.update()
        time.sleep(.01)
    root.update()


def capture(root, path):
    if not path:
        return
    from PIL import ImageGrab
    root.deiconify()
    root.lift()
    root.attributes('-topmost', True)
    root.focus_force()
    root.update()
    time.sleep(.25)
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(root.winfo_id(), ctypes.byref(rect)):
            raise RuntimeError('GetWindowRect failed')
        bbox = (rect.left, rect.top, rect.right, rect.bottom)
    else:
        left, top = root.winfo_rootx(), root.winfo_rooty()
        bbox = (left, top, left + root.winfo_width(), top + root.winfo_height())
    image = ImageGrab.grab(bbox=bbox, all_screens=True)
    root.attributes('-topmost', False)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def main():
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='lunheng-quality-') as folder:
        session = dispatch({'op': 'check', 'data_dir': folder,
                            'path': str(ROOT / 'prototype/data/sample.json')})
        root = tk.Tk()
        try:
            root.geometry('1100x760')
            app = Desktop(root, data_dir=folder)
            app.session = dispatch({'op': 'open', 'data_dir': folder, 'id': session['id']})
            app.paint()
            view = app.open_quality()
            drain(root, app)
            assert view.data['insights']['coverage']['executed_roles'] == 5
            assert len(view.data['insights']['submission_checklist']) == 7
            stats = view.body.nametowidget('quality_stats')
            assert stats.winfo_reqwidth() <= view.scroller.canvas.winfo_width(), (stats.winfo_reqwidth(), view.scroller.canvas.winfo_width())
            assert view.toolbar.winfo_reqwidth() <= root.winfo_width(), (view.toolbar.winfo_reqwidth(), root.winfo_width())
            geometry = {'root': [root.winfo_rootx(), root.winfo_width()],
                        'canvas': [view.scroller.canvas.winfo_rootx(), view.scroller.canvas.winfo_width()],
                        'stats': [stats.winfo_rootx(), stats.winfo_width(), stats.winfo_reqwidth()],
                        'rows': [[row.winfo_rootx(), row.winfo_width()] for row in stats.winfo_children()],
                        'cards': [[card.winfo_rootx(), card.winfo_width()] for row in stats.winfo_children() for card in row.winfo_children()]}
            capture(root, args.output / 'desktop-quality.png' if args.output else None)
            view.show('chain')
            root.update()
            assert any(child.winfo_name().startswith('chain_node_') for child in view.body.winfo_children())
            capture(root, args.output / 'desktop-evidence-chain.png' if args.output else None)
            view.locate('finding:data.leakage')
            root.update()
            assert app.view == 'review'
            assert app.session['findings'][app.finding]['id'] == 'data.leakage'
            drain(root, app)
            assistant = app.open_assistant()
            revised = dispatch({'op': 'recheck', 'data_dir': folder, 'id': session['id'],
                                'path': str(ROOT / 'prototype/data/sample_revision.json'), 'response': '已修订'})
            app.accept_session(revised)
            root.update()
            assert assistant.session_id == revised['id'], (assistant.session_id, revised['id'], [(c.winfo_name(), hasattr(c, 'assistant_view')) for c in root.winfo_children()])
            assert assistant.session_title.endswith('v2')
            print(json.dumps({'checks': 9, 'quality_roles': 5, 'checklist': 7,
                              'returned_finding': 'data.leakage', 'provider_calls': 0,
                              'geometry': geometry}))
        finally:
            try:
                if 'app' in locals():
                    drain(root, app)
                root.destroy()
            except tk.TclError:
                pass


if __name__ == '__main__':
    main()
