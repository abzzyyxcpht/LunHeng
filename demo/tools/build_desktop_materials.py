"""Render desktop judging materials from the native workbench recording."""
import argparse
from html import escape
import json
from pathlib import Path
import tempfile

import fitz
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from win32com.client import DispatchEx

from build_first_release_materials import ROOT, box, note, picture, rgb, table, text


OUT = ROOT / '.local/desktop-release'
PAPER, INK, MUTED, RED = 'FAFAF8', '282A29', '5D615E', '654440'


def presentation(out, shots, events):
    ppt = DispatchEx('PowerPoint.Application')
    doc = None
    try:
        doc = ppt.Presentations.Open(str(ROOT / 'submission_source/official_template.pptx'), True, True, False)
        while doc.Slides.Count:
            doc.Slides(doc.Slides.Count).Delete()
        def page(title=None, sub=None, dark=False):
            i = doc.Slides.Count+1
            p = doc.Slides.Add(i,12)
            p.HeadersFooters.SlideNumber.Visible = False
            p.FollowMasterBackground = p.DisplayMasterShapes = False
            p.Background.Fill.ForeColor.RGB = rgb(INK if dark else PAPER)
            if title:
                text(p,title,39,27,885,56,31,INK,True)
                if sub:
                    text(p,sub,41,84,884,39,16,MUTED)
                box(p,40,499,877,.8,'CDC7BA')
                text(p,'论衡   /   不爱吃冻梨队',42,508,350,18,10,MUTED)
                text(p,str(i),890,508,34,18,10,MUTED)
            return p
        p = page(dark=True)
        p.Background.Fill.ForeColor.RGB = rgb('FAFAF8')
        text(p,'openJiuwen 智能体创新大赛   /   科研方向',55,52,847,35,16,'555955')
        text(p,'论衡 LunHeng',52,162,854,92,53,INK,True)
        text(p,'科研稿件预审与修订复核',55,277,840,62,27,INK)
        text(p,'不爱吃冻梨队',56,433,450,32,17,MUTED)
        note(p,'桌面工作台供作者在投稿前核对实验材料。我们从一份 Word 合成短稿开始。')
        def exhibit(p, img, statements):
            picture(p, img, 39,131,610,350)
            y=147
            for title, body in statements:
                text(p,title,676,y,247,41,22,RED,True)
                text(p,body,676,y+43,243,66,16,INK)
                y += 145
        p=page('四份稿例，从不同材料开始核查','在首页直接选择稿例，先读预览，再运行本机核查。')
        picture(p,shots/'00-稿件.png',37,128,611,358)
        for idx, (kind, description) in enumerate([
                ('Word','核对摘要与原生结果表。'),('LaTeX','核对正文与源码表格。'),
                ('Markdown + CSV','从逐行预测复算准确率。'),('结构化 JSON','检查实验划分与结论范围。')]):
            y=133+idx*83
            text(p,kind,672,y,251,34,20,RED,True)
            text(p,description,672,y+33,249,40,15,INK)
        note(p,'本页来自实际桌面工作台，四类样例随包离线提供。下面从 Word 的同一数值在两处取值不同说起。')
        p=page('同一测试准确率，摘要与表格相差 1 个百分点','原文对照并列呈现两处来源。选择任一处都能核对引文及位置。')
        exhibit(p,shots/'02-证据.png', [('92.4%','原稿摘要第 3 段报告的测试准确率。'),('91.4%','表 1 第 3 行第 2 列，XNet 在同一测试集上的结果。')])
        note(p,'两处数值和实验范围均可回查。由作者回看原始实验，决定应改哪一处。')
        p=page('修正摘要后，一张工单关闭','复核使用作者交回的修订稿，保留两个版本和关闭依据。')
        exhibit(p,shots/'03-修订.png',[('1 项已解决','关闭工单保留原稿与修订稿的证据。摘要从 92.4% 改为 91.4%。'),('3 项待核实','划分独立性、逐行预测与外推依据仍缺少相应材料。')])
        note(p,'实录中作者先把两处原文收藏到证据夹，再将选中的两条摘录引用到修订回应。三项证据缺口保留。')
        p=page('作者回应后，SwarmFlow 恢复原任务','同一个运行编号串联初次核查、人工等待点和定向复核。')
        exhibit(p,shots/'06-恢复.png',[(f"{events[0]['events']} 条事件",'初次核查后进入等待作者状态。'),(f"{events[1]['events']} 条事件",'同一任务完成时的累计数，包含回应和复核结果。')])
        note(p,'此页取自随包桌面实录，事件数由本轮实际执行读取。此处运行的是本机原生编排引擎。')
        p=page('设置与助手各有独立的桌面窗口','作者可以检查设置，也可在助手中单独处理对话。')
        picture(p,shots/'07-设置.png',37,137,435,294)
        picture(p,shots/'08-智能助手.png',487,137,438,294)
        text(p,'设置窗口',40,440,430,30,18,INK,True)
        text(p,'智能助手',491,440,420,30,18,INK,True)
        note(p,'两幅图均来自本次桌面运行。演示时可以打开外观与字号，返回工作区后打开助手。')
        p=page('在 Windows 评审电脑上复现','最新版为 Windows x64 提供安装与免安装两种交付，均自带运行环境。')
        install_table = table(p,['使用方式','第一次打开','下次使用'],[
            ('安装版','双击论衡安装程序.exe，按中文向导完成当前用户安装。','从开始菜单打开「论衡」。'),
            ('免安装版','完整解压 ZIP，双击解压目录中的论衡.exe。','保留解压目录，从同一入口打开。'),
        ],[175,383,301],y=150,height=166)
        for row in range(1,4):
            for col in range(1,4):
                cell = install_table.Cell(row,col).Shape
                cell.Fill.ForeColor.RGB = rgb('333633' if row==1 else 'F0F1EE' if row==2 else PAPER)
                cell.TextFrame.TextRange.Font.Color.RGB = rgb('FFFFFF' if row==1 else INK)
        text(p,'选择 Word 稿例，核对表格与摘要。载入修订稿后，从关闭工单回看两个版本，再导出作者报告。',46,351,859,78,20,INK)
        text(p,'会话保存在当前 Windows 用户的工作区。卸载保留本机核查记录。',46,448,860,39,14,MUTED)
        note(p,'本次提交的两个成品都已在 Windows x64 实机检查。安装与免安装步骤见随包技术说明。')
        doc.SaveAs(str(out/'论衡_桌面项目答辩.pptx'),24)
        doc.SaveAs(str(out/'论衡_桌面项目答辩.pdf'),32)
    finally:
        if doc is not None:
            doc.Close()
        ppt.Quit()


