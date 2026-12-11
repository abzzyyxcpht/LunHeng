"""Rebuild the DEMO defense deck from the official template and release evidence.

Use --draft only before the current reports/screenshots are ready. No model calls.
Every number on a slide is read from evidence/release/material_facts.json; screenshots
are the captured UI images in assets/ui, cropped for legibility and never edited.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
SOURCE = ROOT / "submission_source"
NAME = "论衡LunHeng_不爱吃冻梨_DEMO答辩"
INK, SEAL, MUTED, PAPER, PALE, GREEN = "252D3A", "8B1F2F", "657080", "FAF8F3", "F1ECE3", "28644B"
ROSE, MINT, SAND, LINE, GOLD = "F6E9E4", "E5EADD", "E9E2D6", "D9D2C5", "CDBA8D"
FONT, CODE = "微软雅黑", "Consolas"
# One grid for every slide: blocks start at L, end at R; titles share the same edge.
L, R = .6, 13.333333 - .6
CW = R - L
NOTES = []


def style(run, size, color, bold=False, font=FONT):
    run.font.name, run.font.size, run.font.bold = font, Pt(size), bold
    run.font.color.rgb = RGBColor.from_string(color)
    props = run._r.get_or_add_rPr()
    for tag, face in (("a:latin", font), ("a:ea", FONT), ("a:cs", FONT)):
        item = props.find(qn(tag))
        if item is None:
            item = props.makeelement(qn(tag), {})
            props.append(item)
        item.set("typeface", face)


def txt(slide, x, y, w, h, text, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT,
        font=FONT, anchor=MSO_ANCHOR.TOP, spacing=1.12, after=9):
    shape = slide.shapes.add_textbox(*map(Inches, (x, y, w, h)))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Inches(0)
    for i, line in enumerate(str(text).split("\n")):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.alignment, paragraph.line_spacing, paragraph.space_after = align, spacing, Pt(after)
        run = paragraph.add_run()
        run.text = line
        style(run, size, color, bold, font)
    return shape


def alpha(shape, value):
    color = shape.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
    color.append(color.makeelement(qn("a:alpha"), {"val": str(int(value * 100000))}))


def panel(slide, x, y, w, h, fill=PALE, line=None, kind=MSO_SHAPE.RECTANGLE, radius=None, width=.75):
    shape = slide.shapes.add_shape(kind, *map(Inches, (x, y, w, h)))
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = RGBColor.from_string(line)
        shape.line.width = Pt(width)
    if radius is not None:
        shape.adjustments[0] = radius
    shape.shadow.inherit = False
    return shape


def label(shape, text, size, color, bold=True, align=PP_ALIGN.CENTER, font=FONT):
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Inches(0)
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    style(run, size, color, bold, font)
    return shape


def text_width(text, size):
    """Approximate rendered width in inches for sizing small labels."""
    units = sum(1.0 if ord(ch) > 0x2E7F else .56 for ch in text)
    return units * size / 72


def tag(slide, x, y, text, fill=SAND, color=MUTED, size=12):
    w, h = text_width(text, size) + .3, size / 72 + .16
    return label(panel(slide, x, y, w, h, fill, kind=MSO_SHAPE.ROUNDED_RECTANGLE, radius=.3), text, size, color)


def badge(slide, x, y, number, d=.36):
    """Numbered callout centred on (x, y), inches."""
    shape = panel(slide, x-d/2, y-d/2, d, d, SEAL, line="FFFFFF", kind=MSO_SHAPE.OVAL, width=1.5)
    return label(shape, str(number), 14, "FFFFFF")


def chevron(slide, x, y, w, h, fill="B8AFA3", kind=MSO_SHAPE.CHEVRON):
    return panel(slide, x, y, w, h, fill, kind=kind)


def picture(slide, name, x, y, w, h, draft=False, crop=None, align="left"):
    """Place a captured UI image (optionally a pixel crop) inside a box.

    Returns a function mapping original image pixels to slide inches, so numbered
    callouts land on the element they explain.
    """
    path = ROOT / "assets/ui" / name
    if not path.is_file():
        if not draft:
            raise FileNotFoundError(path)
        panel(slide, x, y, w, h)
        txt(slide, x+.3, y+.3, w-.6, h-.6, f"草稿：待本版实机截图\n{name}", 22, MUTED)
        return lambda px, py: (x, y)
    with Image.open(path) as im:
        iw, ih = im.size
    left, top, right, bottom = crop or (0, 0, iw, ih)
    cw, ch = right-left, bottom-top
    scale = min(w/cw, h/ch)
    dw, dh = cw*scale, ch*scale
    dx = x if align == "left" else x+(w-dw)/2
    shape = slide.shapes.add_picture(str(path), Inches(dx), Inches(y), width=Inches(dw), height=Inches(dh))
    shape.crop_left, shape.crop_top = left/iw, top/ih
    shape.crop_right, shape.crop_bottom = (iw-right)/iw, (ih-bottom)/ih
    shape.line.color.rgb = RGBColor.from_string(LINE)
    shape.line.width = Pt(.75)
    return lambda px, py: (dx+(px-left)*scale, y+(py-top)*scale)


def table(slide, x, y, widths, rows, heights, size=16, bold_cols=(0,), cell_fill=None, cell_color=None,
          row_fill=None, col_fill=None, merges=(), header_size=None):
    shape = slide.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y),
                                   Inches(sum(widths)), Inches(sum(heights)))
    for col, width in zip(shape.table.columns, widths):
        col.width = Inches(width)
    for row, height in zip(shape.table.rows, heights):
        row.height = Inches(height)
    cell_fill, cell_color = cell_fill or {}, cell_color or {}
    row_fill, col_fill = row_fill or {}, col_fill or {}
    for (r1, c1), (r2, c2) in merges:
        for r in range(r1, r2+1):
            for c in range(c1, c2+1):
                if (r, c) != (r1, c1):
                    rows[r][c] = ""
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = shape.table.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(.14)
            cell.margin_top = cell.margin_bottom = Inches(.05)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            fill = SEAL if i == 0 else cell_fill.get((i, j)) or row_fill.get(i) or col_fill.get(j) or \
                (PALE if i % 2 == 0 else PAPER)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string(fill)
            cell.text = str(value)
            for paragraph in cell.text_frame.paragraphs:
                paragraph.line_spacing, paragraph.space_after = 1.08, Pt(0)
                for run in paragraph.runs:
                    color = "FFFFFF" if i == 0 else cell_color.get((i, j), INK)
                    style(run, header_size or size if i == 0 else size, color, i == 0 or j in bold_cols)
    for (r1, c1), (r2, c2) in merges:
        shape.table.cell(r1, c1).merge(shape.table.cell(r2, c2))
    return shape


def note(slide, title, content):
    slide.notes_slide.notes_text_frame.text = title + "\n\n" + content
    NOTES.append((title, content))


def new_slide(prs, title, subtitle, page, dark=False, footer=True):
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    for shape in list(slide.shapes):
        shape._element.getparent().remove(shape._element)
    # Preserve official masters/layout/theme. A full panel defines the adaptation.
    panel(slide, 0, 0, 13.333333, 7.5, INK if dark else PAPER)
    if title:
        txt(slide, L, .38, CW, .62, title, 29, "FFFFFF" if dark else SEAL, True)
    if subtitle:
        txt(slide, L, 1.06, CW, .4, subtitle, 15, "D6DADF" if dark else MUTED)
    if footer:
        txt(slide, L, 7.04, 10.8, .22, "论衡 LunHeng  /  不爱吃冻梨队  /  首届 openJiuwen 智能体创新大赛", 9,
            "C8CCD3" if dark else MUTED)
        txt(slide, R-.8, 7.0, .8, .28, f"{page:02d}", 12, "C8CCD3" if dark else MUTED, align=PP_ALIGN.RIGHT)
    return slide


def load_facts(draft):
    path = ROOT / "evidence/release/material_facts.json"
    if not path.exists():
        if not draft:
            raise FileNotFoundError("Current release evidence required: " + str(path))
        return {"backend_tests": "待验收", "ui_checks": "待验收", "framework_tests": "待验收",
                "framework_integration_tests": "待验收", "framework_boundary_tests": "待验收",
                "framework_version": "0.2.7", "framework_core_version": "0.1.19", "video_seconds": "待录制"}
    facts = json.loads(path.read_text(encoding="utf-8-sig"))
    for key in ("backend_tests", "ui_checks", "framework_tests"):
        if not isinstance(facts.get(key), int) or facts[key] <= 0:
            raise ValueError(f"Missing current evidence metric {key}")
    for relative in facts.get("source_reports", []):
        if not (ROOT / relative).is_file():
            raise FileNotFoundError(ROOT / relative)
    if not draft and (not isinstance(facts.get("video_seconds"), (int, float)) or not 0 < facts["video_seconds"] <= 180):
        raise ValueError("Current video must be real and <=180 seconds")
    return facts


def build(draft=False):
    f = load_facts(draft)

    def pct(key, digits=1):
        value = f.get(key)
        return "待验收" if not isinstance(value, (int, float)) else f"{value*100:.{digits}f}%"

    def count(rate_key, total_key):
        """Numerator behind a published rate; refuses rates that are not whole counts."""
        rate, total = f.get(rate_key), f.get(total_key)
        if not isinstance(rate, (int, float)) or not isinstance(total, int):
            return "待验收"
        n = round(rate * total)
        if abs(rate * total - n) > .01:
            raise ValueError(f"{rate_key} is not a whole count of {total_key}")
        return f"{n}/{total}"

    status = f.get("panel_finding_status") or {}
    actionable = f.get("e2e_actionable_cases", "待验收")
    template = SOURCE / "official_template.pptx"
    prs = Presentation(str(template))
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)

    # 1 Cover
    s = new_slide(prs, "", "", 1, True, footer=False)
    txt(s, L, .62, 9, .4, "科研方向  ·  DEMO 答辩", 17, GOLD)
    txt(s, L, 1.55, 9.6, 1.0, "论衡 LunHeng", 48, "FFFFFF", True)
    txt(s, L, 2.78, 9.6, .8, "先找反证，再建议改稿", 33, "FFFFFF", True)
    txt(s, L, 4.02, CW, .5, "把稿件、实验记录与作者决定，接成可复核的工作流程。", 23, "D6DADF")
    txt(s, L, 4.74, CW, .4, "不爱吃冻梨队  ·  首届 openJiuwen 智能体创新大赛", 18, GOLD)
    seal = panel(s, R-2.2, 1.15, 2.2, 2.2, SEAL, kind=MSO_SHAPE.ROUNDED_RECTANGLE, radius=.12)
    label(seal, "衡", 112, "FFFFFF")
    panel(s, R-2.2+.13, 1.28, 1.94, 1.94, None, line="E8D5C4", kind=MSO_SHAPE.ROUNDED_RECTANGLE, radius=.1, width=1.25)
    steps = ("1  核对事实", "2  追查反证", "3  作者处置", "4  恢复与交付")
    chip_w, gap = 2.7, (CW - 4*2.7)/3
    for i, value in enumerate(steps):
        x = L + i*(chip_w+gap)
        label(panel(s, x, 5.75, chip_w, .62, SEAL if i == 2 else "3A4351"), value, 17, "FFFFFF")
        if i < 3:
            chevron(s, x+chip_w+(gap-.2)/2, 5.88, .2, .36, "6B7482")
    txt(s, L+2*(chip_w+gap), 5.36, chip_w, .3, "作者决定点", 13, GOLD, align=PP_ALIGN.CENTER)
    note(s, "定位", "目标用户为机器学习论文作者与课题组。V5 已作为初赛最终版本提交，本 DEMO 在独立目录继续开发。进展集中在可执行任务、作者介入、恢复和报告交付，不把规则角色称为六位大模型盲审专家。四步中的第三步是作者决定点：程序给证据，作者作处置。")

    # 2 Problem
    s = new_slide(prs, "作者需要的是能完成的核查", "一次投稿前检查，应留下能继续改稿的结果", 2)
    problems = [
        ("数字是否对得上？", "稿件写 95%，能否复算？\n要能定位数据与计算过程。",
         "稿件声称 95%，逐行复算 6/8 = 75%"),
        ("质疑是否站得住？", "审稿说“缺少说明”，\n答案可能就在附录。\n要找反证，并标明未查范围。",
         "意见称缺少评估阈值，原稿第 3 页已写明 0.78 与 180 ms"),
        ("修改后如何接着做？", "原意见、回复和新稿\n要逐条对应、保留历史，\n并明确哪些仍待复核。",
         "修订后 3 项关闭，1 项引文仍待核实"),
    ]
    card_w = (CW - .6)/3
    for i, (title, body, example) in enumerate(problems):
        x = L + i*(card_w+.3)
        panel(s, x, 1.75, card_w, 4.15)
        txt(s, x+.24, 1.99, card_w-.48, .45, title, 22, SEAL, True)
        txt(s, x+.24, 2.68, card_w-.48, 1.7, body, 17)
        panel(s, x+.24, 4.42, card_w-.48, 1.22, PAPER)
        panel(s, x+.24, 4.42, .06, 1.22, SEAL)
        txt(s, x+.46, 4.55, card_w-.9, .3, "示例", 13, SEAL, True)
        txt(s, x+.46, 4.88, card_w-.9, .7, example, 15)
    txt(s, L, 6.18, CW, .45, "服务对象：机器学习论文作者、课题组内部把关人员。", 20, SEAL, True)
    note(s, "场景与痛点", "三个任务是产品定位，不是用户调研已验证的结论。当前只有公开论文和合成案例；没有真实作者收益、专家认可或录用率提升证据。三个示例都来自随包合成材料，后面几页会逐一展示。")

    # 3 Baseline vs increment
    s = new_slide(prs, "从 V5 核验能力，走向可恢复的作者任务", "V5 = 初赛已提交并冻结的版本；历史评测与本版工程验收分开记录", 3)
    table(s, L, 1.8, [2.45, 4.75, CW-7.2], [
        ["能力", "V5 已有基础", "本版实际增量"],
        ["检查与判断", "四类规则检查；模型候选与必要性复核", "四个确定性检查角色并行，接入实际 SwarmFlow"],
        ["作者介入", "采纳、暂缓、拒绝；修订基线", "原生 human 暂停、回复关联与继续执行"],
        ["中断恢复", "审计包导出与导入", "任务状态持久化；重启后恢复待处理任务"],
        ["交付结果", "原始记录与证据追踪", "面向作者的独立 HTML 核查报告"],
    ], [.58, .8, .8, .8, .8], 17, bold_cols=(0, 2), col_fill={2: ROSE})
    txt(s, L, 5.95, CW, .4, "本版新增均为工程能力；不据此宣称模型准确率提高。", 17, MUTED)
    note(s, "完成度对照", "V5 是初赛已提交并冻结的版本，572 个文件哈希保持不变。V5 模型提示与反证结果沿用历史版本，不据新框架的工程通过数声称模型准确率提高。本版真实运行 WorkSwarm 包内的 SwarmFlow 运行时，不声明已部署 WorkSwarm Leader 或 WebSocket 团队服务。")

    # 4 Workbench (cropped real UI, numbered callouts)
    s = new_slide(prs, "从一份稿件，完成一项作者任务", "修订复核完成后的真实界面（合成示例 · 材料版本 v2）", 4)
    at = picture(s, "workbench_revised.png", L, 1.6, CW, 4.58, draft, crop=(250, 340, 1408, 775))
    for n, (px, py) in enumerate([(420, 393), (1240, 578), (1050, 662), (420, 662)], 1):
        badge(s, *at(px, py), n)
    legend = ["本轮结果：0 已确认 · 1 待核实 · 3 已解决", "写明重新检查的四个确定性检查角色",
              "每张工单标出前后状态，并可回到依据", "证据不足的问题保留为“待核实”"]
    for i, item in enumerate(legend):
        x, y = L + (i % 2)*6.1, 6.27 + (i // 2)*.35
        txt(s, x, y, .3, .3, "①②③④"[i], 15, SEAL, True)
        txt(s, x+.32, y, 5.7, .3, item, 15)
    note(s, "本版真实界面", "截图来自本版运行界面，裁切到修订复核结果区域并放大，未做任何编辑。编号对应：①本轮结果计数；②重新检查的四个确定性检查角色；③工单前后状态与回到依据的入口；④证据不足的引文问题保留为待核实。固定规则任务无需外部模型调用；既有语义审查与反证模型能力需单独同意。")

    # 5 Architecture
    s = new_slide(prs, "编排真实执行，核验能力各司其职", "四层分工：工作台交互 → Core 核验 → SwarmFlow 编排与作者暂停 → 本地记录与报告", 5)
    layers = [
        ("浏览器工作台", "本机 Web 工作台\n127.0.0.1:8770", "载入材料、定位证据\n提交作者回应\n下载报告与审计包"),
        ("应用核验层", "openJiuwen Core\n0.1.19.post2", "Workflow 图编排\n确定性规则 + 事实计算\n模型候选与反证（需同意）"),
        ("作者流程层", f"WorkSwarm {f['framework_version']}\nSwarmFlow（Core {f['framework_core_version']}）",
         "map_parallel 四角色并行\nhuman 节点等待作者\njournal / WAL 原生恢复"),
        ("记录交付层", "本机 .local 目录\nJSON + HTML", "任务与会话落盘\nSHA-256 事件链审计\n独立 HTML 报告"),
    ]
    arrow_gap = .44
    box_w = (CW - 3*arrow_gap)/4
    for i, (name, stack, body) in enumerate(layers):
        x = L + i*(box_w+arrow_gap)
        panel(s, x, 1.75, box_w, 3.6)
        label(panel(s, x, 1.75, box_w, .62, SEAL), name, 19, "FFFFFF")
        txt(s, x+.2, 2.56, box_w-.4, .7, stack, 13, SEAL, True, spacing=1.0, after=2)
        panel(s, x+.2, 3.36, box_w-.4, .02, LINE)
        txt(s, x+.2, 3.52, box_w-.4, 1.7, body, 14, spacing=1.05, after=8)
        if i < 3:
            chevron(s, x+box_w+(arrow_gap-.3)/2, 3.34, .3, .42, "B8AFA3", MSO_SHAPE.RIGHT_ARROW)
    panel(s, L, 5.6, CW, .72, PALE)
    panel(s, L, 5.6, .06, .72, SEAL)
    txt(s, L+.26, 5.69, CW-.4, .6, "隔离：编排在独立解释器子进程运行，剥离全部 *_API_KEY / *_API_TOKEN 并封锁外网（仅保留回环自管道）；应用进程不导入 WorkSwarm SDK。", 14, spacing=1.08, after=0)
    txt(s, L, 6.5, CW, .32, "四个确定性检查角色：数据完整性 · 统计复核 · 主张边界 · 引文证据（规则检查，不是模型）。", 15, MUTED)
    note(s, "系统架构与生态", f"应用保留 openjiuwen 0.1.19.post2；独立环境安装 workswarm {f['framework_version']} 与其锁定 Core {f['framework_core_version']}，两个环境不混装。使用实际 SwarmFlow map_parallel、human 及 journal；核验能力另以 MCP 工具服务暴露。四个确定性检查角色是规则检查，不是模型。未部署 Leader/WebSocket 服务，未接入 DeepSearch、agent-memory 或 SkillHub。")

    # 6 Pause and resume
    s = new_slide(prs, "人机协作落在一次真实的暂停与继续", "检查已完成，不代表作者决定已经完成", 6)
    txt(s, L, 1.62, CW, .3, "map_parallel  ·  四个确定性检查角色并行", 14, SEAL, True)
    roles = [("数据完整性", "集合重合、记录合法性"), ("统计复核", "逐行复算、精度对照"),
             ("主张边界", "来源与泛化范围"), ("引文证据", "证据可用性与限制")]
    role_w = (CW - .9)/4
    centres = []
    for i, (title, body) in enumerate(roles):
        x = L + i*(role_w+.3)
        panel(s, x, 2.0, role_w, 1.25)
        txt(s, x+.22, 2.17, role_w-.44, .36, title, 18, SEAL, True)
        txt(s, x+.22, 2.66, role_w-.44, .4, body, 14)
        centres.append(x + role_w/2)
        panel(s, centres[-1]-.012, 3.25, .024, .3, "B8AFA3")
    panel(s, centres[0]-.012, 3.53, centres[-1]-centres[0]+.024, .024, "B8AFA3")
    flow_w = (CW - 2*.66)/3
    drop = L + flow_w/2
    panel(s, drop-.012, 3.53, .024, .18, "B8AFA3")
    chevron(s, drop-.16, 3.68, .32, .26, "B8AFA3", MSO_SHAPE.DOWN_ARROW)
    flow = [("① 汇总结果", "四项结果汇总为待处理任务", MINT, GREEN),
            ("② 作者暂停", "human 节点等待作者明确回复", "F4DFD6", SEAL),
            ("③ 恢复交付", "关联回复、定向复核并生成报告", MINT, GREEN)]
    for i, (title, body, fill, color) in enumerate(flow):
        x = L + i*(flow_w+.66)
        panel(s, x, 3.98, flow_w, 1.5, fill)
        txt(s, x+.24, 4.2, flow_w-.48, .44, title, 23, color, True)
        txt(s, x+.24, 4.84, flow_w-.48, .55, body, 15)
        if i == 1:
            panel(s, x+flow_w-.62, 4.27, .08, .3, SEAL)
            panel(s, x+flow_w-.48, 4.27, .08, .3, SEAL)
        if i < 2:
            chevron(s, x+flow_w+.17, 4.52, .32, .42)
    txt(s, L, 5.82, CW, .42, "作者回复记录处置意图；不能仅凭一句“已修改”关闭证据问题。", 19, SEAL, True)
    txt(s, L, 6.38, CW, .32, "刷新浏览器或重启后，等待点不会丢失：任务从框架 journal / WAL 恢复。", 15, MUTED)
    note(s, "真实框架运行", "可以查看 framework journal 与运行轨迹。四个确定性检查角色并行执行既有规则，不制造六席讨论或模拟模型辩论。作者暂停是 SwarmFlow 原生 human 节点抛出的真实暂停；作者任务结束表示流程完成，不表示所有稿件问题已解决。")

    # 7 Deterministic arithmetic
    s = new_slide(prs, "能复算的判断，交给确定性计算", "随包合成案例：未训练任何真实模型，不构成科学结论", 7)
    panel(s, L, 1.8, 7.85, 2.95)
    tag(s, L+.24, 1.98, "合成案例")
    txt(s, L+.3, 2.45, 3.0, .35, "稿件声称", 17, MUTED, True)
    txt(s, L+.3, 2.83, 3.0, .95, "95%", 54, INK, True)
    txt(s, L+.3, 3.95, 3.3, .35, "论文正文报告的准确率", 15)
    txt(s, L+3.45, 2.83, .9, .95, "≠", 54, SEAL, True, align=PP_ALIGN.CENTER)
    txt(s, L+4.6, 2.45, 3.0, .35, "程序复算", 17, MUTED, True)
    txt(s, L+4.6, 2.83, 3.0, .95, "75%", 54, SEAL, True)
    txt(s, L+4.6, 3.95, 3.1, .35, "逐行复算预测记录：6/8 正确", 15)
    x7 = L + 7.85 + .3
    panel(s, x7, 1.8, R-x7, 2.95)
    txt(s, x7+.3, 2.45, R-x7-.6, .35, "训练 / 测试重合", 17, MUTED, True)
    txt(s, x7+.3, 2.83, .8, .95, "2", 54, SEAL, True)
    txt(s, x7+1.05, 3.27, 2.4, .45, "个样本编号", 20, SEAL, True)
    txt(s, x7+.3, 3.95, R-x7-.6, .35, "S007、S008 同时出现在两个集合", 15)
    txt(s, L, 5.45, CW, .85, "报告返回具体差异、输入来源与检查限制。\n清单更正不等于重新训练，计算一致也不证明数据真实。", 19)
    note(s, "合成计算示例", "来源 prototype/data/sample.json。测试8行中6行正确，训练与测试交集S007、S008。95% 是稿件自述，75% 是程序逐行复算，二者不一致正是需要作者处理的发现。修订示例仅调整合成清单与稿件；没有实际重新训练。只核验材料一致性，不为真实性背书。")

    # 8 Counterevidence (cropped real UI, quoted clause highlighted in place)
    s = new_slide(prs, "追查反证，避免把“没看到”写成“没有”", "继承 V5：范围外本地检索 + 四项条件 + 精确引文", 8)
    at = picture(s, "counterevidence_detail.png", L, 1.62, CW, 4.0, draft, crop=(22, 75, 1136, 440))
    for box in ((939, 335, 1103, 356), (43, 362, 372, 383)):
        (x0, y0), (x1, y1) = at(box[0], box[1]), at(box[2], box[3])
        alpha(panel(s, x0, y0, x1-x0, y1-y0, "F2C14E", kind=MSO_SHAPE.ROUNDED_RECTANGLE, radius=.2), .38)
    tag(s, R-2.45, 5.22, "模型校验 · 待人工确认")
    txt(s, L, 5.76, 7.7, .62, "“…a segment is accepted only when its probability is at least 0.78 and its duration is at least 180 milliseconds.”", 14, SEAL, True, spacing=1.05, after=0)
    txt(s, L, 6.42, 7.7, .32, "原稿第 3 页写明两项最终评估设置，正好回答“缺少评估阈值”的意见。", 14)
    txt(s, 8.6, 5.76, R-8.6, .34, "四项条件全部满足才提示“可能补足”", 15, SEAL, True)
    txt(s, 8.6, 6.16, R-8.6, .6, "仍需人工核对；V5 历史结果\n仍有 1 次误补足、1 次引文拒收。", 14, spacing=1.08, after=0)
    note(s, "反证能力与诚实边界", "截图为范围外反证核验结果，裁切放大，黄色底纹标出被引用的原文条款。V5冻结新集包含12适用例与1控制，有答案6/6严格通过，不足/冲突4/6未被判补足，另有1误补足和1引文拒收。此页为历史能力，不是本次重新调用模型的新成绩。引用真实不代表推断正确，未命中不证明全文没有答案。")

    # 9 Author report (cropped real report, numbered callouts)
    s = new_slide(prs, "让复核结果成为作者可以带走的产物", "独立报告可浏览、打印；历史意见与修订依赖继续保留", 9)
    at = picture(s, "demo_report.png", L, 1.62, 8.35, 4.95, draft, crop=(238, 290, 1202, 860))
    for n, (px, py) in enumerate([(395, 313), (500, 536), (1168, 848)], 1):
        badge(s, *at(px, py), n)
    xr = 9.3
    txt(s, xr, 1.72, R-xr, .45, "交付内容", 22, SEAL, True)
    items = ["行动清单：问题、证据位置与下一步", "程序复算：精度、混淆矩阵与集合重合",
             "边界说明：不验证数据真实性", "独立 HTML，可打印为 PDF；审计 JSON 另行导出"]
    for i, item in enumerate(items):
        y = 2.42 + i*.86
        if i < 3:
            badge(s, xr+.18, y+.17, i+1, .32)
        else:
            panel(s, xr+.06, y+.07, .24, .24, MUTED, kind=MSO_SHAPE.OVAL)
        txt(s, xr+.5, y, R-xr-.5, .7, item, 16)
    txt(s, xr, 5.95, R-xr, .6, "截图为修订后材料（v2）：作者已将报告精度改为 75% 并移除重合样本。", 13, MUTED, spacing=1.08, after=0)
    note(s, "报告与修订连续性", "报告导出是本次新交付；跨版本精确迁移继承V5。截图是修订后材料的报告节选，所以复算与声明一致、集合重合为 0，与第 7 页的原始材料不同。历史采纳不会成为新稿的自动通过。源文件或依赖变化需复核，文字移除不表示问题解决。HTML用于浏览，JSON审计包用于机器核验与恢复。")

    # 10 Evidence layers
    s = new_slide(prs, "验证分层呈现，不把工程通过当成审稿正确率", "当前工程证据来自本版报告；历史模型测量保留原始记录", 10)
    table(s, L, 1.78, [2.9, 2.5, CW-5.4], [
        ["证据层", "结果", "能够说明什么"],
        ["本版后端测试", f"{f['backend_tests']} 项通过", "核心契约、任务持久化与报告等当前代码回归"],
        ["本版界面检查", f"{f['ui_checks']} 项通过", "主要交互可完成；模型入口在测试中被阻断"],
        ["框架集成及边界", f"{f['framework_tests']} 项通过", "实际 SwarmFlow 执行、暂停恢复及输入边界"],
        ["V5 历史反证评测", "12 例 + 1 对照", "正例 6/6；负例仍有 1 次误补足、1 次引文拒收"],
        ["独立作者 / 专家效果", "尚未验证", "不宣称节省工时、提高录用率或专家级正确率"],
    ], [.56, .68, .68, .68, .68, .68], 16, bold_cols=(0, 1), row_fill={5: ROSE}, cell_color={(5, 1): SEAL})
    txt(s, L, 5.98, CW, .3,
        f"框架 {f['framework_tests']} 项（{f.get('framework_integration_tests', '待验收')} 集成 + {f.get('framework_boundary_tests', '待验收')} 边界）已包含在后端 {f['backend_tests']} 项内；本轮工程验收新增模型调用 0 次。",
        14, MUTED)
    note(s, "测试证据", "本版数字由 evidence/release/material_facts.json 读取并指向实际报告。历史375项后端和83项UI检查只属于V5。不把测试通过数当作模型质量分数；没有独立专家真值与真实用户效果证据，这一行用底色标出。")

    # 11 End-to-end frozen evaluation
    s = new_slide(prs, "把“只关闭真修好的问题”变成可测的数字",
                  f"{f.get('e2e_cohort_cases', '待验收')} 例合成冻结集（标注为设计者规格）；历史测量可追溯，本轮沿用原始结果", 11)
    table(s, L, 1.75, [3.5, 2.0, CW-5.5], [
        ["端到端指标（确定性规则路径）", "结果", "能说明什么"],
        ["修改后被正确关闭", pct('e2e_correct_close_rate'), "作者真修好的工单被关闭"],
        ["只解释时不被误关", pct('e2e_correct_reopen_rate'), "口头说明不关闭任何问题"],
        ["虚假关闭", pct('e2e_spurious_close_rate'), "没有任何问题被错误放行"],
        ["干净稿误报", pct('e2e_clean_fpr'), f"{f.get('e2e_clean_cases', '待验收')} 例干净稿无误报"],
        ["定向复核与全量重审一致", pct('e2e_ablation_agreement'),
         f"{f.get('e2e_ablation_runs', '待验收')} 次对照省下 {f.get('e2e_roles_saved', '待验收')} 次角色重算"],
        ["确定性规则检出率", f"{pct('e2e_detection_rate')}（{f.get('e2e_detected_cases', '待验收')}/{actionable}）",
         f"已知局限：漏检 {f.get('e2e_missed_cases', '待验收')} 例均为散文矛盾，交由模型层补足"],
    ], [.56, .6, .6, .6, .6, .6, .68], 15, bold_cols=(0, 1), cell_color={(6, 1): SEAL}, row_fill={6: ROSE})
    txt(s, L, 6.14, CW, .3, "开发集与冻结集分离；历次测量均保留，失败与漏检计入分母；标注为设计者规格，不是专家裁定。", 14, MUTED)
    note(s, "端到端冻结评测",
         "三个带标注的合成冻结集（v2/v3/v4，共36例）用于端到端闭环测量。历史执行均留在台账，"
         "本轮没有重跑模型评测或修改冻结数据。该测量范围内，修改后只关闭规则验证通过的工单，"
         "只提交解释不会关闭任何问题，没有任何虚假关闭。消融对照显示定向复核与全量重审结论一致，"
         "但省下大量角色重算。确定性规则的检出率偏低是诚实结果：多数可判定缺陷是散文层面的矛盾，"
         "结构化规则看不到；这正是模型层要补的部分。标注是设计者规格，不是专家裁定。")

    # 12 Model panel
    s = new_slide(prs, "模型评审团：盲审 → 逐字证据闸门 → 交叉质询 → 确定性裁决",
                  "四位模型评审员（同一后端模型扮演）· 程序裁决 · 分歧保留不合并", 12)
    stages = [("盲审", "互不可见，各自提出意见"), ("逐字证据闸门", "引文须为原文逐字子串"),
              ("交叉质询", "逐条回应他人，并自辩"), ("确定性裁决", "程序判定，不取多数")]
    stage_gap = .42
    stage_w = (CW - 3*stage_gap)/4
    for i, (title, body) in enumerate(stages):
        x = L + i*(stage_w+stage_gap)
        panel(s, x, 1.72, stage_w, 1.12)
        txt(s, x+.22, 1.88, stage_w-.44, .36, title, 19, SEAL, True)
        txt(s, x+.22, 2.36, stage_w-.44, .34, body, 14)
        if i < 3:
            chevron(s, x+stage_w+(stage_gap-.24)/2, 2.1, .24, .36)
    table(s, L, 3.08, [3.55, 2.25, CW-5.8], [
        [f"同一 {f.get('e2e_cohort_cases', '待验收')} 例冻结集上的分层表现", "结果（n/N）", "口径"],
        ["确定性规则：检出率", f"{pct('e2e_detection_rate')}（{f.get('e2e_detected_cases', '待验收')}/{actionable}）",
         "四条结构化规则的覆盖上限"],
        ["语义审查：候选定位率", f"{pct('semantic_localisation_rate')}（{count('semantic_localisation_rate', 'e2e_actionable_cases')}）",
         "任一候选的引用段落含期望段落；衡量定位，不等于检出"],
        ["规则 ∪ 语义：联合检出率", f"{pct('combined_detection_rate')}（{f.get('combined_detected_cases', '待验收')}/{actionable}）",
         "规则检出或候选主段落即期望段落；口径更严"],
        ["评审团：意见分歧比例", f"{pct('panel_disagreement_rate')}（{status.get('disputed', '待验收')}/{f.get('panel_finding_total', '待验收')}）",
         f"{f.get('panel_model_calls', '待验收')}；分歧原样保留"],
    ], [.5, .55, .55, .55, .55], 15, bold_cols=(0, 1))
    panel(s, L, 6.02, CW, .7, PALE)
    panel(s, L, 6.02, .06, .7, SEAL)
    txt(s, L+.26, 6.1, CW-.4, .58, "诚实边界：四位评审员是同一后端模型的不同提示，不是四个厂商模型或人类专家；评审团意见只作待人工确认的候选，不写进规则工单。", 14, spacing=1.08, after=0)
    note(s, "模型专家评审团",
         "本版把材料里原先写着“未实现专家辩论”的缺口做成了可核验的工程能力："
         "四位模型评审员盲审、逐字证据闸门、交叉质询、程序化确定性裁决，并且每个角色的原始输出都留存，"
         "可离线重放而不再次调用模型。注意它与第 5、6 页的四个确定性检查角色不是一回事。"
         "候选定位率高于联合检出率，是因为两者口径不同：定位率只要求候选引用的段落里含期望段落，"
         "联合检出率要求候选的主段落就是期望段落；有 2 例候选锚定在相邻段落但引用了期望段落。"
         "诚实边界有三条：四位评审员由同一个后端模型扮演，所以“互相独立”只在程序层面成立；"
         "评审团意见不写进规则工单、不进入审查对象的哈希链；被拒绝的意见连同原因码一并留存，不修复、不模糊匹配。")

    # 13 Ecosystem
    s = new_slide(prs, "openJiuwen 生态使用深度：逐项可复现", "只声明真实运行过的部分，未接入项写明原因", 13)
    done, absent = (MINT, GREEN), (SAND, MUTED)
    marks = {(i, 2): done for i in range(1, 5)} | {(5, 2): absent}
    table(s, L, 1.75, [1.75, 3.6, 1.35, CW-6.7], [
        ["层级", "组件", "状态", "证据"],
        ["框架 / 编排", f"Core 0.1.19.post2 · WorkSwarm {f['framework_version']}", "已实测",
         "SwarmFlow map_parallel / human / journal 与 WAL 真实执行"],
        ["", "core.workflow：3 张 SDK 工作流图", "已实测", "prototype/jiuwen_*.py 与集成测试"],
        ["工具", "MCP 工具服务：5 个工具，stdio", "已实测", "客户端实测与直接调用逐字段相等"],
        ["模型", "MiniMax-M3.1-Flash-Preview\nAnthropic 兼容协议", "已实测", "模型标识与 token 用量写入证据"],
        ["记忆 / 检索 / DeepSearch", "记忆子系统 · 知识库检索 · DeepSearch", "未接入", "导入探针结论与真实原因，逐项列在清单中"],
    ], [.54, .66, .66, .66, .84, .78], 13, bold_cols=(0, 2),
          cell_fill={k: v[0] for k, v in marks.items()}, cell_color={k: v[1] for k, v in marks.items()},
          row_fill={5: SAND}, merges=[((1, 0), (2, 0))])
    txt(s, L, 6.0, CW, .3, "完整清单、版本、用途与复现命令随包提交：docs/ecosystem-usage.md", 14, MUTED)
    note(s, "生态使用深度",
         "官方评分里“使用 openJiuwen 生态”在技术方案维度加分，幅度由评委按利用程度和使用深度评定，"
         "所以每一项声明都必须能当场复现。本页只列真实运行过的部分，并给出证据位置；"
         "未接入的记忆子系统、知识库检索与 DeepSearch 如实标注，并写明真实原因——"
         "core.memory 需要额外配置嵌入与持久化存储，core.retrieval 在本机导入即失败。"
         "完整清单在 docs/ecosystem-usage.md，含评委可复现命令。")

    # 14 Judge path
    s = new_slide(prs, "评委能从压缩包独立运行", "固定版本安装、无密钥体验、真实模型路径分开", 14)
    runs = [("01 先体验", "打开评委导览，按步骤核查；\n规则任务无需模型密钥。", "00_评委导览.html（双击）\npython quickstart.py"),
            ("02 验证编排", "安装两个固定环境，\n启动任务、暂停后恢复。", "cd 01_可运行DEMO\n.\\setup.ps1\n.\\start.ps1"),
            ("03 选择模型", "配置自己的模型凭据，\n确认范围后发起核验。", ".\\tools\\configure_model.ps1")]
    for i, (title, body, code) in enumerate(runs):
        x = L + i*(card_w+.3)
        panel(s, x, 1.8, card_w, 3.85)
        txt(s, x+.24, 2.04, card_w-.48, .45, title, 22, SEAL, True)
        txt(s, x+.24, 2.72, card_w-.48, 1.0, body, 17)
        panel(s, x+.24, 3.95, card_w-.48, 1.4, PAPER)
        panel(s, x+.24, 3.95, .06, 1.4, SEAL)
        txt(s, x+.46, 4.1, card_w-.8, 1.15, code, 14, INK, font=CODE, spacing=1.15, after=4)
    txt(s, L, 6.0, CW, .4, "安装需要联网；模型调用需要密钥。离线示例、导入回放和新推理在界面上区分。", 17, MUTED)
    note(s, "可运行交付", "准确命令以包内README为准：快速体验只需 Python 标准库，完整模式由 setup.ps1 安装两个固定环境，start.ps1 启动后打开 127.0.0.1:8770。应用与WorkSwarm使用独立环境。当前只验证MiniMax Anthropic兼容接口，未验证任意OpenAI兼容服务、国产私有模型或昇腾部署。")

    # 15 Commercial validation
    s = new_slide(prs, "商业价值先用任务收益证明", "首批目标：机器学习课题组的投稿前自查与组内复核", 15)
    table(s, L, 1.8, [2.9, 4.6, CW-7.5], [
        ["需要验证", "试点做法（拟议）", "判断是否有价值"],
        ["作者能否独立完成", "同一作者用 / 不用本工具完成匹配任务，轮换先后顺序", "成功率、耗时、错误定位"],
        ["意见是否值得处理", "独立评阅，记录分歧与仲裁", "有效意见、误补足、无效返工"],
        ["是否形成持续使用", "让作者带着第二版稿件返回", "复核使用率、重复使用意愿"],
        ["付费是否合理", "访谈课题组负责人并核算成本", "明确采购者、单篇成本与需求"],
    ], [.58, .78, .78, .78, .78], 17, bold_cols=(0, 2))
    txt(s, L, 5.9, CW, .42, "第一步：在机器学习课题组试点投稿前自查，以任务成功率与耗时决定是否继续投入。", 18, SEAL, True)
    note(s, "商业验证", "这是下一步计划，不是现有客户、收入或用户试验结果。优先验证课题组工作区，再探索机构服务。不用未经核查的研究生人数、基金申请量和拒稿率作市场测算。")

    # 16 Closing
    s = new_slide(prs, "智体共生：证据可查，作者可决，任务可续", "呼应大赛主题“智体共生 · 创新无限”：智能体给证据，作者作决定", 16, True)
    pillars = [("证据可查", pct('e2e_clean_fpr'), f"干净稿误报 · {count('e2e_clean_fpr', 'e2e_clean_cases')} 例干净稿", "每条意见绑定逐字引文"),
               ("作者可决", pct('e2e_spurious_close_rate'), f"虚假关闭 · {count('e2e_spurious_close_rate', 'e2e_closed_tickets')} 张重审关闭工单", "分歧保留，不取多数"),
               ("任务可续", f"{f['backend_tests']} + {f['ui_checks']}", "项验收通过", "原生暂停，重启后恢复")]
    for i, (title, number, unit, proof) in enumerate(pillars):
        x = L + i*(card_w+.3)
        panel(s, x, 1.85, card_w, 2.75, "364151")
        txt(s, x+.28, 2.08, card_w-.56, .45, title, 24, "FFFFFF", True)
        txt(s, x+.28, 2.72, card_w-.56, .7, number, 34, "DCCEA8", True)
        txt(s, x+.28, 3.44, card_w-.56, .32, unit, 15, "D6DADF")
        txt(s, x+.28, 3.92, card_w-.56, .4, proof, 16, "FFFFFF")
    txt(s, L, 4.95, CW, .45, "下一步：降低误补足，验证真实作者收益；以结果决定功能去留。", 19, "DCCEA8", True)
    txt(s, L, 5.72, CW, .6, "谢谢，请评委提问", 30, "FFFFFF", True)
    txt(s, L, 6.42, CW, .32, "论衡 LunHeng  ·  不爱吃冻梨队  ·  提交包入口：00_评委导览.html", 15, "C8CCD3")
    note(s, "结束与下一步", "本次交付重点是可信的工程完成度。三个数字都来自冻结评测与本版验收：确定性规则在 12 例干净稿上无误报，只解释时没有任何问题被关闭，后端与界面验收全部通过。后续研究针对未记录信息误补足、具体答案契约、原页定位和独立作者验证推进。路线图能力没有计入当前完成项。谢谢，欢迎提问。")

    OUT.mkdir(exist_ok=True)
    prs.save(str(OUT/f"{NAME}.pptx"))
    (OUT/"答辩讲稿.md").write_text("# 论衡 DEMO 答辩讲稿\n\n" + "\n\n".join(
        f"## {i}. {title}\n\n{text}" for i, (title, text) in enumerate(NOTES, 1)), encoding="utf-8")
    meta = {"draft": draft, "slides": len(prs.slides), "official_template": str(template.relative_to(ROOT)),
            "official_template_sha256": hashlib.sha256(template.read_bytes()).hexdigest(), "facts": f}
    dest = ROOT/"evidence/release/deck_build.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"slides": len(prs.slides), "draft": draft, "path": str(OUT/f"{NAME}.pptx")}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", action="store_true")
    build(parser.parse_args().draft)
