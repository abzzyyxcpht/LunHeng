"""Portable author reports from validated snapshots, without I/O or model calls.

Every report is deterministic for its input snapshot. HTML is rendered directly
from escaped text, never from model-authored Markdown. Reports contain no scripts,
external assets or external links. Navigation uses generated document-local fragments. Audit JSON remains the machine-readable record.
"""
from __future__ import annotations

import html
import json
import re

from prototype.computed_facts import compute_facts
from prototype.insights import build_insights
from prototype.closure_evidence import build_closure_evidence, matches_source_span
from prototype.provenance import word_location
from prototype.engine import digest, ROLE_NAMES
from prototype.session_store import SessionStore

MAX_SESSION_BYTES = 4 * 1024 * 1024
RULE_STATUS = {'confirmed': '规则已确认', 'unverified': '规则待核实',
               'resolved': '已解决（仅本条规则）', 'clear': '本条规则通过'}
BASIS = {'material_gap': '材料缺口', 'direct_conflict': '材料内冲突（模型判断）',
         'optional_suggestion': '可选建议'}
AUTHOR = {'accept': '作者采纳', 'defer': '作者暂缓', 'reject': '作者拒绝'}
ASSESSMENT = {'keep': '保留', 'downgrade': '降为可选', 'abstain': '弃权',
              'unassessed': '未完成必要性复核'}
MAPPING = {'unchanged': '原文未变', 'relocated': '位置迁移',
           'context_changed': '上下文变化', 'missing': '未找到原文', 'ambiguous': '多处匹配'}
COUNTER = {'counterevidence_found': '可能补足（仍需作者判断）',
           'conflicting_evidence': '证据冲突', 'insufficient': '仍不足'}
STAGE = {'completed': '完成', 'partial': '部分完成', 'failed': '失败',
         'skipped': '跳过', 'pending': '等待执行'}
FOUR = {
    'answer_status': ('回答完整性', {'complete': '完整回答', 'partial': '部分回答', 'absent': '未回答'}),
    'study_match': ('研究对象', {'same': '同一研究', 'different': '其他研究', 'uncertain': '无法判断'}),
    'consistency': ('证据一致性', {'consistent': '一致', 'conflicting': '冲突', 'uncertain': '无法判断'}),
    'source_kind': ('来源性质', {'study_report': '本研究报告', 'citation_only': '仅转述引用',
                               'instruction': '指令或建议', 'uncertain': '无法判断'}),
}
PANEL_STATUS = {'corroborated': '多角色一致（仍需人工复核）',
                'disputed': '存在分歧（保留双方论证）',
                'single_source': '单一角色来源（待人工确认）',
                'span_unbound': '引文未绑定（已拒收）'}
PANEL_GROUP_BOUNDARY = ('共享证据组状态不等于各建议独立获支持；同一引文下的建议逐条保留，'
                        '每条建议仍需结合对应质询和原文单独判断。')
PANEL_BOUNDARY = (
    '本评审团由 4 个模型角色组成，角色来自同一后端模型的不同提示，不是 4 位人类专家，'
    '也不是多个不同厂商模型；同源角色之间的一致不构成独立信源的相互印证。'
    'corroborated 只表示程序规则下至少两个角色持有同一条逐字证据的意见，不表示该意见为真。'
    'disputed 分歧被原样保留，未做多数决合并、未取平均、未生成折中结论。'
    '本节不作录用、拒稿或科研诚信结论；所有意见仍需作者与人工评审判断。')

