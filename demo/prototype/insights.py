"""Read-only quality metrics derived from an existing review snapshot.

Every number here is counted from records the author already has: rule findings,
their anchors, manuscript paragraphs and provenance. Nothing is estimated,
scored by a model, or invented for display. When a denominator is zero the
metric is reported as null along with a reason instead of a fake 0%.
"""
from __future__ import annotations

SCHEMA = 'lunheng.insights.v1'
STATUSES = ('confirmed', 'unverified', 'resolved', 'clear')
SEVERITIES = ('high', 'medium', 'low')
ROLE_ORDER = ('data', 'statistics', 'scope', 'references', 'ledger')
ROLE_LABELS = {
    'data': '数据完整性', 'statistics': '统计复核', 'scope': '主张边界',
    'references': '引文证据', 'ledger': '数值一致性',
}

DEFINITIONS = {
    'anchored_coverage': '带有至少一个可解析锚点（指向当前稿件段落）的工单数 ÷ 工单总数',
    'source_linked_coverage': '带有来源文件、源行范围或原 PDF 页码的工单数 ÷ 工单总数',
    'resolution_rate': '已解决工单数 ÷（已确认 + 已解决）工单数',
    'high_open': '严重度为 high 且状态不是“已解决/通过”的工单数',
    'source_documents': '当前材料中出现的不同来源文件数（含随附原文件）',
    'role_coverage': '审查记录中具有实际角色结果的规则角色数 ÷ 五类预期规则角色；旧记录缺 roles 时返回 null',
    'submission_checklist': '按材料同步、规则覆盖、未决工单、作者确认、来源和报告状态逐项派生，不代表期刊录用标准',
}


def _as_list(value):
    return value if isinstance(value, list) else []


def _paragraphs(document):
    manuscript = document.get('manuscript') if isinstance(document, dict) else {}
    return [p for p in _as_list(manuscript.get('paragraphs')) if isinstance(p, dict) and p.get('id')]


def _anchors(finding):
    return [a for a in _as_list(finding.get('anchors')) if isinstance(a, dict)]


def rule_paragraph_id(anchor):
    kind = anchor.get('kind')
    if kind in ('span', 'cell') and anchor.get('paragraph_id') == anchor.get('ref'):
        return anchor.get('ref')
    if kind == 'paragraph':
        return anchor.get('ref')
    return None


def _paragraph_has_source(paragraph, pdf_pages=False):
    if not isinstance(paragraph, dict):
        return False
    if pdf_pages and isinstance(paragraph.get('page'), int):
        return True
    if isinstance(paragraph.get('source_path'), str) and paragraph['source_path'].strip():
        return True
    if _as_list(paragraph.get('source_ranges')):
        return True
    table = paragraph.get('table')
    if isinstance(table, dict):
        for row in _as_list(table.get('source_cells')):
            for cell in _as_list(row):
                if isinstance(cell, dict) and isinstance(cell.get('source_path'), str) and cell['source_path'].strip():
                    return True
    return False


def _ratio(numerator, denominator):
    if not denominator:
        return None
    return round(numerator / denominator, 4)


def _coverage(review):
    supplied = [role for role in _as_list(review.get('roles')) if isinstance(role, dict)]
    by_id = {role.get('id'): role for role in supplied if role.get('id') in ROLE_ORDER}
    roles = []
    checks = {'total': 0, 'clear': 0, 'confirmed': 0, 'unverified': 0, 'failed': 0}
    for role_id in ROLE_ORDER:
        role = by_id.get(role_id)
        role_checks = role.get('checks') if isinstance(role, dict) and isinstance(role.get('checks'), dict) else {}
        for status in role_checks.values():
            checks['total'] += 1
            if status in ('clear', 'confirmed', 'unverified'):
                checks[status] += 1
            else:
                checks['failed'] += 1
        findings = [item for item in _as_list(role.get('findings')) if isinstance(item, dict)] if role else []
        roles.append({
            'id': role_id,
            'name': (role or {}).get('name') or ROLE_LABELS[role_id],
            'status': 'executed' if role is not None else 'not_recorded',
            'checks_total': len(role_checks),
            'open_findings': sum(item.get('status') not in ('resolved', 'clear') for item in findings),
        })
    executed = sum(role['status'] == 'executed' for role in roles)
    return {
        'expected_roles': len(ROLE_ORDER), 'executed_roles': executed,
        'role_coverage': _ratio(executed, len(ROLE_ORDER)) if supplied else None,
        'roles': roles, 'checks': checks,
    }


