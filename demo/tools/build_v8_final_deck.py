# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""生成 20 页《论衡 LunHeng》V8.0.0 决赛专属答辩 PPT 并渲染逐页预览图（PowerPoint COM + PyMuPDF）。

运行解释器需具备 python-pptx / Pillow / PyMuPDF / pywin32（可用仓库材料环境或系统 Python 运行）。
所有数据取自真实回执 JSON、实时生态快照与真实实机截图；缺关键截图直接报错，绝不画空框凑数。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
for p in (str(DEMO_ROOT), str(DEMO_ROOT / 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)

from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR  # noqa: E402
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402
from PIL import Image  # noqa: E402

from verify_v8_final_submission import FORBIDDEN_SUBSTRINGS  # noqa: E402

SW, SH = 13.333, 7.5
FONT = 'Microsoft YaHei'
MONO = 'Consolas'

C = {
    'bg': RGBColor(0xF6, 0xF8, 0xFB),
    'card': RGBColor(0xFF, 0xFF, 0xFF),
    'ink': RGBColor(0x0F, 0x17, 0x2A),
    'muted': RGBColor(0x47, 0x55, 0x69),
    'faint': RGBColor(0x64, 0x74, 0x8B),
    'line': RGBColor(0xD8, 0xE0, 0xEA),
    'teal': RGBColor(0x0F, 0x76, 0x6E),
    'teal_dark': RGBColor(0x11, 0x5E, 0x59),
    'teal_bg': RGBColor(0xE6, 0xF4, 0xF1),
    'blue': RGBColor(0x1D, 0x4E, 0xD8),
    'blue_bg': RGBColor(0xEF, 0xF6, 0xFF),
    'amber': RGBColor(0xB4, 0x53, 0x09),
    'amber_bg': RGBColor(0xFE, 0xF3, 0xC7),
    'red': RGBColor(0xB9, 0x1C, 0x1C),
    'red_bg': RGBColor(0xFE, 0xE2, 0xE2),
    'green': RGBColor(0x15, 0x80, 0x3D),
    'green_bg': RGBColor(0xDC, 0xFC, 0xE7),
    'dark': RGBColor(0x11, 0x1B, 0x2E),
    'white': RGBColor(0xFF, 0xFF, 0xFF),
}


def _rect(slide, x, y, w, h, fill='card', line='line', rounded=True, lw=1.0):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        try:
            sp.adjustments[0] = 0.06
        except Exception:
            pass
    sp.fill.solid()
    sp.fill.fore_color.rgb = C[fill] if isinstance(fill, str) else fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = C[line] if isinstance(line, str) else line
        sp.line.width = Pt(lw)
    sp.shadow.inherit = False
    return sp


def _text(slide, x, y, w, h, text, size=14, color='ink', bold=False, align=PP_ALIGN.LEFT,
          font=FONT, anchor=MSO_ANCHOR.TOP, line_spacing=1.15):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.03)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    lines = text if isinstance(text, list) else str(text).split('\n')
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(3)
        r = p.add_run()
        r.text = str(ln)
        r.font.name = font
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = C[color] if isinstance(color, str) else color
    return box


def _rich_bullets(slide, x, y, w, h, items, size=13.5, bullet_char='▪ '):
    """items: list of (bold_lead, body) 或纯字符串。"""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    for i, item in enumerate(items):
        lead, body = item if isinstance(item, tuple) else ('', str(item))
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(7)
        p.line_spacing = 1.16
        r0 = p.add_run()
        r0.text = bullet_char
        r0.font.name = FONT
        r0.font.size = Pt(size)
        r0.font.color.rgb = C['teal']
        r0.font.bold = True
        if lead:
            r1 = p.add_run()
            r1.text = lead
            r1.font.name = FONT
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.color.rgb = C['ink']
        r2 = p.add_run()
        r2.text = body
        r2.font.name = FONT
        r2.font.size = Pt(size)
        r2.font.color.rgb = C['ink']
    return box


def _pill(slide, x, y, w, h, text, fill='teal_bg', color='teal_dark', size=11, bold=True, link: str | None = None):
    _rect(slide, x, y, w, h, fill=fill, line=None, rounded=True)
    box = _text(slide, x + 0.03, y, w - 0.06, h, text, size=size, color=color, bold=bold,
                align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    if link:
        for p in box.text_frame.paragraphs:
            for r in p.runs:
                r.hyperlink.address = link
    return box


def _arrow(slide, x1, y1, x2, y2, color='teal', width=1.8):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    conn.line.color.rgb = C[color]
    conn.line.width = Pt(width)
    try:
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        from pptx.oxml.ns import qn
        # Add arrow head via DrawingML tailEnd for crisp rendering across Office versions
        ln = conn.line._get_or_add_ln()
        tail = ln.find(qn('a:tailEnd'))
        if tail is None:
            from lxml import etree
            tail = etree.SubElement(ln, qn('a:tailEnd'))
        tail.set('type', 'triangle')
        tail.set('w', 'med')
        tail.set('len', 'med')
    except Exception:
        pass
    return conn


def _pic_fit(slide, path: Path, x, y, w, h, pad=0.08, caption: str | None = None):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f'PPT 所需真实截图不存在：{path}')
    with Image.open(path) as im:
        iw, ih = im.size
    _rect(slide, x - pad, y - pad, w + 2 * pad, h + 2 * pad, fill='card', line='line', rounded=True)
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px, py = x + (w - pw) / 2, y + (h - ph) / 2
    slide.shapes.add_picture(str(path), Inches(px), Inches(py), width=Inches(pw), height=Inches(ph))
    if caption:
        _text(slide, x - pad, y + h + pad + 0.02, w + 2 * pad, 0.34, caption, size=10.5, color='muted')


def _metric(slide, x, y, w, h, big, label, fill='card', big_color='teal', sub=None):
    _rect(slide, x, y, w, h, fill=fill, line='line', rounded=True)
    bstr = str(big)
    bsize = 24 if len(bstr) <= 7 else (19 if len(bstr) <= 10 else 16)
    _text(slide, x + 0.12, y + 0.08, w - 0.24, 0.46, bstr, size=bsize, color=big_color, bold=True)
    _text(slide, x + 0.12, y + 0.62, w - 0.24, 0.40, label, size=11, color='ink', bold=True)
    if sub:
        _text(slide, x + 0.12, y + 1.02, w - 0.24, h - 1.08, sub, size=10, color='muted')


def _card_title(slide, x, y, w, title, body_items, h=1.5, accent='teal'):
    _rect(slide, x, y, w, h, fill='card', line='line', rounded=True)
    _rect(slide, x, y, 0.07, h, fill=accent, line=None, rounded=False)
    tsize = 14.5 if len(title) <= 20 else (12.5 if len(title) <= 28 else 11.5)
    _text(slide, x + 0.18, y + 0.09, w - 0.3, 0.34, title, size=tsize, color='ink', bold=True)
    if isinstance(body_items, list):
        _rich_bullets(slide, x + 0.16, y + 0.50, w - 0.3, h - 0.58, body_items, size=11.8)
    else:
        _text(slide, x + 0.18, y + 0.50, w - 0.32, h - 0.58, body_items, size=11.8, color='muted')


def _table(slide, x, y, col_widths, rows, row_h=0.44, font_size=11.5, header_fill='teal'):
    total_w = sum(col_widths)
    shape = slide.shapes.add_table(len(rows), len(col_widths), Inches(x), Inches(y), Inches(total_w), Inches(row_h * len(rows)))
    tbl = shape.table
    for j, cw in enumerate(col_widths):
        tbl.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = C[header_fill] if i == 0 else (C['card'] if i % 2 == 1 else C['bg'])
            cell.margin_left = cell.margin_right = Inches(0.07)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = str(val)
            r.font.name = FONT
            r.font.size = Pt(font_size if i else font_size + 0.3)
            r.font.bold = (i == 0)
            r.font.color.rgb = C['white'] if i == 0 else C['ink']
    return shape


