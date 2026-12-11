"""桌面真实源稿入口、来源显示和失败原子性。"""
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from prototype.desktop_bridge import dispatch


ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'prototype/data/real_sources/dev/2105-03011'


def widget_text(widget):
    values = []
    for child in widget.winfo_children():
        try:
            values.append(str(child.cget('text')))
        except (tk.TclError, AttributeError):
            pass
        values.extend(widget_text(child))
    return values


class DesktopRealSourceTests(unittest.TestCase):
    def test_desktop_case_runs_real_project_and_displays_sources(self):
        from prototype.desktop_app import Desktop

        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            try:
                app = Desktop(root, folder)
                app.check_case(4)
                deadline = time.monotonic() + 20
                while (not app.session or app.pending) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                self.assertIsNotNone(app.session)
                self.assertEqual(app.session['summary']['confirmed'], 1)
                finding = next(item for item in app.session['findings'] if item['id'].endswith('auditprobe'))
                self.assertTrue(any('lh_audit_probe.tex' in anchor['label']
                                    for anchor in finding['anchors']))
                self.assertTrue(any('lh_audit_probe.tex' in text for text in widget_text(app.body)))
            finally:
                deadline = time.monotonic() + 2
                while app.home.reading is not None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                root.update()
                root.destroy()

    def test_bad_project_does_not_create_a_session(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / 'bad.zip'
            bad.write_bytes(b'not-a-zip')
            with self.assertRaises(ValueError):
                dispatch({'op': 'check', 'path': str(bad), 'data_dir': folder})
            self.assertEqual(dispatch({'op': 'list', 'data_dir': folder})['sessions'], [])


if __name__ == '__main__':
    unittest.main()