CSS = '''
@page {size:A4;margin:0} *{box-sizing:border-box}
body{margin:0;font:15.3px/1.75 "Microsoft YaHei",sans-serif;color:#282c28}
section{position:relative;break-after:page;width:210mm;height:297mm;padding:16mm 18mm 20mm}
section:last-child{break-after:auto}header{color:#5c605d;font-size:11px;border-bottom:1px solid #c8cac7;padding-bottom:2.3mm;margin-bottom:7mm}
h1{font-size:29px;line-height:1.4;margin:0 0 5mm}h2{font-size:19px;margin:5mm 0 1.4mm;color:#343734}
p{margin:0 0 2.6mm}figure{margin:4mm 0}figure img{display:block;width:100%;height:88mm;object-fit:contain;background:#f4f5f3}
figcaption{font-size:11.5px;margin:1mm 0 0;color:#5c625b}table{width:100%;border-collapse:collapse;font-size:13px;margin:2mm 0 4mm}
td,th{border-bottom:1px solid #d8d1c5;padding:2mm;vertical-align:top;text-align:left}
th{background:#343c34;color:white}code{font:12px Consolas,"Microsoft YaHei",monospace}
footer{position:absolute;bottom:11mm;left:18mm;right:18mm;border-top:1px solid #cac3b5;padding-top:2mm;display:flex;justify-content:space-between;color:#66695e;font-size:11px}
'''


def figure(path, caption):
    return f'<figure><img src="{path.as_uri()}"><figcaption>{escape(caption)}</figcaption></figure>'


