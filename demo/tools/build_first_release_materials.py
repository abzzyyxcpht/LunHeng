"""Build the December local-judging slides and report without touching the previous release.

Run on Windows with PowerPoint, Microsoft YaHei, Pillow, pywin32, Markdown,
Playwright and a Chromium browser. PDFs are rendered from the actual PPTX or HTML.
"""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import markdown
from PIL import Image
from playwright.sync_api import sync_playwright
import win32com.client

from verify_v4_ui import launch

ROOT = Path(__file__).resolve().parents[1]
WORD_RUN = ROOT / '.local/runs/2026-12-01-Word稿件'
DEFAULT_OUT = ROOT / '.local/first-release/materials'
DECK = '论衡_项目答辩'
REPORT = '论衡_技术方案与部署说明'
INK, PAPER, MUTED, PURPLE, RED, RULE = '242129', 'FAF8F2', '54505A', '44335F', '913B32', 'D8D0C3'
FONT = 'Microsoft YaHei'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def evidence():
    dev = read(WORD_RUN/'开发验收.json')
    old = read(ROOT/'evidence/release/material_facts.json')
    swarm = read(ROOT/'evidence/workswarm_runtime_validation.json')
    flows = {c['case']: c for c in swarm['cases']}
    assert dev['commit'].startswith('b4f06f7') and dev['cli_report_matches_download_bytewise']
    assert dev['review_versions'][0]['confirmed'] == 1 and dev['review_versions'][1]['unverified'] == 3
    assert flows['explanation_only']['completed']['review']['summary']['resolved'] == 0
    assert flows['metric_correction']['completed']['review']['summary']['resolved'] == 1
    assert old['e2e_actionable_cases'] == 19 and old['e2e_clean_cases'] == 12
    start = read(DEFAULT_OUT.parent/'qa/WorkSwarm_等待作者.json')
    completed = read(DEFAULT_OUT.parent/'qa/WorkSwarm_复核完成.json')
    portable = read(DEFAULT_OUT.parent/'qa/portable.json')
    assert start['status'] == 'awaiting_author' and completed['status'] == 'completed'
    assert start['run_id'] == completed['run_id'] and completed['runtime']['model_calls'] == 0
    assert len(start['events']) == 11 and len(completed['events']) == portable['events'] == 26
    assert portable['verified'] and portable['resumed_after_exe_restart'] and portable['no_system_python_on_path']
    return dev, old


def rgb(code):
    return int.from_bytes(bytes.fromhex(code), byteorder='little')


def box(slide, x, y, w, h, color):
    shape = slide.Shapes.AddShape(1, x, y, w, h)
    shape.Fill.ForeColor.RGB = rgb(color)
    shape.Line.Visible = False
    return shape


def text(slide, value, x, y, w, h, size=18, color=INK, bold=False):
    shape = slide.Shapes.AddTextbox(1, x, y, w, h)
    tf = shape.TextFrame
    tf.AutoSize, tf.WordWrap = 0, -1
    tf.MarginTop = tf.MarginBottom = tf.MarginLeft = tf.MarginRight = 0
    run = tf.TextRange
    run.Text = value
    run.Font.Name = run.Font.NameFarEast = FONT
    run.Font.Size, run.Font.Bold, run.Font.Color.RGB = size, -1 if bold else 0, rgb(color)
    run.ParagraphFormat.SpaceAfter = 0
    return shape


def note(slide, message):
    slide.NotesPage.Shapes.Placeholders(2).TextFrame.TextRange.Text = message


def picture(slide, path, x, y, w, h):
    with Image.open(path) as source:
        scale = min(w / source.width, h / source.height)
        width, height = source.width * scale, source.height * scale
    return slide.Shapes.AddPicture(str(path), 0, -1, x+(w-width)/2, y+(h-height)/2, width, height)


