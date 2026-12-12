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
    soak = read(ROOT / 'evidence/click-stability/after/soak-30min-final.json')
    logo = ROOT / 'prototype/web/lunheng-seal.png'
    image_files = {
        'home':'00-旗舰工作台与真实源稿.png','graph':'01-逐字证据与聚焦图谱.png',
        'overview':'01b-质量总览环形仪.png','report':'02-修订闭环与作者报告.png',
        'investigator':'03-ReAct自主调查与逐字护栏.png','swarm':'04-WorkSwarm双轨协同蜂群.png',
        'experience':'05-多协议引擎与自演进工作室.png','ecosystem':'05b-openJiuwen生态与护栏沙盒.png','search':'06-曜石深色主题收尾.png',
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
            text(sl,f'{idx:02d} / 16',840,503,78,22,10,MUTED,True,align=3)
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

        s=page('参赛作品介绍','论衡 LunHeng','科研作者投稿前的证据核查与修订工作台','打开同一份稿件，作者可以从发现问题直接走到原文、修订材料和复核记录。')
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
            ('桌面入口','另有原生 Windows 工作台，提供文件导入和本地设置。')])
        s=page('验证 · 开放语料','把受控探针与原始论文结果分开记录','开发集与冻结集各含四份开放源稿；每项受控验证以原始工程、注入版和修复版比较。',
            '数据来源 demo/evidence/real_sources/dev_v2_final.json、holdout_final.json。历史冻结结果只有四个样本，不构成普适准确率。')
        metrics(s,[(f"{dev['papers']} + {frozen['papers']}",'论文工程','开发组和冻结组分开统计。'),
                   (f"{round(frozen['target_detection_rate']*frozen['papers'])}/{frozen['papers']}",'冻结组探针检出','受控变更可定位、修复后可复核。'),
                   (str(frozen['unmodified_confirmed_findings']),'冻结原稿的确认工单','需作者解释与复核。CASIMIR 提供了限定词反例。')])
        text(s,'探针检出率只衡量有标注的受控问题。',45,411,865,56,20,JADE,True)
        s=page('验证 · 运行边界','评审现场能复查哪些工程记录','持续运行、功能回归与真实模型记录采用不同协议并分别留档。',
            '数据来源 demo/evidence/click-stability/after/soak-30min-final.json。此页为历史环境测量，无多用户并发、真实模型或无限时长保证。')
        metrics(s,[(f"{soak['elapsed_seconds']/60:.1f} 分钟",'历史持续运行','本机规则路径；轮流执行稿件处理操作。'),
                   (str(soak['cycles']),'循环次数',f"两位评委配置轮流，共记录 {len(soak['errors'])} 次错误。"),
                   (str(soak['provider_calls']),'外部模型调用','该次持续运行未评估外部模型可用性。')])
        text(s,'部署检查包括实际启动、文件导入、工单生成、复核与报告导出。',45,408,865,65,18,JADE,True)
        s=page('生态 · 可复用资产与实时护栏','7 项 SDK 接入 · 4 类 Hub 资产 · 2 项上游 PR','生态中心内置零密钥 VerbatimEvidenceRail 实时攻防沙盒，现场验证引文拦截与权限边界。',
            '四个目录可从 demo/ecosystem 查看。2026-12-12 通过 GitHub 公共 API 读取上游两项 PR，均 open、未合并。右侧为 1920x1080 实录的生态与护栏攻防中心。')
        item(s,43,171,365,'4 类零 UI 跨领域资产','Skill / AgentRail Plugin / WorkSwarm SwarmSkill / 9 专家团，均含独立自检与待上传包。')
        for row,(n,title) in enumerate([(3729,'Pydantic v2 ConfigDict 迁移'),(3731,'DefaultLogger 可配 stderr 输出流')]):
            y=276+row*80
            item(s,43,y,365,'openJiuwen-ai/agent-core PR #'+str(n),title+'（公开评审中）')
            link=text(s,'查看上游 PR #'+str(n)+' ↗',43,y+52,180,22,11.5,JADE,True)
            link.ActionSettings(1).Hyperlink.Address=f'https://github.com/openJiuwen-ai/agent-core/pull/{n}'
        shot(s,'ecosystem',426,166,492,296)
        text(s,'公开仓库  ·  '+REPO_URL,43,450,375,28,12.5,MUTED)
        s=page('部署 · 评委体验','三步复现“定位—修订—复核”','从用户自己的材料或附带的受控稿例开始；开启外部模型前单独核对发送内容和服务配置。','本地服务及源码入口见 README，Web 与原生桌面提供不同入口。公开仓库内含 CLI、示例、生态目录和安装依赖说明。')
        for i,(title,body) in enumerate([('启动','Windows 打开免安装桌面版，或按仓库 README 启动 Web 工作台。'),('核查','导入多文件工程或 Word、Markdown 等支持格式，进入工单定位原文。'),('复核','提供具体修订材料，重新运行核查，查看作者报告和审计记录。')]):
            x=42+i*299
            text(s,f'0{i+1}',x,184,260,50,32,JADE,True)
            item(s,x,245,260,title,body)
        text(s,f'演示视频 {rec["seconds"]:.1f} 秒  ·  1080p  ·  中文旁白',44,392,860,30,17,INK,True)
        link=text(s,REPO_URL,44,431,860,34,16,JADE)
        link.ActionSettings(1).Hyperlink.Address=REPO_URL
        assert doc.Slides.Count==16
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
    print(json.dumps({'slides':16,'source':'official_template.pptx','outputs':['defense.pptx','defense.pdf'],'overflow':overflow},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,default=ROOT/'.local/delivery-20261212')
    build(parser.parse_args().base)