def documents(out, shots, events):
    figures = {name: shots/name for name in ['02-证据.png','03-修订.png','06-恢复.png']}
    tech = [
        '<h1>桌面版技术方案与部署说明</h1><p>论衡面向科研作者的投稿前自查。从桌面工作台选择稿件，系统核对可复算的事实，逐条保存发现、理由和证据。作者交回修订稿后，可在同一条证据链中比较两个版本。</p>'
        +figure(figures['02-证据.png'],'图 1　XNet 合成 Word 稿例。原文对照保留了表格与摘要的数值和位置。')
        +'<h2>材料如何变成可定位的证据</h2><p>Word 解析器按原顺序读取正文与原生表格，记录段落、表格及单元格的位置。LaTeX、Markdown、TXT 和有文字层的 PDF 使用各自的段落或页码定位。扫描 PDF 需先完成文字识别。作者可另附逐行实验 CSV。</p>'
        '<h2>数值核查</h2><p>检查器比较同一模型、指标和数据划分上的报告量，并考虑打印精度。样例摘要给出 92.4%，表 1 的 XNet 行给出 91.4%。规则确认材料内冲突，作者查阅原始实验决定修订位置。</p>',
        '<h1>复核、报告与本机记录</h1>'
        +figure(figures['03-修订.png'],'图 2　打开已解决工单，从原稿和修订稿的对照证据查看修改依据。')
        +'<h2>从问题到关闭依据</h2><p>在数值工单的两张来源卡中分别点「收藏当前证据」。进入「修订复核」后，从证据夹选中两条摘录，将原文及出处追加到作者回应。载入配套修订稿并提交后，已确认数从 1 变为 0，一项冲突关闭，另三项证据缺口仍待核实。</p>'
        '<h2>复审记录</h2><p>本机 SQLite 保存会话快照。作者可从历史记录重新打开稿件，导出审计 JSON 或独立 HTML、Markdown 报告。审计包可用 CLI 校验事件链，或重新生成报告。链校验用于发现记录内容发生变化。</p>'
        '<h2>模型与作者控制</h2><p>初稿检查和此例修订均可离线完成。模型接入由作者单独配置。助手、设置和稿件工单分别有自己的入口。归档和跨机器交接时，请保留所需的审计包及原始材料。</p>',
        '<h1>Windows x64 安装与本地测试</h1><p>两种 Windows 成品均自带 CPython 3.13.9 和 Tcl/Tk。在标准桌面环境可离线核查随包样例。</p><table><tr><th>交付形式</th><th>第一次使用</th><th>之后如何启动</th></tr>'
        '<tr><td>安装程序 EXE</td><td>运行「论衡安装程序.exe」，在中文向导中选择空目录。安装只针对当前用户。</td><td>从开始菜单选择「论衡」，或双击桌面快捷方式。</td></tr>'
        '<tr><td>免安装 ZIP</td><td>完整解压「论衡-Windows-x64-免安装.zip」，保留 source 和 runtime 目录。</td><td>双击与这两个目录同级的「论衡.exe」。</td></tr></table>'
        '<h2>五步复现</h2><p>打开桌面工作台，在稿例列表选 Word，运行核查。打开已确认工单，点选「原文对照」的两处来源核对摘要与表格。进入「修订复核」，选择配套修订稿，填写回应并提交。检查已解决工单的原稿和修订稿，再打开作者报告，确认 1 项已解决、3 项仍待核实。需要交接时导出审计 JSON。</p>'
        '<p>将导出的审计包命名为 <code>audit.json</code>，放在 Windows 免安装版的根目录。可在该目录执行 <code>.\\runtime\\python.exe -B -m prototype.cli verify audit.json</code> 校验记录，再用 <code>.\\runtime\\python.exe -B -m prototype.cli report audit.json --html author.html</code> 还原报告。</p>'
        '<h2>数据目录与卸载</h2><p>本机默认数据目录为 <code>%LOCALAPPDATA%\\LunHeng\\workbench</code>。移除程序前可另外导出重要会话。在 Windows 设置的应用列表中选择「论衡」即可卸载。卸载器只移除安装清单中的应用文件。</p>'
        '<h2>本轮验收</h2><p>Windows 实机分别从免安装 ZIP 和中文安装程序打开工作台，核查 Word 稿例、访问设置和使用离线助手。比对安装文件与免安装文件，并在卸载后检查自建稿件及会话数据库仍然可读。</p>'
    ]
    eco = [
        '<h1>openJiuwen 生态使用与贡献说明</h1><p>本次提交的 Windows x64 桌面工作台提供安装与免安装两种入口。作者复核任务需要在两次操作间等待。论衡用原生 SwarmFlow 运行初次检查，将作者回应留作人工步骤，再恢复同一项任务。</p>'
        +figure(figures['06-恢复.png'],'图 1　桌面实录中的同一作者任务已恢复并完成。')
        +'<h2>框架与团队实现</h2><p>桌面分发包含 openJiuwen 0.1.19 中的原生 SwarmFlow 引擎。运行环境保留其上游模块路径和许可。论衡实现稿件解析、核查规则、证据位置、作者等待与恢复流程，以及桌面交互和本地记录。</p>'
        '<p>在完整源码环境中，Core 工作流和独立的 WorkSwarm 环境有各自的版本配置。桌面版用随包编排引擎执行此处的作者任务，可在未配置在线模型的情况下复现。</p>',
        '<h1>复现一次人工等待与恢复</h1><table><tr><th>操作</th><th>可核查的证据</th></tr>'
        '<tr><td>核查 XNet Word 初稿</td><td>初稿摘要和试验表报告同一指标，数值相差一个百分点。</td></tr>'
        '<tr><td>打开「作者任务」，用当前材料开始任务</td><td>本机运行初步检查，记录运行编号并进入等待作者状态。</td></tr>'
        '<tr><td>选择修订稿，填写回应并恢复</td><td>原编号上的事件继续增加，任务状态进入完成。</td></tr></table>'
        f'<h2>本轮实机记录</h2><p>运行编号 <code>{escape(events[0]["id"])}</code>。等待时记录 {events[0]["events"]} 条事件，任务完成时共 {events[1]["events"]} 条。两个状态来自本轮桌面视频所用的同一个本机流程。</p>'
        '<h2>生态贡献的范围</h2><p>团队交付可再次运行的研究稿件核查流程与示例，展示如何将原生编排器的等待点与证据驱动的稿件修订关联。本材料记录应用侧集成和复现方式。团队未在本次材料中主张上游合并记录、云端实测或独立同行评测。</p>'
        '<h2>源码定位</h2><p><code>prototype/swarmflow/lunheng_review_flow.py</code> 定义核查流程。<code>prototype/swarm_worker.py</code> 执行运行与恢复，<code>prototype/jiuwen_swarm.py</code> 管理独立进程和持久记录。桌面工作台由 <code>prototype/desktop_app.py</code> 连接各项作者操作。</p>'
    ]
    with tempfile.TemporaryDirectory(prefix='desktop-docs-') as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        try:
            for name, pages in [('论衡_技术方案与部署说明',tech),('论衡_生态使用与贡献说明',eco)]:
                html = Path(temp)/'print.html'
                html.write_text(f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>'+''.join(
                    f'<section><header>论衡 LunHeng　／　不爱吃冻梨队</header><article>{content}</article>'
                    f'<footer><span>{name.replace("论衡_","")}</span><span>{i} / {len(pages)}</span></footer></section>'
                    for i, content in enumerate(pages,1)),encoding='utf-8')
                page = browser.new_page()
                page.goto(html.as_uri()); page.evaluate('document.fonts.ready')
                assert page.locator('img').evaluate_all('xs=>xs.every(x=>x.complete&&x.naturalWidth>0)')
                assert page.locator('section').evaluate_all("xs=>xs.every(s=>s.querySelector('article').getBoundingClientRect().bottom<s.querySelector('footer').getBoundingClientRect().top-6)")
                page.pdf(path=str(out/(name+'.pdf')),print_background=True,prefer_css_page_size=True)
                page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    base=parser.parse_args().out.resolve()
    shots, materials=base/'desktop-evidence',base/'materials'
    events=json.loads((shots/'desktop-recording.json').read_text(encoding='utf-8'))['native_workflow']
    presentation(materials,shots,events)
    documents(materials,shots,events)
    thumbs=[]
    for basename in ('论衡_桌面项目答辩.pdf','论衡_技术方案与部署说明.pdf','论衡_生态使用与贡献说明.pdf'):
        path = materials / basename
        with fitz.open(path) as doc:
            for i,p in enumerate(doc):
                assert len(p.get_text().strip())>20
                pix=p.get_pixmap(matrix=fitz.Matrix(.65,.65),alpha=False)
                im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
                im.thumbnail((370,310))
                thumbs.append((path.stem,i+1,im))
    board=Image.new('RGB',(1140,345*((len(thumbs)+2)//3)),'#ecebe8')
    draw=ImageDraw.Draw(board)
    for index, (name,page,im) in enumerate(thumbs):
        x,y=(index%3)*380,(index//3)*345
        board.paste(im,(x+(380-im.width)//2,y))
        draw.text((x+7,y+314),f'{index+1} / p.{page}',fill='black')
    board.save(shots/'materials-preview.jpg')
    print(materials)