def body(deck, title, subtitle, section):
    n = deck.Slides.Count + 1
    page = deck.Slides.Add(n, 12)
    page.HeadersFooters.SlideNumber.Visible = False
    page.FollowMasterBackground, page.DisplayMasterShapes = False, False
    page.Background.Fill.ForeColor.RGB = rgb(PAPER)
    text(page, title, 42, 31, 876, 51, 30, PURPLE, True)
    text(page, subtitle, 44, 85, 870, 42, 16, MUTED)
    box(page, 44, 500, 872, .8, RULE)
    text(page, '论衡  /  不爱吃冻梨队', 44, 511, 300, 17, 10, MUTED)
    text(page, section, 713, 511, 162, 17, 10, MUTED)
    text(page, f'{n:02d}', 890, 511, 30, 17, 10, PURPLE, True)
    return page


def table(slide, headers, rows, widths, y=158, height=190):
    left, width = 45, sum(widths)
    shape = slide.Shapes.AddTable(len(rows)+1, len(headers), left, y, width, height)
    t = shape.Table
    for j, w in enumerate(widths, 1):
        t.Columns(j).Width = w
    for i, row in enumerate([headers, *rows], 1):
        for j, value in enumerate(row, 1):
            c = t.Cell(i,j)
            c.Shape.Fill.ForeColor.RGB = rgb(PURPLE if i == 1 else ('F1EDE5' if i % 2 == 0 else PAPER))
            for border in (1, 2, 3, 4):
                c.Borders.Item(border).ForeColor.RGB = rgb(PAPER)
                c.Borders.Item(border).Weight = 1
            tf = c.Shape.TextFrame
            tf.MarginLeft, tf.MarginRight, tf.MarginTop, tf.MarginBottom = 10, 7, 3, 3
            tf.VerticalAnchor = 3
            r = tf.TextRange
            r.Text, r.Font.Name, r.Font.NameFarEast = str(value), FONT, FONT
            r.Font.Size, r.Font.Bold = 16, (-1 if i == 1 or j == 1 else 0)
            r.Font.Color.RGB = rgb('FFFFFF' if i == 1 else INK)
            r.ParagraphFormat.SpaceAfter = 0
    return t


