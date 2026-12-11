"""Native assistant with local manuscript tools, saved conversations and optional model replies."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
import os
import tempfile
from uuid import uuid4
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

from . import desktop_widgets as ui
from .desktop_bridge import dispatch
from .desktop_fieldguide import GUIDES, ROLES, search_literature
from .desktop_tiles import tile
from .desktop_settings_store import data_folder, list_entries, load_settings, save_entry
from .model_adapter import call_model

TOOLS = {'/记忆':'memory', '/项目':'project', '/技能':'skill', '/命令':'command',
         '/子智能体':'agent', '/钩子':'hook', '/插件':'plugin', '/连接':'connection', '/MCP':'mcp'}
HELP = ('本机可用\n/手册  打开研究者案头手册\n/摘要  查看最近一次稿件核查\n/工单  展开最近稿件的问题与引文\n'
        '/统计  汇总已保存的稿件和对话\n/记住 内容  保存长期偏好\n'
        '/记忆、/项目、/技能、/子智能体、/钩子、/插件、/MCP  查看已配置资源\n\n'
        '模型对话\n在设置中配置模型并允许联网后，可以直接提问。'
        '用「/协作 问题」可邀请最多三个角色分别作答。发送前可检查发给模型的全部内容。\n'
        '用「/检索 题名或关键词」直接查 Crossref 书目，返回作者、年份与 DOI。')


@contextmanager
def database(folder):
    root = data_folder(folder)
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / 'assistant.sqlite3', timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY,title TEXT NOT NULL,archived INTEGER NOT NULL,updated TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,chat_id TEXT NOT NULL,role TEXT NOT NULL,body TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS messages_by_chat ON messages(chat_id,id)')
            yield db
    finally:
        db.close()


def append_turn(folder, ident, prompt, response):
    now = datetime.now(timezone.utc).isoformat()
    with database(folder) as db:
        if not ident:
            ident = uuid4().hex
            db.execute('INSERT INTO chats VALUES (?,?,0,?)', (ident, prompt.splitlines()[0][:36], now))
        if not db.execute('UPDATE chats SET updated=? WHERE id=? AND archived=0', (now, ident)).rowcount:
            raise ValueError('对话已归档。请先恢复对话。')
        db.executemany('INSERT INTO messages(chat_id,role,body) VALUES (?,?,?)',
                       [(ident, 'user', prompt), (ident, 'assistant', response)])
    from .desktop_integrations import emit_event
    try:
        emit_event(folder, 'assistant.replied')
    except (OSError, sqlite3.Error):
        pass  # Optional notification history must not cause a saved turn to be retried.
    return ident


def messages(folder, ident):
    with database(folder) as db:
        return [dict(r) for r in db.execute('SELECT role,body FROM messages WHERE chat_id=? ORDER BY id',(ident,))]


def respond_local(folder, prompt, settings, session_id=None):
    command, _, arg = prompt.strip().partition(' ')
    if command in ('/帮助', '/help'):
        return HELP
    if command == '/手册':
        topic = arg.strip()
        if topic in GUIDES:
            return topic + '\n\n' + GUIDES[topic]
        return '研究者案头手册\n\n'+'\n\n'.join(k+'\n'+v for k,v in GUIDES.items())
    if command not in {*TOOLS, '/摘要', '/工单', '/统计', '/记住'}:
        return None
    if not settings['tools_enabled']:
        return '本地工具已关闭。可在「设置 → 行为与工具权限」开启。'
    if command in ('/记住', '/记忆') and not settings['memory_enabled']:
        return '记忆已关闭。可在设置中开启。'
    if command == '/记住':
        if not arg.strip():
            return '在 /记住 后输入想保存的偏好。'
        save_entry(folder, 'memory', arg.strip()[:32], arg.strip())
        return '已保存这条记忆。可在设置中编辑或移除。'
    if command in TOOLS:
        rows = list_entries(folder, TOOLS[command])
        if command == '/技能':
            rows = [*rows,*({'name':k,'value':v} for k,v in GUIDES.items())]
        if command == '/子智能体' and not rows:
            rows = ROLES
        if arg.strip():
            rows = [r for r in rows if arg.strip().casefold() in r['name'].casefold()]
        return '\n\n'.join(r['name'] + '\n' + r['value'] for r in rows) or '尚无匹配的条目。可在设置中心添加。'
    sessions = dispatch({'op':'list', 'data_dir':str(folder)})['sessions']
    if command == '/统计':
        with database(folder) as db:
            chats = db.execute('SELECT count(*) FROM chats WHERE archived=0').fetchone()[0]
            archived = db.execute('SELECT count(*) FROM chats WHERE archived=1').fetchone()[0]
        return f'本机保存了 {len(sessions)} 条稿件记录、{chats} 个活跃对话、{archived} 个归档对话。'
    if not sessions:
        return '还没有稿件记录。回到稿件工作台，打开示例或导入自己的稿件，运行初审后再查看。'
    selected = next((item for item in sessions if item['id'] == session_id), None) if session_id else sessions[0]
    if selected is None:
        return '找不到指定稿件记录。请回到工作台重新打开稿件，或清除助手绑定。'
    review = dispatch({'op':'open','data_dir':str(folder),'id':selected['id']})
    counts = review['summary']
    lines = [review['title'], f"已确认 {counts['confirmed']} 项 · 待核实 {counts['unverified']} 项 · 已解决 {counts['resolved']} 项"]
    for f in review['findings']:
        lines.append('\n' + f['title'])
        if command == '/工单':
            lines.extend(f"{a['label']}　{a['quote']}" for a in f['anchors'][:3])
        elif f.get('action'):
            lines.append(f['action'])
    return '\n'.join(lines)


def model_inputs(folder, settings, prompt, history):
    system = (settings['assistant_name'] + '是科研写作和项目工作的助手。保留证据出处，说明材料缺口。'
              '回复语言偏好：' + settings['output_language'] + '。\n' + settings['instructions'])
    if settings['memory_enabled']:
        notes = list_entries(folder,'memory')
        if notes:
            system += '\n用户保存的偏好：\n' + '\n'.join(n['value'] for n in notes)
    roles = []
    if prompt.startswith('/协作 '):
        roles = list_entries(folder,'agent')[:3] or ROLES
        prompt = prompt.removeprefix('/协作 ').strip()
        if not prompt:
            raise ValueError('在 /协作 后输入要讨论的问题。')
    context = '\n\n'.join(('用户' if r['role']=='user' else '助手') + '：' + r['body'] for r in history[-8:])
    user = (context + '\n\n' if context else '') + '本轮提问：' + prompt
    return [(r['name'], system + '\n本轮职责：' + r['value'], user) for r in roles] or [(settings['assistant_name'],system,user)]


def open_assistant(root, data_dir=None, archived=False, host=None, on_close=None, session_id=None, session_title=None):
    for child in root.winfo_children():
        if hasattr(child, 'assistant_view'):
            if isinstance(child, tk.Toplevel):
                child.deiconify()
                child.lift()
            else:
                child.lift()
            child.assistant_view.session_id = session_id
            child.assistant_view.session_title = session_title or '最近保存的稿件'
            if hasattr(child.assistant_view, 'context_label'):
                child.assistant_view.context_label.configure(text='当前稿件：' + child.assistant_view.session_title)
            child.assistant_view.switch_collection(bool(archived))
            return child.assistant_view
    view = Assistant(root, data_folder(data_dir), archived, host=host, on_close=on_close,
                     session_id=session_id, session_title=session_title)
    return view


class Assistant:
    def __init__(self, parent, folder, archived, host=None, on_close=None, session_id=None, session_title=None):
        self.folder = folder
        self.on_close = on_close
        self.session_id = session_id
        self.session_title = session_title or '最近保存的稿件'
        self.preferences = load_settings(folder)
        if host is not None:
            self.window = w = host
        else:
            self.window = w = tk.Toplevel(parent)
            w.title(self.preferences['assistant_name'] + ' · 论衡')
            w.geometry(f'{min(940,w.winfo_screenwidth()-36)}x{min(690,w.winfo_screenheight()-85)}')
            w.minsize(min(620,w.winfo_screenwidth()-20),440)
        w.assistant_view = self
        w.configure(bg=ui.PAPER)
        w.bind('<Escape>', lambda _event: self.close())
        self.ident = None
        self.busy = False
        self.archived = archived
        fonts=self.fonts=ui.Type(w,self.preferences['font_size'])
        def action(parent, text, callback, **pack):
            widget = ui.button(parent,text,callback,fonts(10),width=0)
            widget.pack(**pack)
            return widget
        side = ui.frame(w,bg=ui.SIDEBAR,width=max(196,fonts(10).measure('返回活跃对话')+58))
        side.pack(side='left',fill='y')
        side.pack_propagate(False)
        ui.label(side,'对话记录',fonts(13,bold=True),color=ui.INK).pack(fill='x',padx=15,pady=(20,14))
        action(side,'＋  新对话',self.new,fill='x',padx=12)
        self.listing = tk.Listbox(side,height=2,bg=ui.SIDEBAR,fg=ui.MUTED,selectbackground=ui.NAV_ACTIVE,
                                  selectforeground=ui.INK,bd=0,highlightthickness=0,exportselection=False,font=fonts(10))
        self.listing.pack(expand=True,fill='both',padx=9,pady=12)
        self.listing.bind('<<ListboxSelect>>',self.selected)
        self.collection = action(side,'归档对话',lambda:self.switch_collection(not self.archived),fill='x',padx=12,pady=12)
        body = ui.frame(w,bg=ui.PAPER)
        body.pack(side='left',fill='both',expand=True,padx=18,pady=15)
        head = ui.frame(body,bg=ui.PAPER)
        head.pack(fill='x')
        self.heading=ui.label(head,'智能助手',fonts(17,bold=True,family="serif"))
        self.heading.pack(side='left')
        self.archive_btn=action(head,'归档',self.toggle_archive,side='right')
        self.export_btn=action(head,'导出对话',self.export_conversation,side='right',padx=4)
        self.context_label = ui.label(body, '当前稿件：' + self.session_title, fonts(9), color=ui.MUTED, wrap=True)
        self.context_label.pack(fill='x', pady=(3, 0))
        self.state=tk.StringVar(w,value='')
        self.starters=ui.frame(body,bg=ui.PAPER)
        self.starters.columnconfigure((0,1),weight=1,uniform='tools')
        for idx,(title,detail,icon,cmd) in enumerate([
            ('当前稿件','读取绑定核查的摘要','sheets','/摘要'),
            ('复核手册','查阅五种研究步骤','book','/手册'),
            ('文献检索','输入题名或关键词','search','/检索 '),
            ('角色协作','起草多个角色的问题','branch','/协作 '),
        ]):
            target=(lambda c=cmd:self.run_local(c)) if cmd in ('/摘要','/手册') else (lambda c=cmd:self.prepare(c))
            tile(self.starters,title,detail,icon,target,fonts).grid(row=idx//2,column=idx%2,sticky='ew',padx=3,pady=3)
        self.readout=tk.Text(body,height=2,wrap='word',relief='flat',bg=ui.CARD,fg=ui.INK,padx=19,pady=14,
                             font=fonts(10),spacing3=5,state='disabled',cursor='xterm',width=30,exportselection=False)
        scroll=ttk.Scrollbar(self.readout,command=self.readout.yview)
        scroll.pack(side='right',fill='y')
        self.readout.configure(yscrollcommand=scroll.set)
        self.readout.tag_configure('user',foreground=ui.MUTED,font=fonts(10,bold=True),spacing1=12)
        self.readout.tag_configure('assistant',foreground=ui.RED,font=fonts(11,bold=True),spacing1=12)
        self.readout.tag_configure('usertext',background=ui.PAPER,lmargin1=9,lmargin2=9,spacing1=4,spacing3=7)
        self.readout.tag_configure('intro',foreground=ui.INK,font=fonts(16,bold=True,family='serif'),spacing1=15,spacing3=6)
        self.readout.pack(fill='both',expand=True,pady=(10,7))
        quick=ui.frame(body,bg=ui.PAPER)
        quick.pack(fill='x')
        self.quick=quick
        tools_button=ttk.Menubutton(quick,text='工作台工具',cursor='hand2',takefocus=True)
        menu=tk.Menu(tools_button,tearoff=False)
        for name,cmd in [('最近稿件','/摘要'),('核对工单','/工单'),('案头手册','/手册'),('全部工具','/帮助')]:
            menu.add_command(label=name,command=lambda c=cmd:self.run_local(c))
        menu.add_separator()
        for name,cmd in [('文献检索','/检索 '),('角色协作','/协作 ')]:
            menu.add_command(label=name,command=lambda c=cmd:self.prepare(c))
        tools_button.configure(menu=menu)
        tools_button.pack(side='left')
        self.quote_btn=action(quick,'引用选段',self.quote_selection,side='right')
        self.entry=tk.Text(body,height=2 if self.preferences['font_size']>=15 else 3,wrap='word',relief='flat',bg=ui.CARD,fg=ui.INK,
                           insertbackground=ui.INK,padx=10,pady=7,font=fonts(10),undo=True)
        self.entry.pack(fill='x',pady=(8,4))
        foot=ui.frame(body,bg=ui.PAPER)
        foot.pack(fill='x')
        tk.Label(foot,textvariable=self.state,bg=ui.PAPER,fg=ui.MUTED,font=fonts(9),anchor='w').pack(side='left',fill='x',expand=True)
        self.send_btn=ui.button(foot,'发送',self.send,fonts(10,bold=True),kind='primary',width=0)
        self.send_btn.pack(side='right', ipady=max(4, round(self.fonts(10).metrics('linespace') / 2)))
        if self.preferences['shortcuts']:
            ui.label(foot,'Ctrl + Enter',fonts(9,family='mono'),color=ui.MUTED).pack(side='right',padx=8)
        if self.preferences['shortcuts']:
            self.entry.bind('<Control-Return>',lambda e:self.send() or 'break')
            self.entry.bind('<Command-Return>',lambda e:self.send() or 'break')
        self.switch_collection(archived)

    def close(self):
        if self.on_close:
            self.on_close()
        else:
            self.window.destroy()

    def refresh(self):
        with database(self.folder) as db:
            self.rows=db.execute('SELECT id,title FROM chats WHERE archived=? ORDER BY updated DESC',(int(self.archived),)).fetchall()
        self.listing.delete(0,'end')
        for i,row in enumerate(self.rows):
            self.listing.insert('end','  '+row['title'])
            if self.ident==row['id']:
                self.listing.selection_set(i)
        self.collection.configure(text='返回活跃对话' if self.archived else '查看已归档')
        self.archive_btn.configure(text='恢复对话' if self.archived else '归档对话',
                                   state='normal' if self.ident and not self.busy else 'disabled')
        self.export_btn.configure(state='normal' if self.ident else 'disabled')
        self.send_btn.configure(state='disabled' if self.busy or self.archived else 'normal')
        self.readout.configure(state='normal')
        self.readout.delete('1.0','end')
        rows=messages(self.folder,self.ident) if self.ident else []
        for row in rows:
            self.readout.insert('end',('你' if row['role']=='user' else self.preferences['assistant_name'])+'\n',row['role'])
            self.readout.insert('end',row['body']+'\n','usertext' if row['role']=='user' else ())
        self.quote_btn.configure(state='normal' if rows and not self.archived and not self.busy else 'disabled')
        self.starters.pack_forget()
        if not rows and not self.archived and (self.preferences['font_size'] < 15 or self.window.winfo_height() >= 640):
            self.starters.pack(before=self.readout,fill='x',pady=(8,0))
        if not rows:
            self.readout.insert('end', '已归档的对话' if self.archived else '开始一段对话', 'intro')
            self.readout.insert('end','\n选择左侧对话可以继续阅读。' if self.archived else
                                '\n选择上方工具，或在下方输入研究问题。')
        self.readout.configure(state='disabled')
        self.readout.see('end')
        if not self.busy:
            self.state.set('已归档 · 可恢复继续对话' if self.archived else '本机工具可离线使用')

    def switch_collection(self,archived):
        if self.busy:return
        self.archived,self.ident=archived,None
        self.refresh()
        if self.rows:
            self.ident=self.rows[0]['id']
            self.refresh()

    def new(self):
        if self.busy:return
        self.archived,self.ident=False,None
        self.fill('')
        self.refresh()

    def selected(self,event):
        indices=self.listing.curselection()
        if indices and not self.busy:
            target=self.rows[indices[0]]['id']
            if self.ident!=target:
                self.ident=target
                self.refresh()

    def toggle_archive(self):
        if not self.ident or self.busy:return
        with database(self.folder) as db:
            db.execute('UPDATE chats SET archived=? WHERE id=?',(int(not self.archived),self.ident))
        self.switch_collection(self.archived)

    def fill(self,text):
        self.entry.delete('1.0','end')
        self.entry.insert('1.0',text)
        self.entry.focus_set()

    def run_local(self,command):
        if self.busy or self.archived:
            return
        draft=self.entry.get('1.0','end-1c')
        self.fill(command)
        try:
            self.send()
        finally:
            self.fill(draft)

    def prepare(self,prefix):
        draft=self.entry.get('1.0','end-1c')
        self.fill(prefix+draft.removeprefix('/协作 ').removeprefix('/检索 '))

    def quote_selection(self):
        ranges=self.readout.tag_ranges('sel')
        if len(ranges)!=2:
            self.state.set('先在上方选中要引用的句子，再点击「引用选段」。')
            self.readout.focus_set()
            return
        selected=self.readout.get(*ranges)
        separator='\n\n' if self.entry.get('1.0','end-1c').strip() else ''
        self.entry.insert('end-1c',separator+'\n'.join('> '+line for line in selected.splitlines())+'\n')
        self.entry.focus_set()

    def export_conversation(self):
        rows=messages(self.folder,self.ident)
        if not rows:
            return
        target=filedialog.asksaveasfilename(parent=self.window,title='导出当前对话',initialfile='论衡对话.md',
                                            defaultextension='.md',filetypes=[('Markdown','*.md')])
        if not target:
            return
        text='\n\n'.join('## '+('你' if row['role']=='user' else self.preferences['assistant_name'])+'\n\n'+row['body'] for row in rows)
        pending=None
        try:
            with tempfile.NamedTemporaryFile('w',dir=Path(target).parent,encoding='utf-8',delete=False) as stream:
                pending=Path(stream.name)
                stream.write('# '+rows[0]['body'].splitlines()[0][:50]+'\n\n'+text+'\n')
            os.replace(pending,target)
        except OSError as exc:
            messagebox.showerror('导出失败',str(exc),parent=self.window)
            return
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
        self.state.set('对话已导出到 '+Path(target).name)

    def send(self):
        prompt=self.entry.get('1.0','end-1c').strip()
        if not prompt or self.busy or self.archived:return
        try:
            self.preferences=load_settings(self.folder)
            if prompt == '/检索' or prompt.startswith('/检索 '):
                self.search(prompt)
                return
            local=respond_local(self.folder,prompt,self.preferences,session_id=self.session_id)
            if local is not None:
                self.ident=append_turn(self.folder,self.ident,prompt,local)
                self.fill('')
                self.refresh()
                return
            if not self.preferences['network_enabled']:
                self.state.set('自由提问需要联网模型。可到设置启用，或点击「全部工具」。')
                return
            jobs=model_inputs(self.folder,self.preferences,prompt,messages(self.folder,self.ident))
            self.preview(prompt,jobs)
        except (ValueError,OSError,sqlite3.Error) as exc:
            messagebox.showerror('智能助手',str(exc),parent=self.window)

    def search(self,prompt):
        query=prompt.removeprefix('/检索').strip()
        if not query or len(query)>256:
            self.state.set('在 /检索 后填写 1 至 256 字的题名、关键词或 DOI。')
            return
        if not self.preferences['tools_enabled'] or not self.preferences['network_enabled']:
            self.state.set('文献检索需要在设置里启用本地工具和联网访问。')
            return
        if not messagebox.askokcancel('检索书目信息','发送以下检索词至 Crossref：\n\n'+query,parent=self.window):
            return
        self.busy=True
        self.refresh()
        self.state.set('正在查询 Crossref…')
        pool=ThreadPoolExecutor(max_workers=1)
        result=pool.submit(search_literature,query)
        pool.shutdown(wait=False)
        def finish():
            if not result.done():
                self.window.after(100,finish)
                return
            self.busy=False
            try:
                self.ident=append_turn(self.folder,self.ident,prompt,result.result())
                self.fill('')
                self.refresh()
            except (OSError,ValueError,KeyError,sqlite3.Error):
                self.refresh()
                self.state.set('未能取得检索结果。请检查网络或稍后重试。')
        self.window.after(100,finish)

    def preview(self,prompt,jobs):
        confirm=tk.Toplevel(self.window)
        confirm.title('检查发送材料')
        confirm.transient(self.window)
        confirm.geometry('620x450')
        confirm.grab_set()
        cfg=self.preferences['model_config']
        ttk.Label(confirm,text=f"{cfg['model']}  ·  {cfg['base_url']}  ·  {len(jobs)} 次模型请求",wraplength=570).pack(anchor='w',padx=12,pady=8)
        area=tk.Text(confirm,wrap='word',padx=10,pady=10)
        area.pack(fill='both',expand=True,padx=10)
        area.insert('1.0','\n\n'.join(name+'\n'+sysmsg+'\n\n'+user for name,sysmsg,user in jobs))
        area.configure(state='disabled')
        row=ttk.Frame(confirm)
        row.pack(fill='x',padx=12,pady=8)
        ttk.Button(row,text='取消',command=confirm.destroy).pack(side='left')
        def launch():
            confirm.destroy()
            self.busy=True
            self.refresh()
            self.state.set('正在等待模型回复…')
            ident=self.ident
            def run():
                def ask(job):
                    name,instruction,user=job
                    try:return name,call_model(instruction,user,cfg)['text'],True
                    except Exception as e:return name,str(e),False
                with ThreadPoolExecutor(max_workers=len(jobs)) as group:
                    replies=list(group.map(ask,jobs))
                if not any(ok for _,_,ok in replies):
                    raise ValueError(replies[0][1])
                body='\n\n'.join((name+'\n' if len(replies)>1 else '')+answer for name,answer,_ in replies)
                return append_turn(self.folder,ident,prompt,body)
            pool=ThreadPoolExecutor(max_workers=1)
            pending=pool.submit(run)
            pool.shutdown(wait=False)
            def poll():
                if not pending.done():
                    self.window.after(100,poll)
                    return
                self.busy=False
                try:
                    self.ident=pending.result()
                    self.fill('')
                    self.refresh()
                except Exception as exc:
                    self.refresh()
                    messagebox.showerror('模型未完成回复',str(exc),parent=self.window)
            self.window.after(100,poll)
        ttk.Button(row,text='确认发送',command=launch).pack(side='right')

