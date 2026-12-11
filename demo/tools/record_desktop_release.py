"""Record the native Windows Tk workbench and its real local Word/SwarmFlow run."""
import argparse
import _tkinter
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import wave

from PIL import Image, ImageDraw, ImageFont, ImageGrab, ImageOps


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.local/desktop-release'
SCENES = [
    ('稿件', '选择 Word、LaTeX、Markdown 和 CSV，或结构化 JSON，查看各自的稿例。',
     '打开论衡的稿件核查窗口。这里有五份样例。LaTeX 用源码表格，Markdown 配套逐行实验记录，结构化稿例内含划分清单，真实源稿读取多文件论文工程。现在选回 Word，核查摘要与结果表中的同一个指标。'),
    ('核查', '初稿发现 1 项数值冲突，另有 3 项需要补充材料。',
     '点击核查。工具在本机解析原生表格。第一张表第三行第二列记录的测试准确率是百分之九十一点四。'),
    ('证据', '在「原文对照」选择表格或摘要，核对 91.4% 与 92.4% 的出处。',
     '原文对照并列显示两处证据。选表格，回到九十一点四所在的单元格；选摘要，看到第三段的九十二点四。两处报告的指标相差一个百分点。'),
    ('修订', '从证据夹引用两处原文，载入修订稿并检查关闭工单的版本对照。',
     '两处原文都已收藏。进入修订复核，从证据夹选择两条摘录，引用到作者回应。载入修订稿并说明按表一更正。提交后可以对照原稿与修订稿，核实这一项为什么关闭。'),
    ('报告', '修订后关闭 1 项工单。双版本报告保留修改依据和待核实事项。',
     '打开作者报告。此次修订解决一项数值冲突，其余三项仍需补证。可以保存独立报告，也可以导出审计包。'),
    ('作者任务', '从原稿发起本机 SwarmFlow 作者任务，保存人工回应等待点。',
     '再次载入初稿，启动原生作者任务。五类核查角色分别处理自己的材料，本机记录保留当前等待点。'),
    ('恢复', '为同一任务提交修订与回应，查看完结状态及运行事件。',
     '提交回应与修订稿后，编排引擎接着原任务运行。任务编号保持一致，运行事件记录了这次复核。'),
    ('设置', '在「搜索操作」中查找工作区设置，再查看外观和字号。',
     '使用搜索操作，输入工作区设置，直接打开原生设置窗口。这里可以调整字号与外观。设置和审查记录存放在当前用户的数据目录。'),
    ('智能助手', '在助手中选择「最近稿件」并发送，读取本机保存的核查摘要。',
     '先打开助手，选择最近稿件并发送。助手从本机记录回答，也可按需要配置在线模型。这里的回答没有调用外部模型。'),
    ('真实源稿', '真实 QASPER 多文件工程中，合成探针的两处数值可定位并在修复后关闭。',
     '最后打开真实源稿稿例。这里读取的是开放许可 QASPER 多文件工程，加入的合成探针在正文写百分之九十二点四，在表格写百分之九十一点四。两处都能回到具体文件和行。提交修复副本后，这一目标工单关闭。'),
]
SIZE = (1920, 1080)
FPS = 8


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def children(w):
    yield w
    for c in w.winfo_children():
        yield from children(c)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    out = args.out.resolve()
    media = out / 'materials'
    shots = out / 'desktop-evidence'
    media.mkdir(exist_ok=True, parents=True)
    shots.mkdir(exist_ok=True, parents=True)
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        candidates = [ROOT / '.venv/Lib/site-packages/imageio_ffmpeg/binaries',
                      ROOT / '.local/tools/ffmpeg-python/imageio_ffmpeg/binaries']
        ffmpeg = str(next(binary for folder in candidates for binary in folder.glob('ffmpeg*.exe')))
    os.environ['LUNHENG_WORKSWARM_PYTHON'] = str(out / 'app/runtime/python.exe')
    ctypes.windll.user32.SetProcessDPIAware()
    source = out/'app/source'
    if not (source/'prototype/desktop_app.py').is_file():
        raise ValueError('Prepare and refresh the portable desktop application before recording.')
    source_files = sorted((ROOT/'prototype').glob('desktop*.py')) + sorted((ROOT/'prototype/data').glob('desktop*.png'))
    source_files += [ROOT/name for name in (
        'prototype/latex_project.py', 'prototype/latex_import.py', 'prototype/ingest.py',
        'prototype/claim_ledger.py', 'prototype/tables.py', 'prototype/closure_evidence.py',
        'prototype/report_export.py', 'prototype/cli.py',
        'prototype/data/real_sources/dev/2105-03011/mutated.zip',
        'prototype/data/real_sources/dev/2105-03011/repaired.zip',
    )]
    source_hashes = {}
    for p in source_files:
        relative = p.relative_to(ROOT)
        if not (source/relative).is_file() or p.read_bytes() != (source/relative).read_bytes():
            raise ValueError('Desktop material is stale: '+relative.as_posix())
        source_hashes[relative.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    sys.path.insert(0, str(source))
    from prototype.desktop_app import CASES, Desktop
    with tempfile.TemporaryDirectory(prefix='lunheng-desktop-film-') as wd:
        work = Path(wd)
        write(work / 'voices.json', [{'id': str(i), 'text': s[2]} for i, s in enumerate(SCENES)])
        subprocess.run(['powershell', '-NoProfile', '-File', str(ROOT / 'tools/create_narration.ps1'),
                        '-SceneFile', str(work / 'voices.json'), '-OutputDir', str(work)], check=True,
                       stdout=subprocess.DEVNULL)
        root = tk.Tk()
        root.tk.call('tk', 'scaling', 96/72)
        app = Desktop(root, work / 'data')
        errors = []
        root.report_callback_exception = lambda typ, exc, trace: errors.append(repr(exc))
        root.geometry('1600x850+10+10')
        root.update()
        def find(name):
            return next(w for w in children(root) if w.winfo_name() == name and w.winfo_exists())
        def click(name):
            b = find(name)
            if name == 'execute':
                window = b.winfo_toplevel()
                offset = b.winfo_rooty()-window.winfo_rooty()
                if not b.winfo_viewable() or offset < 0 or offset+b.winfo_height() > window.winfo_height():
                    raise ValueError('The on-screen command execution button is clipped')
            b.focus_set()
            b.invoke()
        visited_cases = []
        def choose(name, display):
            button = find(name)
            if not button.winfo_viewable():
                raise ValueError('Manuscript selector is hidden: '+name)
            click(name)
            if CASES[app.case][0] != display:
                raise ValueError('Manuscript selector did not open '+display)
            visited_cases.append(display)
        def show_source(index):
            cards = [w for w in children(root) if w.winfo_name().startswith('source_pair_')]
            if len(cards) != 2:
                raise ValueError('Expected a pair of evidence sources, found '+str(len(cards)))
            b = cards[index]
            if not b.winfo_viewable():
                raise ValueError('Source comparison is hidden')
            canvas = app.scroll.canvas
            rel_y = b.winfo_rooty()-canvas.winfo_rooty()
            if rel_y < 32 or rel_y+b.winfo_height() > canvas.winfo_height()-80:
                y0, y1 = canvas.bbox('all')[1::2]
                canvas.yview_moveto(max(0,canvas.canvasy(0)+rel_y-160-y0)/max(1,y1-y0))
            b.focus_set()
            number = int(b.winfo_name().rsplit('_',1)[1])
            b.event_generate('<Button-1>',x=5,y=5)
            if app.anchor != number:
                raise ValueError('The selected evidence source did not open')
        def visible_copy():
            words = []
            for w in children(root):
                if isinstance(w, (tk.Label,tk.Button,ttk.Label,ttk.Button)):
                    words.append(str(w.cget('text')))
                elif isinstance(w, tk.Text):
                    words.append(w.get('1.0','end-1c'))
            return '\n'.join(words)
        def response():
            field = find('author_response')
            field.insert('end', ('\n' if field.get('1.0','end-1c').strip() else '')+'已核对表 1，将摘要更正为 91.4%。')
        def select_clips():
            table = find('clip_list')
            rows = table.get_children()
            if len(rows) != 2:
                raise ValueError('Expected two actual source excerpts in the notebook')
            table.selection_set(rows)
        def cite():
            click('cite_clips')
            if not all(number in app.reply for number in ('91.4','92.4')):
                raise ValueError('Both selected excerpts must appear in the author response')
        def top():
            try:
                exists = root.winfo_exists()
            except tk.TclError as exc:
                raise RuntimeError('桌面根窗口已关闭，录制停止；不生成成功视频。') from exc
            if not exists:
                raise RuntimeError('桌面根窗口已关闭，录制停止；不生成成功视频。')
            tops = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
            return tops[-1] if tops else root
        def appearance():
            tree = next(w for w in children(top()) if isinstance(w, ttk.Treeview))
            tree.selection_set('外观与字号')
            tree.see('外观与字号')
        def assistant_sample():
            next(w for w in children(top()) if isinstance(w, (tk.Button, ttk.Button))
                 and w.cget('text') == '最近稿件').invoke()
        actions = [
            [(1.5, lambda: choose('case_latex','LaTeX')), (4.2, lambda: choose('case_csv','Markdown + CSV')),
             (7.2, lambda: choose('case_json','结构化 JSON')), (10.3, lambda: choose('case_word','Word'))],
            [(1.0, lambda: click('sample'))],
            [(1.1, lambda: show_source(0)), (2.6, lambda: click('save_evidence')),
             (4.2, lambda: show_source(1)), (6.1, lambda: click('save_evidence'))],
            [(.4, lambda: click('tab_revision')), (1.4, lambda: click('cite_notebook')), (2.3, select_clips),
             (4.1, cite), (5.5, lambda: click('sample_revision')), (6.5, response),
             (8.2, lambda: click('submit_revision')), (10.1, lambda: show_source(1))],
            [(.7, lambda: click('tab_report'))],
            [(.3, lambda: click('new_review')), (1, lambda: click('sample')), (2.2, lambda: click('nav_tasks')),
             (3.2, lambda: click('start_task'))],
            [(.7, lambda: click('sample_revision')), (1.8, response), (3.4, lambda: click('resume_task'))],
            [(.6, lambda: click('search_commands')), (1.4, lambda: find('query').insert(0,'工作区设置')),
             (2.8, lambda: click('execute')), (4.0, appearance)],
            [(.4, lambda: top().destroy()), (1, lambda: click('nav_assistant')),
             (2.5, assistant_sample), (3.9, lambda: top().assistant_view.send_btn.invoke())],
            [(.4, lambda: top().destroy()), (1.0, lambda: click('new_review')),
             (2.0, lambda: choose('case_source', '真实源稿')), (3.0, lambda: click('sample')),
             (5.0, lambda: show_source(0)), (7.0, lambda: show_source(1)),
             (9.0, lambda: click('tab_revision')), (10.0, lambda: click('sample_revision')),
             (11.0, response), (12.0, lambda: click('submit_revision'))],
        ]
        fonts = Path(os.environ['WINDIR']) / 'Fonts'
        heading = ImageFont.truetype(str(fonts / 'msyhbd.ttc'), 26)
        caption = ImageFont.truetype(str(fonts / 'msyh.ttc'), 22)
        parts, events, elapsed = [], [], 0
        try:
            for i, (name, summary, _) in enumerate(SCENES):
                print('录制', i, name, flush=True)
                sound = work / f'{i}.wav'
                with wave.open(str(sound)) as audio:
                    duration = max(13 if i in (0,3) else 7, audio.getnframes()/audio.getframerate()+1.2)
                frames = round(duration*FPS)
                part = work / f'{i}.mp4'
                proc = subprocess.Popen([ffmpeg,'-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
                    '-s',f'{SIZE[0]}x{SIZE[1]}','-r',str(FPS),'-i','pipe:0','-i',str(sound),
                    '-af','apad','-t',str(frames/FPS),'-c:v','libx264','-preset','veryfast','-crf','19',
                    '-pix_fmt','yuv420p','-c:a','aac','-b:a','96k',str(part)], stdin=subprocess.PIPE)
                steps = list(actions[i])
                start = time.monotonic()
                try:
                    for f in range(frames):
                        now = f/FPS
                        if steps and now >= steps[0][0] and not app.pending:
                            steps.pop(0)[1]()
                        for _ in range(350):
                            if not root.tk.dooneevent(_tkinter.ALL_EVENTS | _tkinter.DONT_WAIT):
                                break
                        if errors:
                            raise RuntimeError(errors)
                        active = top()
                        hwnd = ctypes.windll.user32.GetAncestor(active.winfo_id(), 2)
                        shot = ImageGrab.grab(window=hwnd).convert('RGB')
                        if f == frames-2:
                            shot.save(shots / f'{i:02d}-{name}.png')
                        canvas = Image.new('RGB', SIZE, '#f3f4f2')
                        picture = ImageOps.contain(shot, (SIZE[0]-28, SIZE[1]-99), method=Image.Resampling.LANCZOS)
                        canvas.paste(picture, ((SIZE[0]-picture.width)//2, (SIZE[1]-99-picture.height)//2))
                        draw = ImageDraw.Draw(canvas)
                        draw.rectangle((0,SIZE[1]-93,SIZE[0],SIZE[1]),fill='#fafbf9')
                        draw.line((0,SIZE[1]-92,SIZE[0],SIZE[1]-92),fill='#c6c9c5',width=1)
                        draw.text((31,SIZE[1]-67), name, font=heading, fill='#383b39')
                        draw.text((202,SIZE[1]-64), summary, font=caption, fill='#282a27')
                        proc.stdin.write(canvas.tobytes())
                        time.sleep(max(0, start+(f+1)/FPS-time.monotonic()))
                    if steps:
                        raise ValueError('Unperformed actions in scene ' + name)
                finally:
                    proc.stdin.close()
                    if proc.wait():
                        raise RuntimeError('Video encoder failed')
                if i == 1:
                    assert app.session['summary']['confirmed'] == 1
                if i in (2,3):
                    copy = visible_copy()
                    assert all(word in copy for word in ('91.4','92.4')), copy
                    if i == 3:
                        assert app.session['summary']['resolved'] == 1 and all(k in copy for k in ('原稿','修订稿'))
                if i == 4:
                    assert app.session['summary']['resolved'] == 1 and app.session['versions'] == 2
                if i == 5:
                    assert app.task['status'] == 'awaiting_author'
                    waitid = app.task['run_id']
                    events.append({'state':'awaiting_author','id':waitid,'events':len(app.task['events'])})
                if i == 6:
                    assert app.task['status'] == 'completed' and app.task['run_id'] == waitid
                    events.append({'state':'completed','id':waitid,'events':len(app.task['events'])})
                if i == 7:
                    assert '设置' in top().title()
                if i == 8:
                    assert top() is not root and top().assistant_view.ident
                    assert 'XNet' in top().assistant_view.readout.get('1.0','end-1c')
                if i == 9:
                    copy = visible_copy()
                    assert app.session['summary']['resolved'] == 1
                    assert 'lh_audit_probe.tex' in copy and '源文件第 10 行' in copy
                parts.append(part)
                elapsed += frames/FPS
        finally:
            try:
                root.destroy()
            except tk.TclError as exc:
                if 'application has been destroyed' not in str(exc):
                    raise
        sequence = work / 'list.txt'
        sequence.write_text('\n'.join(f"file '{p.name}'" for p in parts), encoding='ascii')
        output = media / '论衡_桌面实机演示.mp4'
        subprocess.run([ffmpeg,'-loglevel','error','-y','-f','concat','-safe','0','-i',str(sequence),
                        '-c','copy','-movflags','+faststart',str(output)],check=True)
        subprocess.run([ffmpeg,'-v','error','-xerror','-i',str(output),'-f','null','-'],check=True)
        info = subprocess.run([ffmpeg, '-hide_banner','-i',str(output)], capture_output=True).stderr.decode('utf-8','replace')
        h,m,s = re.search(r'Duration: (\d+):(\d+):([\d.]+)',info).groups()
        seconds = 3600*int(h)+60*int(m)+float(s)
        assert 'Video: h264' in info and 'Audio: aac' in info and 0 < seconds < 300 and abs(seconds-elapsed) < 1
        record = {'seconds':seconds, 'frames_per_second': FPS, 'dimensions':SIZE, 'scenes':[s[0] for s in SCENES],
                  'sample_controls_used':visited_cases, 'initial_and_revised_evidence_compared':True,
                  'evidence_notebook_citations':2, 'settings_opened_from_command_search':True,
                  'real_multi_file_project': 'QASPER 2105.03011v1 + labeled synthetic AuditProbe',
                  'real_project_revision_closed': True,
                  'desktop_source_sha256':source_hashes,
                  'native_workflow':events,'full_video_decode':True,'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}
        write(shots / 'desktop-recording.json', record)
        print(json.dumps(record, ensure_ascii=False))


if __name__ == '__main__':
    main()
