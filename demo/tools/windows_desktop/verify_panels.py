"""Check installed desktop settings and an offline assistant reply in the shipped interpreter."""
import json
import ctypes
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import ttk

from prototype.desktop_assistant import open_assistant
from prototype.desktop_app import Desktop
from prototype.desktop_settings_store import save_settings


def main():
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.tk.call('tk','scaling',2.0)
    data = Path(sys.argv[1])
    try:
        def walk(parent):
            for w in parent.winfo_children():
                yield w
                yield from walk(w)
        def find(name):
            return next(w for w in walk(root) if w.winfo_name() == name)
        def horizontal_fit(widget, host):
            left = widget.winfo_rootx()-host.winfo_rootx()
            assert widget.winfo_viewable() and left >= 0 and left+widget.winfo_width() <= host.winfo_width(), str(widget)
        save_settings(data, {'font_size':18})
        app = Desktop(root, data)
        root.geometry('880x640+20+20')
        root.update()
        assert root.winfo_width() == 880 and app.settings['font_size'] == 18
        formats = ('case_latex','case_csv','case_json','case_word')
        for name in formats:
            selector = find(name)
            horizontal_fit(selector,root)
            selector.event_generate('<Enter>')
            root.update()
            horizontal_fit(find(name.replace('case_', 'case_run_')),root)
            selector.invoke()
            root.update()
        find('sample').invoke()
        deadline = time.monotonic()+12
        while not app.session and time.monotonic()<deadline:
            root.update()
            time.sleep(.04)
        assert app.session and app.session['summary']['confirmed']==1
        for idx in (0,1):
            cards = [w for w in walk(root) if w.winfo_name().startswith('source_pair_')]
            assert len(cards) == 2 and cards[idx].winfo_viewable()
            horizontal_fit(cards[idx],root)
            number = int(cards[idx].winfo_name().rsplit('_',1)[1])
            cards[idx].event_generate('<Button-1>',x=5,y=5)
            root.update()
            assert app.anchor == number
        find('search_commands').invoke()
        root.update()
        find('query').insert(0,'工作区设置')
        root.update()
        execute = find('execute')
        palette = execute.winfo_toplevel()
        offset = execute.winfo_rooty()-palette.winfo_rooty()
        assert execute.winfo_viewable() and 0 <= offset <= palette.winfo_height()-execute.winfo_height()
        execute.invoke()
        root.update()
        assert not [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)], '设置不应再开新窗口'
        panel = next(w for w in root.winfo_children() if isinstance(w, tk.Frame) and w.winfo_name() == 'sheet_settings')
        tree = next(w for w in walk(panel) if isinstance(w, ttk.Treeview))
        tree.selection_set('外观与字号')
        root.update()
        assert any(w.cget('text') == '外观与字号' for w in walk(panel) if isinstance(w, ttk.Label))
        panel.destroy()
        root.update()
        assistant = open_assistant(root, data)
        assistant.fill('/摘要')
        assistant.send_btn.invoke()
        root.update()
        reply = assistant.readout.get('1.0', 'end-1c')
        assert assistant.ident and 'XNet' in reply and '已确认 1 项' in reply
        print(json.dumps({'sample_buttons':formats, 'source_pair_buttons':2, 'command_execute_visible_at_150pct':True,
                          'viewport_width':880, 'viewport_height':640, 'font_size_points':18,
                          'settings': '外观与字号', 'assistant': '本地摘要', 'persisted_chat': True},
                         ensure_ascii=False))
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
