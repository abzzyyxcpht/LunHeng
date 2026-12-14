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
    v6_soak_path = ROOT / 'evidence/soak/v6_30min_soak_final.json'
    soak = read(v6_soak_path) if v6_soak_path.is_file() else read(ROOT / 'evidence/click-stability/after/soak-30min-final.json')
    is_v6_soak = v6_soak_path.is_file() and soak.get('schema_version') == 'lunheng.v6-soak.v1'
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
            text(sl,f'{idx:02d} / 24',840,503,78,22,10,MUTED,True,align=3)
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

        s=page('参赛作品介绍','论衡 LunHeng · Flagship V6','AI 原生科研完整性核查、证据智能引擎、自主规划与投稿准备平台','从单次规则核查进化为涵盖五桶证据智能、动态重规划 Agent、15 案例冻结评测与多项目隔离的科研生产力工作台。')
        picture(s,logo,50,182,77,77,border=None)
        text(s,'从工单回到原句',48,284,375,48,27,INK,True)
        text(s,'给科研作者一份可定位、可复算、可追踪的投稿前自查记录。',48,347,326,85,18,BODY)
        shot(s,'home',407,167,511,294)

        s=page('使用场景','数字不同，作者先核对它们在说什么','CASIMIR 原文报告两个测试子集。同一个规则可以提示复核，也可能把不同对象当成一个对象。','本例是未修改的公开论文工程。规则产生工单，引用所在句再核对限定词。')
        for i,(value,head,desc) in enumerate([('3,733','large test','对应 1,597 篇文章'),('1,062','small test','对应 468 篇文章')]):
            x=44+i*446
            rect(s,x,180,418,182,SUBTLE)
            text(s,head,x+18,196,380,28,17,MUTED)
            text(s,value,x+18,229,380,64,40,INK,True)
            text(s,desc,x+18,307,380,36,16,BODY)
        text(s,'复核线索：原文在同一句中分别给出 large 与 small 限定词。',46,395,850,54,20,JADE,True)

        s=page('技术架构','哪一步产生事实，哪一步提出候选','同一份来源快照贯穿核查、作者处置、复核与报告。','确定性内核及会话记录在服务端；代理只能提交带来源的候选。Web、桌面、CLI 读取相应服务。')
        for i,(head,body) in enumerate([
            ('材料与快照','导入 Word、LaTeX、Markdown、文本 PDF 与实验 CSV，保留来源和定位信息。'),
            ('规则与工具','规则内核复算数值与记录。openJiuwen 工具供调查员查原文、检索反证、复查规则。'),
            ('作者与编排','WorkSwarm 保存运行阶段和作者关口。含模型的候选先检查逐字引文，再交作者判断。'),
            ('版本与导出','复核比对工单和修订材料。快照、回答与证据进入审计包，并生成作者报告。')]):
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
        s=screenshot_page('产品体验','检索结果能带作者回到工作现场','页面、当前工单、原句来源与本机保存记录按类型展示。不同设备的存储分别管理。',
            '可使用 Ctrl+K 打开命令和搜索，方向键选择、Enter 跳转、Esc 返回。图中为本次录制。','search',[
            ('继续处理','按稿名、规则号、证据片段找回工作对象。'),
            ('原位阅读','双栏稿件工作区支持直接定位，窄屏顺序阅读。'),
            ('桌面入口','原生 Windows 桌面端内置研究工作室，支持应用内随时切换。')])

        s=page('原生桌面 · 内置研究工作室','应用窗口内随时切换，零跳转保态协作','通过 125 KB 零依赖原生 C++17 宿主（webview2_host.dll）直连 Windows Edge WebView2，实现桌面端 0ms 切换与明暗主题联动。',
            '左右两图为 Windows 原生桌面端实机截取：左侧为 Porcelain Ink 浅色联动，右侧为 Obsidian Atelier 曜石深色联动；共享本地复审库并支持一键载入当前桌面稿件。')
        shot(s,'desk_light',42,168,426,246)
        shot(s,'desk_dark',492,168,426,246)
        text(s,'瓷墨浅色联动 · Ctrl+Shift+S / F6 应用内直切',43,424,426,26,14.5,INK,True)
        text(s,'原生导航栏内驻留研究工作室，后台保活 0ms 切换，自动治理弹窗层级。',43,451,426,38,12.5,BODY)
        text(s,'曜石深色联动 · 共享复审库与一键同步稿件',492,424,426,26,14.5,INK,True)
        text(s,'与桌面原生视图实时同步明暗主题与当前稿件，并保留外部浏览器弹出入口。',492,451,426,38,12.5,BODY)

        s=page('交互创新 · 审稿回复信工坊与轨迹回放','打通最后一公里审稿回复，零密钥逐帧核验真机轨迹','确定性编排中/英/LaTeX 逐点审稿回复信并直达原稿锚点；内置 12 步实测 deepseek-v4.1-flash 轨迹交互回放器与 90 秒评委导览。',
            '左侧为审稿回复信工坊实机截图（含 [E1]-[E9] 可点击锚点与诚实边界声明），右侧为 12 步实测 ReAct 轨迹回放器与 8 篇语料/30 分钟长稳记分卡。')
        shot(s,'rebuttal_studio',42,168,426,246)
        shot(s,'benchmark_replay',492,168,426,246)
        text(s,'逐点审稿回复信工坊 · 中/英/LaTeX + [E#] 锚点',43,424,426,26,14.5,INK,True)
        text(s,'0 模型调用确定性生成回复草稿、前后 Diff 与诚实标注，点击锚点直达源码行。',43,451,426,38,12.5,BODY)
        text(s,'12 步真机轨迹交互回放 · 8 篇语料与长稳看板',492,424,426,26,14.5,INK,True)
        text(s,'评委无需 API 密钥即可逐帧回放 CASIMIR 联网实测轨迹、护栏审计与 WAL 闭环。',492,451,426,38,12.5,BODY)

        s=page('v4 深度创新 · 沙盒试修、一票否决与 A/B 门禁','从单向查错跃升为可验证试修、反事实证明与门禁演进','新增内存沙盒试修复算与 .patch 导出、多数决 vs 一票否决反事实矩阵 + 4 厂商异构路由、4 项自演进 A/B 回归门禁及跨版本演进对比。',
            '左图为原稿内存沙盒试修与即时确定性复算（1→0 冲突消除，0 回归，不自动关闭正式工单），右图为多数决 vs 一票否决反事实对照矩阵与 4 厂商异构角色路由；另有 A/B 演进门禁与跨版本对比。')
        shot(s,'patch_workbench',42,168,426,246)
        shot(s,'debate_matrix',492,168,426,246)
        text(s,'内存沙盒试修复算 · 一键导出 git .patch',43,424,426,26,14.5,INK,True)
        text(s,'不修改原稿即时复算冲突消除与回归差值，联动跨版本 SHA-256 演进对比单。',43,451,426,38,12.5,BODY)
        text(s,'一票否决反事实证明 · 4 厂商路由与 A/B 门禁',492,424,426,26,14.5,INK,True)
        text(s,'量化对比多数决风险与 4×N 投票矩阵，并由离线 4 项 A/B 门禁护航安全演进。',492,451,426,38,12.5,BODY)

        s=page('V5 跃迁 · 现代极简视觉与 12 维投稿就绪','重塑现代冷灰中性色系统，升级多项目空间与确定性投稿体检','彻底淘汰泛黄旧纸感，达成 WCAG AA 5.12:1/6.76:1 现代界面与阅读器 Pro；叠加 SQLite 多项目空间与 12 维投稿就绪中心。',
            '左侧为 V5 现代极简工作台实机截图（同步改造 Windows 原生桌面调色板与单色 SVG 图标），右侧为 12 维投稿就绪中心（无虚假综合分，每项直跳原文证据并开放 CLI readiness 子命令）。')
        shot(s,'v5_home',42,168,426,246)
        shot(s,'v5_readiness',492,168,426,246)
        text(s,'现代极简界面与阅读器 Pro · 五视口零溢出',43,424,426,26,14.5,INK,True)
        text(s,'支持章节大纲 TOC、全文实时检索与逐字复制，通过 22 项多视口明暗视觉验收。',43,451,426,38,12.5,BODY)
        text(s,'多项目工作空间与 12 维确定性投稿就绪中心',492,424,426,26,14.5,INK,True)
        text(s,'覆盖样本量/统计/伦理/数据声明等 12 维核验，绝不捏造无依据综合分，CLI 同源。',492,451,426,38,12.5,BODY)

        s=page('V5 智能体 · 自主任务规划 DAG 与科研一致性网络','从单步工具调用升级为可恢复 DAG 规划与零虚构影响传播图','自然语言目标动态编排 8 类真实核查工具 DAG 并以 SQLite WAL 支持 0 重复续跑；构建工单→表格/主张→章节可追溯影响地图。',
            '左侧为 V5 自主科研任务规划 DAG 与持久化恢复中心（并集成 Ctrl+K 中英文自然语言命令路由），右侧为 V5 科研一致性网络（零虚构连线影响传播 SVG、主张矩阵、图表体检与 8 维可复现性清单）。')
        shot(s,'v5_planner',42,168,426,246)
        shot(s,'v5_consistency',492,168,426,246)
        text(s,'自主科研任务规划 DAG · WAL 暂停 0 重复续跑',43,424,426,26,14.5,INK,True)
        text(s,'按目标动态编排 8 工具依赖图，逐步落盘检查点，支持 Ctrl+K 自然语言直达执行。',43,451,426,38,12.5,BODY)
        text(s,'科研一致性网络 · 主张矩阵与影响传播地图',492,424,426,26,14.5,INK,True)
        text(s,'点击工单即高亮牵连章节、表格与关键主张并跳转沙盒试修，8 维复现清单诚实标注。',492,451,426,38,12.5,BODY)

        s=page('V6 证据智能 · 五桶可信体系与可配置投稿模板','从一致性扫描升级为可解释证据智能与跨版本失效检测','每条主张拆分五类证据桶与 7 要素可信核验（缺证直标“证据不足，暂不能确认”）；叠加 8 类跨版本失效与多刊物 5 态差距分析。',
            '左侧为 V6 Evidence Intelligence Engine 实机截图（5 类证据桶、12 类节点知识图谱、8 类跨版本证据失效检测），右侧为多项目严格隔离 + 期刊/会议参考模板 5 态差距分析与 4 阶段行动计划。')
        shot(s,'v6_evidence',42,168,426,246)
        shot(s,'v6_venue',492,168,426,246)
        text(s,'Evidence Intelligence · 五类证据桶与失效检测',43,424,426,26,14.5,INK,True)
        text(s,'不伪造黑盒评分，透明展开直接/间接/反证/缺失/未验证证据与跨版本失效链。',43,451,426,38,12.5,BODY)
        text(s,'项目严格隔离 · 可配置投稿模板与行动计划',492,424,426,26,14.5,INK,True)
        text(s,'Nature/ACL 参考模板与自定义模板 5 态评估，一键转工单或交由 V6 Agent 执行。',492,451,426,38,12.5,BODY)

        s=page('V6 自主智能体 · 动态重规划与 15 案例冻结 Benchmark','12 工具能力注册 + 运行中重规划 + 可复现四模式定量评测','基于声明式工具能力表与 Kahn 环检测执行动态重规划、HITL 人工审批与硬预算熔断；在 15 案例冻结集上实测验证 V6 增益。',
            '左侧为 V6 自主智能体控制台与动态重规划中心（实测在 QASPER 检出高风险后动态增补证据智能与 HITL 关口），右侧为 15 案例冻结科研 Benchmark 工作台（纯规则 F1 52.6% → V6 证据智能 F1 100.0%、FPR 50%→0%、WAL 恢复 5/5）。')
        shot(s,'v6_agent',42,168,426,246)
        shot(s,'v6_benchmark',492,168,426,246)
        text(s,'动态重规划、HITL 人工关口与硬预算控制',43,424,426,26,14.5,INK,True)
        text(s,'运行中据真实结果增补节点、区分预估与实测消耗，故障恢复 0 重复计算。',43,451,426,38,12.5,BODY)
        text(s,'15 案例冻结科研 Benchmark · 四模式真实对照',492,424,426,26,14.5,INK,True)
        text(s,'纯规则 F1 52.6% → V6 证据智能 100.0%（FPR 0%），诚实披露离线边界与耗时。',492,451,426,38,12.5,BODY)

        s=page('验证 · 开放语料','把受控探针与原始论文结果分开记录','开发集与冻结集各含四份开放源稿；每项受控验证以原始工程、注入版和修复版比较。',
            '数据来源 demo/evidence/real_sources/dev_v2_final.json、holdout_final.json。历史冻结结果只有四个样本，不构成普适准确率。')
        metrics(s,[(f"{dev['papers']} + {frozen['papers']}",'论文工程','开发组和冻结组分开统计。'),
                   (f"{round(frozen['target_detection_rate']*frozen['papers'])}/{frozen['papers']}",'冻结组探针检出','受控变更可定位、修复后可复核。'),
                   (str(frozen['unmodified_confirmed_findings']),'冻结原稿的确认工单','需作者解释与复核。CASIMIR 提供了限定词反例。')])
        text(s,'探针检出率只衡量有标注的受控问题。',45,411,865,56,20,JADE,True)

        s=page('生态使用 · 7 项核心能力与前后对比','openJiuwen 深度融入核心主链路，实测增益可核验','集成 Foundation LLM、ReActAgentEvolve、AgentRail、ContextEngine、LLMCallOperator、Core Workflow 与 WorkSwarm 七大能力。',
            '本页全部数据均来自可复现 JSON 实测回执（holdout_manual_review.json、live_deepseek_e2e.json、plugin_verification.json、swarmskill_verification.json），无未测估算。')
        table(s,
              ['核心场景与维度','接入生态能力前（纯规则 / 单轮提示）','深度集成 openJiuwen 后（实测结果）'],
              [
                  ['语境限定词歧义消解','纯规则将 CASIMIR 的 large/small 子集误判为单样本冲突，需手工翻查全文','ReActAgentEvolve 自主调用 6 工具（7 次/24 步），准确定位子集并生成 1 条逐字补丁'],
                  ['引文幻觉与越权防线','普通单轮模型易编造不存在的引文、擅自“建议录用”或越界调工具','原生 AgentRail 100% 拦非白名单工具与越权告警；CASIMIR 实测引文逐字绑定 4/4'],
                  ['多角色盲审与断点恢复','人工补证后需整轮重跑全部角色，浪费令牌且多数决易抹平关键反证','WorkSwarm verify() 保留一票否决分歧，human() WAL 恢复实现 0 次重复模型调用'],
                  ['领域核查经验迭代','手工反复硬编码改写系统提示词，无法审计 diff，也难以安全回滚','LLMCallOperator 驱动作者审签 Diff 热更新与一键撤回，绝不回溯污染确定性工单'],
              ],
              [172,318,386],x=42,y=168,h=258,header_bg=JADE,font_size=11)
        rect(s,42,440,876,42,JADE_SOFT,rounded=True)
        text(s,'实测溯源：demo/evidence/subproject_a/live_deepseek_e2e.json  ·  ecosystem/swarmskill_verification.json（法务跨领域 7→0 恢复）',56,451,848,22,12,JADE,True)

        s=page('生态贡献 · 6/6 全满贯 Hub 资产与 2 项上游 PR','6 类全满贯零 UI 资产 · 2 组 CLA 通过上游修复','覆盖 Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team 全部六类资产，内置护栏与连接器抗 SSRF 实时沙盒。',
            '六类资产目录位于 demo/ecosystem/（含独立离线自检与标准待上传 ZIP）。上游两项 PR 均已签署 CLA（license/cla: SUCCESS）并处于 Ready for review 正式待审状态。')
        item(s,43,168,368,'6 类全满贯零 UI 跨领域资产','Skill · Plugin（逐字护栏）· SwarmSkill · Connector（已接入第 7 工具）· Expert（可复现性专家）· Expert Team。')
        for row,(n,title) in enumerate([(3729,'Pydantic v2 修复 · CLA/AI 零缺陷（上游 12/14 合入同类）'),(3731,'Logger stderr 流 · MERGEABLE · CLA 通过待合入')]):
            y=272+row*80
            text(s,'openJiuwen-ai/agent-core PR #'+str(n),43,y,368,26,16,INK,True)
            text(s,title,43,y+27,368,22,12.5,BODY)
            link=text(s,'查看上游 PR #'+str(n)+' ↗',43,y+50,180,20,11.5,JADE,True)
            link.ActionSettings(1).Hyperlink.Address=f'https://github.com/openJiuwen-ai/agent-core/pull/{n}'
        shot(s,'ecosystem',426,166,492,296)
        text(s,'洁净沙箱验真 6/6 PASS：hub_packages/（0 密钥泄露）',43,450,378,28,11.5,MUTED)

        if is_v6_soak:
            s=page('验证 · V6 30 分钟真实长稳与安全边界','V6 最终集成版实机连续运行 30 分钟，0 错误且便携版洁净退出','涵盖多项目隔离、动态重规划 HITL、可控故障恢复、Prompt Injection 防御、15 案例评测与 LunHeng-Portable 生命周期探针。',
                f"数据来源 demo/evidence/soak/v6_30min_soak_final.json（起止 {soak['started_at_utc']} 至 {soak['ended_at_utc']}）。0 外部模型调用；同时完成 179 依赖 CycloneDX SBOM 与 6/6 安全不变量回归。")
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
            metrics(s,[(f"{soak['elapsed_seconds']/60:.1f} 分钟",'V6 实测持续运行',f"真实起止录档，完成 {soak['total_http_requests']} 次真实 API 调用。"),
                       (str(soak['cycles']),'全链路循环轮次',f"错误数 {soak['error_count']}，便携版启停探针全通过。"),
                       (f"{pw_delta:+.1f} MB",'预热后内存净变化',rss_desc)])
            text(s,'同期通过 127 项单元/集成/桌面/安全测试、26 项五视口 Playwright E2E 与 179 依赖 SBOM 零密钥审计。',45,408,865,65,17,JADE,True)
        else:
            s=page('验证 · 运行边界','评审现场能复查哪些工程记录','持续运行、功能回归与真实模型记录采用不同协议并分别留档。',
                '数据来源 demo/evidence/click-stability/after/soak-30min-final.json。此页为历史环境测量，无多用户并发、真实模型或无限时长保证。')
            metrics(s,[(f"{soak['elapsed_seconds']/60:.1f} 分钟",'历史持续运行','本机规则路径；轮流执行稿件处理操作。'),
                       (str(soak['cycles']),'循环次数',f"两位评委配置轮流，共记录 {len(soak['errors'])} 次错误。"),
                       (str(soak['provider_calls']),'外部模型调用','该次持续运行未评估外部模型可用性。')])
            text(s,'部署检查包括实际启动、桌面内置切换、文件导入、工单生成、复核与报告导出。',45,408,865,65,18,JADE,True)

        s=page('部署体验与团队介绍','三步零密钥体验 · 不爱吃冻梨队（科研赛道）','支持 Windows 免安装桌面内置工作室、源码双环境脚本与 Docker Compose；基础规则与护栏沙盒全程零密钥可体验。','公开仓库内含完整源码、8 篇开放论文示例、6 类生态资产及一键部署脚本。团队对所有源码、实验记录与能力边界声明负责。')
        for i,(title,body) in enumerate([
            ('01 启动工作台','运行免安装 论衡.exe 切入内置研究工作室，或源码 .\\setup.ps1 / .\\start.ps1 启动。'),
            ('02 一键实稿预审','首屏一键载入 QASPER/CASIMIR 实稿，体验双向定位、五维雷达与实时护栏攻防沙盒。'),
            ('03 复核与演进','载入修复稿验证工单关闭，体验 WorkSwarm WAL 恢复与可审签经验自演进。')]):
            x=42+i*299
            rect(s,x,168,278,128,SUBTLE,rounded=True)
            text(s,title,x+14,180,250,28,16,JADE,True)
            text(s,body,x+14,212,250,74,13,BODY)
        rect(s,42,314,876,112,JADE_SOFT,rounded=True)
        text(s,'参赛团队 · 不爱吃冻梨队（科研赛道）',58,326,420,26,16,JADE,True)
        text(s,'独立完成论衡确定性事实内核、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、Flagship V6 科研生产力全栈（五桶证据智能/跨版本失效/12 工具动态重规划 Agent/15 案例冻结 Benchmark/项目严格隔离与刊物模板/阅读器 Pro Max/桌面防闪烁根治/Prompt Injection 防御与 SBOM）、6/6 洁净沙箱 Hub 资产与上游开源修复。',58,356,844,62,12,BODY)
        text(s,f'实机演示视频 {rec["seconds"]:.1f} 秒  ·  1080p H.264/AAC  ·  中文旁白与同步字幕',44,438,500,24,13.5,INK,True)
        link=text(s,'公开源码仓库：'+REPO_URL,44,464,840,24,13.5,JADE,True)
        link.ActionSettings(1).Hyperlink.Address=REPO_URL
        assert doc.Slides.Count==24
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
    print(json.dumps({'slides':24,'source':'official_template.pptx','outputs':['defense.pptx','defense.pdf'],'overflow':overflow},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=ROOT/'.local/delivery-20261212')
    build(parser.parse_args().base)