def _recheck(review, history):
    rebuttal = review.get('rebuttal') if isinstance(review.get('rebuttal'), dict) else None
    if not rebuttal:
        return {'performed': False, 'changed_roles': [], 'retained_roles': [],
                'closed_ids': [], 'unresolved_after': [], 'denominator': 0}
    changed = [role for role in _as_list(rebuttal.get('changed_roles')) if role in ROLE_ORDER]
    closed = [item for item in _as_list(rebuttal.get('closed_ids')) if isinstance(item, str)]
    previous = next((item for item in reversed(history)
                     if isinstance(item, dict) and item.get('version') == review.get('version', 0) - 1), None)
    before = [item.get('id') for item in _as_list((previous or {}).get('findings'))
              if isinstance(item, dict) and item.get('status') in ('confirmed', 'unverified')
              and isinstance(item.get('id'), str)]
    return {
        'performed': True, 'changed_roles': changed,
        'retained_roles': [role for role in ROLE_ORDER if role not in changed],
        'closed_ids': closed,
        'unresolved_after': [item for item in before if item not in closed],
        'denominator': len(before),
    }


def _checklist(review, findings, evidence, coverage, recheck, material_changed):
    total = findings['total']
    unverified = findings['by_status']['unverified']
    items = [
        {'id': 'material-current', 'title': '材料与审查同步',
         'status': 'attention' if material_changed else 'done',
         'detail': '材料已变更，现有指标对应上一版。' if material_changed else '当前规则结果绑定这版材料。',
         'action': '提交作者回应并定向复核。' if material_changed else '继续核对未决事项。'},
        {'id': 'rule-coverage', 'title': '五类规则覆盖',
         'status': 'done' if coverage['executed_roles'] == len(ROLE_ORDER) else 'attention',
         'detail': f"已记录 {coverage['executed_roles']} / {len(ROLE_ORDER)} 类角色结果。",
         'action': '缺角色的旧记录需重新审查，不能推定已检查。'},
        {'id': 'high-open', 'title': '高风险未决工单',
         'status': 'attention' if findings['high_open'] else 'done',
         'detail': f"{findings['high_open']} 张高风险工单仍未解决。",
         'action': '优先定位高风险工单的真实证据。'},
        {'id': 'author-confirm', 'title': '作者确认事项',
         'status': 'confirm' if unverified else 'done',
         'detail': f'{unverified} 张工单需要作者补充材料或判断。',
         'action': '待核实不等于错误，确认后记录依据。'},
        {'id': 'evidence-source', 'title': '证据来源完整',
         'status': 'done' if not total or evidence['source_linked_findings'] == total else 'attention',
         'detail': f"{evidence['source_linked_findings']} / {total} 张工单能回到来源。",
         'action': '补充来源映射；无来源时保持证据不足标记。'},
        {'id': 'recheck', 'title': '修订后定向复核',
         'status': 'attention' if material_changed or recheck['unresolved_after'] else ('done' if recheck['performed'] else 'not_required'),
         'detail': (f"复核后仍有 {len(recheck['unresolved_after'])} 张原未决工单。" if recheck['performed']
                    else '材料变化后需要按依赖关系复核。' if material_changed else '当前没有已记录的修订复核。'),
         'action': '查看本轮重算角色与保留结果。'},
        {'id': 'report', 'title': '核查报告状态',
         'status': 'attention' if material_changed else 'done',
         'detail': '报告会如实包含未完成事项与核查边界。',
         'action': '先复核当前材料再导出。' if material_changed else '可生成 HTML 或 Markdown 报告。'},
    ]
    return items


