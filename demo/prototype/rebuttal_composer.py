# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Deterministic Point-by-Point Rebuttal Letter & Revision Diff Composer.

Pure deterministic projection over recorded rule findings, verbatim anchors,
and structured revision diffs. Zero LLM calls, zero network calls, zero
fabricated claims:
  - Never marks an unresolved finding as resolved.
  - Never predicts or claims manuscript acceptance.
  - Explicitly labels every unresolved item with
    `[待作者补证 / Pending Author Verification]`.
"""
from __future__ import annotations

import re
from typing import Any

SUPPORTED_STYLES = ('academic_zh', 'academic_en', 'latex')
PENDING_VERIFICATION_TAG = '[待作者补证 / Pending Author Verification]'

ROLE_LABELS_ZH: dict[str, str] = {
    'data': '数据完整性审查员',
    'statistics': '统计复核员',
    'scope': '主张边界审查员',
    'references': '引文证据审查员',
    'ledger': '数值一致性审查员',
}

ROLE_LABELS_EN: dict[str, str] = {
    'data': 'Data Integrity Auditor',
    'statistics': 'Statistical Re-computation Auditor',
    'scope': 'Claim Scope Auditor',
    'references': 'Reference Evidence Auditor',
    'ledger': 'Numeric Consistency Auditor',
}

SEVERITY_LABELS_ZH: dict[str, str] = {
    'high': '高优先级',
    'medium': '中优先级',
    'low': '低优先级',
}

SEVERITY_LABELS_EN: dict[str, str] = {
    'high': 'High',
    'medium': 'Medium',
    'low': 'Low',
}

_LATEX_ESCAPES: dict[str, str] = {
    '\\': r'\textbackslash{}',
    '&': r'\&',
    '%': r'\%',
    '$': r'\$',
    '#': r'\#',
    '_': r'\_',
    '{': r'\{',
    '}': r'\}',
    '~': r'\textasciitilde{}',
    '^': r'\textasciicircum{}',
}
_LATEX_RE = re.compile(r'[\\&%$#_{}~^]')


def _latex_escape(text: Any) -> str:
    raw = str(text if text is not None else '')
    return _LATEX_RE.sub(lambda m: _LATEX_ESCAPES[m.group(0)], raw)


def _clean_single_line(text: Any, *, max_len: int | None = None) -> str:
    s = re.sub(r'\s+', ' ', str(text if text is not None else '')).strip()
    if max_len is not None and len(s) > max_len:
        return s[: max_len - 1].rstrip() + '…'
    return s


def _safe_slug(title: str) -> str:
    slug = re.sub(r'[^a-zA-Z0-9\u4e00-\u9fa5_-]+', '_', title).strip('_')
    return (slug[:40] or 'manuscript')


def _normalize_status(raw_status: Any) -> str:
    status = str(raw_status or '').strip().lower()
    if status == 'resolved':
        return 'resolved'
    if status == 'confirmed':
        return 'confirmed'
    if status in ('needs_verification', 'unverified', 'pending', 'pending_verification'):
        return 'needs_verification'
    if status in ('dismissed', 'ignored', 'rejected', 'wontfix'):
        return 'dismissed'
    return 'other'


def _format_source_lines(raw_lines: Any, line_start: Any = None, line_end: Any = None) -> str | None:
    if raw_lines is not None and raw_lines != '':
        if isinstance(raw_lines, (list, tuple)):
            nums = [str(x).strip() for x in raw_lines if x is not None and str(x).strip()]
            if not nums:
                return None
            if len(nums) == 1 or nums[0] == nums[-1]:
                return nums[0]
            return f'{nums[0]}-{nums[-1]}'
        if isinstance(raw_lines, int):
            return str(raw_lines)
        text = str(raw_lines).strip()
        if text:
            return text
    if isinstance(line_start, int):
        if isinstance(line_end, int) and line_end != line_start:
            return f'{line_start}-{line_end}'
        return str(line_start)
    return None


def _format_cell(raw_cell: Any, para: dict[str, Any] | None, start: Any, end: Any) -> str | None:
    if raw_cell is not None and raw_cell != '':
        if isinstance(raw_cell, dict):
            row = raw_cell.get('row_label') or (f"R{raw_cell['row']}" if raw_cell.get('row') is not None else '')
            col = raw_cell.get('header') or raw_cell.get('column_label') or (
                f"C{raw_cell['column']}" if raw_cell.get('column') is not None else ''
            )
            joined = ' / '.join(part for part in (str(row).strip(), str(col).strip()) if part)
            if joined:
                return joined
        else:
            text = str(raw_cell).strip()
            if text:
                return text
    if (
        isinstance(para, dict)
        and para.get('kind') == 'table'
        and isinstance(para.get('table'), dict)
        and isinstance(start, int)
        and isinstance(end, int)
        and start < end
    ):
        table = para['table']
        cells = table.get('cells')
        if isinstance(cells, list):
            hits: list[tuple[int, int]] = []
            for r_idx, row in enumerate(cells):
                if not isinstance(row, list):
                    continue
                for c_idx, span in enumerate(row):
                    if (
                        isinstance(span, (list, tuple))
                        and len(span) == 2
                        and isinstance(span[0], int)
                        and isinstance(span[1], int)
                        and span[0] <= start
                        and end <= span[1]
                    ):
                        hits.append((r_idx + 1, c_idx + 1))
            if len(hits) == 1:
                return f'R{hits[0][0]}C{hits[0][1]}'
    return None


def _resolve_table_id(anchor: dict[str, Any], para: dict[str, Any] | None, kind: str, ref: str) -> str | None:
    if anchor.get('table_id'):
        return str(anchor['table_id']).strip() or None
    if isinstance(para, dict) and para.get('kind') == 'table':
        table = para.get('table') if isinstance(para.get('table'), dict) else {}
        if table.get('label'):
            return str(table['label']).strip()
        if table.get('number') not in (None, ''):
            return f"Table {table['number']}"
        return str(para.get('id') or '').strip() or None
    if kind == 'table' and ref:
        return ref
    return None


def _extract_anchor_record(
    raw: dict[str, Any],
    para_by_id: dict[str, dict[str, Any]],
    ref_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    kind = str(raw.get('kind') or '').strip()
    ref = str(raw.get('ref') or '').strip()
    pid_raw = raw.get('paragraph_id')
    paragraph_id: str | None = str(pid_raw).strip() if isinstance(pid_raw, str) and pid_raw.strip() else None
    if paragraph_id is None and ref and (kind in ('paragraph', 'span', 'cell') or ref in para_by_id):
        paragraph_id = ref

    para = para_by_id.get(paragraph_id) if paragraph_id else None
    locator = para.get('locator') if isinstance(para, dict) and isinstance(para.get('locator'), dict) else {}

    quote = ''
    if isinstance(raw.get('quote'), str) and raw['quote'].strip():
        quote = raw['quote'].strip()
    elif isinstance(raw.get('excerpt'), str) and raw['excerpt'].strip():
        quote = raw['excerpt'].strip()
    elif para is not None and isinstance(para.get('text'), str) and para['text'].strip():
        quote = _clean_single_line(para['text'], max_len=240)
    elif kind == 'reference' and ref in ref_by_id:
        ref_obj = ref_by_id[ref]
        parts = [str(ref_obj[k]).strip() for k in ('title', 'doi', 'excerpt') if ref_obj.get(k)]
        quote = ' | '.join(parts)

    context_quote = str(raw.get('context_quote') or '').strip()
    start = raw.get('start') if isinstance(raw.get('start'), int) else None
    end = raw.get('end') if isinstance(raw.get('end'), int) else None

    source_path_raw = raw.get('source_path') or locator.get('source_path')
    source_path = str(source_path_raw).strip() if isinstance(source_path_raw, str) and source_path_raw.strip() else None

    source_lines = _format_source_lines(
        raw.get('source_lines'),
        raw.get('source_line_start') if raw.get('source_line_start') is not None else locator.get('line_start'),
        raw.get('source_line_end') if raw.get('source_line_end') is not None else locator.get('line_end'),
    )

    page = raw.get('page') if isinstance(raw.get('page'), int) else (
        para.get('page') if isinstance(para, dict) and isinstance(para.get('page'), int) else None
    )

    table_id = _resolve_table_id(raw, para, kind, ref)
    cell = _format_cell(raw.get('cell'), para, start, end)

    label = str(raw.get('label') or '').strip()
    if not label:
        label_parts = []
        if paragraph_id:
            label_parts.append(f'§{paragraph_id}')
        elif ref:
            label_parts.append(ref)
        if table_id and table_id != paragraph_id and table_id != ref:
            label_parts.append(table_id)
        if cell:
            label_parts.append(cell)
        if source_path:
            label_parts.append(source_path)
        if source_lines:
            label_parts.append(f'L{source_lines}')
        elif page is not None:
            label_parts.append(f'p.{page}')
        label = ' · '.join(label_parts) or 'Evidence Anchor'

    return {
        'ref': ref or paragraph_id or table_id or '',
        'kind': kind or ('span' if quote and paragraph_id else ('table' if table_id else 'paragraph')),
        'label': label,
        'paragraph_id': paragraph_id,
        'quote': quote,
        'context_quote': context_quote,
        'start': start,
        'end': end,
        'source_path': source_path,
        'source_lines': source_lines,
        'page': page,
        'table_id': table_id,
        'cell': cell,
    }


def _anchor_location_text(cit: dict[str, Any], *, lang: str = 'zh') -> str:
    parts: list[str] = []
    if cit.get('paragraph_id'):
        parts.append(f"§{cit['paragraph_id']}")
    elif cit.get('ref'):
        parts.append(str(cit['ref']))
    if cit.get('table_id') and cit['table_id'] not in (cit.get('paragraph_id'), cit.get('ref')):
        parts.append(str(cit['table_id']))
    if cit.get('cell'):
        parts.append(f"Cell {cit['cell']}" if lang == 'en' else f"单元格 {cit['cell']}")
    if cit.get('source_path'):
        loc = str(cit['source_path'])
        if cit.get('source_lines'):
            loc += f":L{cit['source_lines']}"
        parts.append(loc)
    elif cit.get('source_lines'):
        parts.append(f"L{cit['source_lines']}")
    elif cit.get('page') is not None:
        parts.append(f"p.{cit['page']}" if lang == 'en' else f"第 {cit['page']} 页")
    return ' · '.join(parts) if parts else str(cit.get('label') or cit.get('id') or '')


def _normalize_diff_entry(
    raw: dict[str, Any],
    finding_titles: dict[str, str],
    finding_statuses: dict[str, str],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    finding_id = str(raw.get('finding_id') or raw.get('id') or raw.get('candidate_id') or '').strip()

    before_obj = raw.get('before')
    after_obj = raw.get('after')
    before_excerpt = (
        raw.get('before_excerpt')
        if raw.get('before_excerpt') is not None
        else (
            raw.get('old_text')
            if raw.get('old_text') is not None
            else (
                raw.get('target_quote')
                if raw.get('target_quote') is not None
                else (before_obj.get('text') if isinstance(before_obj, dict) else before_obj)
            )
        )
    )
    after_excerpt = (
        raw.get('after_excerpt')
        if raw.get('after_excerpt') is not None
        else (
            raw.get('new_text')
            if raw.get('new_text') is not None
            else (
                raw.get('replacement_text')
                if raw.get('replacement_text') is not None
                else (after_obj.get('text') if isinstance(after_obj, dict) else after_obj)
            )
        )
    )

    before_str = str(before_excerpt).strip() if before_excerpt is not None else ''
    after_str = str(after_excerpt).strip() if after_excerpt is not None else ''
    if not before_str and not after_str:
        return None

    status_transition = str(raw.get('status_transition') or '').strip()
    if not status_transition:
        b_st = raw.get('before_status') or raw.get('from_status')
        a_st = raw.get('after_status') or raw.get('to_status') or finding_statuses.get(finding_id)
        if b_st and a_st:
            status_transition = f'{b_st} -> {a_st}'
        elif a_st:
            status_transition = f'prior -> {a_st}'
        else:
            status_transition = 'recorded_change'

    location = str(
        raw.get('location')
        or (before_obj.get('location') if isinstance(before_obj, dict) else '')
        or (after_obj.get('location') if isinstance(after_obj, dict) else '')
        or raw.get('label')
        or ''
    ).strip()

    paragraph_id = raw.get('paragraph_id')
    if not paragraph_id and isinstance(after_obj, dict) and after_obj.get('kind') in ('paragraph', 'table'):
        paragraph_id = after_obj.get('ref')
    if not paragraph_id and isinstance(before_obj, dict) and before_obj.get('kind') in ('paragraph', 'table'):
        paragraph_id = before_obj.get('ref')
    paragraph_id = str(paragraph_id).strip() if isinstance(paragraph_id, str) and paragraph_id.strip() else None

    if not location and paragraph_id:
        location = f'§{paragraph_id}'

    title = str(raw.get('title') or finding_titles.get(finding_id) or raw.get('label') or finding_id).strip()
    return {
        'finding_id': finding_id or 'general',
        'title': title or finding_id or 'Revision Change',
        'status_transition': status_transition,
        'location': location,
        'paragraph_id': paragraph_id,
        'before_excerpt': before_str,
        'after_excerpt': after_str,
    }


def _extract_diffs_from_previous_review(
    previous_review: dict[str, Any],
    current_review: dict[str, Any],
    current_doc: dict[str, Any],
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    prev_doc = previous_review.get('input_snapshot') if isinstance(previous_review.get('input_snapshot'), dict) else {}
    prev_paras = {
        p['id']: p
        for p in (prev_doc.get('manuscript') or {}).get('paragraphs', [])
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    }
    curr_paras = {
        p['id']: p
        for p in (current_doc.get('manuscript') or {}).get('paragraphs', [])
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    }
    prev_findings = {
        f['id']: f
        for f in previous_review.get('findings', [])
        if isinstance(f, dict) and isinstance(f.get('id'), str)
    }
    curr_findings = {
        f['id']: f
        for f in current_review.get('findings', [])
        if isinstance(f, dict) and isinstance(f.get('id'), str)
    }

    for fid, prev_f in prev_findings.items():
        curr_f = curr_findings.get(fid)
        prev_st = _normalize_status(prev_f.get('status'))
        curr_st = _normalize_status(curr_f.get('status')) if curr_f else 'resolved'
        transition = f'{prev_st} -> {curr_st}'
        seen_pids: set[str] = set()
        for anchor in (prev_f.get('anchors') or []):
            if not isinstance(anchor, dict):
                continue
            pid = anchor.get('paragraph_id') or (anchor.get('ref') if anchor.get('kind') in ('paragraph', 'span') else None)
            if not isinstance(pid, str) or pid in seen_pids:
                continue
            seen_pids.add(pid)
            old_p = prev_paras.get(pid)
            new_p = curr_paras.get(pid)
            if old_p and new_p and old_p.get('text') != new_p.get('text'):
                diffs.append({
                    'finding_id': fid,
                    'title': str((curr_f or prev_f).get('title') or fid),
                    'status_transition': transition,
                    'location': f'§{pid}',
                    'paragraph_id': pid,
                    'before_excerpt': _clean_single_line(old_p.get('text', ''), max_len=280),
                    'after_excerpt': _clean_single_line(new_p.get('text', ''), max_len=280),
                })
    return diffs


def _extract_diff_items(
    review: dict[str, Any],
    doc: dict[str, Any],
    revision: dict[str, Any] | None,
    finding_titles: dict[str, str],
    finding_statuses: dict[str, str],
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []

    def _consume_list(entries: Any) -> None:
        if not isinstance(entries, list):
            return
        for entry in entries:
            norm = _normalize_diff_entry(entry, finding_titles, finding_statuses)
            if norm is not None:
                collected.append(norm)

    def _consume_source(src: Any) -> None:
        if not isinstance(src, dict):
            return
        # 1. Explicit diff_items / changes arrays
        _consume_list(src.get('diff_items'))
        _consume_list(src.get('changes'))

        # 2. Closure-evidence or compute_revision items
        items = src.get('items')
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                if 'before_excerpt' in item or 'after_excerpt' in item or 'before' in item or 'after' in item:
                    norm = _normalize_diff_entry(item, finding_titles, finding_statuses)
                    if norm is not None:
                        collected.append(norm)
                ev_rows = item.get('evidence')
                if isinstance(ev_rows, list):
                    fid = str(item.get('id') or item.get('finding_id') or item.get('candidate_id') or '').strip()
                    title = str(item.get('title') or finding_titles.get(fid) or fid).strip()
                    curr_status = finding_statuses.get(fid, 'resolved' if item.get('id') else str(item.get('status') or 'updated'))
                    for row in ev_rows:
                        if not isinstance(row, dict):
                            continue
                        # closure_evidence row shape
                        if isinstance(row.get('before'), dict) or isinstance(row.get('after'), dict):
                            if row.get('status') not in ('changed', 'updated', None) and row.get('before') == row.get('after'):
                                continue
                            norm = _normalize_diff_entry(
                                {
                                    'finding_id': fid,
                                    'title': title,
                                    'label': row.get('label'),
                                    'before': row.get('before'),
                                    'after': row.get('after'),
                                    'status_transition': f'prior -> {curr_status}',
                                },
                                finding_titles,
                                finding_statuses,
                            )
                            if norm is not None:
                                collected.append(norm)
                        # revision.compute_revision evidence mapping shape
                        elif isinstance(row.get('original'), dict):
                            orig = row['original']
                            matches = row.get('matches') or []
                            after_loc = (
                                f"§{matches[0]['paragraph_id']}"
                                if matches and isinstance(matches[0], dict) and matches[0].get('paragraph_id')
                                else str(row.get('status') or 'unmatched')
                            )
                            norm = _normalize_diff_entry(
                                {
                                    'finding_id': fid,
                                    'title': title,
                                    'paragraph_id': orig.get('paragraph_id'),
                                    'location': f"§{orig.get('paragraph_id', '')} -> {after_loc}",
                                    'before_excerpt': orig.get('quote', ''),
                                    'after_excerpt': f"[{row.get('status', 'changed')}] {after_loc}",
                                    'status_transition': f"evidence:{row.get('status', 'changed')}",
                                },
                                finding_titles,
                                finding_statuses,
                            )
                            if norm is not None:
                                collected.append(norm)

        # 3. Sealed history via build_closure_evidence if available
        history = src.get('history')
        if isinstance(history, list) and history:
            try:
                from prototype.closure_evidence import build_closure_evidence
                closure = build_closure_evidence(review, history)
                if closure.get('items'):
                    _consume_source({'items': closure['items']})
            except Exception:
                # Fallback to pairwise comparison against the immediately preceding review
                prev = history[-1] if isinstance(history[-1], dict) else None
                if prev is not None and prev is not review:
                    collected.extend(_extract_diffs_from_previous_review(prev, review, doc))

        # 4. Direct previous_review snapshot
        prev_review = src.get('previous_review')
        if isinstance(prev_review, dict):
            collected.extend(_extract_diffs_from_previous_review(prev_review, review, doc))

    if revision is not None:
        _consume_source(revision)
    if isinstance(review.get('revision_summary'), dict):
        _consume_source(review['revision_summary'])
    if isinstance(review.get('changes'), list):
        _consume_list(review['changes'])

    # Deterministic deduplication preserving first-seen order
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str, str, str]] = set()
    for d in collected:
        key = (
            d['finding_id'],
            d['paragraph_id'] or '',
            d['location'],
            d['before_excerpt'],
            d['after_excerpt'],
            d['status_transition'],
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(d)
    return deduped


def _honesty_notice(style: str) -> str:
    if style == 'academic_zh':
        return (
            '本审稿回复信草稿由 LunHeng 确定性引擎根据已记录的规则工单、原文逐字锚点与修订对照自动编排（模型调用 0 次）。'
            f'所有未闭环工单均明确标注 {PENDING_VERIFICATION_TAG}，绝不将未解决事项伪称为已解决；'
            '已通过定向复核的事项仅代表符合当前结构化规则检查，不构成对研究真实性、同行评审结论或稿件录用的任何保证。'
        )
    if style == 'academic_en':
        return (
            'This point-by-point response draft was deterministically compiled by LunHeng from recorded rule findings, '
            'verbatim source anchors, and structured revision diffs (0 LLM calls). Every unresolved finding is explicitly '
            f'marked {PENDING_VERIFICATION_TAG} and is never claimed to be resolved. Items marked resolved reflect only '
            'recorded deterministic re-checks and do not constitute acceptance, peer-review endorsement, or independent '
            'verification of experimental authenticity.'
        )
    return (
        'Deterministically compiled by LunHeng with 0 LLM calls. Unresolved items are strictly tagged '
        f'{PENDING_VERIFICATION_TAG} and never claimed resolved; passing deterministic checks never guarantees acceptance.'
    )


def _render_academic_zh(
    *,
    title: str,
    version: int,
    input_hash: str,
    chain_head: str,
    author_note: str,
    summary: dict[str, int],
    items: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    diff_items: list[dict[str, Any]],
    honesty_notice: str,
) -> str:
    lines: list[str] = [
        f'# 审稿意见逐条回复信（草稿）— 《{title}》',
        '',
        f'> **稿件版本**：v{version}'
        + (f' ｜ **材料 SHA-256**：`{input_hash[:16]}…`' if input_hash else '')
        + (f' ｜ **审计链头**：`{chain_head[:16]}…`' if chain_head else ''),
        f'> **核查汇总**：共 {summary["total"]} 项 ｜ 已通过定向复核 {summary["resolved"]} 项 ｜ '
        f'已确认待修订 {summary["confirmed"]} 项 ｜ 待核实补证 {summary["needs_verification"]} 项 ｜ '
        f'逐字锚点引用 {summary["anchors_count"]} 处',
        f'> **学术诚实声明**：{honesty_notice}',
        '',
        '尊敬的编辑与各位审稿专家：',
        '',
        '感谢您对本稿件的细致核查与建设性意见。以下依据本机记录的逐字原文锚点与修订对照，逐条汇报已完成的修订核查结果，并如实列明尚待作者进一步补充实证的未决事项。',
        '',
    ]

    if author_note:
        lines.extend([
            '## 作者总体修订说明（作者自述记录）',
            '',
            f'> {author_note}',
            '> *注：以上为作者填写的说明记录，不自动作为关闭规则工单或验证实验真实性的依据。*',
            '',
        ])

    if not items:
        lines.extend([
            '## 核查工单明细',
            '',
            '当前审查版本未记录任何待处理工单。请注意：零工单仅表示在当前显式结构化规则范围内未检出冲突，不代表全文已通过全部科学性验证，也不构成录用保证。',
            '',
        ])
    else:
        resolved_items = [x for x in items if x['status_bucket'] == 'resolved']
        confirmed_items = [x for x in items if x['status_bucket'] == 'confirmed']
        verify_items = [x for x in items if x['status_bucket'] == 'needs_verification']
        other_items = [x for x in items if x['status_bucket'] in ('dismissed', 'other')]

        if resolved_items:
            lines.extend(['## 一、已通过定向复核的修订事项', ''])
            for idx, item in enumerate(resolved_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '（无文本锚点）'
                role_label = ROLE_LABELS_ZH.get(item['role'], item['role'] or '规则审查')
                lines.append(f'### 1.{idx} `{item["finding_id"]}` — {item["title"]}')
                lines.append(f'- **审查角色**：{role_label} ｜ **状态**：已通过定向复核（仅限本条确定性规则）')
                lines.append(f'- **原文锚点**：{cits}')
                if item['detail']:
                    lines.append(f'- **原始问题记录**：{item["detail"]}')
                lines.append(
                    f'- **复核说明**：{item["resolution"] or "修订材料已通过同一结构化规则复核；不代表外部独立验证或录用保证。"}'
                )
                for d in item['diff_items']:
                    lines.extend([
                        f'- **修订对照**（{d["location"] or d["finding_id"]} · `{d["status_transition"]}`）：',
                        f'  - 修改前：`{d["before_excerpt"]}`',
                        f'  - 修改后：`{d["after_excerpt"]}`',
                    ])
                lines.append('')

        if confirmed_items:
            lines.extend([f'## 二、已确认待修订事项 {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(confirmed_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '（无文本锚点）'
                role_label = ROLE_LABELS_ZH.get(item['role'], item['role'] or '规则审查')
                sev = SEVERITY_LABELS_ZH.get(item['severity'], item['severity'] or '未标注')
                lines.append(f'### 2.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **审查角色**：{role_label} ｜ **严重度**：{sev} ｜ **当前状态**：已确认未关闭（尚未解决）')
                lines.append(f'- **原文锚点**：{cits}')
                if item['detail']:
                    lines.append(f'- **核查发现**：{item["detail"]}')
                if item['action']:
                    lines.append(f'- **建议修订动作**：{item["action"]}')
                for d in item['diff_items']:
                    lines.extend([
                        f'- **已记录变更片段**（{d["location"] or d["finding_id"]} · `{d["status_transition"]}`）：',
                        f'  - 修改前：`{d["before_excerpt"]}`',
                        f'  - 修改后：`{d["after_excerpt"]}`',
                    ])
                lines.append(f'- **作者回复占位**：{PENDING_VERIFICATION_TAG} 请作者在完成原稿/实验数据核对后，在此据实填写具体修改位置、数据依据与复算结果。')
                lines.append('')

        if verify_items:
            lines.extend([f'## 三、待核实与补充证据事项 {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(verify_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '（无文本锚点）'
                role_label = ROLE_LABELS_ZH.get(item['role'], item['role'] or '规则审查')
                lines.append(f'### 3.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **审查角色**：{role_label} ｜ **当前状态**：待核实（现有材料不足以自动关闭，不等同于已解决）')
                lines.append(f'- **原文锚点**：{cits}')
                if item['detail']:
                    lines.append(f'- **核查边界说明**：{item["detail"]}')
                if item['action']:
                    lines.append(f'- **待补证要求**：{item["action"]}')
                lines.append(f'- **作者补证占位**：{PENDING_VERIFICATION_TAG} 请作者核对原始文献、样本划分或语境限定并补充可复核依据。')
                lines.append('')

        if other_items:
            lines.extend([f'## 四、其余记录事项（已标注忽略 / 其他状态） {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(other_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '（无文本锚点）'
                lines.append(f'### 4.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **原始状态**：`{item["raw_status"] or "other"}`（未自动视作已解决）')
                lines.append(f'- **原文锚点**：{cits}')
                if item['detail']:
                    lines.append(f'- **说明**：{item["detail"]}')
                lines.append('')

    if diff_items:
        lines.extend([
            '## 修订前后对照汇总（Before → After）',
            '',
            '| 工单编号 | 状态变化 | 定位 | 修改前摘录 | 修改后摘录 |',
            '| --- | --- | --- | --- | --- |',
        ])
        for d in diff_items:
            b = d['before_excerpt'].replace('|', r'\|')
            a = d['after_excerpt'].replace('|', r'\|')
            loc = (d['location'] or '—').replace('|', r'\|')
            lines.append(f'| `{d["finding_id"]}` | `{d["status_transition"]}` | {loc} | {b} | {a} |')
        lines.append('')

    if anchors:
        lines.extend(['## 逐字证据锚点索引', ''])
        for cit in anchors:
            loc = _anchor_location_text(cit, lang='zh')
            quote_part = f' — “{cit["quote"]}”' if cit.get('quote') else ''
            lines.append(f'- **`[{cit["id"]}]`** {loc}{quote_part}')
        lines.append('')

    return '\n'.join(lines).rstrip() + '\n'


def _render_academic_en(
    *,
    title: str,
    version: int,
    input_hash: str,
    chain_head: str,
    author_note: str,
    summary: dict[str, int],
    items: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    diff_items: list[dict[str, Any]],
    honesty_notice: str,
) -> str:
    lines: list[str] = [
        f'# Point-by-Point Response to Review Findings — {title}',
        '',
        f'> **Revision**: v{version}'
        + (f' | **Input SHA-256**: `{input_hash[:16]}...`' if input_hash else '')
        + (f' | **Audit Chain Head**: `{chain_head[:16]}...`' if chain_head else ''),
        f'> **Audit Summary**: Total {summary["total"]} | Resolved (Targeted Re-check) {summary["resolved"]} | '
        f'Confirmed Open {summary["confirmed"]} | Needs Verification {summary["needs_verification"]} | '
        f'Verbatim Anchors {summary["anchors_count"]}',
        f'> **Epistemic Honesty Notice**: {honesty_notice}',
        '',
        'Dear Editor and Reviewers,',
        '',
        'Thank you for your careful review and constructive feedback. Below we provide a point-by-point response grounded strictly in verbatim manuscript anchors and recorded revision diffs. Resolved items reflect deterministic re-checks only; all remaining open or unverified items are explicitly flagged for author verification.',
        '',
    ]

    if author_note:
        lines.extend([
            '## Author General Note (Recorded Context)',
            '',
            f'> {author_note}',
            '> *Note: This author statement is recorded for transparency and does not automatically close rule findings or certify experimental authenticity.*',
            '',
        ])

    if not items:
        lines.extend([
            '## Recorded Findings',
            '',
            'No findings are recorded in the current review snapshot. Zero recorded findings indicate only that explicit deterministic checks did not trigger on the provided structured inputs; this does not certify scientific correctness or imply acceptance.',
            '',
        ])
    else:
        resolved_items = [x for x in items if x['status_bucket'] == 'resolved']
        confirmed_items = [x for x in items if x['status_bucket'] == 'confirmed']
        verify_items = [x for x in items if x['status_bucket'] == 'needs_verification']
        other_items = [x for x in items if x['status_bucket'] in ('dismissed', 'other')]

        if resolved_items:
            lines.extend(['## 1. Items Resolved in Targeted Re-Review', ''])
            for idx, item in enumerate(resolved_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '(no span anchor)'
                role_label = ROLE_LABELS_EN.get(item['role'], item['role'] or 'Deterministic Rule')
                lines.append(f'### 1.{idx} `{item["finding_id"]}` — {item["title"]}')
                lines.append(f'- **Auditor Role**: {role_label} | **Status**: Resolved (deterministic re-check passed; does not imply acceptance)')
                lines.append(f'- **Verbatim Anchors**: {cits}')
                if item['detail']:
                    lines.append(f'- **Original Finding**: {item["detail"]}')
                lines.append(
                    f'- **Resolution Basis**: {item["resolution"] or "The revised submission passed the same deterministic structured check; independent external verification remains outside rule scope."}'
                )
                for d in item['diff_items']:
                    lines.extend([
                        f'- **Revision Diff** ({d["location"] or d["finding_id"]} · `{d["status_transition"]}`):',
                        f'  - Before: `{d["before_excerpt"]}`',
                        f'  - After: `{d["after_excerpt"]}`',
                    ])
                lines.append('')

        if confirmed_items:
            lines.extend([f'## 2. Confirmed Open Issues — {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(confirmed_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '(no span anchor)'
                role_label = ROLE_LABELS_EN.get(item['role'], item['role'] or 'Deterministic Rule')
                sev = SEVERITY_LABELS_EN.get(item['severity'], item['severity'] or 'Unspecified')
                lines.append(f'### 2.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **Auditor Role**: {role_label} | **Severity**: {sev} | **Status**: Confirmed Open (NOT resolved)')
                lines.append(f'- **Verbatim Anchors**: {cits}')
                if item['detail']:
                    lines.append(f'- **Finding Detail**: {item["detail"]}')
                if item['action']:
                    lines.append(f'- **Recommended Revision**: {item["action"]}')
                for d in item['diff_items']:
                    lines.extend([
                        f'- **Recorded Partial Change** ({d["location"] or d["finding_id"]} · `{d["status_transition"]}`):',
                        f'  - Before: `{d["before_excerpt"]}`',
                        f'  - After: `{d["after_excerpt"]}`',
                    ])
                lines.append(f'- **Author Response Placeholder**: {PENDING_VERIFICATION_TAG} Please insert verified manuscript corrections, raw data reconciliation, and exact line/table references before submission.')
                lines.append('')

        if verify_items:
            lines.extend([f'## 3. Items Requiring Further Verification — {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(verify_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '(no span anchor)'
                role_label = ROLE_LABELS_EN.get(item['role'], item['role'] or 'Deterministic Rule')
                lines.append(f'### 3.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **Auditor Role**: {role_label} | **Status**: Needs Verification (NOT resolved)')
                lines.append(f'- **Verbatim Anchors**: {cits}')
                if item['detail']:
                    lines.append(f'- **Evidence Boundary**: {item["detail"]}')
                if item['action']:
                    lines.append(f'- **Action Required**: {item["action"]}')
                lines.append(f'- **Author Verification Placeholder**: {PENDING_VERIFICATION_TAG} Please supply full-text verification, split definitions, or qualifying context.')
                lines.append('')

        if other_items:
            lines.extend([f'## 4. Dismissed / Other Recorded Items — {PENDING_VERIFICATION_TAG}', ''])
            for idx, item in enumerate(other_items, 1):
                cits = ' '.join(f'`[{cid}]`' for cid in item['citation_ids']) or '(no span anchor)'
                lines.append(f'### 4.{idx} `{item["finding_id"]}` — {item["title"]} {PENDING_VERIFICATION_TAG}')
                lines.append(f'- **Recorded Status**: `{item["raw_status"] or "other"}` (kept transparent; not claimed resolved)')
                lines.append(f'- **Verbatim Anchors**: {cits}')
                if item['detail']:
                    lines.append(f'- **Detail**: {item["detail"]}')
                lines.append('')

    if diff_items:
        lines.extend([
            '## Before -> After Revision Summary',
            '',
            '| Finding ID | Status Transition | Location | Before Excerpt | After Excerpt |',
            '| --- | --- | --- | --- | --- |',
        ])
        for d in diff_items:
            b = d['before_excerpt'].replace('|', r'\|')
            a = d['after_excerpt'].replace('|', r'\|')
            loc = (d['location'] or '—').replace('|', r'\|')
            lines.append(f'| `{d["finding_id"]}` | `{d["status_transition"]}` | {loc} | {b} | {a} |')
        lines.append('')

    if anchors:
        lines.extend(['## Verbatim Evidence Anchor Index', ''])
        for cit in anchors:
            loc = _anchor_location_text(cit, lang='en')
            quote_part = f' — "{cit["quote"]}"' if cit.get('quote') else ''
            lines.append(f'- **`[{cit["id"]}]`** {loc}{quote_part}')
        lines.append('')

    return '\n'.join(lines).rstrip() + '\n'


def _render_latex(
    *,
    title: str,
    version: int,
    input_hash: str,
    chain_head: str,
    author_note: str,
    summary: dict[str, int],
    items: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    diff_items: list[dict[str, Any]],
    honesty_notice: str,
) -> str:
    e = _latex_escape
    lines: list[str] = [
        '% LunHeng Deterministic Point-by-Point Rebuttal Letter (0 LLM calls)',
        f'% Manuscript: {_clean_single_line(title)} (v{version})',
    ]
    if input_hash:
        lines.append(f'% Input SHA-256: {input_hash}')
    if chain_head:
        lines.append(f'% Audit Chain Head: {chain_head}')
    lines.extend([
        '',
        rf'\section*{{Point-by-Point Response Letter: {e(title)} (v{version})}}',
        '',
        r'\paragraph*{Summary Ledger}',
        (
            f'Total findings: {summary["total"]}; '
            f'Resolved (targeted re-check): {summary["resolved"]}; '
            f'Confirmed open: {summary["confirmed"]}; '
            f'Needs verification: {summary["needs_verification"]}; '
            f'Verbatim anchors: {summary["anchors_count"]}.'
        ),
        '',
        r'\paragraph*{Epistemic Honesty Notice}',
        e(honesty_notice),
        '',
    ])

    if author_note:
        lines.extend([
            r'\subsection*{Author General Statement (Recorded Context)}',
            r'\begin{quote}',
            e(author_note),
            r'\end{quote}',
            r'\noindent\textit{Note: Author statements are recorded transparently and do not automatically close deterministic checks.}',
            '',
        ])

    if not items:
        lines.extend([
            r'\subsection*{Recorded Findings}',
            r'\begin{quote}',
            r'No findings are recorded in the current review snapshot. Zero findings do not establish scientific correctness or guarantee acceptance.',
            r'\end{quote}',
            '',
        ])
    else:
        bucket_specs = [
            ('resolved', 'Resolved in Targeted Re-Review'),
            ('confirmed', f'Confirmed Open Issues {PENDING_VERIFICATION_TAG}'),
            ('needs_verification', f'Items Requiring Author Verification {PENDING_VERIFICATION_TAG}'),
            ('dismissed', f'Dismissed Items {PENDING_VERIFICATION_TAG}'),
            ('other', f'Other Recorded Items {PENDING_VERIFICATION_TAG}'),
        ]
        for bucket, heading in bucket_specs:
            bucket_items = [x for x in items if x['status_bucket'] == bucket]
            if not bucket_items:
                continue
            lines.append(rf'\subsection*{{{e(heading)}}}')
            lines.append('')
            for item in bucket_items:
                tag_suffix = '' if bucket == 'resolved' else f' {PENDING_VERIFICATION_TAG}'
                cits_tex = ', '.join(rf'\textbf{{[{e(cid)}]}}' for cid in item['citation_ids']) or 'None'
                lines.append(rf'\paragraph*{{{e(item["finding_id"])}: {e(item["title"])}{e(tag_suffix)}}}')
                lines.append(r'\begin{quote}')
                if item['detail']:
                    lines.append(e(item['detail']))
                else:
                    lines.append(e(item['title']))
                lines.append(r'\end{quote}')
                lines.append(r'\begin{itemize}')
                if bucket == 'resolved':
                    lines.append(r'  \item \textbf{Status:} Resolved in deterministic targeted re-review (does not guarantee acceptance).')
                    if item['resolution']:
                        lines.append(rf'  \item \textbf{{Resolution Basis:}} {e(item["resolution"])}')
                else:
                    lines.append(rf'  \item \textbf{{Status:}} {e(item["raw_status"] or bucket)} --- \textbf{{{e(PENDING_VERIFICATION_TAG)}}} (not resolved).')
                lines.append(rf'  \item \textbf{{Verbatim Anchors:}} {cits_tex}')
                if item['action']:
                    lines.append(rf'  \item \textbf{{Action / Guidance:}} {e(item["action"])}')
                for d in item['diff_items']:
                    lines.append(
                        rf'  \item \textbf{{Revision Diff}} ({e(d["location"] or d["finding_id"])}, '
                        rf'\texttt{{{e(d["status_transition"])}}}): '
                        rf'Before: \texttt{{{e(d["before_excerpt"])}}} $\rightarrow$ '
                        rf'After: \texttt{{{e(d["after_excerpt"])}}}.'
                    )
                lines.append(r'\end{itemize}')
                lines.append('')

    if diff_items:
        lines.extend([r'\subsection*{Revision Diff Overview (Before $\rightarrow$ After)}', r'\begin{itemize}'])
        for d in diff_items:
            lines.append(
                rf'  \item \texttt{{{e(d["finding_id"])}}} (\texttt{{{e(d["status_transition"])}}}, '
                rf'{e(d["location"] or "manuscript")}): '
                rf'\texttt{{{e(d["before_excerpt"])}}} $\rightarrow$ \texttt{{{e(d["after_excerpt"])}}}'
            )
        lines.extend([r'\end{itemize}', ''])

    if anchors:
        lines.extend([r'\subsection*{Verbatim Evidence Anchor Index}', r'\begin{itemize}'])
        for cit in anchors:
            loc = _anchor_location_text(cit, lang='en')
            lines.append(rf'  \item \textbf{{[{e(cit["id"])}]}} {e(loc)}')
            if cit.get('quote'):
                lines.extend([r'  \begin{quote}', e(cit['quote']), r'  \end{quote}'])
        lines.extend([r'\end{itemize}', ''])

    return '\n'.join(lines).rstrip() + '\n'


def compose_rebuttal_letter(
    review: dict,
    document: dict | None = None,
    *,
    revision: dict | None = None,
    author_note: str = '',
    style: str = 'academic_zh',
) -> dict[str, Any]:
    """Deterministically compose a point-by-point rebuttal letter with verbatim anchors and diffs."""
    if not isinstance(review, dict):
        raise ValueError('review 必须为 JSON 对象（dict）')
    if document is not None and not isinstance(document, dict):
        raise ValueError('document 必须为 JSON 对象（dict）或 None')
    if revision is not None and not isinstance(revision, dict):
        raise ValueError('revision 必须为 JSON 对象（dict）或 None')
    if author_note is None:
        author_note = ''
    if not isinstance(author_note, str):
        raise ValueError('author_note 必须为字符串')
    if style not in SUPPORTED_STYLES:
        raise ValueError(f'不支持的回复信样式：{style!r}；可选值为 {", ".join(SUPPORTED_STYLES)}')

    doc = document if isinstance(document, dict) else (
        review.get('input_snapshot') if isinstance(review.get('input_snapshot'), dict) else {}
    )
    manuscript = doc.get('manuscript') if isinstance(doc.get('manuscript'), dict) else {}
    title = str(manuscript.get('title') or review.get('title') or 'Untitled Manuscript').strip() or 'Untitled Manuscript'
    version = review.get('version') if isinstance(review.get('version'), int) and review.get('version') >= 1 else 1
    input_hash = str(review.get('input_hash') or '').strip()
    integrity = review.get('integrity') if isinstance(review.get('integrity'), dict) else {}
    chain_head = str(integrity.get('chain_head') or '').strip()

    note_clean = author_note.strip()
    if not note_clean and isinstance(review.get('rebuttal'), dict):
        recorded_resp = review['rebuttal'].get('response')
        if isinstance(recorded_resp, str) and recorded_resp.strip():
            note_clean = recorded_resp.strip()

    para_by_id: dict[str, dict[str, Any]] = {
        p['id']: p
        for p in (manuscript.get('paragraphs') or [])
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    }
    ref_by_id: dict[str, dict[str, Any]] = {
        r['id']: r
        for r in (doc.get('references') or [])
        if isinstance(r, dict) and isinstance(r.get('id'), str)
    }

    raw_findings = review.get('findings')
    findings_list = [f for f in raw_findings if isinstance(f, dict)] if isinstance(raw_findings, list) else []

    finding_titles: dict[str, str] = {}
    finding_statuses: dict[str, str] = {}
    for f in findings_list:
        fid = str(f.get('id') or '').strip()
        if fid:
            finding_titles[fid] = str(f.get('title') or fid).strip()
            finding_statuses[fid] = _normalize_status(f.get('status'))

    diff_items = _extract_diff_items(review, doc, revision, finding_titles, finding_statuses)
    diffs_by_finding: dict[str, list[dict[str, Any]]] = {}
    for d in diff_items:
        diffs_by_finding.setdefault(d['finding_id'], []).append(d)

    anchors_registry: list[dict[str, Any]] = []
    anchor_key_to_id: dict[tuple[str, ...], str] = {}
    anchor_by_id: dict[str, dict[str, Any]] = {}

    def _register_anchor(rec: dict[str, Any]) -> dict[str, Any]:
        key = (
            rec.get('paragraph_id') or '',
            rec.get('quote') or '',
            rec.get('source_path') or '',
            rec.get('source_lines') or '',
            rec.get('table_id') or '',
            rec.get('cell') or '',
            rec.get('ref') or '',
            rec.get('kind') or '',
        )
        existing_id = anchor_key_to_id.get(key)
        if existing_id is not None:
            return anchor_by_id[existing_id]
        eid = f'E{len(anchors_registry) + 1}'
        entry = {'id': eid, **rec}
        anchors_registry.append(entry)
        anchor_key_to_id[key] = eid
        anchor_by_id[eid] = entry
        return entry

    items: list[dict[str, Any]] = []
    counts = {'resolved': 0, 'confirmed': 0, 'needs_verification': 0, 'dismissed': 0, 'other': 0}

    for idx, f in enumerate(findings_list, 1):
        fid = str(f.get('id') or f'finding.{idx}').strip()
        raw_status = str(f.get('status') or '').strip()
        bucket = _normalize_status(raw_status)
        counts[bucket] += 1

        raw_anchors = f.get('anchors') if isinstance(f.get('anchors'), list) else []
        if not raw_anchors and (f.get('paragraph_id') or f.get('quote') or f.get('table_id')):
            raw_anchors = [{
                'paragraph_id': f.get('paragraph_id'),
                'quote': f.get('quote'),
                'source_path': f.get('source_path'),
                'source_lines': f.get('source_lines'),
                'table_id': f.get('table_id'),
                'cell': f.get('cell'),
            }]

        item_citations: list[dict[str, Any]] = []
        seen_eids: set[str] = set()
        for raw_a in raw_anchors:
            if not isinstance(raw_a, dict):
                continue
            extracted = _extract_anchor_record(raw_a, para_by_id, ref_by_id)
            registered = _register_anchor(extracted)
            if registered['id'] not in seen_eids:
                seen_eids.add(registered['id'])
                item_citations.append(registered)

        role = str(f.get('role') or (fid.split('.')[0] if '.' in fid else '')).strip()
        items.append({
            'finding_id': fid,
            'role': role,
            'raw_status': raw_status or bucket,
            'status_bucket': bucket,
            'severity': str(f.get('severity') or '').strip(),
            'title': str(f.get('title') or fid).strip(),
            'detail': str(f.get('detail') or f.get('reason') or '').strip(),
            'action': str(f.get('action') or f.get('suggested_action') or '').strip(),
            'resolution': str(f.get('resolution') or '').strip() if bucket == 'resolved' else '',
            'verification_label': '' if bucket == 'resolved' else PENDING_VERIFICATION_TAG,
            'citation_ids': [c['id'] for c in item_citations],
            'citations': item_citations,
            'diff_items': diffs_by_finding.get(fid, []),
        })

    summary = {
        'total': len(items),
        'resolved': counts['resolved'],
        'confirmed': counts['confirmed'],
        'needs_verification': counts['needs_verification'],
        'dismissed': counts['dismissed'],
        'other': counts['other'],
        'anchors_count': len(anchors_registry),
    }

    honesty_notice = _honesty_notice(style)
    slug = _safe_slug(title)

    if style == 'academic_zh':
        filename = f'LunHeng-Rebuttal-{slug}-v{version}-zh.md'
        mime_type = 'text/markdown; charset=utf-8'
        content = _render_academic_zh(
            title=title,
            version=version,
            input_hash=input_hash,
            chain_head=chain_head,
            author_note=note_clean,
            summary=summary,
            items=items,
            anchors=anchors_registry,
            diff_items=diff_items,
            honesty_notice=honesty_notice,
        )
    elif style == 'academic_en':
        filename = f'LunHeng-Rebuttal-{slug}-v{version}-en.md'
        mime_type = 'text/markdown; charset=utf-8'
        content = _render_academic_en(
            title=title,
            version=version,
            input_hash=input_hash,
            chain_head=chain_head,
            author_note=note_clean,
            summary=summary,
            items=items,
            anchors=anchors_registry,
            diff_items=diff_items,
            honesty_notice=honesty_notice,
        )
    else:
        filename = f'LunHeng-Rebuttal-{slug}-v{version}.tex'
        mime_type = 'application/x-tex; charset=utf-8'
        content = _render_latex(
            title=title,
            version=version,
            input_hash=input_hash,
            chain_head=chain_head,
            author_note=note_clean,
            summary=summary,
            items=items,
            anchors=anchors_registry,
            diff_items=diff_items,
            honesty_notice=honesty_notice,
        )

    return {
        'ok': True,
        'style': style,
        'filename': filename,
        'mime_type': mime_type,
        'summary': summary,
        'content': content,
        'items': items,
        'anchors': anchors_registry,
        'diff_items': diff_items,
        'honesty_notice': honesty_notice,
    }