def make_deck(out, zoom, workflow_shot, dev, old):
    source = ROOT/'submission_source/official_template.pptx'
    app = win32com.client.DispatchEx('PowerPoint.Application')
    doc = None
    try:
        # An untitled copy retains the competition template's theme, master and slide dimensions.
        doc = app.Presentations.Open(str(source), True, True, False)
        while doc.Slides.Count:
            doc.Slides(doc.Slides.Count).Delete()
        assert abs(doc.PageSetup.SlideWidth - 960) < 1 and abs(doc.PageSetup.SlideHeight - 540) < 1
        s = doc.Slides.Add(1, 12)
        s.HeadersFooters.SlideNumber.Visible = False
        s.FollowMasterBackground, s.DisplayMasterShapes = False, False
        s.Background.Fill.ForeColor.RGB = rgb(PURPLE)
        text(s, '科研方向   /   openJiuwen 智能体创新大赛', 54, 54, 650, 33, 17, 'E2D9EB')
        text(s, '论衡 LunHeng', 48, 155, 675, 104, 57, 'FFFFFF', True)
        text(s, '科研稿件的证据预审与修订复核', 54, 281, 676, 63, 27, 'FAF5EB')
        text(s, '不爱吃冻梨队', 55, 437, 650, 39, 18, 'E2D9EB')
        box(s, 738, 186, 140, 140, PAPER)
        picture(s, ROOT/'prototype/web/lunheng-seal.png', 750, 198, 116, 116)
        note(s, '面向机器学习论文投稿前自查。请从一个作者会遇到的实际问题讲起：更新结果表后，摘要还留着旧数值。图为论衡工作台印记。')

        s = body(doc, '摘要与表 1，相差一个百分点', 'XNet 合成 Word 短稿。两处文字报告同一模型在测试集上的准确率。', '原稿核对')
        text(s, '摘要', 47, 156, 200, 30, 17, MUTED)
        text(s, '92.4%', 43, 189, 331, 68, 43, RED, True)
        text(s, 'Word 第 3 段', 47, 259, 300, 30, 16)
        text(s, '表 1 · XNet 行', 47, 310, 300, 28, 17, MUTED)
        text(s, '91.4%', 43, 341, 331, 68, 43, PURPLE, True)
        text(s, '第 3 行第 2 列', 47, 411, 300, 30, 16)
        picture(s, zoom, 371, 135, 535, 334)
        note(s, '原件为 XNet_初稿.docx。截图裁自 2026-12-01 的 1440px 浏览器验收图 Word原文定位-1440.png。点“下一处”可从表格切到摘要。系统识别两值冲突，实际值由作者回查实验决定。')

        s = body(doc, '改回 91.4% 后，只关闭这张工单', '配套修订稿更正摘要。作者回应、双版本原文和关闭依据一同进入报告。', '作者复核')
        table(s, ['规则状态', '初稿 v1', '修订稿 v2'], [
            ['已确认', '1 项', '0 项'], ['已解决', '0 项', '1 项'], ['待核实', '3 项', '3 项'],
        ], [242, 160, 160], y=150, height=222)
        text(s, '仍需作者核对', 640, 149, 265, 33, 21, PURPLE, True)
        text(s, '训练与测试是否独立\r逐行预测能否复算准确率\r结论适用于哪些数据来源', 641, 201, 255, 148, 16)
        text(s, '同一审计包可在网页恢复，也可用 CLI 校验并还原作者报告。', 47, 415, 856, 48, 18)
        note(s, '这张工单是“正文与表格报告的同一数值对不上”。三项待核实源于随包短稿没有交付完整实验记录。12 月 1 日开发验收用同一双版本审计包生成的 CLI HTML 与网页下载逐字节一致。')

        s = body(doc, '作者回应后，WorkSwarm 续跑原任务', '本机 SwarmFlow 把并行核查和作者回应放在同一个可恢复的任务里。', 'openJiuwen 生态')
        for i,(heading,description) in enumerate([
            ('接收材料','登记本次输入\r保存稿件与实验绑定'),
            ('并行核查','按角色调用规则工具\r记录工单与原文依据'),
            ('等待作者','写入等待点\r允许保存后再继续'),
            ('恢复执行','提交回应与修订材料\r用同一任务编号复核')]):
            x=46+i*224
            text(s, heading,x,164,203,38,23,PURPLE,True)
            box(s,x,210,190,1.5,RULE)
            text(s,description,x,231,200,83,17)
        text(s, '实机对照', 46, 340, 198, 34, 19, RED, True)
        text(s, '2026 年 10 月的两次本机记录中，仅补说明关闭 0 项，修正报告指标关闭 1 项。', 46, 387, 856, 75, 19)
        note(s, '历史证据 workswarm_runtime_validation.json 的 explanation_only 与 metric_correction 各有启动、等待、恢复及最终 journal。SDK 为 WorkSwarm 0.2.7。12 月 1 日浏览器验收另有两次本机框架运行。这里展示本机 SDK 能力，云服务部署尚待验证。')

        s = body(doc, '同一任务从等待作者运行到复核完成', '12 月 2 日，本机 WorkSwarm 对 Word 稿例的实机记录。', '任务记录')
        text(s, '等待作者', 46, 155, 250, 35, 19, MUTED)
        text(s, '11 条事件', 43, 196, 310, 60, 34, PURPLE, True)
        text(s, '复核完成', 46, 285, 250, 35, 19, MUTED)
        text(s, '26 条事件', 43, 326, 310, 60, 34, PURPLE, True)
        text(s, '恢复后累计事件数', 47, 393, 285, 37, 16)
        picture(s, workflow_shot, 368, 148, 537, 298)
        text(s, '任务编号前缀 lh_5b0188e9　/　关闭 1 项，待核实 3 项　/　外部模型调用 0 次', 47, 467, 856, 27, 13, MUTED)
        note(s, '画面取自 2026-12-02 本地演示视频「定向复核」段落，保留工作台原始结果面板。11 与 26 是同一任务两个时点的累计事件数。独立便携运行验收也验证了重启后恢复，未部署 WorkSwarm 云服务。')

        s = body(doc, '规则发现矛盾，模型意见交给作者判断', '历史冻结集共有 36 个合成案例，其中 19 例有可处理问题、12 例为干净样本。', '历史评测')
        table(s, ['历史配置', '19 个问题样本中检出', '干净样本上的观察'], [
            ['确定性规则', f"{old['e2e_detected_cases']} / 19", '0 / 12 触发误报'],
            ['规则与语义候选合并', f"{old['combined_detected_cases']} / 19", '干净样本共收到 6 条语义候选'],
            ['同一模型扮演四个评审角色', '19 / 19', '12 / 12 均触发提示'],
        ], [279, 234, 357], y=148, height=225)
        text(s, '样本由设计者标注。历史评审团共尝试 296 次模型请求，其中包含格式修复。', 46, 405, 851, 65, 16, MUTED)
        note(s, '数据来自 2026-11-06 material_facts.json 和对应冻结原始记录。36 例中另有 5 例属于其他口径；19 与 12 是不同指标的分母。评审团在问题样本上检出更广，也在全部干净样本产生提示，故模型建议逐条保留原文、分歧和作者处置。此处没有将历史指标推广到真实投稿总体。')

        s = body(doc, '从工单回到原文，也能把复核记录带走', '2026 年 12 月 1 日开发验收，版本 b4f06f7。', '开发验收')
        for i,(value,label,caption) in enumerate([
            (str(dev['backend_tests_passed']), '后端回归', '规则、导入、版本记录等用例'),
            (str(sum(dev['browser_checks'].values())), '浏览器检查', '六组流程，含桌面与窄屏走查'),
            (str(dev['tool_tests_passed']), '工具测试', '命令行及开发工具配套验证')]):
            x=47+i*298
            text(s,value,x,156,258,73,49,PURPLE,True)
            text(s,label,x,242,245,41,22,INK,True)
            text(s,caption,x,296,251,60,16,MUTED)
        text(s,'真实 Word 文件往返后仍可定位单元格。浏览器记录 0 个错误、0 次外部模型调用。',47,398,848,75,18)
        note(s, '12 月 1 日开发验收 JSON 与浏览器验收 JSON 记录上述数量；工程验收衡量功能与交互，论文问题检出表现另见上一页。标准库开发快照对 Word 案例 check/recheck/verify/report 的退出码为 1/0/0/0。')

        s = body(doc, '从评审包打开一份稿，核对一次修订', '本机演示可直接从随包 Word 稿例开始。', '现场演示')
        for i,(n,label,detail) in enumerate([
            ('01','打开工作台','解压整个提交包，双击根目录的「论衡.exe」。'),
            ('02','核对数字','打开稿例目录，选 XNet 的 Word 短稿。开始核查，再点「核对正文与表格」。'),
            ('03','复核并交付','载入 Word 修订稿，提交作者回应。打开作者报告查看关闭依据，导出审计 JSON。')]):
            y=150+i*90
            text(s,n,46,y,56,45,23,RED,True)
            text(s,label,111,y,200,43,21,PURPLE,True)
            text(s,detail,327,y,579,66,17)
        text(s,'适用场景：课题组内部的投稿前自查与共同作者复核。真实使用中的核查耗时和无效提醒率仍需独立试点测量。',46,436,854,52,15,MUTED)
        note(s,'按本地评审导览操作。对需要编排、原 PDF 或在线模型的演示，请参考同包技术方案与部署说明。')
        pptx = out/f'{DECK}.pptx'
        doc.SaveAs(str(pptx), 24)
        doc.SaveAs(str(out/f'{DECK}.pdf'), 32)
    finally:
        if doc is not None:
            doc.Close()
        app.Quit()