CSS = """
@page {size:A4; margin:16mm 15mm 18mm}
:root {color-scheme:light dark;--canvas:#f5f7f8;--surface:#fff;--subtle:#f2f5f6;--text:#19232b;--muted:#576570;--border:#d9e0e4;--accent:#17685f;--selection:#e2f2ee}
@media screen and (prefers-color-scheme:dark) {
 :root {--canvas:#171e23;--surface:#1e282f;--subtle:#242f37;--text:#edf2f5;--muted:#a9b7c0;--border:#38454e;--accent:#86d5c6;--selection:#233e3b}
}
* {box-sizing:border-box}
body {margin:0;background:var(--canvas);color:var(--text);font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI","Microsoft YaHei",
 "PingFang SC",Arial,sans-serif;font-size:15px;line-height:1.78}
main {max-width:920px;margin:24px auto;padding:34px 46px 42px;background:var(--surface);border-top:1px solid var(--border)}
h1,h2 {font-family:inherit;font-weight:600;text-wrap:pretty}
h1 {font-size:30px;line-height:1.35;margin:0 0 6px;overflow-wrap:anywhere}
h1 + p {color:var(--muted);margin:0 0 20px;font-size:14px}
h2 {font-size:20px;border-bottom:1px solid var(--border);padding-bottom:6px;margin-top:30px;break-after:avoid}
h3 {font-size:16px;margin:21px 0 8px;break-after:avoid}
h4 {font-size:14px;line-height:1.5;margin:15px 0 4px;break-after:avoid;overflow-wrap:anywhere}
p,li,td,th,blockquote {overflow-wrap:anywhere;word-break:normal}
p {margin:8px 0;white-space:pre-wrap}
table {border-collapse:collapse;table-layout:fixed;width:100%;margin:12px 0}
thead {display:table-header-group} tr {break-inside:avoid}
th,td {text-align:left;vertical-align:top;padding:9px 10px;border:0;border-bottom:1px solid var(--border)}
th {background:var(--subtle);font-weight:600;border-bottom-color:var(--border)}
.revision-excerpts th:first-child {width:20%}
.revision-excerpts td {line-height:1.55}
.revision-excerpts td:first-child {color:var(--text)}
.revision-excerpts del {text-decoration:line-through;text-decoration-thickness:.1em}
.revision-excerpts ins {color:var(--accent);font-weight:700;text-decoration:underline double;text-underline-offset:.14em}
.excerpt-location {display:block;margin-top:3px;font-size:.88em;line-height:1.4;color:var(--muted)}
.action-ref {font:600 .85em/1.5 Consolas,monospace;color:var(--muted);white-space:nowrap}
.action-items a,.action-back {color:inherit;text-decoration:underline;text-underline-offset:3px}
.action-detail {display:flex;align-items:baseline;justify-content:space-between;gap:8px 18px;flex-wrap:wrap;break-after:avoid}
.action-detail :is(h3,h4) {flex:1 1 16em;overflow-wrap:anywhere}
.action-back {font-size:13px;color:var(--muted);white-space:nowrap}
:is(.action-items a,.action-detail h3,.action-detail h4) {scroll-margin-top:12px}
:focus-visible {outline:2px solid var(--accent);outline-offset:3px}
blockquote mark {background:var(--selection);color:var(--accent);text-decoration:underline;text-underline-offset:3px}
blockquote {border-left:2px solid var(--border);padding:9px 14px;margin:10px 0;background:var(--subtle);white-space:pre-wrap}
@media screen and (max-width:650px) {
 main {margin:0;padding:20px 14px} body {font-size:14px} h1 {font-size:24px}
 .wide-table {overflow-x:auto} .wide-table table {min-width:32rem}
 :is(.revision-excerpts,.action-items), :is(.revision-excerpts,.action-items) :is(tbody,tr,td) {display:block}
 :is(.revision-excerpts,.action-items) thead {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 :is(.revision-excerpts,.action-items) tr {border-top:1px solid var(--border);margin:12px 0}
 .revision-excerpts td {border:0;border-bottom:1px solid var(--border)}
 .revision-excerpts td:first-child {font-weight:600;background:var(--subtle)}
 .action-items td {border:0;padding:3px 0}
 .action-items td:first-child {font-size:12px;color:var(--muted);padding-top:8px}
 .action-items td:nth-child(2) {font-weight:700}
 td[data-side]::before {content:attr(data-side);display:block;font-size:12px;color:var(--muted)}
}
@media print {
 body {background:#fff;color:#111;font-size:10pt} main {max-width:none;margin:0;padding:0}
 h1 {font-size:22pt} h2 {font-size:15pt} h3 {font-size:12pt}
 th,td {padding:5px 7px} blockquote {border-left-width:2px}
 h4 {font-size:10.5pt} p,blockquote {orphans:2;widows:2}
 .action-back {display:none} .action-detail {display:block} .action-items a {color:inherit;text-decoration:none}
 .revision-excerpts {margin:4pt 0 10pt}
 .revision-excerpts th {border-top:1pt solid var(--text)}
 .revision-excerpts ins {color:#000}
}
"""


def _text(value):
    if value is None:
        return '未提供'
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return str(value)


def _md(value):
    """Escape raw HTML and Markdown syntax, including autolink angle brackets."""
    text = html.escape(_text(value), quote=False).replace('\r\n', '\n').replace('\r', '\n')
    return re.sub(r'([\\`*_{}\[\]()#+!|>~-])', r'\\\1', text)


def _marked_excerpt(text, changes, side):
    """Render the verified code-point ranges from this side of the comparison."""
    tag = 'del' if side == 'before' else 'ins'
    parts, cursor = [], 0
    for change in changes:
        start, end = change[side + '_start'], change[side + '_end']
        if start == end:
            continue
        parts.append(html.escape(text[cursor:start]))
        parts.append(f'<{tag}>{html.escape(text[start:end])}</{tag}>')
        cursor = end
    parts.append(html.escape(text[cursor:]))
    return ''.join(parts)


class _Report:
    def __init__(self):
        self.html = []
        self.markdown = []

    def heading(self, text, level=2, *, action_ref=None):
        title = html.escape(_text(text))
        if action_ref:
            self.html.append(
                f'<div class="action-detail"><h{level} id="evidence-{action_ref}" tabindex="-1">'
                f'<span class="action-ref">{action_ref}</span> · {title}</h{level}>'
                f'<a class="action-back" href="#action-{action_ref}" aria-label="返回行动清单 {action_ref}">返回清单</a></div>')
        else:
            self.html.append(f'<h{level}>{title}</h{level}>')
        prefix = action_ref + ' · ' if action_ref else ''
        self.markdown.append('#' * level + ' ' + prefix + _md(text) + '\n')

    def paragraph(self, text):
        self.html.append('<p>' + html.escape(_text(text)) + '</p>')
        self.markdown.append(_md(text) + '\n')

    def quote(self, text, *, mark=None):
        raw = _text(text)
        if mark is None:
            excerpt = html.escape(raw)
        else:
            start, end = mark
            excerpt = (html.escape(raw[:start]) + '<mark>' + html.escape(raw[start:end]) +
                       '</mark>' + html.escape(raw[end:]))
        self.html.append('<blockquote>' + excerpt + '</blockquote>')
        self.markdown.append('\n'.join('> ' + _md(line) for line in _text(text).splitlines()) + '\n')

    def table(self, headers, rows, *, revision_excerpts=False, action_list=False):
        if not rows:
            return
        def cell(value, *, markdown):
            escape = _md if markdown else lambda text: html.escape(_text(text))
            br = ' / ' if markdown else '<br>'
            if action_list and isinstance(value, tuple):
                ref, title = value
                label = escape(title).replace('\n', br)
                if markdown:
                    return ref + ' · ' + label
                return (f'<a id="action-{ref}" href="#evidence-{ref}">'
                        f'<span class="action-ref">{ref}</span> · {label}</a>')
            if revision_excerpts and isinstance(value, tuple):
                excerpt, location, changes, side = value
                snippet = (_md(excerpt) if markdown else _marked_excerpt(excerpt, changes, side)).replace('\n', br)
                locator = escape(location).replace('\n', br)
                return (snippet + ' · ' + locator if markdown else
                        snippet + '<small class="excerpt-location">' + locator + '</small>')
            return escape(value).replace('\n', br)
        tag = '<table>'
        if revision_excerpts:
            tag = '<table class="revision-excerpts">'
        elif action_list:
            tag = '<table class="action-items">'
        def html_cell(index, value):
            label_on_mobile = (revision_excerpts and index > 0) or (action_list and index > 1)
            side = ' data-side="' + html.escape(_text(headers[index])) + '"' if label_on_mobile else ''
            return '<td' + side + '>' + cell(value, markdown=False) + '</td>'
        table = (tag + '<thead><tr>' + ''.join('<th scope="col">' + html.escape(_text(h)) + '</th>' for h in headers)
                 + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(html_cell(i, c) for i, c in enumerate(row))
                 + '</tr>' for row in rows) + '</tbody></table>')
        self.html.append('<div class="wide-table" tabindex="0">' + table + '</div>' if len(headers) > 3 and not action_list else table)
        def line(row):
            return '| ' + ' | '.join(cell(c, markdown=True) for c in row) + ' |'
        self.markdown.extend([line(headers), '| ' + ' | '.join('---' for _ in headers) + ' |',
                              *(line(row) for row in rows), ''])