def build_insights(document, review, history=None, provenance=None, *, material_changed=False):
    """Return counts, coverage and denominators for one review snapshot."""
    document = document if isinstance(document, dict) else {}
    review = review if isinstance(review, dict) else {}
    history = _as_list(history)
    provenance = provenance if isinstance(provenance, dict) else (review.get('provenance') or {})
    pdf_pages = provenance.get('media_type') == 'application/pdf'

    paragraphs = _paragraphs(document)
    by_id = {p['id']: p for p in paragraphs}
    findings = [f for f in _as_list(review.get('findings')) if isinstance(f, dict)]

    by_status = {key: 0 for key in STATUSES}
    by_severity = {key: 0 for key in SEVERITIES}
    anchored = source_linked = 0
    orphan, unlinked = [], []

    for finding in findings:
        status = finding.get('status')
        if status in by_status:
            by_status[status] += 1
        severity = finding.get('severity')
        if severity in by_severity:
            by_severity[severity] += 1

        anchors = _anchors(finding)
        resolved_anchor = False
        linked = False
        for anchor in anchors:
            paragraph = by_id.get(rule_paragraph_id(anchor))
            if paragraph is not None:
                resolved_anchor = True
                if (_paragraph_has_source(paragraph, pdf_pages)
                        or isinstance(anchor.get('source_path'), str) and anchor['source_path'].strip()):
                    linked = True
        if resolved_anchor:
            anchored += 1
        else:
            orphan.append(finding.get('id') or finding.get('title') or '未命名工单')
        if linked:
            source_linked += 1
        elif resolved_anchor:
            unlinked.append(finding.get('id') or finding.get('title') or '未命名工单')

    files = []
    for paragraph in paragraphs:
        path = paragraph.get('source_path')
        if isinstance(path, str) and path.strip() and path not in files:
            files.append(path)
        table = paragraph.get('table')
        if isinstance(table, dict):
            for row in _as_list(table.get('source_cells')):
                for cell in _as_list(row):
                    path = cell.get('source_path') if isinstance(cell, dict) else None
                    if isinstance(path, str) and path.strip() and path not in files:
                        files.append(path)
    filename = provenance.get('filename')
    if isinstance(filename, str) and filename.strip() and filename not in files:
        files.insert(0, filename)

    total = len(findings)
    closed = by_status['resolved']
    open_confirmed = by_status['confirmed']
    resolved_denominator = closed + open_confirmed
    summary = review.get('summary') if isinstance(review.get('summary'), dict) else {}
    coverage = _coverage(review)
    recheck = _recheck(review, history)
    finding_summary = {
        'total': total,
        'by_status': by_status,
        'by_severity': by_severity,
        'high_open': sum(1 for f in findings if f.get('severity') == 'high'
                         and f.get('status') not in ('resolved', 'clear')),
        'medium_open': sum(1 for f in findings if f.get('severity') == 'medium'
                           and f.get('status') not in ('resolved', 'clear')),
    }
    evidence_summary = {
        'anchored_findings': anchored,
        'anchored_coverage': _ratio(anchored, total),
        'source_linked_findings': source_linked,
        'source_linked_coverage': _ratio(source_linked, total),
        'orphan_findings': orphan[:50],
        'unlinked_findings': unlinked[:50],
        'denominator': total,
    }

    return {
        'schema': SCHEMA,
        'material': {
            'title': (document.get('manuscript') or {}).get('title') or '',
            'paragraphs': len(paragraphs),
            'tables': sum(1 for p in paragraphs if p.get('kind') == 'table'),
            'experiment_rows': len(_as_list((document.get('experiment') or {}).get('test_rows'))),
            'references': len(_as_list(document.get('references'))),
            'media_type': provenance.get('media_type') or '',
            'pages': provenance.get('page_count'),
            'source_documents': len(files),
            'source_files': files[:40],
        },
        'findings': finding_summary,
        'evidence': evidence_summary,
        # Actionable IDs are kept separate from the capped overview previews.
        'source_gap_ids': orphan + unlinked,
        'coverage': coverage,
        'recheck': recheck,
        'progress': {
            'open': by_status['confirmed'] + by_status['unverified'],
            'resolved': closed,
            'pending_author': by_status['unverified'],
            'denominator': total,
        },
        'submission_checklist': _checklist(
            review, finding_summary, evidence_summary, coverage, recheck, bool(material_changed)),
        'resolution': {
            'resolved': closed,
            'confirmed': open_confirmed,
            'rate': _ratio(closed, resolved_denominator),
            'denominator': resolved_denominator,
        },
        'versions': {
            'review_version': review.get('version'),
            'history_reviews': len(history),
            'summary_confirmed': summary.get('confirmed'),
            'summary_unverified': summary.get('unverified'),
            'summary_resolved': summary.get('resolved'),
        },
        'definitions': DEFINITIONS,
    }