CSS = """
@page{size:A4;margin:0} *{box-sizing:border-box} body{margin:0;color:#242129;font:14.5px/1.65 "Microsoft YaHei",sans-serif}
.page{position:relative;width:210mm;height:297mm;padding:16mm 19mm 20mm;break-after:page}.page:last-child{break-after:auto}
header{font-size:11px;color:#665b72;border-bottom:1px solid #d8d0c3;padding-bottom:3mm;margin-bottom:7mm}
h1,h2,h3{color:#44335f}h1{font-size:32px;line-height:1.3;margin:0 0 4mm}h2{font-size:25px;line-height:1.4;margin:0 0 5mm}
h3{font-size:18px;line-height:1.4;margin:5mm 0 1.8mm}p{margin:0 0 2.5mm}strong{font-weight:600}
table{border-collapse:collapse;width:100%;font-size:13.7px;line-height:1.55;margin:3mm 0 4mm}td,th{text-align:left;padding:2mm 2.5mm;border-bottom:1px solid #d8d0c3;vertical-align:top}
th{color:#fff;background:#44335f;font-weight:600}tr:nth-child(even){background:#f6f3ee}
ul,ol{padding-left:6mm;margin:2mm 0 3mm}li{margin-bottom:1mm}code,pre{font-family:Consolas,"Microsoft YaHei",monospace;font-size:12.2px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2eee7;padding:3mm;line-height:1.6}
figure{margin:4mm 0}figure img{display:block;max-width:100%;object-fit:contain}figcaption,.small{font-size:12px;color:#5b565d}
footer{position:absolute;left:19mm;right:19mm;bottom:10mm;border-top:1px solid #d8d0c3;padding-top:2mm;display:flex;justify-content:space-between;color:#615665;font-size:11px}
"""