def _location(evidence, paragraphs=None):
    pid = evidence.get('paragraph_id') or (evidence.get('ref') if evidence.get('kind') == 'paragraph' else None)
    paragraph = (paragraphs or {}).get(pid, {})
    locator = paragraph.get('locator') or {}
    if evidence.get('source_path'):
        locator = {**locator, 'source_path': evidence['source_path'],
                   'line_start': evidence.get('source_line_start'),
                   'line_end': evidence.get('source_line_end')}
    page = evidence.get('page', paragraph.get('page'))
    parts = []
    kinds = {'text-lines': '文本', 'tex-lines': 'LaTeX 源文件', 'tex-table': 'LaTeX 源文件',
             'markdown-table': 'Markdown 源文件'}
    word = word_location(paragraph, evidence.get('start'), evidence.get('end'))
    if word:
        parts.append(word)
    elif isinstance(locator, dict) and locator.get('kind') in kinds:
        start, end = locator.get('line_start'), locator.get('line_end')
        if type(start) is int and type(end) is int and 1 <= start <= end:
            lines = str(start) if start == end else f'{start}—{end}'
            source = f"{locator['source_path']} · " if locator.get('source_path') else ''
            parts.append(f"{source}{kinds[locator['kind']]}第 {lines} 行")
    elif page is not None:
        parts.append(f'物理页 {page}')
    if pid is not None:
        parts.append('段落 ' + _text(pid))
    if type(evidence.get('start')) is int and type(evidence.get('end')) is int:
        parts.append(f'字符 [{evidence["start"]}, {evidence["end"]})')
    return ' · '.join(parts) or _text(evidence.get('label') or evidence.get('kind') or '结构化记录')


def _pages(value):
    return ', '.join(str(page) for page in value) if value else '无'


def _closure_comparison(report, comparison):
    if comparison['status'] == 'missing_previous':
        report.paragraph('审计包保留了本轮关闭记录，但缺少与本轮直接相连的前版快照，无法逐项对照原文。')
        return
    before_version = comparison['before']['version']
    after_version = comparison['after']['version']
    headers = ('核对项目', f'原稿 · v{before_version}', f'修订稿 · v{after_version}')
    unavailable = {'missing': '本版未找到对应位置', 'ambiguous': '存在多处可能的位置',
                   'unmatched': '两版位置无法可靠对应'}
    titles = {item['id']: item['title'] for item in comparison['items']}
    noted = set()
    for item in comparison['items']:
        report.heading(item['title'] + ' · ' + item['id'], 4)
        rows, notes = [], []
        for entry in item['evidence']:
            old, new = entry['before'], entry['after']
            missing = unavailable.get(entry['status'], '没有可展示的定位')
            left = (old['text'], old['location'], entry['changes'], 'before') if old else missing
            if new:
                same = old is not None and old['text'] == new['text']
                right = ('同原稿摘录' if same else new['text'], new['location'], entry['changes'], 'after')
            else:
                right = missing
            rows.append((entry['label'], left, right))
            peers = entry.get('shared_with', [])
            if peers and new:
                spot = digest([old, new])
                if spot not in noted:
                    names = '、'.join(titles.get(pid, pid) for pid in peers)
                    notes.append(f"{new['location']}的这处变动也列在“{names}”的复核记录中。")
                    noted.add(spot)
        if rows:
            report.table(headers, rows, revision_excerpts=True)
            for note in notes:
                report.paragraph(note)
        else:
            report.paragraph('本工单没有可对照的原稿和修订稿位置。')


def _evidence(report, items, paragraphs):
    for item in items:
        report.paragraph(_location(item, paragraphs) + ' · ' + _text(item.get('role', '引用原文')))
        if isinstance(item.get('quote'), str):
            report.quote(item['quote'])


def _candidate_evidence(candidate):
    entries = list(candidate.get('evidence') or [])
    if not any(item.get('paragraph_id') == candidate.get('paragraph_id')
               and candidate.get('quote', '') in item.get('quote', '') for item in entries):
        entries.insert(0, {'paragraph_id': candidate.get('paragraph_id'),
                           'quote': candidate.get('quote'), 'role': '主引文'})
    return entries


def _scope(report, document):
    scope = document.get('review_scope')
    if scope:
        report.paragraph('审查页：' + _pages(scope.get('reviewed_pages', [])) +
                         '；未审页：' + _pages(scope.get('omitted_pages', [])) +
                         '；原文件物理页数：' + _text(scope.get('total_pages')))


