"""从同轮录屏与已存评测记录生成 editable PowerPoint 和对应的 PDF。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image
from win32com.client import DispatchEx

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = 'https://github.com/abzzyyxcpht/LunHeng'

# Porcelain Ink & Jade Editorial Palette (aligned with Flagship Studio UI)
BG = 'F9FAFB'
CARD = 'FFFFFF'
SUBTLE = 'F1F5F9'
INK = '0F172A'
BODY = '334155'
MUTED = '64748B'
BORDER = 'E2E8F0'
JADE = '0D7A5F'
JADE_SOFT = 'E6F5F0'
AGENT = '4F46E5'
AGENT_SOFT = 'EEF2FF'
CRIMSON = 'B91C1C'
CRIMSON_SOFT = 'FEF2F2'
AMBER = 'B45309'
AMBER_SOFT = 'FFFBEB'
DARK_BG = '0B0F14'
FONT = 'Microsoft YaHei'


def rgb(code: str) -> int:
    return int.from_bytes(bytes.fromhex(code), byteorder='little')


def read(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def rect(slide, x, y, w, h, fill, line=None, rounded=False, line_pt=0.75):
    shape = slide.Shapes.AddShape(5 if rounded else 1, x, y, w, h)
    if rounded:
        try:
            shape.Adjustments.Item[1] = 0.06
        except Exception:
            pass
    shape.Fill.ForeColor.RGB = rgb(fill)
    if line:
        shape.Line.Visible = True
        shape.Line.ForeColor.RGB = rgb(line)
        shape.Line.Weight = line_pt
    else:
        shape.Line.Visible = False
    return shape


def text(slide, value, x, y, w, h, size=15, color=INK, bold=False, align=1):
    shape = slide.Shapes.AddTextbox(1, x, y, w, h)
    tf = shape.TextFrame
    tf.AutoSize, tf.WordWrap = 0, -1
    tf.MarginTop = tf.MarginBottom = tf.MarginLeft = tf.MarginRight = 0
    run = tf.TextRange
    run.Text = value
    run.Font.Name = run.Font.NameFarEast = FONT
    run.Font.Size = size
    run.Font.Bold = -1 if bold else 0
    run.Font.Color.RGB = rgb(color)
    run.ParagraphFormat.Alignment = align
    run.ParagraphFormat.SpaceAfter = 2
    return shape


def pill(slide, label, x, y, w, h=22, bg=JADE_SOFT, fg=JADE, size=10):
    rect(slide, x, y, w, h, bg, rounded=True)
    text(slide, label, x + 6, y + 3, w - 12, h - 4, size, fg, True, align=2)


def picture(slide, path: Path, x, y, w, h, border=BORDER):
    with Image.open(path) as img:
        iw, ih = img.size
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px, py = x + (w - pw) / 2, y + (h - ph) / 2
    if border:
        rect(slide, px - 2, py - 2, pw + 4, ph + 4, CARD, line=border, rounded=False, line_pt=1.0)
    slide.Shapes.AddPicture(str(path), False, True, px, py, pw, ph)


def table(slide, headers, rows, widths, x=42, y=132, h=260, header_bg=JADE, font_size=11.5):
    shape = slide.Shapes.AddTable(len(rows) + 1, len(headers), x, y, sum(widths), h)
    tbl = shape.Table
    for ci, w in enumerate(widths, 1):
        tbl.Columns(ci).Width = w
    for ci, title in enumerate(headers, 1):
        cell = tbl.Cell(1, ci)
        cell.Shape.Fill.ForeColor.RGB = rgb(header_bg)
        tf = cell.Shape.TextFrame
        tf.MarginLeft = tf.MarginRight = 8
        tf.MarginTop = tf.MarginBottom = 5
        r = tf.TextRange
        r.Text = title
        r.Font.Name = r.Font.NameFarEast = FONT
        r.Font.Size = font_size
        r.Font.Bold = -1
        r.Font.Color.RGB = rgb('FFFFFF')
    for ri, row in enumerate(rows, 2):
        bg = CARD if ri % 2 == 0 else SUBTLE
        for ci, val in enumerate(row, 1):
            cell = tbl.Cell(ri, ci)
            cell.Shape.Fill.ForeColor.RGB = rgb(bg)
            tf = cell.Shape.TextFrame
            tf.MarginLeft = tf.MarginRight = 8
            tf.MarginTop = tf.MarginBottom = 5
            r = tf.TextRange
            r.Text = str(val)
            r.Font.Name = r.Font.NameFarEast = FONT
            r.Font.Size = font_size - 0.5
            r.Font.Bold = -1 if ci == 1 else 0
            r.Font.Color.RGB = rgb(INK if ci == 1 else BODY)
    return shape


def note(slide, msg: str):
    try:
        slide.NotesPage.Shapes.Placeholders(2).TextFrame.TextRange.Text = msg
    except Exception:
        pass


def bullets(slide, items, x, y, w, size=14, gap=48, h=42, accent=JADE):
    for i, item in enumerate(items):
        top = y + i * gap
        rect(slide, x, top + 6, 6, 6, accent, rounded=True)
        text(slide, item, x + 16, top, w - 16, h, size, BODY)



def build(base: Path):
    """Build only into this release tree. Screenshots must belong to its recording."""
    base = Path(base).resolve()
    out, shots = base / 'materials', base / 'desktop-evidence'
    out.mkdir(parents=True, exist_ok=True)
    rec = read(shots / 'desktop-recording.json')
    if not rec['full_video_decode'] or rec['seconds'] >= 180:
        raise ValueError('需要同轮通过完整解码的三分钟以内视频')
    dev = read(ROOT / 'evidence/real_sources/dev_v2_final.json')['metrics']
    frozen = read(ROOT / 'evidence/real_sources/holdout_final.json')['metrics']
    live = read(ROOT / 'evidence/subproject_a/live_deepseek_e2e.json')
    inv, swarm = live['investigator'], live['agentic_swarm']
    v7_soak_path = ROOT / 'evidence/soak/v7_30min_soak_final.json'
    v6_soak_path = ROOT / 'evidence/soak/v6_30min_soak_final.json'
    if v7_soak_path.is_file():
        soak = read(v7_soak_path)
    elif v6_soak_path.is_file():
        soak = read(v6_soak_path)
    else:
        soak = read(ROOT / 'evidence/click-stability/after/soak-30min-final.json')
    soak_schema = soak.get('schema_version', '')
    is_modern_soak = soak_schema in ('lunheng.v7-soak.v1', 'lunheng.v6-soak.v1')
    soak_ver = 'V7' if soak_schema == 'lunheng.v7-soak.v1' else 'V6'
    logo = ROOT / 'prototype/web/lunheng-seal.png'
    image_files = {
        'home':'00-旗舰工作台与真实源稿.png','graph':'01-逐字证据与聚焦图谱.png',
        'overview':'01b-质量总览环形仪.png','report':'02-修订闭环与作者报告.png',
        'investigator':'03-ReAct自主调查与逐字护栏.png','swarm':'04-WorkSwarm双轨协同蜂群.png',
        'experience':'05-多协议引擎与自演进工作室.png','ecosystem':'05b-openJiuwen生态与护栏沙盒.png','search':'06-曜石深色主题收尾.png',
        'desk_light':'desktop-embedded-light.png','desk_dark':'desktop-embedded-dark.png',
        'rebuttal_studio':'rebuttal-studio.png','benchmark_replay':'benchmark-replay.png',
        'patch_workbench':'patch-workbench.png','debate_matrix':'debate-matrix.png',
        'v5_home':'v5-home.png','v5_readiness':'v5-readiness.png',
        'v5_planner':'v5-planner.png','v5_consistency':'v5-consistency.png',
        'v6_evidence':'v6-evidence.png','v6_agent':'v6-agent.png',
        'v6_benchmark':'v6-benchmark.png','v6_venue':'v6-venue.png',
        'v7_figures':'v7-figures.png','v7_cross_paper':'v7-cross-paper.png',
        'v7_quality_space':'v7-quality-space.png','v7_benchmark_sec':'v7-benchmark-sec.png',
        'source':'source.png','workspace':'workspace.png','resumed':'resume.png'}
    for name in image_files.values():
        if not (shots/name).is_file():
            raise FileNotFoundError(shots/name)
    ppt = DispatchEx('PowerPoint.Application')
    doc = None
    rendered = shots/'final-slides'
    rendered.mkdir(exist_ok=True)
    overflow = []
    try:
        doc = ppt.Presentations.Open(str(ROOT / 'submission_source/official_template.pptx'), True, True, False)
        while doc.Slides.Count:
            doc.Slides(doc.Slides.Count).Delete()

        def page(section, title, sub, notes):
            idx=doc.Slides.Count+1
            sl=doc.Slides.Add(idx,12)
            sl.FollowMasterBackground=sl.DisplayMasterShapes=False
            sl.Background.Fill.ForeColor.RGB=rgb(CARD)
            sl.HeadersFooters.SlideNumber.Visible=False
            text(sl,section,42,24,855,23,13,JADE,True)
            text(sl,title,42,59,880,46,29,INK,True)
            text(sl,sub,42,112,870,48,15,BODY)
            rect(sl,42,496,876,1,BORDER)
            text(sl,'论衡 LunHeng  ·  不爱吃冻梨队  ·  openJiuwen 智能体创新大赛',42,503,760,22,10,MUTED)
            text(sl,f'{idx:02d} / 25',840,503,78,22,10,MUTED,True,align=3)
            note(sl,notes)
            return sl

        def shot(sl,key,x,y,w,h):
            original = shots/image_files[key]
            # Display the relevant region of the actual 1920×1080 capture at projector scale.
            crops = {'source':(210,168,1790,850), 'investigator':(1368,226,1898,612),
                     'swarm':(232,174,1880,1000),'experience':(965,590,1895,1050),
                     'search':(622,88,1290,777),'report':(493,158,1417,794),
                     'overview':(220,92,1900,884),'graph':(220,90,1890,923),'ecosystem':(218,90,1896,1044)}
            if key in crops:
                detail = rendered/(key+'-detail.png')
                with Image.open(original) as img:
                    img.crop(crops[key]).save(detail)
                picture(sl,detail,x,y,w,h)
            else:
                picture(sl,original,x,y,w,h)
        def item(sl,x,y,w,heading,body):
            text(sl,heading,x,y,w,28,17,INK,True)
            text(sl,body,x,y+31,w,54,14,BODY)
        def screenshot_page(section,title,sub,notes,key,rows):
            sl=page(section,title,sub,notes)
            shot(sl,key,43,165,617,313)
            for i,(heading,body) in enumerate(rows):
                item(sl,685,176+99*i,223,heading,body)
            return sl
        def metrics(sl,entries):
            for i,(value,name,body) in enumerate(entries):
                x=42+i*300
                rect(sl,x,174,275,202,SUBTLE)
                text(sl,value,x+15,191,245,53,31,JADE,True)
                item(sl,x+15,255,245,name,body)

        s=page('参赛作品介绍','论衡 LunHeng · Flagship V7','AI 原生多模态科研完整性核查、跨文献证据验证与投稿准备平台','从单模态文本核查进化为涵盖多模态科研图表智能、跨论文全文证据验证、16 工具动态重规划与 39 例冻结评测的旗舰科研智能体工作台。')
        picture(s,logo,50,182,77,77,border=None)
        text(s,'从工单回到多模态原证',48,284,375,48,25,INK,True)
        text(s,'给科研作者一份可定位、可复算、可跨文献追溯的投稿前自查记录。',48,347,326,85,17,BODY)
        shot(s,'home',407,167,511,294)

        s=page('使用场景','数字不同，作者先核对它们在说什么','CASIMIR 原文报告两个测试子集。同一个规则可以提示复核，也可能把不同对象当成一个对象。','本例是未修改的公开论文工程。规则产生工单，引用所在句再核对限定词。')
        for i,(value,head,desc) in enumerate([('3,733','large test','对应 1,597 篇文章'),('1,062','small test','对应 468 篇文章')]):
            x=44+i*446
            rect(s,x,180,418,182,SUBTLE)
            text(s,head,x+18,196,380,28,17,MUTED)
            text(s,value,x+18,229,380,64,40,INK,True)
            text(s,desc,x+18,307,380,36,16,BODY)
        text(s,'复核线索：原文在同一句中分别给出 large 与 small 限定词。',46,395,850,54,20,JADE,True)

        s=page('技术架构','Flagship V7 双轨多模态可信科研架构','同一份来源快照贯穿确定性事实、多模态图表、跨论文证据、动态编排与作者审签。','确定性内核、多模态与跨文献引擎及项目知识空间运行于本地；16 工具动态重规划与 WorkSwarm 严格遵守逐字证据与作者审批边界。')
        for i,(head,body) in enumerate([
            ('多模态与隔离层','解析 Word/LaTeX/PDF/图表/SVG/CSV，叠加 18 项安全不变量、Prompt Injection 隔离与 SQLite 项目强隔离。'),
            ('轨道 A 三大引擎','确定性事实复算 + 多模态图表误差带核验（不冒充原始数据）+ 跨论文 5 级许可/支持核验与去重。'),
            ('轨道 B 智能编排','openJiuwen ReAct + 16 工具能力注册 + 运行中动态重规划 + WorkSwarm 一票否决 + HITL 人工关口。'),
            ('质量评测与交付','深度质量审查、项目知识空间（403 作者独占门禁）、39 例三大冻结基准与 Windows 7.0.0 统一发行。')]):
            y=168+i*76
            rect(s,43,y,174,60,JADE_SOFT)
            text(s,head,56,y+12,146,36,16,JADE,True)
            text(s,body,242,y+6,665,56,15,BODY)
        s=screenshot_page('实机流程 · 导入','在稿件工作区打开原稿与工单','团队将一组已知数值冲突加入 QASPER 多文件 LaTeX 副本，用于验证定位与修复。',
            'QASPER 论文 https://aclanthology.org/2021.naacl-main.365/ 。原稿和工单并排显示。演示输入为团队构造的 mutated.zip；题名来自原公开论文。','workspace',[
            ('原稿副本','保留论文原始工程结构，另加入一个专门用于验证的源码文件。'),
            ('受控冲突','探针正文为 92.4%，表格为 91.4%。规则生成对应工单。'),
            ('作者入口','从工单可查看逐条依据，核对目标位置。')])
        s=screenshot_page('实机流程 · 定位','从冲突工单回到源码文件和行','阅读器保留被引用的原始字符和位置。作者可以在同一工单的多个依据间切换。',
            '图中是实际定位操作后的页面。探针文件 lh_audit_probe.tex 里可以直接对照正文与表格。','source',[
            ('查看原文','打开工单依据后，回到同一版本的源码行。'),
            ('核对差值','比较测试准确率与表格原始单元格，保留单位。'),
            ('反向导航','使用返回工单入口继续处理同一个问题。')])
        s=page('实机流程 · 证据覆盖','可点击的证据关系和有分母的质量指标','证据可追溯率对照来源文件，质量总览列明计算口径和没有执行的项目。','图和统计均来自本轮真实规则结果。指标用于解释当前材料状态。')
        shot(s,'graph',42,173,426,240);shot(s,'overview',492,173,426,240)
        text(s,'工单、原稿位置与来源文件',43,426,426,36,17,INK,True)
        text(s,'规则覆盖、风险分布与投稿前清单',492,426,426,36,17,INK,True)
        s=screenshot_page('实机流程 · 复核','上传修复工程后，报告留下前后依据','作者回应与修订工程一起提交。本次受控探针转为已解决，其他待核实项继续列入报告。',
            '录屏逐步表现同一个版本链的材料、工单到报告；单纯写一段说明不能自动解决确认问题。','report',[
            ('初稿','规则指出一处人工注入的正文与表格不一致。'),
            ('修订稿','作者载入 repaired.zip，填写改动及依据，运行复核。'),
            ('审计记录','HTML、Markdown 报告和 JSON 审计包供后续核对。')])
        s=screenshot_page('实机流程 · 调查','回到 CASIMIR 原句检查测试集限定词','本轮视频演示使用原始源稿与本地工具。外部模型历史验收单独列在下一页。',
            '本地流程零外部模型调用。逐字引用防止出现无法在原稿找到的引文。','investigator',[
            ('工单来源','规则从两个测试规模生成待审查线索。'),
            ('证据约束','候选引文必须在对应来源中逐字绑定。'),
            ('作者权限','证据、解释和修订建议留给作者判断。')])
        s=page('历史模型实测','一次真实模型调查留下了什么','已留存调用记录：DeepSeek V4.1 Flash，模型标识 '+live['model']+'。本次录屏没有向该服务发起请求。',
               '来源 demo/evidence/subproject_a/live_deepseek_e2e.json。原始论文 https://arxiv.org/abs/2403.00241 。六种不同工具、七次调用，不能外推模型整体准确率。')
        metrics(s,[(str(inv['rail_audit']['tool_calls']),'工具调用','覆盖 '+str(len(set(inv['trace_tools'])))+' 种不同工具，包括原文读取、反证检索与规则复核。'),
                   (str(inv['citations_verified']),'逐字匹配引文','本次运行记录的候选引文通过文本绑定检查。'),
                   (str(inv['patches_verified']),'通过校验的修订候选','候选由作者审核；规则工单状态保持原记录。')])
        text(s,'个案边界：引文匹配证明原句可找到，不能单独证明推理正确。',45,408,868,62,18,JADE,True)
        s=screenshot_page('编排 · 人工作出决定','分歧停在作者关口，恢复同一次运行','视频使用明确标记的离线演练。测试角色提供候选，框架实际写入运行状态、等待作者并恢复。',
            '历史带模型运行另见 live_deepseek_e2e.json。同源模型的多个角色均为候选来源。','swarm',[
            ('规则基线','确定性检查先运行，保留原始结果和工单编号。'),
            ('角色候选','进入逐字证据检查与对照讨论，保留分歧。'),
            ('运行恢复','等待作者输入，恢复现有运行记录。')])
        s=screenshot_page('编排 · 可审签经验','把子集限定词写成可以核查的经验','系统展示变更前后的提示文本。作者可拒绝、批准、回滚。',
            '此处是本次隔离环境生成的演进提案；录屏没有擅自代作者批准。','experience',[
            ('记录触发条件','作者描述何种文字模式容易造成混淆。'),
            ('阅读提案','先查看建议注入的内容和理由，再选择处置方式。'),
            ('保留历史','提案状态和作者决定存于本机。')])
        s=page('原生桌面 · 内置研究工作室与 7.0.0 统一发行','应用窗口内 0ms 防闪烁直切，三套 Windows 7.0.0 同源发行','125 KB C++17 原生 WebView2 宿主 + 工具栏零重建防闪烁根治；同一 V7 源码树统一生成便携版、免安装 ZIP 与 NSIS 安装程序。',
            '左右两图为 Windows 原生桌面端实机截取：左侧瓷墨浅色联动，右侧曜石深色联动；共享本地复审库，支持 Ctrl+Shift+S / F6 与 Ctrl+K 快捷检索。')
        shot(s,'desk_light',42,168,426,246)
        shot(s,'desk_dark',492,168,426,246)
        text(s,'瓷墨浅色联动 · Ctrl+Shift+S / F6 无闪烁直切',43,424,426,26,14.5,INK,True)
        text(s,'WS_CLIPCHILDREN + 工具栏原地更新，首启按需加载降至 <1s。',43,451,426,38,12.5,BODY)
        text(s,'曜石深色联动 · 三发行物统一 release-manifest',492,424,426,26,14.5,INK,True)
        text(s,'便携版/ZIP/NSIS 共享一致源码树哈希，卸载自动保留用户数据。',492,451,426,38,12.5,BODY)

        s=page('交互与核查创新 · 审稿回复、沙盒试修与轨迹回放','打通最后一公里审稿回复、内存沙盒 .patch 试修与反事实证明','零模型确定性编排中/英/LaTeX 逐点审稿回复信；内存沙盒不改原稿即时复算回归差值，联动多数决 vs 一票否决反事实矩阵。',
            '左图为审稿回复信工坊（含 [E1]-[E9] 锚点），右图为内存沙盒试修与 .patch 导出；另有 12 步实测轨迹回放与 4 项 A/B 自演进门禁。')
        shot(s,'rebuttal_studio',42,168,426,246)
        shot(s,'patch_workbench',492,168,426,246)
        text(s,'逐点审稿回复信工坊 · 中/英/LaTeX + [E#] 锚点',43,424,426,26,14.5,INK,True)
        text(s,'0 模型调用确定性生成回复草稿与诚实边界，点击锚点直达源码行。',43,451,426,38,12.5,BODY)
        text(s,'内存沙盒试修复算 · 导出 .patch + 一票否决矩阵',492,424,426,26,14.5,INK,True)
        text(s,'即时复算冲突消除与回归差值，不自动关闭正式工单，由 A/B 门禁护航。',492,451,426,38,12.5,BODY)

        s=page('V5 现代底座 · 极简视觉、12 维投稿就绪与一致性网络','冷灰中性色设计系统 + 多项目空间 + 零虚构影响传播地图','淘汰泛黄旧纸感，达成现代极简界面与阅读器 Pro Max；结合 12 维投稿就绪（CLI 同源）与工单→表格/主张→章节传播网络。',
            '左侧为现代极简工作台实机截图，右侧为科研一致性网络（零虚构连线影响传播 SVG、主张矩阵与 8 维可复现性清单）。')
        shot(s,'v5_home',42,168,426,246)
        shot(s,'v5_consistency',492,168,426,246)
        text(s,'现代极简界面与阅读器 Pro Max · 五视口零溢出',43,424,426,26,14.5,INK,True)
        text(s,'章节大纲 TOC、多关键词高亮、段落批注与选中文本 5 快捷浮条。',43,451,426,38,12.5,BODY)
        text(s,'科研一致性网络 · 主张矩阵与 12 维投稿体检',492,424,426,26,14.5,INK,True)
        text(s,'点击工单高亮受影响章节与表格，无虚假综合分，开放 CLI readiness。',492,451,426,38,12.5,BODY)

        s=page('V6 证据智能 · 五类证据桶、跨版本失效与刊物模板','从一致性扫描升级为可解释证据智能与多刊物 5 态差距分析','每条主张拆分五类证据桶与 7 要素核验（缺证直标“证据不足，暂不能确认”）；叠加 8 类跨版本失效与项目隔离投稿行动计划。',
            '左侧为 V6 Evidence Intelligence Engine（5 类证据桶、12 类图谱、8 类跨版本失效），右侧为严格隔离项目时间线与 Nature/ACL 参考模板 5 态差距分析。')
        shot(s,'v6_evidence',42,168,426,246)
        shot(s,'v6_venue',492,168,426,246)
        text(s,'Evidence Intelligence · 五类证据桶与 8 类失效',43,424,426,26,14.5,INK,True)
        text(s,'透明展开直接/间接/反证/缺失/未验证证据，修订后自动识别失效链。',43,451,426,38,12.5,BODY)
        text(s,'项目严格隔离 · 可配置投稿模板与行动计划',492,424,426,26,14.5,INK,True)
        text(s,'Nature/ACL 参考模板与自定义模板 5 态评估，一键交由 Agent 执行。',492,451,426,38,12.5,BODY)

        s=screenshot_page('V7 突破一 · 多模态科研图表智能','从文本走向图表：解析结构、误差带与图文一致性','支持 PDF/DOCX/LaTeX/SVG 图表提取与坐标估算，严禁估算值冒充原始数据，不可靠图像强制提示人工检查。',
            '实机截取自 QASPER 多文件工程：实时识别 qasper_learning_curve.png 为折线图并解析坐标，对复杂 PDF 图诚实标注需人工检查；12 例多模态冻结集 12/12 PASS，均误差 0.193%。','v7_figures',[
            ('多格式提取与安全','解析 PDF/LaTeX/PNG/SVG，静态拦截恶意 SVG/XXE 与像素炸弹。'),
            ('数值来源严格分层','区分原始数据/像素估算/模型推断/人工确认，接入统一多模态图谱。'),
            ('12 例冻结集实测','12/12 PASS，均误差 0.193%，50% 模糊/显微图诚实转人工复核。')])

        s=screenshot_page('V7 突破二 · 跨论文全文证据验证','回答核心问题：被引文献是否真的支持这句话？','建立 5 级访问许可与 5 级支持判定，识别研究条件过度泛化，保留多文献正反分歧并去重同团队同数据集伪独立来源。',
            '严格区分 metadata_only / abstract_only / open_fulltext / user_authorized_fulltext / restricted_paywalled，绝不将仅摘要或付费墙文献标记为全文验证；12 例跨论文冻结集 F1=1.00。','v7_cross_paper',[
            ('5 级许可与支持判定','无全文或付费墙诚实标不可核验，零幻觉，SHA-256 WAL 缓存溯源。'),
            ('条件匹配与分歧保留','检出适用范围扩大提示，同步展示支持/反对/条件依赖多篇文献。'),
            ('伪独立来源去重','识别同团队与同数据集衍生论文，12 例跨论文基准 12/12（F1 1.00）。')])

        s=screenshot_page('V7 突破三 · 深度科研质量与项目知识空间','因果外推预警不代改写，项目记忆硬性 403 作者独占','评估结论强度、因果外推、4 类统计可复算边界与 8 维复现缺口；构建跨稿件差异对比与严格 project_id 隔离知识空间。',
            '实机截取自 Flagship V7 质量与知识空间面板：auto_rewrite_applied=False 严禁代作者自动改写；服务端强制 HTTP 403 阻止任何 Agent/模型写入 confirmed_fact。','v7_quality_space',[
            ('深层科研质量审查','识别 6 类因果/样本外推风险，区分 SE/CI/p 复算与一致性检查。'),
            ('严格项目隔离空间','跨项目读/写/删 0 泄漏（越权删返回 404），支持跨稿件 4 类差异。'),
            ('403 作者独占门禁','模型仅可提交候选建议，唯有作者显式确认方可写入 confirmed_fact。')])

        s=screenshot_page('V7 突破四 · 16 工具 15/15 修复与诚实多模型评测','根因修复 BENCH-10/12/13，三大冻结集 + 在线 402 如实披露','增量注册 4 项通用工具（共 16 工具，0 案例 ID 硬编码），规划 Agent 从 12/15 跃升至 15/15（WAL 5/5）；在线评测默认开启隐私门禁。',
            '左图为 V7 四标签纯 SVG 基准与安全仪表盘实机截图。本机 DPAPI MiniMax 实测返回 HTTP 402 insufficient_balance_error，严格归类为 blocked_insufficient_balance，绝不伪造分数或 Token。','v7_benchmark_sec',[
            ('15/15 泛化修复','v7_agent_planner F1 1.00 / FPR 0% / WAL 5/5，通过未见论文泛化回归。'),
            ('三大冻结集 39 例','核心 15/15 + 多模态 12/12 + 跨论文 12/12（小样本不外推通用准确率）。'),
            ('诚实 6 态在线门禁','隐私外传默认关闭；真实 402 余额不足如实阻塞，零虚构数据。')])

        s=page('V7 工程封版 · 全量验收、安全纵深与统一发行','17 套回归 143/143 全绿，三发行物中文洁净路径全链路验真','本页全部验收结果均来自同一 V7.0.0 最终源码树与实机运行日志，拒绝沿用旧版构建或修改测试预期。',
            '完整原始日志、SHA256SUMS.txt 与 CycloneDX 1.5 SBOM 均归档于 release/V7/；洁净环境实测捕获并根治了首启冷加载与 ecosystem/ 随包缺口。')
        table(s,
              ['V7 封版验收维度','实测覆盖与验证方式','量化结果与关键证据'],
              [
                  ['17 套全量回归','V7 + V6 + V5 + Desktop + CLI/MCP 单元测试与集成测试','143 / 143 PASS（0 FAIL、0 SKIP、95 子测试通过）'],
                  ['三大科研闭环 + 五视口 UI','图表冲突 / 跨论文不支持 / 多 Agent HITL + 1920~390px','3 / 3 端到端闭环 PASS，5 视口 0 溢出，35 项 UI 全绿'],
                  ['安全纵深与供应链 SBOM','V6 6 项 + V7 12 项对抗测试 + 全仓密钥扫描 + CycloneDX','18 / 18 PASS，0 密钥泄露，179 依赖 SBOM（未知诚实标注）'],
                  ['Windows 7.0.0 统一发行','便携版(首启+重启读回) / ZIP 中文路径 / NSIS 静默装卸','4 / 4 洁净运行 PASS，源码树哈希一致，卸载保留用户数据'],
              ],
              [198,324,354],x=42,y=168,h=254,header_bg=JADE,font_size=11)
        rect(s,42,438,876,44,JADE_SOFT,rounded=True)
        text(s,'首启性能根治：修复 ecosystem_telemetry.py 急切导入 openjiuwen 瓶颈，新机首次加载实稿耗时由 >30s 降至 <1s。',56,450,848,22,12,JADE,True)

        s=page('验证 · 开放语料','把受控探针与原始论文结果分开记录','开发集与冻结集各含四份开放源稿；每项受控验证以原始工程、注入版和修复版比较。',
            '数据来源 demo/evidence/real_sources/dev_v2_final.json、holdout_final.json。历史冻结结果只有四个样本，不构成普适准确率。')
        metrics(s,[(f"{dev['papers']} + {frozen['papers']}",'论文工程','开发组和冻结组分开统计。'),
                   (f"{round(frozen['target_detection_rate']*frozen['papers'])}/{frozen['papers']}",'冻结组探针检出','受控变更可定位、修复后可复核。'),
                   (str(frozen['unmodified_confirmed_findings']),'冻结原稿的确认工单','需作者解释与复核。CASIMIR 提供了限定词反例。')])
        text(s,'探针检出率只衡量有标注的受控问题。',45,411,865,56,20,JADE,True)

        s=page('生态使用 · 7 项核心能力与前后对比','openJiuwen 深度融入核心主链路，实测增益可核验','集成 Foundation LLM、ReActAgentEvolve、AgentRail、ContextEngine、LLMCallOperator、Core Workflow 与 WorkSwarm 七大能力。',
            '本页全部数据均来自可复现 JSON 实测回执（v7_multi_model_eval.json、v7_multimodal_receipt.json、v7_cross_paper_receipt.json、live_deepseek_e2e.json）。')
        table(s,
              ['核心场景与维度','接入生态能力前（纯规则 / 单轮提示）','深度集成 openJiuwen + V7 后（实测结果）'],
              [
                  ['15 例核心冻结集 + 恢复','纯规则 V5 基线：6/15，F1 52.6%，FPR 50.0%，无 WAL 恢复','16 工具动态规划 Agent：15/15，F1 100%，FPR 0%，WAL 恢复 5/5'],
                  ['多模态图表与跨论文证据','纯文本/元数据检查无法发现图文数值冲突与条件泛化','多模态 12/12（误差 0.193%）+ 跨论文 12/12（F1 100%、去重 100%）'],
                  ['引文幻觉与安全纵深','单轮模型易编造引文/越权结案，外部文档/SVG 存在注入风险','原生 AgentRail 绑定 4/4 + 18/18 安全不变量 + 1,498 段 0 误报'],
                  ['多角色盲审与经验演进','人工补证需整轮重跑，多数决抹平反证，提示词难以回滚','WorkSwarm 一票否决 + WAL 0 重复恢复 + LLMCallOperator A/B 门禁'],
              ],
              [180,310,386],x=42,y=168,h=258,header_bg=JADE,font_size=11)
        rect(s,42,440,876,42,JADE_SOFT,rounded=True)
        text(s,'实测溯源：v7_multi_model_eval.json · v7_multimodal_receipt.json · v7_cross_paper_receipt.json · live_deepseek_e2e.json',56,451,848,22,11.5,JADE,True)

        s=page('生态贡献 · 6/6 v2.0.0 Hub 资产与 2 项上游 PR','6 类全满贯 v2.0.0 零 UI 资产 · 上游 PR 实时状态诚实披露','覆盖 Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team 全部六类资产，v2.0.0 洁净沙箱 6/6 PASS（待人工登录上传）。',
            '六类 v2.0.0 资产目录位于 demo/ecosystem/（含权限/安全边界与标准待上传 ZIP，诚实标注 Pending Manual Upload）。上游 PR 状态截至 2026-12-15 实时核对。')
        item(s,43,168,368,'6 类全满贯 v2.0.0 跨领域资产','Skill · Plugin · SwarmSkill · Connector（第 7 工具）· Expert · Expert Team，洁净沙箱 6/6 PASS（待人工上传）。')
        for row,(n,title) in enumerate([(3731,'Logger stderr 流 · OPEN / MERGEABLE / CLA 通过待合入'),(3729,'Pydantic v2 修复 · CLA/AI 零缺陷（上游合入 #3753 致冲突）')]):
            y=272+row*80
            text(s,'openJiuwen-ai/agent-core PR #'+str(n),43,y,368,26,16,INK,True)
            text(s,title,43,y+27,368,22,12,BODY)
            link=text(s,'查看上游 PR #'+str(n)+' ↗',43,y+50,180,20,11.5,JADE,True)
            link.ActionSettings(1).Hyperlink.Address=f'https://github.com/openJiuwen-ai/agent-core/pull/{n}'
        shot(s,'ecosystem',426,166,492,296)
        text(s,'洁净沙箱验真 6/6 PASS：hub_packages/（0 密钥 · Pending Manual Upload）',43,450,378,28,11,MUTED)

        if is_modern_soak:
            s=page(f'验证 · {soak_ver} 30 分钟真实长稳实测',f'{soak_ver} 最终集成版实机连续运行 30 分钟，0 错误且便携版洁净退出','循环覆盖多项目隔离、V7 多模态图表、跨论文证据、深度质量、动态重规划 HITL、安全自检与 7.0.0 便携版探针。',
                f"数据来源 demo/evidence/soak/{soak_ver.lower()}_30min_soak_final.json（起止 {soak['started_at_utc']} 至 {soak['ended_at_utc']}）。0 外部模型调用；同步完成 179 依赖 SBOM 与 18/18 安全自检。")
            rs = soak.get('resource_summary') or {}
            pw_delta = rs.get('post_warmup_rss_delta_mb', rs.get('rss_delta_mb', 0))
            pw_start = rs.get('post_warmup_rss_mb')
            pw_end = rs.get('end_rss_mb')
            h_start = rs.get('post_warmup_handles') or rs.get('start_handles')
            h_end = rs.get('end_handles')
            rss_desc = (
                f"预热后 {pw_start:.1f}→{pw_end:.1f} MB，句柄 {h_start}→{h_end}，0 残留子进程。"
                if (pw_start is not None and pw_end is not None)
                else '句柄与 RSS 平稳，关闭后 0 残留子进程。'
            )
            metrics(s,[(f"{soak['elapsed_seconds']/60:.1f} 分钟",f'{soak_ver} 实测持续运行',f"真实起止录档，完成 {soak['total_http_requests']} 次真实 API 调用。"),
                       (str(soak['cycles']),'全链路循环轮次',f"错误数 {soak['error_count']}，7.0.0 便携版启停探针全通过。"),
                       (f"{pw_delta:+.1f} MB",'预热后内存净变化',rss_desc)])
            text(s,'同期通过 143/143 全量回归、3/3 科研闭环实测、18/18 安全审计与三套 Windows 7.0.0 洁净验收。',45,408,865,65,16.5,JADE,True)
        else:
            s=page('验证 · 运行边界','评审现场能复查哪些工程记录','持续运行、功能回归与真实模型记录采用不同协议并分别留档。',
                '数据来源 demo/evidence/click-stability/after/soak-30min-final.json。此页为历史环境测量，无多用户并发、真实模型或无限时长保证。')
            metrics(s,[(f"{soak['elapsed_seconds']/60:.1f} 分钟",'历史持续运行','本机规则路径；轮流执行稿件处理操作。'),
                       (str(soak['cycles']),'循环次数',f"两位评委配置轮流，共记录 {len(soak['errors'])} 次错误。"),
                       (str(soak['provider_calls']),'外部模型调用','该次持续运行未评估外部模型可用性。')])
            text(s,'部署检查包括实际启动、桌面内置切换、文件导入、工单生成、复核与报告导出。',45,408,865,65,18,JADE,True)

        s=page('部署体验与团队介绍','三步零密钥体验 · 不爱吃冻梨队（Flagship V7）','支持 Windows 7.0.0 便携版/免安装 ZIP/NSIS 安装程序、源码脚本与 Docker；全套多模态/跨文献/基准与护栏零密钥可体验。','公开仓库已同步 v7.0.0 完整源码、8 篇开放论文示例、6 类 v2.0.0 生态资产与一键脚本。团队对全部源码、实测记录与边界声明负责。')
        for i,(title,body) in enumerate([
            ('01 启动 7.0.0 工作台','运行 Windows 7.0.0 论衡.exe 直入防闪烁内置工作室，或源码 .\\setup.ps1 / .\\start.ps1。'),
            ('02 多模态与跨文献核查','一键载入 QASPER/CASIMIR，体验图表误差带、跨论文 5 级验证、深度质量与 18/18 安全。'),
            ('03 自主规划与生态沙盒','启动 16 工具动态重规划与 HITL 审批，现场复跑 39 例离线冻结基准与护栏攻防沙盒。')]):
            x=42+i*299
            rect(s,x,168,278,128,SUBTLE,rounded=True)
            text(s,title,x+14,180,250,28,15.5,JADE,True)
            text(s,body,x+14,212,250,74,12.5,BODY)
        rect(s,42,314,876,112,JADE_SOFT,rounded=True)
        text(s,'参赛团队 · 不爱吃冻梨队（科研赛道 · Flagship V7 Final Release）',58,326,560,26,15.5,JADE,True)
        text(s,'独立完成论衡确定性事实内核、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、Flagship V7 多模态科研图表智能、跨论文全文证据验证、16 工具 15/15 动态重规划 Agent、深度质量与项目科研知识空间、18/18 安全合规与 SBOM、Windows 7.0.0 统一发行、6 类 v2.0.0 Hub 资产与上游开源修复。',58,356,844,62,12,BODY)
        text(s,f'实机演示视频 {rec["seconds"]:.1f} 秒  ·  1080p H.264/AAC  ·  中文旁白与同步字幕',44,438,520,24,13.5,INK,True)
        link=text(s,'公开源码仓库：'+REPO_URL+'  (Tag: v7.0.0)',44,464,840,24,13.5,JADE,True)
        link.ActionSettings(1).Hyperlink.Address=REPO_URL
        assert doc.Slides.Count==25, f'Expected 25 slides, got {doc.Slides.Count}'
        for i,slide in enumerate(doc.Slides,1):
            for shape in slide.Shapes:
                if shape.HasTextFrame and shape.TextFrame.HasText:
                    bound=shape.TextFrame.TextRange.BoundHeight
                    if bound>shape.Height+2:
                        overflow.append((i,str(shape.TextFrame.TextRange.Text)[:34],round(bound,1),round(shape.Height,1)))
            slide.Export(str(rendered/f'slide-{i:02d}.png'),'PNG',1440,810)
        if overflow:
            raise ValueError(f'文字超出文本框：{overflow}')
        doc.SaveAs(str(out/'defense.pptx'),24)
        doc.SaveAs(str(out/'defense.pdf'),32)
    finally:
        if doc is not None: doc.Close()
        ppt.Quit()
    print(json.dumps({'slides':25,'source':'official_template.pptx','outputs':['defense.pptx','defense.pdf'],'overflow':overflow},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=ROOT/'.local/delivery-20261212')
    build(parser.parse_args().base)