def make_report(out, zoom):
    source = (ROOT/'submission_source/first_release_report.md').read_text(encoding='utf-8')
    pages = source.split('\n<!-- page -->\n')
    sections = []
    for index, fragment in enumerate(pages, 1):
        fragment = fragment.replace('WORD_FIGURE', zoom.as_uri())
        content = markdown.markdown(fragment, extensions=['tables', 'fenced_code'])
        sections.append(f'<section class="page"><header>论衡 LunHeng　/　不爱吃冻梨队</header>'
                        f'<article>{content}</article><footer><span>技术方案与部署说明</span>'
                        f'<span>{index:02d} / {len(pages):02d}</span></footer></section>')
    doc = f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{escape(REPORT)}</title><style>{CSS}</style>{"".join(sections)}</html>'
    html = zoom.parent/'report.html'
    html.write_text(doc, encoding='utf-8')
    with sync_playwright() as pw:
        browser = launch(pw)
        try:
            page = browser.new_page()
            page.goto(html.as_uri(), wait_until='networkidle')
            page.emulate_media(media='print')
            for section in page.locator('.page').all():
                assert section.evaluate("s=>s.querySelector('article').getBoundingClientRect().bottom+12<s.querySelector('footer').getBoundingClientRect().top"), 'report content exceeds page'
            assert page.locator('img').evaluate_all('imgs=>imgs.every(i=>i.complete && i.naturalWidth>0)')
            page.pdf(path=str(out/f'{REPORT}.pdf'), print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    dev, old = evidence()
    with tempfile.TemporaryDirectory(prefix='lunheng-first-materials-') as temp:
        zoom = Path(temp)/'word-source.png'
        with Image.open(WORD_RUN/'Word原文定位-1440.png') as img:
            assert img.size == (1440, 1000)
            img.crop((275, 171, 791, 553)).save(zoom)
        recording = read(DEFAULT_OUT.parent/'qa/演示视频验收.json')
        scene = next(s for s in recording['scenes'] if s['title'] == '定向复核')
        frame = Path(temp)/'video.png'
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:
                ffmpeg = str(next((ROOT/'.venv/Lib/site-packages/imageio_ffmpeg/binaries').glob('ffmpeg*.exe')))
        subprocess.run([ffmpeg, '-v', 'error', '-ss', str(scene['start']+.79*scene['duration']),
                        '-i', str(DEFAULT_OUT/recording['file']), '-frames:v', '1', str(frame)], check=True)
        shot = Path(temp)/'workswarm.png'
        with Image.open(frame) as img:
            assert img.size == (1360, 872)
            img.crop((264, 129, 1331, 644)).save(shot)
        make_deck(out, zoom, shot, dev, old)
        make_report(out, zoom)
    print(out)


if __name__ == '__main__':
    main()
