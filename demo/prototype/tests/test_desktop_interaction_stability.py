"""Native controls must preserve stable content during repeated interactions."""
import gc
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from prototype.desktop_app import Desktop
from prototype import desktop_app as desktop_module
from prototype.desktop_commands import open_finding
from prototype.desktop_notebook import Notebook


def visible_text(widget):
    values = []
    for child in widget.winfo_children():
        try:
            values.append(str(child.cget('text')))
        except (tk.TclError, AttributeError):
            pass
        values.extend(visible_text(child))
    return values


@unittest.skipUnless(sys.platform == 'win32', '原生 Tk 窗口验收在 Windows 上执行')
class DesktopInteractionStabilityTests(unittest.TestCase):
    def test_native_interactions_remain_stable_in_one_window(self):
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            app = Desktop(root, folder)
            try:
                app.check_case(0)
                deadline = time.monotonic() + 15
                while (not app.session or app.pending) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                self.assertIsNotNone(app.session)
                root.update()

                with self.subTest('same-state actions do not repaint'):
                    with patch.object(app, 'paint', wraps=app.paint) as paint:
                        app.navigate('review')
                        app.select(app.finding)
                        app.filter_by(app.filter)
                        self.assertEqual(paint.call_count, 0)

                with self.subTest('anchor and finding changes preserve document and evidence panel'):
                    content = app.content
                    evidence = app.evidence_panel.winfo_children()[0]

                    def all_source_text(widget):
                        return ([widget] if widget.winfo_name() == 'source_text' else []) + [
                            match for child in widget.winfo_children() for match in all_source_text(child)]

                    before_viewers = all_source_text(evidence)
                    self.assertEqual(len(before_viewers), 1)
                    other = next(index for index in range(len(app.session['findings']))
                                 if index != app.finding)
                    with patch.object(app, 'paint', wraps=app.paint) as paint:
                        app.change_anchor(1)
                        self.assertIs(app.evidence_panel.winfo_children()[0], evidence)
                        self.assertEqual(set(all_source_text(evidence)), set(before_viewers))
                        root.update()
                        visible = [widget for widget in before_viewers if widget.winfo_ismapped()]
                        self.assertEqual(len(visible), 1)
                        self.assertIn('92.4', visible[0].get('1.0', 'end-1c'))
                        app.change_anchor(-1)
                        root.update()
                        self.assertEqual(set(all_source_text(evidence)), set(before_viewers))
                        app.select(other)
                        self.assertEqual(paint.call_count, 0)
                    self.assertIs(app.content, content)
                    self.assertTrue(content.winfo_exists())

                with self.subTest('anchor change reuses application chrome'):
                    with patch.object(app.home, 'chrome', wraps=app.home.chrome) as chrome:
                        app.change_anchor(1)
                        self.assertEqual(chrome.call_count, 0)

                with self.subTest('native redraw is suspended and flushed as one frame'):
                    with patch.object(desktop_module, 'SendMessageW', create=True) as send, \
                            patch.object(desktop_module, 'RedrawWindow', create=True) as redraw:
                        app.change_anchor(1)
                    self.assertEqual(send.call_args_list[0].args[1:3], (0x000B, 0))
                    self.assertEqual(send.call_args_list[-1].args[1:3], (0x000B, 1))
                    self.assertEqual(redraw.call_count, 1)
                    self.assertTrue(redraw.call_args.args[3] & 0x0004)

                with self.subTest('destroyed completion receipt cancels hide'):
                    app.notify()
                    app.receipt.destroy()
                    callbacks = [str(root.tk.call('after', 'info', ident))
                                 for ident in root.tk.call('after', 'info')]
                    self.assertFalse(any('hide' in callback for callback in callbacks), callbacks)

                with self.subTest('same case selection does not rebuild shelf'):
                    app.new_review()
                    root.update()
                    shelf = app.home.shelf
                    with patch.object(shelf, 'redraw', wraps=shelf.redraw) as redraw:
                        app.home.select(app.case)
                        self.assertEqual(redraw.call_count, 0)
                    app.back_current()

                with self.subTest('opening a manuscript refreshes the current review route'):
                    with patch.object(desktop_module.filedialog, 'askopenfilename',
                                      return_value=str(desktop_module.DRAFT)):
                        app.open_manuscript()
                    self.assertTrue(app.new_form)
                    self.assertIn('开始本机核查', visible_text(app.content))
                    other_file = str(desktop_module.CASES[1][2])
                    with patch.object(desktop_module.filedialog, 'askopenfilename',
                                      return_value=other_file):
                        app.open_manuscript()
                    self.assertEqual(app.new_material, other_file)
                    self.assertIn('latex_showcase.tex', visible_text(app.content))

                with self.subTest('command palette finding changes visible evidence'):
                    app.back_current()
                    other = next(index for index in range(len(app.session['findings']))
                                 if index != app.finding)
                    open_finding(app, other)
                    expected = app.session['findings'][other]['title']
                    self.assertIn(expected, visible_text(app.evidence_panel))
                    app.change_anchor(1)
                    previous_panel = app.evidence_panel.winfo_children()[0]
                    open_finding(app, app.finding)
                    self.assertEqual(app.anchor, 0)
                    self.assertIsNot(app.evidence_panel.winfo_children()[0], previous_panel)
                    with patch.object(app, 'paint', wraps=app.paint) as paint:
                        app.navigate('review')
                        self.assertEqual(paint.call_count, 0)

                with self.subTest('quality finding changes visible evidence'):
                    view = app.open_quality()
                    view.locate('finding:statistics.accuracy')
                    expected = next(item['title'] for item in app.session['findings']
                                    if item['id'] == 'statistics.accuracy')
                    self.assertIn(expected, visible_text(app.evidence_panel))

                with self.subTest('task index restores the list instead of leaving task detail'):
                    app.task = {'run_id': 'native-test-task', 'title': '测试任务',
                                'status': 'completed', 'summary': {}, 'events': []}
                    app.view = 'tasks'
                    app.paint()
                    self.assertTrue(any('native-test-task' in value for value in visible_text(app.content)))
                    app.task_index()
                    deadline = time.monotonic() + 5
                    while app.pending and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    self.assertIsNone(app.task)
                    self.assertFalse(any('native-test-task' in value for value in visible_text(app.content)))

                with self.subTest('real navigation keeps previous content until replacement is ready'):
                    root.deiconify()
                    root.update()
                    previous = app.content
                    observed = {}
                    original = app.revision_view

                    def inspect():
                        observed['exists'] = previous.winfo_exists()
                        observed['mapped'] = bool(previous.winfo_ismapped()) if observed['exists'] else False
                        original()

                    with patch.object(app, 'revision_view', side_effect=inspect):
                        app.navigate('revision')
                    self.assertEqual(observed, {'exists': 1, 'mapped': True})

                with self.subTest('new content is visible before previous is destroyed'):
                    app.navigate('review')
                    previous = app.content
                    original_destroy = previous.destroy
                    observed = {}

                    def destroy_previous():
                        observed['new_mapped'] = bool(app.content.winfo_ismapped())
                        original_destroy()

                    with patch.object(previous, 'destroy', side_effect=destroy_previous):
                        app.navigate('revision')
                    self.assertTrue(observed['new_mapped'])

                with self.subTest('leaving revision cancels pending history callback'):
                    app.navigate('review')
                    callbacks = [str(root.tk.call('after', 'info', ident))
                                 for ident in root.tk.call('after', 'info')]
                    self.assertFalse(any('display' in callback for callback in callbacks), callbacks)

                with self.subTest('render failure restores navigation and author response'):
                    app.reply = '尚未提交的作者说明'
                    app.navigate('revision')
                    previous = app.content
                    editor = app.reply_editor
                    previous_view = app.view
                    previous_scroll = app.scroll.canvas.yview()
                    with patch.object(app, 'revision_view', side_effect=RuntimeError('render failed')):
                        with self.assertRaisesRegex(RuntimeError, 'render failed'):
                            app.navigate('revision', force=True)
                    self.assertIs(app.content, previous)
                    self.assertIs(app.reply_editor, editor)
                    self.assertEqual(app.view, previous_view)
                    self.assertEqual(app.scroll.canvas.yview(), previous_scroll)
                    self.assertEqual(editor.get('1.0', 'end-1c'), '尚未提交的作者说明')
                    app.navigate('revision')
                    self.assertIn('提交修订材料', visible_text(app.content))

                with self.subTest('render failure restores reply ownership across routes'):
                    app.reply = '跨路由草稿'
                    app.navigate('revision')
                    editor = app.reply_editor
                    editor.delete('1.0', 'end')
                    editor.insert('1.0', '跨路由草稿')
                    app.view = 'tasks'
                    with patch.object(app, 'response_input', side_effect=RuntimeError('owner failed')):
                        with self.assertRaisesRegex(RuntimeError, 'owner failed'):
                            app.navigate('revision', force=True)
                    self.assertEqual(app.view, 'tasks')
                    self.assertEqual(app.reply_owner, 'revision')
                    self.assertIs(app.reply_editor, editor)
                    app.capture()
                    self.assertEqual(app.reply, '跨路由草稿',
                                     (app.reply, app.reply_owner, app.reply_editor.get('1.0', 'end-1c')))

                with self.subTest('selection focus does not call destroyed widget command'):
                    errors = []
                    root.report_callback_exception = lambda exc, value, tb: errors.append(str(value))
                    app.navigate('review')
                    other = next(index for index in range(len(app.session['findings']))
                                 if index != app.finding)
                    app.select(other)
                    app.navigate('revision')
                    root.update()
                    self.assertEqual(errors, [])

                with self.subTest('notebook append refreshes the existing revision editor'):
                    notebook = Notebook(folder)
                    clip = notebook.save(app.session['id'], app.session['findings'][0]['id'], 0)
                    view = app.open_notebook()
                    row = next(item for item in view.store.items() if item['id'] == clip)
                    app.navigate('revision')
                    with patch.object(view, 'selected', return_value=[row]):
                        view.append()
                    self.assertIn('91.4', app.reply_editor.get('1.0', 'end-1c'))

                with self.subTest('revision history refreshes after a new version'):
                    app.navigate('revision')
                    deadline = time.monotonic() + 5
                    while getattr(app, '_version_series', None) is None and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.02)
                    app.set_path('rev_path', str(desktop_module.CASES[0][4]))
                    app.reply = '已按表格更正摘要准确率。'
                    app.submit_revision()
                    deadline = time.monotonic() + 15
                    while app.pending and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    app.navigate('revision')
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        root.update()
                        text = ' '.join(visible_text(app.content))
                        if 'v2' in text:
                            break
                        time.sleep(.02)
                    self.assertIn('v2', ' '.join(visible_text(app.content)))

                with self.subTest('revision history cache cannot reuse an older version'):
                    app._version_series = (app.session['id'], [(1, '初审', {})])
                    app.revision_view()
                    self.assertNotIn('v1 初审', ' '.join(visible_text(app.content)))

                with self.subTest('deleting history refreshes the visible list'):
                    app.navigate('history')
                    deadline = time.monotonic() + 5
                    while app.pending and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    row = app.history[0]
                    remaining = len(app.history) - 1
                    with patch.object(desktop_module.messagebox, 'askyesno', return_value=True):
                        app.delete_saved(row)
                    deadline = time.monotonic() + 5
                    while app.pending and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    self.assertEqual(len(app.history), remaining)
                    self.assertNotIn(row['id'], [item['id'] for item in app.history])

                with self.subTest('close cancels scheduled callbacks'):
                    app.notify()
                    app.home.icons.clear()
                    app.seal = app.balance = app.balance_small = None
                    app.query = app.status = None
                    gc.collect()
                    with patch.object(root, 'after_cancel', wraps=root.after_cancel) as cancel:
                        app.close()
                        root = None
                    self.assertTrue(cancel.call_count)
                    app = None
                    gc.collect()
            finally:
                if root is None:
                    app = None
                    gc.collect()
                if root is not None:
                    for ident in root.tk.call('after', 'info'):
                        root.after_cancel(ident)
                    app.home.icons.clear()
                    app.seal = app.balance = app.balance_small = None
                    app.query = app.status = None
                    root.update()
                    app = None
                    gc.collect()
                    root.destroy()


if __name__ == '__main__':
    unittest.main()
