"""Exercise the native command palette, theme controls and assistant conversation tools."""
import argparse
import ctypes
import json
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

if not sys.flags.isolated and not (Path(sys.executable).parent/'portable-runtime.json').is_file():
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from prototype.desktop_app import Desktop
from prototype.desktop_assistant import open_assistant
from prototype.desktop_settings import open_settings
from prototype.desktop_settings_store import load_settings


def destroy_root(root):
    """Tk 根窗口只允许清理一次；不得掩盖更早的操作异常。"""
    try:
        root.destroy()
    except tk.TclError as exc:
        if 'application has been destroyed' not in str(exc):
            raise


def children(widget):
    for item in widget.winfo_children():
        yield item
        yield from children(item)


def settle(root,condition,seconds=12):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update()
        if condition():
            return
        time.sleep(.03)
    raise RuntimeError('Native operation timed out')


def capture(widget,dest):
    from PIL import ImageGrab
    widget.lift()
    widget.update()
    hwnd=ctypes.windll.user32.GetParent(widget.winfo_id()) or widget.winfo_id()
    image=ImageGrab.grab(window=hwnd)
    if min(image.size)<120 or image.convert('L').getextrema()[1]-image.convert('L').getextrema()[0]<80:
        raise ValueError('Empty native window capture')
    image.save(dest)


def verify(data,shots):
    root=tk.Tk()
    errors=[]
    root.report_callback_exception=lambda exc,value,tb:errors.append(str(value))
    try:
        work=Desktop(root,data)
        work.check_case(0)
        settle(root,lambda:work.session is not None and not work.pending)
        work.open_commands()
        root.update()
        pal=work.command_palette
        find=lambda name:next(w for w in children(pal) if w.winfo_name()==name)
        entry=find('query');results=find('results')
        entry.insert(0,'no-match-000')
        assert not results.get_children() and find('execute').instate(['disabled'])
        entry.delete(0,'end');entry.insert(0,'91.4')
        assert results.get_children()
        assert all(results.item(row,'values')[1]=='定位工单' for row in results.get_children())
        root.update()
        button=find('execute')
        assert button.winfo_viewable() and button.winfo_rooty()+button.winfo_height()<=pal.winfo_rooty()+pal.winfo_height()
        if shots:capture(pal,shots/'操作搜索.png')
        find('execute').invoke()
        root.update()
        assert work.view=='review' and not work.new_form
        assert any('91.4' in str(anchor) for anchor in work.session['findings'][work.finding]['anchors'])
        settings=open_settings(root,data,work.settings_changed)
        settings.jump('外观与字号')
        root.update()
        if shots:capture(settings.window,shots/'设置外观.png')
        dark=next(w for w in children(settings.body) if hasattr(w,'invoke') and w.cget('text')=='深色')
        dark.invoke()
        root.update()
        assert load_settings(data)['theme']=='dark'
        paper=next(w for w in children(settings.body) if hasattr(w,'invoke') and w.cget('text')=='纸色')
        paper.invoke()
        root.update()
        settings.window.destroy()
        chat=open_assistant(root,data)
        chat.new()
        root.update()
        if shots:capture(chat.window,shots/'智能助手.png')
        chat.fill('请核对这项数据。')
        tool=next(w for w in children(chat.starters) if hasattr(w,'invoke') and w.cget('text')=='当前稿件')
        tool.invoke();root.update()
        assert '已确认 1 项' in chat.readout.get('1.0','end') and chat.entry.get('1.0','end-1c')=='请核对这项数据。'
        pos=chat.readout.search('已确认 1 项','1.0')
        chat.readout.tag_add('sel',pos,f"{pos}+{len('已确认 1 项')}c")
        chat.quote_btn.invoke()
        assert '> 已确认 1 项' in chat.entry.get('1.0','end-1c') and chat.entry.get('1.0','end-1c').startswith('请核对')
        report=Path(data)/'对话.md'
        with patch('prototype.desktop_assistant.filedialog.asksaveasfilename',return_value=str(report)):
            chat.export_btn.invoke()
        assert '已确认 1 项' in report.read_text(encoding='utf-8')
        work.check_case(4)
        settle(root,lambda:work.session is not None and not work.pending)
        assert work.session['summary']['confirmed'] == 1
        work.set_path('rev_path', str(work.home.cases[4][4]))
        work.reply = '稳定性验收：修复真实工程中的合成探针。'
        work.submit_revision()
        settle(root,lambda:work.session['summary']['resolved'] == 1 and not work.pending)
        assert not errors,errors
        return {'command_search_by_evidence':True,'no_results_disabled':True,'theme_persisted':True,
                'assistant_local_action':True,'draft_and_quote_preserved':True,'chat_markdown_export':True,
                'real_source_closed':True}
    finally:
        destroy_root(root)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots',type=Path)
    parser.add_argument('--data-dir',type=Path)
    args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=True)
    ctypes.windll.user32.SetProcessDPIAware()
    if args.data_dir:
        print(json.dumps(verify(str(args.data_dir),args.screenshots),ensure_ascii=False))
    else:
        with tempfile.TemporaryDirectory(prefix='lunheng-interactions-') as data:
            print(json.dumps(verify(data,args.screenshots),ensure_ascii=False))