def _fact_rows(bundle):
    rows = []
    for fact in bundle['facts']:
        fid = fact['id']
        if fid == 'accuracy':
            percent = '无法计算' if fact['percent'] is None else format(fact['percent'], '.8g') + '%'
            value = f'{percent}；正确/总数 = {fact["correct_count"]}/{fact["total_count"]}'
        elif fid.startswith('confusion.'):
            recall = fact['recall']['exact_fraction'] or '无法计算'
            value = (f'标签 {fact["label"]}：TP={fact["true_positive"]}，FP={fact["false_positive"]}，'
                     f'FN={fact["false_negative"]}，TN={fact["true_negative"]}；召回率={recall}')
        elif fid == 'split.overlap':
            value = ('未提供完整划分，尚不能判断' if fact['status'] == 'unverified'
                     else f'{fact["overlap_count"]} 个相同样本 ID；样例：' + _text(fact['overlap_sample']))
        else:
            value = ('未能比较' if fact['compatible'] is None else '与声明精度相容' if fact['compatible'] else '不相容')
            value += '；报告百分数=' + _text(fact['reported_percent']) + '；小数位=' + _text(fact['reported_accuracy_decimals'])
        rows.append((fid, value))
    return rows


def build_author_report(payload):
    """Return ``{html, markdown, summary}`` after full session validation.

    Input is the SessionStore payload shape. For portable audit JSON call
    ``audit_io.import_audit`` first. Malformed, unbound and over-4-MiB inputs
    raise ValueError before rendering. No files, clocks or providers are used.
    """
    try:
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_SESSION_BYTES:
            raise ValueError('单个会话不能超过4 MiB')
        session = SessionStore.validate_payload(payload)
    except (KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        raise ValueError('会话结构无效，未生成作者报告') from None
    current = session['review']
    document = current['input_snapshot']
    title = document['manuscript'].get('title')
    title = title if isinstance(title, str) and title.strip() else '未命名稿件'
    paragraphs = {item['id']: item for item in document['manuscript'].get('paragraphs', [])}
    findings = current['findings']
    semantic = session.get('semantic') or {}
    retained = semantic.get('findings', [])
    withheld = semantic.get('withheld_findings', [])
    rejected = semantic.get('rejected_findings', [])
    events = session.get('triage', [])
    revision = session.get('revision') or {}
    revision_report = revision.get('report') or {}
    panel = session.get('expert_panel') or {}
    panel_findings = [item for item in panel.get('findings', []) if isinstance(item, dict)]
    # The panel also keeps span-gate rejections in findings for audit purposes.
    panel_retained = [item for item in panel_findings
                      if item.get('status') in ('corroborated', 'disputed', 'single_source')]
    panel_roles = {role.get('id'): role.get('name') for role in panel.get('roles', [])
                   if isinstance(role, dict) and isinstance(role.get('id'), str)}
    summary = {
        'schema_version': 'lunheng.author-report.v1', 'title': title,
        'input_hash': current['input_hash'], 'session_hash': digest(session),
        'rule_confirmed': sum(item['status'] == 'confirmed' for item in findings),
        'rule_unverified': sum(item['status'] == 'unverified' for item in findings),
        'rule_resolved': sum(item['status'] == 'resolved' for item in findings),
        'semantic_retained': len(retained), 'semantic_withheld': len(withheld),
        'semantic_rejected': len(rejected), 'author_events': len(events),
        'reply_count': sum(isinstance(item.get('rebuttal'), dict) for item in session['history']),
        'revision_requires_recheck': sum(item['requires_recheck'] for item in revision_report.get('items', [])),
        'panel_findings': len(panel_findings),
        'panel_retained': len(panel_retained),
        'panel_corroborated': sum(item.get('status') == 'corroborated' for item in panel_findings),
        'panel_disputed': sum(item.get('status') == 'disputed' for item in panel_findings),
        'panel_rejected': len(panel.get('rejected', [])),
    }
    insights = build_insights(document, current, session.get('history'), session.get('provenance'))
    from prototype.evidence_chain import build_evidence_chain
    evidence_chain = build_evidence_chain(session)
    summary.update(
        evidence_coverage=insights['evidence']['anchored_coverage'],
        source_linked_coverage=insights['evidence']['source_linked_coverage'],
        high_open=insights['findings']['high_open'],
        source_documents=insights['material']['source_documents'],
        resolution_rate=insights['resolution']['rate'],
    )
    report = _Report()
    report.heading(title, 1)
    report.paragraph(f'作者核查与修订报告 · v{current["version"]}')
    counts = [f"规则已确认 {summary['rule_confirmed']} 项", f"待核实 {summary['rule_unverified']} 项"]
    for key, label in [('rule_resolved', '复核通过'), ('semantic_retained', '保留模型候选'),
                       ('panel_retained', '评审团待核对'), ('revision_requires_recheck', '历史意见待复核')]:
        if summary[key]:
            counts.append(f'{label} {summary[key]} 项')
    report.paragraph('，'.join(counts) + '。')

    percent = lambda value: '—' if value is None else f'{value * 100:.1f}%'
    report.heading('质量摘要（只读计算）')
    report.table(('指标', '数值', '计算口径'), [
        ('工单总数', str(insights['findings']['total']), '当前审查中的规则工单数'),
        ('高风险未决', str(insights['findings']['high_open']), '严重度 high 且未解决'),
        ('证据锚点覆盖', percent(insights['evidence']['anchored_coverage']),
         f"{insights['evidence']['anchored_findings']} / {insights['findings']['total']} 张工单带可解析锚点"),
        ('来源可追溯', percent(insights['evidence']['source_linked_coverage']),
         f"{insights['evidence']['source_linked_findings']} / {insights['findings']['total']} 张工单带来源文件或源行范围"),
        ('解决率', percent(insights['resolution']['rate']),
         f"{insights['resolution']['resolved']} / {insights['resolution']['denominator']} 张（已解决 ÷ 已确认+已解决）"),
        ('来源文件', str(insights['material']['source_documents']), '当前材料中出现的不同来源文件数'),
    ])
    report.paragraph('以上数字只统计当前材料与已记录工单；它们描述证据是否可回溯，不代表研究结论正确或将被录用。')

    report.heading('核查覆盖与投稿准备清单')
    coverage = insights['coverage']
    report.table(('规则角色', '执行记录', '检查项', '未决工单'), [
        (role['name'], '已记录' if role['status'] == 'executed' else '旧记录未提供',
         str(role['checks_total']), str(role['open_findings']))
        for role in coverage['roles']])
    checklist_status = {'done': '已核对', 'attention': '待处理', 'confirm': '作者确认', 'not_required': '暂不需要'}
    report.table(('事项', '状态', '实际依据', '下一步'), [
        (item['title'], checklist_status.get(item['status'], item['status']), item['detail'], item['action'])
        for item in insights['submission_checklist']])
    report.paragraph('清单只描述本次自查的记录状态，不代表期刊录用标准，也不预测论文质量。')

    report.heading('定向复核执行范围')
    recheck = insights['recheck']
    if recheck['performed']:
        role_names = {role.get('id'): role.get('name', role.get('id')) for role in current.get('roles', [])}
        changed_roles = '、'.join(role_names.get(role, role) for role in recheck['changed_roles']) or '未记录'
        retained_roles = '、'.join(role_names.get(role, role) for role in recheck['retained_roles']) or '无'
        report.table(('执行范围', '角色'), [('实际重算角色', changed_roles), ('沿用原角色结果（未重算）', retained_roles)])
        report.paragraph('范围来源：rebuttal.changed_roles = ' + ', '.join(recheck['changed_roles']) +
                         '。原未决 ' + str(recheck['denominator']) + ' 张；本轮关闭 ' + str(len(recheck['closed_ids'])) +
                         ' 张；仍需处理 ' + str(len(recheck['unresolved_after'])) + ' 张。')
    else:
        report.paragraph('当前版本尚未记录定向复核；不能据此推定任何角色已重算或已保留。')

    report.heading('证据关系索引')
    origin_labels = {'deterministic': '确定性规则', 'model': '模型辅助', 'author': '作者决定'}
    primary_nodes = [node for node in evidence_chain['nodes']
                     if node['kind'] in ('finding', 'model_candidate', 'panel_finding', 'counterevidence', 'author_decision')]
    report.table(('来源类型', '记录', '状态', '证据位置'), [
        (origin_labels.get(node['origin'], node['origin']), node['title'], node.get('status') or '未记录',
         ('稿件 §' + node['paragraph_id']) if node.get('paragraph_id') else
         ('证据不足' if node.get('evidence_status') == 'unbound' else '见审计记录'))
        for node in primary_nodes[:80]])
    if len(primary_nodes) > 80:
        report.paragraph('索引仅展示前 80 条；完整节点与关系保留在证据链接口和审计会话中。')
    report.paragraph('模型建议不等于事实，作者处置不自动关闭规则工单；缺锚点记录明确标为证据不足。')
    _scope(report, document)

    report.heading('当前行动清单')
    actions, action_refs = [], {}

    def add_action(key, kind, title, location, next_step):
        ref = f'A{len(actions) + 1:02d}'
        action_refs[key] = ref
        actions.append((kind, (ref, title), location, next_step))

    latest = {event['candidate_id']: event for event in events}
    for item in findings:
        if item['status'] != 'resolved':
            add_action(('rule', item['id']), RULE_STATUS[item['status']], item['title'],
                       '；'.join(_location(anchor, paragraphs) for anchor in item.get('anchors', [])),
                       item.get('action', '核对所需证据并补交材料。'))
    for candidate in retained:
        disposition = latest.get(candidate['id'])
        action = _text(candidate.get('suggested_action') or '核对引文及其上下文，记录采纳、暂缓或拒绝的理由。')
        if candidate.get('basis') == 'optional_suggestion':
            action = '可选事项，由作者决定是否处理。' + action
        if disposition:
            action += ' 当前处置：' + AUTHOR[disposition['action']] + '，并不代表意见已解决。'
        add_action(('candidate', candidate['id']), '模型候选', candidate.get('title', candidate['id']),
                   _location(candidate, paragraphs), action)
    for item in panel_retained:
        for index, proposal in enumerate(item.get('proposals') or [item], 1):
            role = panel_roles.get(proposal.get('role'), proposal.get('role'))
            label = '评审团 · 共享证据组：' + PANEL_STATUS[item['status']]
            if role:
                label += ' · ' + role
            add_action(('panel', item['id'], index), label, proposal.get('title', item['id']),
                       _location(item, paragraphs),
                       proposal.get('suggested_action') or '核对逐字证据和各角色论证，记录作者判断。')
    report.table(('类别', '需要核对的问题', '证据位置', '建议下一步'), actions, action_list=True)
    if panel_retained:
        report.paragraph(PANEL_GROUP_BOUNDARY)
    if not actions:
        report.paragraph('当前没有待处理的规则工单、保留模型候选或评审团意见；这不表示科学结论已经通过审查。')

    report.heading('程序复算：当前上传记录')
    report.paragraph('以下核查使用本版材料；规则通过只表示对应结构化检查通过，不证明实验真实性。')
    facts = compute_facts(document)
    report.table(('事实 ID', '复算结果'), _fact_rows(facts))
    report.paragraph(facts['boundary'] + ' 划分检查仅比较样本 ID，不识别不同 ID 的近重复样本。')

    history = session['history']
    comparisons = {}
    documented_closures = {}
    current_chain = {event['hash'] for event in current['events']}
    for index, record in enumerate(history):
        if (record.get('rebuttal') or {}).get('closed_ids'):
            head = record['integrity']['chain_head']
            comparison = build_closure_evidence(record, history[:index + 1])
            comparisons[head] = comparison
            if head in current_chain:
                for closed in comparison['items']:
                    documented_closures[closed['id']] = bool(closed['evidence'])

    ledger = next((role for role in current.get('roles', []) if role.get('id') == 'ledger'), None)
    if ledger and isinstance(ledger.get('ledger_stats'), dict):
        stats = ledger['ledger_stats']
        columns = [('typed', '已识别'), ('unresolved', '待辨认'), ('qualified', '有限定词'),
                   ('modifier', '修饰信息'), ('excluded', '已排除')]
        report.heading('本版数值底稿')
        report.table([label for _, label in columns], [[stats.get(key, '未记录') for key, _ in columns]])
        report.paragraph('计数取自本次规则运行，包括从实验记录重算的条目。已识别只表示程序读出了数值用途；'
                         '待辨认项可在工作台中逐条定位。')

    report.heading('规则核查明细')
    if any(documented_closures.values()):
        report.paragraph('已关闭工单的两版材料摘录按复核轮次列在下一节。')
    for item in findings:
        report.heading(RULE_STATUS[item['status']] + ' · ' + item['title'], 3,
                       action_ref=action_refs.get(('rule', item['id'])))
        report.paragraph('工单：' + item['id'])
        if item['status'] == 'resolved':
            report.paragraph(item.get('resolution', '修订材料通过同一规则，不代表科学结论已获验证。'))
            if not documented_closures.get(item['id']):
                report.paragraph('原始工单意见：' + item.get('detail', ''))
                report.table(('原始证据字段', '原始记录值'),
                             [(entry.get('label', ''), entry.get('value')) for entry in item.get('evidence', [])])
        else:
            report.paragraph(item.get('detail', ''))
            report.table(('证据字段', '记录值'), [(entry.get('label', ''), entry.get('value')) for entry in item.get('evidence', [])])
            for anchor in item.get('anchors', []):
                paragraph = paragraphs.get(anchor.get('ref'))
                report.paragraph('位置：' + _location(anchor, paragraphs))
                if anchor.get('kind') == 'span' and paragraph:
                    # A ledger anchor quotes the sentence around the number it read.
                    mark = None
                    if matches_source_span(anchor, paragraph):
                        base = anchor['context_start']
                        mark = (anchor['start'] - base, anchor['end'] - base)
                    report.quote(anchor.get('context_quote') or paragraph['text'], mark=mark)
                elif anchor.get('kind') == 'paragraph' and paragraph:
                    report.quote(paragraph['text'])
            report.paragraph('下一步：' + _text(item.get('action')))
    if not findings:
        report.paragraph('当前规则没有产生工单。规则范围之外的问题未作判断。')

    report.heading('作者回应与规则复核历史')
    report.paragraph('以下按审查记录顺序保留作者说明和定向复核。历史记录不替代当前行动清单；'
                     '本轮关闭仅指对应结构化规则通过，不表示整个项目或模型意见已解决，'
                     '也不会凭作者解释自动关闭问题。')
    for index, historical in enumerate(history, 1):
        report.heading(f'记录 {index} · 材料版本 {historical["version"]}' +
                       ('（当前）' if index == len(history) else '（历史）'), 3)
        report.paragraph('材料哈希：' + historical['input_hash'])
        response = historical.get('rebuttal')
        if not response:
            report.paragraph('首次规则检查；此记录没有作者回应。')
            continue
        report.paragraph('作者回应：')
        report.quote(response['response'])
        report.paragraph('材料变化：' + ('有' if response['changed'] else '无'))
        report.paragraph('重新检查的角色：' +
                         ('、'.join(ROLE_NAMES.get(role, role) for role in response['changed_roles']) or '无，复用未变化的检查'))
        if response['closed_ids']:
            comparison = comparisons[historical['integrity']['chain_head']]
            report.paragraph('本轮新增规则关闭：' + ('、'.join(response['closed_ids']) if
                             comparison['status'] == 'missing_previous' else f"{len(comparison['items'])} 项"))
            _closure_comparison(report, comparison)
        else:
            report.paragraph('本轮新增规则关闭：无')

    extractions = session.get('claim_extractions', [])
    if extractions:
        report.heading('模型摘录的数值主张')
        report.paragraph('以下摘录已与本版稿件逐字匹配，数值和研究结论仍需作者核对。')
        summary['claim_extractions'] = len(extractions)
        summary['extracted_claims'] = sum(len(item['claims']) for item in extractions)
        summary['rejected_extracted_claims'] = sum(item['rejected_count'] for item in extractions)
        for extraction in extractions:
            pid = extraction['paragraph_id']
            report.heading(_location({'paragraph_id': pid}, paragraphs), 3)
            report.paragraph(f"模型 {_text(extraction['model'])} · 摘录 {len(extraction['claims'])} 条 · 拒收 {extraction['rejected_count']} 条")
            for claim in extraction['claims']:
                report.quote(claim['quote'])
                report.paragraph(f"引文位于段内字符 [{claim['start']}, {claim['end']})，"
                                 f"数值 {claim['value_text']} 位于 [{claim['value_start']}, {claim['value_end']})。")

    report.heading('模型意见与作者决定')
    if not semantic:
        report.paragraph('当前没有绑定语义候选审查结果；评审团结果见下文。' if panel else
                         '尚未发起模型审查，或当前材料没有绑定模型结果。')
    else:
        report.paragraph('生成阶段通过结构校验 ' + str(len(semantic.get('generated_findings', retained + withheld))) +
                         ' 项；引文或结构拒收 ' + str(len(rejected)) + ' 项；最终保留 ' +
                         str(len(retained)) + ' 项；必要性复核弃权 ' + str(len(withheld)) + ' 项。')
        report.paragraph('当前模型结果状态：' + STAGE.get(semantic.get('status'), _text(semantic.get('status', '历史记录未提供'))))
        for group, candidates in (('保留候选', retained), ('复核弃权（不纳入行动清单）', withheld)):
            for candidate in candidates:
                ref = action_refs.get(('candidate', candidate['id'])) if candidates is retained else None
                report.heading(group + ' · ' + _text(candidate.get('title', candidate['id'])), 3, action_ref=ref)
                report.paragraph('候选：' + candidate['id'] + '；分类：' + BASIS.get(candidate.get('basis'), '历史记录未提供') +
                                 '；必要性：' + ASSESSMENT.get(candidate.get('assessment', 'unassessed'), '未完成必要性复核'))
                report.paragraph('理由：' + _text(candidate.get('reason', '历史记录未提供')))
                if candidate.get('assessment_reason'):
                    report.paragraph('必要性复核理由：' + candidate['assessment_reason'])
                if candidate.get('fact_ids'):
                    report.paragraph('引用计算事实：' + ', '.join(candidate['fact_ids']))
                _evidence(report, _candidate_evidence(candidate), paragraphs)
        if rejected:
            report.table(('拒收编号', '原因'), [(item.get('index'), item.get('reason', item.get('code'))) for item in rejected])
    if events:
        report.table(('次序 / 候选', '作者处置', '理由（不自动关闭工单）'),
                     [(str(event['sequence']) + ' / ' + event['candidate_id'],
                       AUTHOR[event['action']], event['note']) for event in events])
    else:
        report.paragraph('当前没有作者处置记录。')

    report.heading('专家评审团：多角色盲审、逐字证据与交叉质询')
    if not panel:
        report.paragraph('当前没有绑定多角色评审团记录。')
    else:
        def role_name(role_id):
            return panel_roles.get(role_id, _text(role_id))
        report.paragraph('运行状态：' + STAGE.get(panel.get('status'), _text(panel.get('status', '历史记录未提供'))) +
                         '；模型：' + _text(panel.get('model')) +
                         '；模型调用：' + _text(panel.get('model_calls')) +
                         '；保留意见 ' + str(summary['panel_retained']) + ' 条（多角色一致 ' +
                         str(summary['panel_corroborated']) + '，存在分歧 ' + str(summary['panel_disputed']) +
                         '），闸门拒收 ' + str(summary['panel_rejected']) + ' 条。')
        report.table(('角色', '状态', '盲审轮', '交叉质询轮', '该角色意见数'), [
            (role_name(role.get('id')), STAGE.get(role.get('status'), _text(role.get('status'))),
             STAGE.get((role.get('blind') or {}).get('status'), '未执行'),
             STAGE.get((role.get('cross_exam') or {}).get('status'), '未执行'),
             len((role.get('blind') or {}).get('findings', [])))
            for role in panel.get('roles', []) if isinstance(role, dict)])
        for finding in panel_findings:
            report.heading(PANEL_STATUS.get(finding.get('status'), _text(finding.get('status'))) +
                           ' · ' + _text(finding.get('title')), 3,
                           action_ref=None if finding.get('proposals') else action_refs.get(('panel', finding['id'], 1)))
            report.paragraph('意见：' + _text(finding.get('id')) + '；段落：' + _text(finding.get('paragraph_id')) +
                             '；等级：' + _text(finding.get('severity')))
            if isinstance(finding.get('quote'), str):
                report.quote(finding['quote'])
            report.paragraph('支持角色：' + ('、'.join(role_name(item) for item in finding.get('supporting_roles', [])) or '无') +
                             '；反对角色：' + ('、'.join(role_name(item) for item in finding.get('objecting_roles', [])) or '无'))
            both = sorted(set(finding.get('supporting_roles', [])) & set(finding.get('objecting_roles', [])))
            if both:
                report.paragraph('注意：' + '、'.join(role_name(item) for item in both) +
                                 ' 同时出现在支持方与反对方（该角色对同一位置的不同措辞提出了异议）；此处原样保留，未做取舍。')
            report.paragraph('理由：' + _text(finding.get('reason')))
            report.paragraph('建议：' + _text(finding.get('suggested_action')))
            if finding.get('proposals'):
                report.paragraph(PANEL_GROUP_BOUNDARY)
                for index, proposal in enumerate(finding['proposals'], 1):
                    report.heading('组内建议 ' + str(index) + ' · ' + _text(proposal.get('title')), 4,
                                   action_ref=action_refs.get(('panel', finding['id'], index)))
                    report.paragraph('提出角色：' + role_name(proposal.get('role')) +
                                     '；质询编号：' + _text(proposal.get('ref')) +
                                     '；该建议等级：' + _text(proposal.get('severity')))
                    report.paragraph('理由：' + _text(proposal.get('reason')))
                    report.paragraph('建议：' + _text(proposal.get('suggested_action')))
        report.heading('保留的分歧', 3)
        disagreements = panel.get('disagreements', [])
        if not disagreements:
            report.paragraph('本轮没有被保留的分歧。')
        for record in disagreements:
            if not isinstance(record, dict):
                continue
            report.paragraph('意见 ' + _text(record.get('finding_id')) + ' · ' + _text(record.get('title')) +
                             '；支持角色：' + ('、'.join(role_name(item) for item in record.get('supporting_roles', [])) or '无') +
                             '；反对角色：' + ('、'.join(role_name(item) for item in record.get('objecting_roles', [])) or '无'))
            for argument in record.get('arguments', []):
                if not isinstance(argument, dict):
                    continue
                report.paragraph(('支持方' if argument.get('side') == 'support' else '反对方') + ' · ' +
                                 role_name(argument.get('role')) + '：' + _text(argument.get('reason')))
            report.paragraph(_text(record.get('note', '分歧被原样保留；未做多数决合并。')))
        rejected = panel.get('rejected', [])
        if rejected:
            report.table(('角色', '原因代码', '说明'),
                         [(role_name(item.get('role')), item.get('code'), item.get('reason'))
                          for item in rejected if isinstance(item, dict)])
    report.paragraph(PANEL_BOUNDARY)

    report.heading('全文反证：检索覆盖与核验')
    counter = session.get('counterevidence')
    if not counter:
        report.paragraph('当前没有绑定全文反证记录。')
    else:
        value = counter['result']
        coverage = value['pack']['coverage']
        report.paragraph('运行状态：' + STAGE.get(value['status'], value['status']))
        report.table(('覆盖层级', '物理页'), [
            ('本机建立索引', _pages(coverage.get('indexed_pages', []))),
            ('本次搜索范围外页', _pages(coverage.get('search_pages', []))),
            ('选中片段所在页', _pages(coverage.get('selected_pages', []))),
            ('未选中页', _pages(coverage.get('unselected_pages', []))),
        ])
        for decision in value.get('decisions', []):
            report.heading(decision['candidate_id'] + ' · ' + COUNTER.get(decision['verdict'], decision['verdict']), 3)
            report.paragraph(decision['reason'])
            assessment = decision.get('assessment', {})
            report.table(('核验条件', '模型分类'), [
                (label, choices.get(assessment.get(key), _text(assessment.get(key, '历史记录未提供'))))
                for key, (label, choices) in FOUR.items()])
            _evidence(report, decision.get('evidence', []), {})
        if value.get('error'):
            report.paragraph('核验失败：' + _text(value['error'].get('message', value['error'].get('code'))))
        if value['pack'].get('skipped_candidates'):
            report.table(('未进入核验的候选', '原因代码'),
                         [(item.get('candidate_id'), item.get('reason')) for item in value['pack']['skipped_candidates']])
    report.paragraph('本机索引不等于模型已阅读全文。未检索到、未选中或核验不足，都不证明全文没有答案；'
                     '引文真实不保证支持关系正确，“可能补足”不自动关闭原意见。')

    report.heading('修订对照：历史意见待复核')
    if not revision:
        report.paragraph('未固定历史审查基线。本报告不推断此前意见是否已经解决。')
    else:
        baseline = revision['baseline']
        report.paragraph('历史基线材料哈希：' + baseline['review']['input_hash'])
        baseline_document = (baseline.get('review') or {}).get('input_snapshot') or {}
        # Each version keeps its own paragraph locators: the original position is
        # resolved against the baseline document, the current match against this one.
        baseline_paragraphs = {entry['id']: entry for entry in
                               (baseline_document.get('manuscript') or {}).get('paragraphs', [])
                               if isinstance(entry, dict) and isinstance(entry.get('id'), str)}
        if not revision_report:
            report.paragraph('基线已保留，但尚未生成当前稿件的对照结果。')
        else:
            changed = [key for key, value in revision_report['dependencies_changed'].items() if value]
            report.paragraph('变化的依赖：' + (', '.join(changed) if changed else '无'))
            for item in revision_report['items']:
                report.heading(_text(item['title']) + ' · ' + MAPPING[item['status']], 3)
                report.paragraph('历史候选：' + item['candidate_id'] + '；' +
                                 ('需要重新判断' if item['requires_recheck'] else '材料依赖未变，仍不表示意见已解决'))
                for evidence in item['evidence']:
                    report.paragraph('原位置：' + _location(evidence['original'], baseline_paragraphs) +
                                     '；迁移：' + MAPPING[evidence['status']])
                    report.quote(evidence['original']['quote'])
                    report.paragraph('当前匹配：' + ('；'.join(_location(match, paragraphs) for match in evidence['matches']) or '未找到原文'))
                    if evidence['matches_truncated']:
                        report.paragraph('匹配总数 ' + str(evidence['match_count']) + '，仅列出前 ' + str(len(evidence['matches'])) + ' 处。')
                for event in item.get('prior_decisions', []):
                    report.paragraph('历史作者处置：' + AUTHOR[event['action']] + '；理由：' + event['note'])
                report.paragraph('后续义务：核对当前原文与实验依赖，必要时重新审查并记录新的作者判断。')
        report.paragraph('历史处置不继承为当前结论。原句删除、位置迁移或上下文变化均不证明原问题解决。')

    report.heading('引文登记核验与追溯')
    refs = session.get('reference_checks', [])
    if refs:
        report.table(('引文', '登记核验状态', '说明'), [
            (entry.get('reference_id', entry.get('id')), entry.get('status', '未提供'),
             entry.get('message') or entry.get('support_message') or '仅元数据；全文支持关系未验证')
            for entry in refs if isinstance(entry, dict)])
    else:
        report.paragraph('未执行或未保存引文登记核验。')
    report.paragraph('DOI 登记存在不证明引文支持稿件主张。')
    report.paragraph('材料哈希：' + current['input_hash'])
    report.paragraph('计算事实哈希：' + facts['facts_hash'])
    report.paragraph('会话哈希：' + summary['session_hash'])
    report.paragraph('建议与审计 JSON 一同保存；JSON 包含原始模型返回及历史事件。哈希仅用于检查内部一致性，不是第三方存证。')
    markup = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
              '<meta name="viewport" content="width=device-width, initial-scale=1">'
              '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
              'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
              '<title>' + html.escape(title) + ' · 作者核查报告</title><style>' + CSS + '</style></head><body><main>' +
              '\n'.join(report.html) + '</main></body></html>')
    return {'html': markup, 'markdown': '\n'.join(report.markdown), 'summary': summary}