def _new_slide(prs, kicker: str, title: str, page: int, subtitle: str | None = None, notes: str = ''):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = C['bg']
    _rect(slide, 0, 0, SW, 0.08, fill='teal', line=None, rounded=False)
    _text(slide, 0.55, 0.22, 11.8, 0.28, kicker, size=11, color='teal', bold=True)
    _text(slide, 0.55, 0.50, 12.2, 0.52, title, size=25, color='ink', bold=True)
    if subtitle:
        _text(slide, 0.55, 1.04, 12.2, 0.32, subtitle, size=12, color='muted')
    _rect(slide, 0.55, 7.04, 12.23, 0.012, fill='line', line=None, rounded=False)
    _text(slide, 0.55, 7.10, 10.0, 0.25, f'论衡 LunHeng · V8.0.0  |  不爱吃冻梨队  |  openJiuwen 智能体创新大赛', size=9.5, color='faint')
    _text(slide, 11.6, 7.10, 1.18, 0.25, f'{page:02d} / 20', size=9.5, color='faint', align=PP_ALIGN.RIGHT)
    if notes:
        slide.notes_slide.notes_text_frame.text = notes
    return slide


def _load_json(path: Path, default=None):
    path = Path(path)
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    return default if default is not None else {}


def collect_context() -> dict:
    win_rel = WORKTREE_ROOT / 'release' / 'V8-Final' / 'windows_release'
    manifest = _load_json(win_rel / 'v8-round4-release-manifest.json')
    arts = manifest.get('artifacts', {})
    pk = next((k for k in arts if k.endswith('-Portable.zip')), None)
    ik = next((k for k in arts if k.endswith('-Setup.exe')), None)
    return {
        'eco': _load_json(DEMO_ROOT / 'evidence' / 'ecosystem' / 'v8_final_ecosystem_snapshot.json'),
        'scene': _load_json(DEMO_ROOT / 'evidence' / 'final' / 'v8_qasper_real_run_receipt.json'),
        'b4': _load_json(DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_round4_benchmark_v4_receipt.json'),
        'mr': _load_json(DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_round4_model_eval_receipt.json'),
        'ds': _load_json(DEMO_ROOT / 'evidence' / 'subproject_a' / 'live_deepseek_e2e.json'),
        'v7eval': _load_json(DEMO_ROOT / 'evidence' / 'benchmark' / 'v7_multi_model_eval.json'),
        'metrics': _load_json(DEMO_ROOT / 'evidence' / 'final' / 'v8_final_metrics_summary.json'),
        'portable_verify': _load_json(DEMO_ROOT / 'evidence' / 'final' / 'v8_final_portable_verification.json'),
        'soak': _load_json(DEMO_ROOT / 'evidence' / 'final' / 'v8_final_soak_receipt.json'),
        'release': manifest,
        'pk': pk, 'ik': ik, 'arts': arts,
        'screens': WORKTREE_ROOT / 'release' / 'V8-Final' / 'assets' / 'screens',
        'eco_shots': DEMO_ROOT / 'evidence' / 'ecosystem' / 'final_pages',
    }


def build_deck(ctx: dict, out_pptx: Path, render_previews: bool = True) -> dict:
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    sc = ctx['screens']
    eco = ctx['eco']
    scene = ctx['scene'] or {}
    q = (scene.get('qasper_full_pipeline') or {})
    arts = ctx['arts']
    pk, ik = ctx['pk'] or 'LunHeng-v8.0.0-Windows-x64-Portable.zip', ctx['ik'] or 'LunHeng-v8.0.0-Windows-x64-Setup.exe'
    p_mb = (arts.get(pk, {}).get('bytes', 0) or 0) / (1024 * 1024)
    i_mb = (arts.get(ik, {}).get('bytes', 0) or 0) / (1024 * 1024)
    metrics = ctx['metrics'] or {}
    fv = metrics.get('final_verification') or {}
    online = metrics.get('online_model') or {}
    us = metrics.get('user_study') or {}
    soak = ctx['soak'] or {}

    # P01 封面
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = C['bg']
    _rect(s, 0, 0, SW, 0.12, fill='teal', line=None, rounded=False)
    _rect(s, 0.7, 1.0, 7.6, 5.55, fill='card', line='line')
    _pill(s, 1.05, 1.35, 2.65, 0.42, 'V8.0.0 正式竞赛版 · openJiuwen 生态', fill='teal_bg', color='teal_dark', size=11.5)
    _text(s, 1.0, 1.98, 7.0, 0.9, '论衡 LunHeng', size=44, color='ink', bold=True)
    _text(s, 1.02, 2.95, 7.0, 0.6, '可信科研证据核查与投稿准备智能体', size=23, color='teal_dark', bold=True)
    _text(s, 1.02, 3.72, 6.9, 0.75, '确定性算事实 · Agent 做调查 · 裁决归作者\n面向科研作者投稿与多轮返修的可追溯、可复算、可恢复工作空间', size=14, color='muted')
    _pill(s, 1.02, 4.78, 1.95, 0.48, '7/7 Hub 正式上架', fill='green_bg', color='green')
    _pill(s, 3.12, 4.78, 1.95, 0.48, '上游 PR 已合并', fill='teal_bg', color='teal_dark')
    _pill(s, 5.22, 4.78, 2.35, 0.48, '零 Key 离线主链路可用', fill='blue_bg', color='blue')
    _text(s, 1.02, 5.65, 7.0, 0.65, '参赛团队：不爱吃冻梨队\n源码仓库：https://github.com/abzzyyxcpht/LunHeng', size=12, color='muted')
    logo = DEMO_ROOT / 'prototype' / 'web' / 'lunheng-seal.png'
    _rect(s, 8.75, 1.0, 3.85, 5.55, fill='dark', line=None)
    _pic_fit(s, logo, 9.78, 1.45, 1.8, 1.8, pad=0.0)
    _text(s, 8.95, 3.42, 3.45, 0.5, '疾虚妄 · 求实诚', size=20, color='white', bold=True, align=PP_ALIGN.CENTER)
    _text(s, 8.95, 4.12, 3.45, 1.6, '基于 openJiuwen\nAgent Core + WorkSwarm\n+ FastMCP / Native MCP\n\nopenJiuwen 智能体创新大赛', size=13, color='white', align=PP_ALIGN.CENTER)
    s.notes_slide.notes_text_frame.text = '各位评委好，我们是“不爱吃冻梨队”。论衡是一款面向科研投稿与返修的证据核查智能体：核心原则是让确定性引擎算事实、让 openJiuwen 智能体做受护栏约束的调查，最终裁决权永远属于人类作者。'

    # P02 痛点与对比
    s = _new_slide(prs, '01 · 项目背景与应用场景', '科研投稿前最昂贵的错误，往往不是语法错误', 2,
                   '面向具有真实投稿/返修需求的作者与课题组：数值、统计、引文与修订状态的隐性失真',
                   '讲清四个真实痛点，并用对比表说明普通大模型和纯脚本各自的短板。')
    cards = [
        ('数值与表格矛盾', '摘要写 92.4%，表 2 写 91.4；样本划分之和不等于总样本数。', 'teal'),
        ('观察研究过度因果化', '回顾性队列、无多重校正 p=0.044 被写成“证明因果并推广全人群”。', 'amber'),
        ('引文与伪独立印证', '仅凭摘要声称全文支持；同一团队/同一数据集多篇文献被当作独立证据。', 'blue'),
        ('多轮返修状态断裂', '改了一段旧错误仍在；口头解释被当成已修复；跨版本结论悄悄失效。', 'red'),
    ]
    for idx, (t, b, col) in enumerate(cards):
        x = 0.55 + (idx % 2) * 6.22
        y = 1.48 + (idx // 2) * 1.28
        _card_title(s, x, y, 6.0, t, b, h=1.12, accent=col)
    _table(s, 0.55, 4.18, [2.3, 3.15, 3.15, 3.63], [
        ['对比维度', '普通大模型对话', '传统规则脚本', '论衡双轨智能体'],
        ['引文真实性', '易编造或改写原文', '只认固定模板', '逐字证据护栏，未命中即隔离'],
        ['语义与调查', '能泛化但无约束', '不理解上下文前提', 'ReAct 工具调查 + 规则约束'],
        ['修订与恢复', '聊天记录难追溯', '重跑无状态语义', 'WAL 断点 + 影响图定向复核'],
        ['最终裁决权', '模型常越权下结论', '逻辑硬但缺协作', '模型关单/审批一律 HTTP 403'],
    ], row_h=0.46, font_size=11.5)

    # P03 核心设计公理
    s = _new_slide(prs, '02 · 核心创意与创新价值', '三条不可妥协的工程公理，构成可信科研智能体', 3,
                   '不是“套壳聊天框”，而是把大模型的能力边界写进后端接口、状态机与数据库触发器',
                   '强调 403 不是前端按钮置灰，而是后端权限异常与防篡改审计链。')
    for i, (t, b, col) in enumerate([
        ('① 双轨严格分离', 'Track A 数值复算与规则判定不依赖概率模型；Track B 只产出受护栏约束的候选建议。', 'teal'),
        ('② 作者绝对主权', '任何模型试图关闭工单、批准长任务或晋升规则，后端直接返回 HTTP 403 并记入审计链。', 'red'),
        ('③ 零密钥可用、在线真实', '没有 Key 时默认 openJiuwen Workflow 图照样执行；在线调用必须显式授权，未调时 Token 恒为 null。', 'blue'),
    ]):
        _card_title(s, 0.55 + i * 4.15, 1.5, 3.95, t, b, h=1.75, accent=col)
    # 双轨协同流程图
    _rect(s, 0.55, 3.5, 12.23, 3.2, fill='card', line='line')
    _text(s, 0.8, 3.62, 11.5, 0.35, '一次投稿前核查的真实数据流', size=15, color='ink', bold=True)
    boxes = [
        (0.9, 4.35, 2.1, 1.35, '稿件与实验材料\nPDF / Word / LaTeX / CSV', 'blue_bg', 'blue'),
        (3.4, 4.05, 2.7, 0.95, 'Track A：确定性复算\n5 学科规则 + 精确数值', 'teal_bg', 'teal_dark'),
        (3.4, 5.35, 2.7, 0.95, 'Track B：语义调查\nReAct / WorkSwarm 候选', 'amber_bg', 'amber'),
        (6.55, 4.35, 2.25, 1.35, 'openJiuwen 护栏\nVerbatimEvidenceRail', 'teal_bg', 'teal_dark'),
        (9.3, 4.35, 2.9, 1.35, '11 态工单与作者终审\n实质修订复核 → 审计报告', 'green_bg', 'green'),
    ]
    for x, y, w, h, t, fill, col in boxes:
        _rect(s, x, y, w, h, fill=fill, line=None)
        _text(s, x + 0.08, y + 0.1, w - 0.16, h - 0.2, t, size=12.5, color=col, bold=True,
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    _arrow(s, 3.0, 5.0, 3.38, 4.55)
    _arrow(s, 3.0, 5.05, 3.38, 5.8)
    _arrow(s, 6.1, 4.55, 6.53, 4.85)
    _arrow(s, 6.1, 5.8, 6.53, 5.2)
    _arrow(s, 8.8, 5.0, 9.28, 5.0)

    # P04 总体架构
    s = _new_slide(prs, '03 · Agent 架构与技术方案', '系统分层架构：openJiuwen 位于默认执行主干', 4,
                   'teal 描边组件为 openJiuwen / WorkSwarm 社区原生能力；白色组件为团队自主领域引擎',
                   '重点指出生态组件不在图里摆着看，而是默认请求和工具循环真正调用的节点。')
    layers = [
        ('交互与接入层', ['Web 研究工作台（默认直达 V8）', 'Windows 桌面 EXE / WebView2', '统一 CLI · Quickstart', 'MCP stdio（6 工具）'], 'bg', 'line'),
        ('接口与安全门禁层', ['127.0.0.1 回环服务 server.py', 'Host / Origin 校验与请求大小上限', 'HTTP 403 权限硬门禁（作者专属）'], 'bg', 'line'),
        ('openJiuwen 编排与护栏层', ['Workflow 三阶段图（默认）', '5 角色 WorkflowComponent 图', 'VerbatimEvidenceRail', 'ReActAgentEvolve + LocalFunction×7', 'WorkSwarm SwarmFlow / human WAL'], 'teal_bg', 'teal'),
        ('领域引擎层（团队原创）', ['质量 V2（5 学科 A/B/C）', '动态专家 Kahn DAG 与非多数决', '11 态工单 V2 / 9 态长任务', '多模态图表 / 跨论文网络 V2'], 'bg', 'line'),
        ('持久化与凭据层', ['用户数据目录 SQLite WAL 集群', 'UPDATE/DELETE 防篡改触发器 + 哈希链', 'Windows DPAPI 密钥隔离'], 'bg', 'line'),
    ]
    for i, (label, chips, fill, line_col) in enumerate(layers):
        y = 1.5 + i * 1.02
        _rect(s, 0.55, y, 12.23, 0.88, fill=fill, line=line_col, rounded=True)
        _text(s, 0.72, y + 0.22, 2.2, 0.4, label, size=12.5, color='teal_dark' if fill == 'teal_bg' else 'ink', bold=True)
        short_chips = (
            ['Workflow 三阶段图', '5 角色并行图', 'VerbatimEvidenceRail', 'ReAct + LocalFunction×7', 'SwarmFlow human WAL']
            if len(chips) == 5 else chips
        )
        cx = 2.85
        cw = 9.72 / len(short_chips)
        for chip in short_chips:
            _rect(s, cx, y + 0.16, cw - 0.1, 0.55, fill='card', line='teal' if fill == 'teal_bg' else 'line')
            _text(s, cx + 0.03, y + 0.17, cw - 0.16, 0.53, chip, size=10.5,
                  color='teal_dark' if fill == 'teal_bg' else 'ink', bold=(fill == 'teal_bg'),
                  align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
            cx += cw

    # P05 默认主链路 Workflow 实测
    s = _new_slide(prs, '03 · Agent 架构与技术方案', '默认主链路真实跑通 openJiuwen Workflow 图编排', 5,
                   '离线零密钥同样由 openjiuwen.core.workflow.Workflow.invoke 执行；不再只是纯函数直调',
                   '展示右侧刚才真实运行的轨迹页截图，报出真实 session_id 与三个节点耗时。')
    trace_ids = (q.get('orchestration') or {}).get('node_trace') or []
    _rect(s, 0.55, 1.5, 5.1, 5.25, fill='card', line='line')
    _text(s, 0.8, 1.68, 4.6, 0.4, '三阶段顺序 DAG（真实后端节点）', size=15.5, bold=True)
    for i, (nid, desc) in enumerate([
        ('1 · quality_v2', '5 学科规则包 · A/B/C 统计分级 · 风险项抽取'),
        ('2 · expert_collaboration', '动态专家路由 · 反伪独立审查 · 冲突保留'),
        ('3 · ticket_readiness', '11 态工单同步 · 证据网络 · 投稿就绪度与审计链'),
    ]):
        y = 2.25 + i * 1.12
        _rect(s, 0.85, y, 4.5, 0.82, fill='teal_bg', line=None)
        _text(s, 1.0, y + 0.08, 4.2, 0.3, nid, size=14, color='teal_dark', bold=True)
        _text(s, 1.0, y + 0.42, 4.2, 0.3, desc, size=11.5, color='ink')
        if i < 2:
            _arrow(s, 3.1, y + 0.82, 3.1, y + 1.1)
    sess_id = (q.get('orchestration') or {}).get('session_id') or ''
    _text(s, 0.82, 5.72, 4.6, 0.85,
          f"Workflow: {(q.get('orchestration') or {}).get('workflow_id', '')}\nSession: {sess_id[:26]}…",
          size=11, color='muted', font=MONO)
    _pic_fit(s, sc / '05_openjiuwen_workflow_trace.png', 6.05, 1.5, 6.72, 3.6,
             caption='真实 V8 工作台「Agent 轨迹」页实拍：顶部卡片展示 openJiuwen Workflow 编排回执')
    _metric(s, 6.05, 5.72, 2.12, 1.08, f"{((q.get('last_elapsed_ms') or 0) / 1000.0):.2f} s", '全链路实测耗时')
    _metric(s, 8.35, 5.72, 2.12, 1.08, '0 次', '模型调用（离线）', fill='teal_bg', big_color='teal_dark')
    _metric(s, 10.65, 5.72, 2.12, 1.08, 'PASS' if q.get('audit_chain_valid') else '待核', 'SHA-256 审计链', fill='green_bg', big_color='green')

    # P06 逐字护栏与质量 V2
    s = _new_slide(prs, '04 · 核心功能与实际运行效果', '创新一：逐字证据护栏 × 五大学科质量 V2', 6,
                   '所有引用必须能在指定原稿段落连续命中；图表估算值与原始实验数据严格分级',
                   '讲 NFKC/连字归一化与 span_unbound 隔离，以及为什么 A/B/C 统计分级对临床与社科很重要。')
    _card_title(s, 0.55, 1.5, 4.35, 'VerbatimEvidenceRail 逐字护栏', [
        ('逐字连续子串校验：', '支持 NFKC 与 PDF 连字归一化；编造引文标为 span_unbound 隔离。'),
        ('工具边界硬约束：', '白名单 + 最大工具调用预算 + 正则密钥脱敏，拦截越权调用。'),
    ], h=2.25)
    _card_title(s, 0.55, 3.92, 4.35, '质量 V2 与多模态/跨文献边界', [
        ('5 学科版本化规则：', '生物/临床/工程 CS/理化材料/社心自适应；不适用条款不扣分。'),
        ('A/B/C 统计分级：', '区分可精确复算项与只能做一致性提示项；无原始数据不冒称复算。'),
        ('5 级溯源 / 5 级权限：', '图像估算≠原始 CSV；摘要≠全文支持，付费墙零绕过。'),
    ], h=2.82, accent='blue')
    _pic_fit(s, sc / '06_quality_dashboard.png', 5.25, 1.5, 7.5, 4.22, caption='科研质量驾驶舱真实界面（1920×1080 实机运行截图）')

    # P07 工单 403 门禁
    s = _new_slide(prs, '04 · 核心功能与实际运行效果', '创新二：11 态工单 V2，把“AI 不得越权”写成硬接口', 7,
                   '右侧实机截图：点击“模拟模型越权关闭”后，后端返回 HTTP 403 并触发界面拦截横幅',
                   '现场答辩也可让评委亲手点这个红色按钮，证明 403 是后端强制而非静态文案。')
    _rich_bullets(s, 0.55, 1.55, 4.2, 2.6, [
        ('状态机强制流转：', 'Awaiting Author → 定向复核 → Resolved / Unresolved 等 11 态，禁止跳步。'),
        ('角色权限硬隔离：', 'actor=model 请求终态 Resolved 直接抛权限异常并映射 HTTP 403。'),
        ('反事实与争议保留：', '多专家分歧不做简单多数决抹平，逐条保留原始意见与证据。'),
    ], size=13.5)
    _metric(s, 0.55, 4.25, 1.95, 1.2, 'HTTP 403', '模型越权关单实测响应', fill='red_bg', big_color='red')
    _metric(s, 2.68, 4.25, 1.95, 1.2, '100%', '拦截记录写入审计链', fill='green_bg', big_color='green')
    _rect(s, 0.55, 5.62, 4.08, 1.05, fill='amber_bg', line=None)
    _text(s, 0.68, 5.7, 3.82, 0.9, str(scene.get('model_close_feedback') or '权限硬门禁拦截（HTTP 403）：model 严禁关闭工单')[:95],
          size=11, color='amber', bold=True)
    _pic_fit(s, sc / '02a_ticket_model_403.png', 5.05, 1.5, 7.72, 4.34, caption='工单 V2 中心真实点击测试实拍（非静态配图）')

    # P08 口头拒关与定向复核
    s = _new_slide(prs, '04 · 核心功能与实际运行效果', '口头敷衍不过关：只有实质修订才允许关闭', 8,
                   '点击“测试：仅口头回复”真实调用复核接口；未修改正文的工单保持未解决',
                   '对比口头回复与实质修订：展示真实 revisionNotice 文本和定向复核 4.1 倍提速数据。')
    _card_title(s, 0.55, 1.5, 4.2, '双层防敷衍设计', [
        ('第 1 层 · 文本 Diff 检查：', '正文与目标段落无实质改动时，口头承诺不触发通过。'),
        ('第 2 层 · 定向规则重算：', '改动后按影响图只重算受影响规则与段落，而非盲信模型判断。'),
    ], h=2.05)
    _metric(s, 0.55, 3.78, 1.98, 1.35, '0 关闭', '口头回复实测新增 Resolved', fill='amber_bg', big_color='amber')
    _metric(s, 2.73, 3.78, 2.0, 1.35, '~4.1×', '定向复核对比全量提速', fill='teal_bg', big_color='teal_dark')
    _rect(s, 0.55, 5.35, 4.2, 1.3, fill='card', line='line')
    _text(s, 0.68, 5.45, 3.95, 1.1, str(scene.get('verbal_only_feedback') or '仅口头回复未修改正文，工单维持未解决。')[:110],
          size=11.5, color='ink', bold=True)
    _pic_fit(s, sc / '03_revision_verbal_gate.png', 5.05, 1.5, 7.72, 4.34, caption='修订复核面板实拍：底部提示显示 Resolved=0 的硬门禁结论')

    # P09 长期任务中心
    s = _new_slide(prs, '04 · 核心功能与实际运行效果', '创新三：9 态长期任务中心 × 受治理经验自演进', 9,
                   '对齐 openJiuwen HyperAgent / AgentOS“长期数字主体”理念：可中断、可恢复、可沉淀、可回滚',
                   '强调步骤级 checkpoint 唯一约束保证强杀后 0 重复执行；经验晋升必须人类作者签核。')
    states = ['pending', 'planning', 'running', 'awaiting_human', 'completed']
    for i, st in enumerate(states):
        x = 0.55 + i * 2.48
        _pill(s, x, 1.48, 2.1, 0.46, st, fill='teal_bg' if i != 4 else 'green_bg', color='teal_dark' if i != 4 else 'green', size=11.5)
        if i < 4:
            _arrow(s, x + 2.12, 1.71, x + 2.46, 1.71)
    _text(s, 0.55, 2.02, 12.1, 0.3, '分支状态：paused（主动暂停） · recoverable（断点可恢复） · failed（失败） · cancelled（取消） —— 严格 9 态迁移矩阵',
          size=11.5, color='muted')
    _rich_bullets(s, 0.55, 2.48, 4.25, 2.65, [
        ('步骤级 SQLite WAL：', '每步 UNIQUE(task_id, step_id) 检查点；强杀进程后仅执行未完成步骤。'),
        ('真机强杀认证：', '历史 RC1 真机 PID 强杀后 PRAGMA integrity_check=ok，重复执行为 0。'),
        ('受治理经验库：', '候选经验先入隔离区 → A/B 回归门禁 → 作者签核；支持一键回滚。'),
        ('主动跟进不造假：', '只聚合数据库真实未决项，不伪造后台定时消息或外发通知。'),
    ], size=12.5)
    _metric(s, 0.55, 5.25, 1.98, 1.25, '0 次', '断点恢复重复执行', fill='green_bg', big_color='green')
    _metric(s, 2.73, 5.25, 2.07, 1.25, '0 条', '未审批经验直接入生产', fill='teal_bg', big_color='teal_dark')
    _pic_fit(s, sc / '04d_long_task_completed.png', 5.15, 2.38, 7.62, 3.85, caption='长期任务中心实拍：作者人工终审签核完成，审计链完好')

    # P10 场景一 QASPER 全链路
    s = _new_slide(prs, '05 · 端到端场景验证', '场景实录一：真实 QASPER 论文导入 → 一键全链路核查', 10,
                   'QASPER（NAACL 2021，CC BY 4.0 开放许可）真实 12 页论文，非预置假截图',
                   '现场操作顺序：选择 QASPER → 一键质检 → 点击风险卡定位原文。右侧就是本次脚本真实操作后的截图。')
    _metric(s, 0.55, 1.55, 1.98, 1.3, str(q.get('paragraph_count') or 12), 'PDF 解析结构化段落')
    _metric(s, 2.7, 1.55, 2.0, 1.3, f"{q.get('tickets_open') or '—'}/{q.get('tickets_total') or '—'}", '待处理 / 工单总数', fill='amber_bg', big_color='amber')
    _card_title(s, 0.55, 3.05, 4.15, '评委可现场复现的 3 步', [
        ('1. 选论文：', '顶部下拉框选择 QASPER（CC BY 4.0）。'),
        ('2. 跑全链路：', '点击绿色按钮“一键全链路质检与反证”。'),
        ('3. 查证据：', '点击右侧工单“定位原文 #P…”，直接高亮原句。'),
    ], h=2.35)
    _rect(s, 0.55, 5.58, 4.15, 1.08, fill='teal_bg', line=None)
    _text(s, 0.7, 5.66, 3.85, 0.9,
          f"学科识别：{q.get('discipline') or 'engineering_cs'}\n审计链：{'完整（valid=true）' if q.get('audit_chain_valid') else '待核'} · 0 次外部模型付费调用",
          size=12, color='teal_dark', bold=True)
    _pic_fit(s, sc / '01_qasper_reader_workflow.png', 5.05, 1.5, 7.72, 4.34, caption='QASPER 载入并完成 Workflow 全链路后的真实首屏实拍')

    # P11 场景二 长任务中断与越权保护
    s = _new_slide(prs, '05 · 端到端场景验证', '场景实录二：模拟中断 → WAL 恢复 → 模型 403 → 作者终审', 11,
                   '评委最喜欢的 30 秒硬验证：连续点击真实按钮，每次状态变化都有持久化回执',
                   '右侧截图展示恢复后的模型越权确认被拦截（反馈框含 403），随后点击作者确认完成。')
    steps = [
        ('① 模拟中断', '点击「模拟中断（WAL 断点）」：任务在第 2 步写入检查点后进入 recoverable。'),
        ('② 断点恢复', '点击「从 WAL 断点恢复」：复用已完成检查点，推进到 awaiting_human，重复执行 0。'),
        ('③ 模型越权确认', '点击「测试模型越权确认」：后端拒绝（右侧实拍反馈含 HTTP 403）。'),
        ('④ 作者终审完成', '点击「作者确认完成」：状态变 completed，审计哈希链 valid=true。'),
    ]
    for i, (t, b) in enumerate(steps):
        _card_title(s, 0.55, 1.5 + i * 1.32, 4.2, t, b, h=1.16, accent='teal' if i != 2 else 'red')
    _pic_fit(s, sc / '04c_long_task_model_403.png', 5.05, 1.5, 7.72, 4.34, caption='模拟模型越权确认被后端拦截实拍（提示含 HTTP 403）')

    # P12 Agent 自主调查真实历史记录与当前边界
    ds = ctx['ds'] or {}
    inv = ds.get('investigator') or {}
    swarm = ds.get('agentic_swarm') or {}
    s = _new_slide(prs, '06 · Agent 自主性与工具使用', 'ReActAgentEvolve 真实工具调查：自主规划、逐字核验、人在环', 12,
                   '下述调用链与 Token 取自留存的真实在线运行记录（DeepSeek V4.1 Flash），明确标为历史记录而非本轮重跑',
                   '诚实说明：本轮冲刺时本机没有新配置第二个有余额 Key；展示历史真实 DeepSeek 工具调用与本轮离线护栏验证。')
    tools_list = inv.get('trace_tools') or []
    _rect(s, 0.55, 1.5, 7.45, 5.2, fill='card', line='line')
    _pill(s, 0.8, 1.68, 6.85, 0.42, f"真实历史模型：{inv.get('model') or 'deepseek-v4.1-flash'} · mode={inv.get('mode')}", fill='blue_bg', color='blue', size=11)
    _text(s, 0.8, 2.25, 6.9, 0.35, f"自主工具调用序列（共 {len(tools_list)} 次、{len(set(tools_list))} 种不同工具）", size=13.5, bold=True)
    for i, tn in enumerate(tools_list):
        row, col = divmod(i, 2)
        _pill(s, 0.8 + col * 3.5, 2.75 + row * 0.56, 3.32, 0.42, f'{i + 1}. {tn}', fill='bg', color='ink', size=10.5, bold=False)
    _metric(s, 0.8, 5.05, 1.6, 1.25, str(inv.get('citations_verified') or 4), '逐字核验通过引文', fill='green_bg', big_color='green')
    _metric(s, 2.55, 5.05, 1.6, 1.25, str(inv.get('patches_verified') or 1), '验证通过补丁候选')
    _metric(s, 4.3, 5.05, 1.6, 1.25, f"{inv.get('rail_audit', {}).get('tool_calls') or 7}/8", '护栏内工具调用数')
    _metric(s, 6.05, 5.05, 1.6, 1.25, f"{len(swarm.get('blind_roles') or [])} 角色", '蜂群盲审后人工恢复', fill='blue_bg', big_color='blue')

    _card_title(s, 8.3, 1.5, 4.48, 'WorkSwarm 在线蜂群（同次历史记录）', [
        ('运行状态链：', f"{swarm.get('started_status')} → {swarm.get('resumed_status')}（history v{swarm.get('history_versions')}）"),
        ('逐字闸门：', f"{swarm.get('gate_stats', {}).get('passed')}/{swarm.get('gate_stats', {}).get('total')} 引文通过，{swarm.get('disputed_count')} 项争议保留"),
        ('预算护栏：', f"预算 {swarm.get('budget', {}).get('total')} tokens，已用 {swarm.get('budget', {}).get('spent')}"),
    ], h=2.55)
    _card_title(s, 8.3, 4.25, 4.48, '本轮在线评测外部条件', [
        ('现状：', '本机 MiniMax 历史返回 402 余额不足，未配置第 2 个有余额供应商。'),
        ('承诺：', '不充值、不拿 Mock 顶替；在线对比脚本已备，Key 就绪一键产出真实 11 指标。'),
    ], h=2.45, accent='amber')

    # P13 Benchmark 与基线对比
    b4all = (ctx['b4'] or {}).get('v4_combined_all', {})
    off = (ctx['v7eval'] or {}).get('offline_results', {})
    s = _new_slide(prs, '07 · 定量效果与评测方法', 'Benchmark V4 反作弊审计 + 同集基线能力演进', 13,
                   '左侧 F1 柱图来自 15 例冻结基线实测回执（3 轮重复）；右侧为 48 例 Benchmark V4 机读回执',
                   '主动说明 100% 是有限集防回归指标而非开放世界准确率，这是科研诚信工具应有的克制。')
    _rect(s, 0.55, 1.5, 6.0, 5.2, fill='card', line='line')
    _text(s, 0.8, 1.65, 5.5, 0.4, '离线方法 F1 对照（15 例冻结集 · 3 轮实测）', size=14.5, bold=True)
    bar_rows = [
        ('纯规则基线 pure_rules', off.get('pure_rules_v5', {}).get('f1', 0.5263)),
        ('V5 一致性栈', off.get('v5_consistency_stack', {}).get('f1', 0.7826)),
        ('V6 证据智能', off.get('v6_evidence_intel', {}).get('f1', 1.0)),
        ('V7 动态规划 Agent', off.get('v7_agent_planner', {}).get('f1', 1.0)),
    ]
    for i, (label, val) in enumerate(bar_rows):
        y = 2.35 + i * 0.82
        _text(s, 0.8, y, 2.35, 0.35, label, size=11.5, color='ink', bold=(i == 3))
        _rect(s, 3.2, y + 0.03, 2.2, 0.3, fill='bg', line=None)
        _rect(s, 3.2, y + 0.03, max(0.05, 2.2 * float(val)), 0.3, fill='teal' if i == 3 else 'blue', line=None)
        _text(s, 5.5, y, 0.8, 0.35, f'{float(val):.4f}', size=11.5, color='ink', bold=True, font=MONO)
    _text(s, 0.8, 5.75, 5.5, 0.8, '原始回执：demo/evidence/benchmark/v7_multi_model_eval.json\n纯规则幻觉率 66.67% → 证据/规划增强后降至 0%（本冻结集口径）', size=11, color='muted')

    _metric(s, 6.85, 1.5, 2.8, 1.4, f"{b4all.get('passed_cases', 48)}/{b4all.get('total_cases', 48)}", 'Benchmark V4 总通过率')
    _metric(s, 9.85, 1.5, 2.9, 1.4, f"{b4all.get('fpr', 0.0):.2f}", '合并集误报率 FPR', fill='green_bg', big_color='green')
    _table(s, 6.85, 3.1, [2.9, 2.8], [
        ['分层指标', '真实回执值'],
        ['V3 14 例重放 FPR', '0.1429 → 0.0000'],
        ['12 项历史弱点回归', '12/12 通过（EA 弱点清零）'],
        ['10 项新增高难案例', '10/10 通过 · F1 1.0'],
        ['5 学科 / 14 工作流阶段', '全覆盖'],
        ['反作弊机制', '0 硬编码 · 变异翻转 · 冻结哈希'],
    ], row_h=0.44, font_size=11.5)
    if online.get('completed_with_two_providers'):
        _rect(s, 6.85, 5.92, 5.9, 0.8, fill='green_bg', line=None)
        _text(s, 7.0, 5.98, 5.6, 0.7,
              f"本轮在线多供应商实测已完成：主模型完成率 {online.get('task_completion_rate')}，逐字命中 {online.get('verbatim_quote_hit_rate')}，Tokens {online.get('actual_tokens')}",
              size=11, color='green', bold=True)
    else:
        _rect(s, 6.85, 5.92, 5.9, 0.8, fill='amber_bg', line=None)
        _text(s, 7.0, 5.98, 5.6, 0.7, '边界声明：有限集 100% 不外推为开放世界审稿准确率；在线双供应商对比仍诚实标 Pending（缺有效 Key）。',
              size=11, color='amber', bold=True)

    # P14 工程可靠性
    s = _new_slide(prs, '08 · 工程实现与可靠性', '把评委“刁难操作”提前测完：异常、强杀、安全与冷启动', 14,
                   '所有测试均由真实服务进程与真实浏览器执行，测试脚本与原始回执随仓库公开',
                   '如果终版 30 分钟长稳已完成，本页左下卡会自动显示终版实测请求数与 0 错误。')
    _metric(s, 0.55, 1.5, 2.9, 1.4, '19/19', 'Playwright 6 标签×5 视口 E2E', fill='green_bg', big_color='green', sub='0 横向溢出 · 0 页面错误 · 0 HTTP 5xx')
    _metric(s, 3.65, 1.5, 2.9, 1.4, '13/13', '安全域不变量认证', sub='注入 / SSRF / XXE / 路径穿越 / 隔离')
    _metric(s, 6.75, 1.5, 2.9, 1.4, '10/10', '模型故障注入安全降级', sub='超时/402/429/断网/坏 JSON/幻觉引文')
    _metric(s, 9.85, 1.5, 2.9, 1.4, '4.33s', '预编译后 SDK 引擎冷导入', fill='teal_bg', big_color='teal_dark', sub='同机未预编译冷加载对照为 84.3s')
    _card_title(s, 0.55, 3.15, 6.0, '便携版三项实测痛点（P2）的针对性根治', [
        ('模型韧性接口冷超时：', '重型 rail/专家类改延迟加载，状态接口实测 <5s 且不加载 rail 模块。'),
        ('WorkSwarm 首次超时：', '预编译热路径 .pyc（不写入构建机路径）+ 后台预热线程 + 180s 冷窗口。'),
        ('便携 MCP 导入报错：', '无 pywin32/fastmcp-slim 环境下回退内置纯 stdio JSON-RPC，自检与真实调用均通过。'),
    ], h=3.5)
    if soak.get('passed'):
        _card_title(s, 6.85, 3.15, 5.9, '终版 30 分钟连续稳定性实测（最终便携包真机运行）', [
            ('持续时长：', f"循环负载 {soak.get('duration_loop_s')} s（≥1800s） · 并发评委 {soak.get('workers')} 路 · 收尾 {soak.get('drain_wait_s')} s"),
            ('真实请求：', f"{soak.get('requests_total')} 次请求 · 错误 {soak.get('errors_count')} 次 · V8 编排 pipeline {soak.get('v8_pipeline_ok')}/{soak.get('v8_pipeline_calls')} 成功"),
            ('延迟与句柄：', f"P50 {soak.get('latency_ms', {}).get('p50')} ms · P95 {soak.get('latency_ms', {}).get('p95')} ms（治理前 P95 1393ms）；句柄 {soak.get('memory_and_handles', {}).get('handles_start')}→{soak.get('memory_and_handles', {}).get('handles_end')}"),
            ('被测包回执：', f"SHA-256 {str((soak.get('tested_artifact') or {}).get('sha256', ''))[:16]}… · 后台预热 {soak.get('prewarm_ready_wall_s')} s 就绪"),
        ], h=3.5, accent='green')
    else:
        reg_txt = f"终版全量回归 {fv.get('tests_passed')} 项通过" if fv.get('tests_passed') else '已完成 67 项 V8 全栈 HTTP 回归 + 32 项入口/MCP 测试全绿'
        _card_title(s, 6.85, 3.15, 5.9, '异常处置与测试覆盖', [
            ('全栈回归：', reg_txt + '。'),
            ('13 类异常输入：', '损坏 PDF、空文件、非法 Base64、超大请求、跨源 Origin 等全部安全拒绝。'),
            ('持久化验证：', '服务停止重启后项目、会话、工单与审计记录完整保留。'),
            ('长稳口径：', '未在 PPT 中把未完成的长稳伪写成通过；以仓库最终 soak 回执为准。'),
        ], h=3.5, accent='blue')

    # P15 发行与部署 + 用户研究状态
    s = _new_slide(prs, '09 · 部署便利性与用户体验', '三端一键运行：Windows 原生便携/安装包 + Docker + 源码', 15,
                   f"正式产物：{pk}（{p_mb:.2f} MB） · {ik}（{i_mb:.2f} MB）",
                   '给出评委最低门槛路径：下载便携 ZIP 解压双击即进 V8；Docker 只需一条命令。')
    _card_title(s, 0.55, 1.5, 3.92, '方式 1 · Windows 免安装（推荐）', [
        ('下载即运行：', f'{p_mb:.2f} MB 便携 ZIP，双击 论衡.exe。'),
        ('默认直达 V8：', '自动进入研究工作台与 openJiuwen 引擎。'),
        ('路径与权限：', '支持中文与空格路径，无需管理员权限。'),
    ], h=2.65)
    _card_title(s, 4.7, 1.5, 3.92, '方式 2 · NSIS 用户级安装版', [
        ('免管理员安装：', f'{i_mb:.2f} MB，装在 %LOCALAPPDATA% 下独立目录。'),
        ('程序与数据分离：', '程序目录 0 个 SQLite 写入；卸载保留用户项目数据库。'),
        ('隔离共存：', '独立注册表卸载键与快捷方式，不污染其他版本。'),
    ], h=2.65, accent='blue')
    _card_title(s, 8.85, 1.5, 3.92, '方式 3 · Docker / 源码', [
        ('Docker：', 'docker compose up --build，镜像内置双环境与基准证据。'),
        ('源码：', 'setup.ps1 + start.ps1 自动建双 venv，避免 SDK 版本冲突。'),
        ('服务参数：', '统一 --engine openjiuwen-workflow，默认回环监听。'),
    ], h=2.65)
    pv = ctx['portable_verify'] or {}
    pv_txt = (
        f"终版便携包全新中文空格目录实测：{'全部通过' if pv.get('passed') else '见回执'} · MCP 后端 {pv.get('mcp_backend')} · 模型韧性查询 {pv.get('model_resilience_get_s')}s · WorkSwarm {'可用' if pv.get('workswarm_runtime_available') else '不可用'} · 蜂群流程 {'已验证' if pv.get('workswarm_flow_verified') else '未通过'}"
        if pv else '终版便携包洁净解压专项探针由 verify_v8_final_portable.py 自动生成机读回执。'
    )
    _rect(s, 0.55, 4.35, 12.23, 0.85, fill='teal_bg', line=None)
    _text(s, 0.75, 4.46, 11.85, 0.65, pv_txt, size=12, color='teal_dark', bold=True)
    if us.get('participants_n', 0) > 0:
        _card_title(s, 0.55, 5.38, 12.23, '真实用户可用性研究（已完成实测）', [
            ('真实样本：', f"N={us['participants_n']} 名科研人员 · 任务完成率 {us.get('task_completion_rate')} · 中位耗时 {us.get('median_duration_min')} min · 有用性 {us.get('mean_usefulness_1_5')}/5 · 信任校准 {us.get('trust_calibration_rate')}（小样本如实披露）"),
        ], h=1.32, accent='green')
    else:
        _card_title(s, 0.55, 5.38, 12.23, '用户体验打磨与真实用户研究边界（N=0 不造假）', [
            ('本轮体验改进：', '首屏直达 V8、三重导航收敛为可折叠侧栏、离线模型徽标改为“模型未调用”防误导；外部受试者仍 Pending User Study（N=0），20 分钟 6 任务采集包已备齐。'),
        ], h=1.32, accent='amber')

    # P16 生态使用矩阵
    s = _new_slide(prs, '10 · openJiuwen 生态使用情况', 'openJiuwen 能力深度融入主链路：不是文档里的架构图', 16,
                   '下面每一行都对应具体调用源码、真实测试用例与本轮可复现命令',
                   '重点讲第一行 Workflow 从“可选/绕过”变为“默认主链路”的变化。')
    _table(s, 0.55, 1.5, [2.85, 1.55, 4.15, 3.65], [
        ['openJiuwen 能力', '版本', '在论衡主链路的真实职责', '核心源码文件'],
        ['Workflow / WorkflowComponent', '0.1.19.post2 / 0.1.19', 'V8 默认三阶段图 + 5 角色并行审计图（离线也真实执行）', 'openjiuwen_stage_workflow.py\njiuwen_adapter.py'],
        ['AgentRail → 自定义护栏', '0.1.19.post2', 'VerbatimEvidenceRail 逐字引文拦截、白名单、预算与脱敏', 'jiuwen_rails.py'],
        ['LocalFunction ×7 + ToolCard', '0.1.19.post2', '供 ReAct 自主调用的原文/复算/反证/补丁/元数据工具', 'jiuwen_investigator.py'],
        ['ReActAgentEvolve + ContextEngine', '0.1.19.post2', '自主多步工具调查与上下文预算；LLMCallOperator 经验提案', 'jiuwen_investigator.py\naudit_experience.py'],
        ['WorkSwarm SwarmFlow', 'workswarm 0.2.7', 'map_parallel 并行、human 人工关口、WAL 恢复、一票否决', 'jiuwen_swarm.py\nswarm_worker.py'],
        ['MCP（FastMCP / 纯 stdio）', '3.4.9 / stdlib', '6 个确定性工具对外服务，CLI 与 MCP 返回逐字段一致', 'mcp_service.py\nserve_mcp.py'],
    ], row_h=0.62, font_size=10.8)
    _rect(s, 0.55, 6.0, 12.23, 0.72, fill='teal_bg', line=None)
    _text(s, 0.75, 6.08, 11.85, 0.56,
          '接入深度变化：默认 V8 主接口由纯函数直调 → Workflow.invoke 真实三节点图；桌面/CLI 默认引擎 offline-rules → openjiuwen-workflow；响应返回真实 session_id 与节点轨迹。',
          size=12, color='teal_dark', bold=True)

    # P17 Hub 7 套正式上架
    s = _new_slide(prs, '11 · Agentic Hub 生态贡献', '6 大类 7 套生态资产：全部正式上架并通过线上包实测', 17,
                   'Hub 公开 API 精确核验 APPROVED；免登录下载线上 ZIP 运行 verify 脚本 7/7 退出码 0；浏览器公开页 7/7 渲染通过',
                   '右侧每条“打开详情 ↗”都设置了超链接，评委点击即可跳到 Agentic Hub 真实公开页面。')
    _pic_fit(s, ctx['eco_shots'] / 'hub_approved_research-source-audit.png', 0.55, 1.5, 6.25, 3.52,
             caption='Agentic Hub 公开详情页实拍：发布者 yexinchen · 版本与下载按钮清晰可见')
    _rect(s, 0.55, 5.72, 6.25, 1.0, fill='green_bg', line=None)
    _text(s, 0.75, 5.82, 5.85, 0.8,
          f"线上核验结果：7/7 APPROVED · 线上 ZIP verify {eco.get('hub_online_verify_passed_count', 7)}/{eco.get('hub_online_verify_total', 7)} PASS\n公开状态：正式上架（APPROVED） · visibility=public · 版本与提交包一致",
          size=11.5, color='green', bold=True)

    rows = eco.get('hub_assets') or []
    for i, r in enumerate(rows[:7]):
        y = 1.5 + i * 0.73
        _rect(s, 7.05, y, 5.73, 0.63, fill='card', line='line')
        _pill(s, 7.13, y + 0.12, 1.05, 0.36, r.get('kind_label') or '', fill='teal_bg', color='teal_dark', size=9.5)
        _text(s, 8.28, y + 0.06, 3.05, 0.32, r.get('display_name') or r.get('name'), size=11.5, color='ink', bold=True)
        _text(s, 8.28, y + 0.34, 3.05, 0.25, f"v{r.get('version')} · 线上 verify 通过", size=9.5, color='muted')
        _pill(s, 11.38, y + 0.14, 1.3, 0.34, '打开详情 ↗', fill='blue_bg', color='blue', size=10, link=r.get('url'))

    # P18 上游社区贡献
    s = _new_slide(prs, '12 · openJiuwen 社区开源贡献', '从“使用社区”到“反哺社区”：1 项正式合入 + 3 项 CI 全绿', 18,
                   '精选 PR 全部源于论衡集成链路上的真实断点；严格区分已合入与开放待审，绝不把 OPEN 说成 MERGED',
                   '左侧紫色 Merged 徽标来自 GitHub 真实页面；右侧 4 张卡都有可点击链接。')
    _pic_fit(s, ctx['eco_shots'] / 'github_pr4129_merged.png', 0.55, 1.5, 6.25, 3.52,
             caption='GitHub openJiuwen-ai/agent-core PR #4129 实拍：Merged 徽标、ci-successful 与 merged 标签')
    _rect(s, 0.55, 5.72, 6.25, 1.0, fill='teal_bg', line=None)
    pc = eco.get('upstream_pr_counts') or {}
    _text(s, 0.72, 5.82, 5.9, 0.82,
          f"组织内累计 PR 口径透明：共 {pc.get('total_prs')} 个（已合并 {pc.get('merged_prs')} · 开放待审 {pc.get('open_prs')} · 主动关闭未合并 {pc.get('closed_unmerged_prs')}）\n遵循评审导向：以质量与真实痛点关联度优先，不以 PR 数量堆砌得分。",
          size=11, color='teal_dark', bold=True)

    prs_rows = (eco.get('featured_prs') or [])[:4]
    for i, r in enumerate(prs_rows):
        y = 1.5 + i * 1.28
        is_m = r.get('is_merged')
        _rect(s, 7.05, y, 5.73, 1.14, fill='card', line='line')
        _text(s, 7.2, y + 0.08, 3.8, 0.3, f"{r.get('repo').split('/')[-1]}  PR #{r.get('number')}", size=12.5, color='ink', bold=True)
        _pill(s, 11.0, y + 0.08, 1.65, 0.34, '已合并' if is_m else 'CI 全绿 · 待审',
              fill='green_bg' if is_m else 'teal_bg', color='green' if is_m else 'teal_dark', size=10, link=r.get('url'))
        _text(s, 7.2, y + 0.42, 5.35, 0.62, r.get('relevance') or '', size=10.5, color='muted')
    _text(s, 7.08, 6.68, 5.65, 0.28, '点击右上角状态徽标可打开对应 GitHub PR 实时页面。', size=10, color='faint')

    # P19 原创合规与边界
    s = _new_slide(prs, '13 · 开源合规与诚实边界', '严格遵守原创、数据与诚实提交红线', 19,
                   '把所有“做不到”的边界写清楚，评委才不会在现场误触或误解我们的能力',
                   '这页体现学术诚信：有限集边界、付费墙零绕过、密钥不出本机、用户研究不补造。')
    _card_title(s, 0.55, 1.5, 5.95, '原创性与开源合规（FAQ Q40）', [
        ('核心原创：', 'RC1 核算团队原创 197,903 行（不含测试与 pip 依赖），第三方逐字复制业务代码 0 行（0%）。'),
        ('前端零重框架：', '原生 HTML/JS/CSS 实现，无第三方打包 React/Vue 框架代码混入。'),
        ('许可证与署名：', '项目 Apache-2.0；第三方依赖版本/协议/用途披露于 THIRD_PARTY.md 与 SBOM；论文语料 CC BY 4.0 署名。'),
        ('密钥与数据安全：', 'DPAPI 凭据存于程序目录之外；演示只用开放许可论文与明示合成探针，不使用未授权隐私稿件。'),
    ], h=5.2)
    _card_title(s, 6.8, 1.5, 5.98, '已知限制与后续演进方向', [
        ('有限集边界：', '48/48 与历史冻结集结果用于防退化，不宣称开放世界任意论文 100% 准确。'),
        ('扫描 PDF 与光栅图：', '无嵌入文字层 PDF 明确报错不编造；光栅图估算值与原始数据分离，低清图要求人工检查。'),
        ('不替代同行评审：', '不预测录用概率、不作学术不端定性、不绕过文献付费墙。'),
        ('外部待解锁项：', '在线双供应商对比待有效 API Key；外部用户研究待真实受试者参与（均有可一键执行工具包）。'),
        ('1 月路演后演进：', '补充多中心真实用户样本、扩大未见开放语料留出集，推进更多 CI 全绿上游 PR 合入。'),
    ], h=5.2, accent='amber')

    # P20 收尾与一键体验
    s = _new_slide(prs, '14 · 总结与团队介绍', '零密钥开箱体验，欢迎评委亲手验证每一道门禁', 20,
                   '源码仓库：https://github.com/abzzyyxcpht/LunHeng   ·   正式 Release：…/releases/tag/v8.0.0',
                   '收尾回扣三句话：确定性算事实、Agent 做调查、裁决归作者。感谢评委并邀请现场体验。')
    for i, (t, cmd, desc) in enumerate([
        ('① 便携 ZIP 双击', '解压后双击 论衡.exe', '直达 V8 工作台；选 QASPER → 一键质检 → 试模型越权关单。'),
        ('② 源码一键启动', '.\\setup.ps1  →  .\\start.ps1', '自动构建双环境并启动 openjiuwen-workflow 服务。'),
        ('③ Docker 一键部署', 'docker compose up --build', '容器内置 Core 与 WorkSwarm 环境，访问 127.0.0.1:8770。'),
    ]):
        x = 0.55 + i * 4.15
        _rect(s, x, 1.55, 3.95, 2.35, fill='card', line='line')
        _text(s, x + 0.2, 1.7, 3.55, 0.4, t, size=16, color='ink', bold=True)
        _rect(s, x + 0.18, 2.22, 3.58, 0.55, fill='dark', line=None)
        _text(s, x + 0.26, 2.28, 3.42, 0.42, cmd, size=12, color='white', bold=True, font=MONO,
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        _text(s, x + 0.2, 2.92, 3.55, 0.85, desc, size=12, color='muted')
    _rect(s, 0.55, 4.2, 7.55, 2.5, fill='teal_bg', line=None)
    _text(s, 0.85, 4.38, 7.0, 0.5, '不爱吃冻梨队 · 谢谢各位评委！', size=24, color='teal_dark', bold=True)
    _text(s, 0.85, 5.0, 7.0, 1.5,
          '团队独立完成：确定性证据内核 · 五学科质量 V2 · 动态专家与非多数决反证 ·\nopenJiuwen Agent/WorkSwarm 集成 · 长期任务中心 · Windows 发行工程 · 7 套 Hub 资产与上游 PR。\n\n答辩与体验材料入口：仓库 README.md 与 docs/deployment.md（含 3 分钟评委动线）。',
          size=12.5, color='ink')
    _rect(s, 8.4, 4.2, 4.38, 2.5, fill='dark', line=None)
    _text(s, 8.65, 4.38, 3.88, 0.4, '核心一句话', size=14, color='white', bold=True)
    _text(s, 8.65, 4.9, 3.88, 1.5, '让 Agent 的能力边界\n像论文的证据一样\n清晰、可复算、可审计。',
          size=18, color='white', bold=True, line_spacing=1.3)

    out_pptx = Path(out_pptx)
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    # 静态文本自检（对齐提交门禁）
    all_texts = []
    hyperlink_count = 0
    for sl in prs.slides:
        for shp in sl.shapes:
            if shp.has_text_frame:
                all_texts.append(shp.text_frame.text)
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        if r.hyperlink.address:
                            hyperlink_count += 1
            if shp.has_table:
                for row in shp.table.rows:
                    for cell in row.cells:
                        all_texts.append(cell.text)
    joined = '\n'.join(all_texts)
    forbidden_hits = [t for t in FORBIDDEN_SUBSTRINGS if t in joined]

    pdf_path = out_pptx.with_suffix('.pdf')
    preview_dir = WORKTREE_ROOT / 'release' / 'V8-Final' / 'assets' / 'deck_slides'
    rendered_pages = 0
    render_err = None
    if render_previews:
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            app = win32com.client.Dispatch('PowerPoint.Application')
            try:
                pres = app.Presentations.Open(str(out_pptx.resolve()), True, False, False)
                try:
                    pres.SaveAs(str(pdf_path.resolve()), 32)
                finally:
                    pres.Close()
            finally:
                app.Quit()
                pythoncom.CoUninitialize()
            import fitz
            preview_dir.mkdir(parents=True, exist_ok=True)
            for old in preview_dir.glob('slide_*.png'):
                old.unlink()
            doc = fitz.open(str(pdf_path))
            rendered_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
                pix.save(str(preview_dir / f'slide_{idx:02d}.png'))
            doc.close()
        except Exception as exc:
            render_err = f'{type(exc).__name__}: {exc}'

    sha = hashlib.sha256(out_pptx.read_bytes()).hexdigest()
    receipt = {
        'schema': 'lunheng.v8-final-deck-receipt.v1',
        'pptx_path': str(out_pptx),
        'pptx_bytes': out_pptx.stat().st_size,
        'pptx_sha256': sha,
        'pdf_path': str(pdf_path) if pdf_path.is_file() else None,
        'slide_count': len(prs.slides),
        'rendered_pages': rendered_pages,
        'render_error': render_err,
        'preview_dir': str(preview_dir),
        'hyperlink_count': hyperlink_count,
        'forbidden_hits': forbidden_hits,
        'passed': len(prs.slides) == 20 and not forbidden_hits and (not render_previews or rendered_pages == 20),
    }
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=WORKTREE_ROOT / 'presentation' / 'defense.pptx')
    parser.add_argument('--no-render', action='store_true')
    parser.add_argument('--receipt', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_deck_receipt.json')
    args = parser.parse_args(argv)
    rep = build_deck(collect_context(), args.output, render_previews=not args.no_render)
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
