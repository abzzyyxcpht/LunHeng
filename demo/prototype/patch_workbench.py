# Copyright (c) 2026 LunHeng. Apache-2.0.
"""In-Memory Sandbox Patch Workbench & Deterministic Recheck Engine.

Applies verbatim paragraph or table-cell edits to an in-memory deep copy of a
manuscript document, re-executes the real deterministic rule engine
(`prototype.engine.review`), computes exact before/after finding deltas
(closed, persisted, and newly introduced regressions), and produces a real
`difflib.unified_diff` patch.

Strict academic honesty guarantees:
- Zero LLM calls, zero network calls, zero mutation of input documents.
- `sandbox_only: True` and `original_workspace_mutated: False` are always set.
- Never closes official tickets automatically; authors must apply the exported
  patch to their manuscript project and re-upload a revision for formal review.
"""
from __future__ import annotations

import copy
import difflib
import re
from typing import Any

from .engine import digest, review as run_deterministic_review, validate_input
from .tables import TABLE_KIND, validate_table

HONESTY_NOTICE = (
    '本结果为内存沙盒试修预演（0 模型调用），不会自动关闭正式工单；'
    '请将补丁落盘至原稿工程并上传修订版完成正式复核。'
)

MAX_EDITS = 50
OPEN_STATUSES = frozenset(('confirmed', 'unverified', 'needs_verification'))
SEVERITY_RANK = {'high': 0, 'medium': 1, 'low': 2}
STATUS_RANK = {'confirmed': 0, 'unverified': 1, 'needs_verification': 1, 'resolved': 2}


def _normalize_status(raw_status: Any) -> str:
    status = str(raw_status or '').strip().lower()
    if status == 'confirmed':
        return 'confirmed'
    if status in ('unverified', 'needs_verification'):
        return 'needs_verification'
    if status == 'resolved':
        return 'resolved'
    return status or 'other'


def _is_open_finding(finding: dict[str, Any]) -> bool:
    return str(finding.get('status') or '').strip().lower() in OPEN_STATUSES


def _count_findings(findings: list[dict[str, Any]]) -> dict[str, int]:
    confirmed = sum(1 for f in findings if _normalize_status(f.get('status')) == 'confirmed')
    needs_verification = sum(1 for f in findings if _normalize_status(f.get('status')) == 'needs_verification')
    resolved = sum(1 for f in findings if _normalize_status(f.get('status')) == 'resolved')
    open_total = confirmed + needs_verification
    return {
        'confirmed': confirmed,
        'needs_verification': needs_verification,
        'unverified': needs_verification,
        'resolved': resolved,
        'total': open_total,
    }


def _safe_slug(title: Any) -> str:
    raw = str(title or 'manuscript')
    slug = re.sub(r'[^a-zA-Z0-9\u4e00-\u9fa5_-]+', '_', raw).strip('_')
    return (slug[:36] or 'manuscript')


def _paragraph_source_meta(para: dict[str, Any], *, row: int | None = None, col: int | None = None) -> dict[str, Any]:
    locator = para.get('locator') if isinstance(para.get('locator'), dict) else {}
    source_path = locator.get('source_path')
    line_start = locator.get('line_start')
    line_end = locator.get('line_end')

    if row is not None and col is not None and para.get('kind') == TABLE_KIND:
        table = para.get('table') if isinstance(para.get('table'), dict) else {}
        source_cells = table.get('source_cells')
        if (
            isinstance(source_cells, list)
            and 0 <= row < len(source_cells)
            and isinstance(source_cells[row], list)
            and 0 <= col < len(source_cells[row])
            and isinstance(source_cells[row][col], dict)
        ):
            origin = source_cells[row][col]
            source_path = origin.get('source_path') or source_path
            line_start = origin.get('line_start', line_start)
            line_end = origin.get('line_end', line_end)

    return {
        'source_path': source_path if isinstance(source_path, str) and source_path.strip() else None,
        'source_line_start': line_start if type(line_start) is int else None,
        'source_line_end': line_end if type(line_end) is int else None,
    }


def _find_table_paragraph(paragraphs: list[dict[str, Any]], table_id: str) -> dict[str, Any]:
    tables = [p for p in paragraphs if p.get('kind') == TABLE_KIND and isinstance(p.get('table'), dict)]
    if not tables:
        raise ValueError(f'当前稿件中没有可编辑的结构化表格（目标：{table_id}）')

    # 1. Exact paragraph id match
    for para in tables:
        if para.get('id') == table_id:
            return para

    # 2. Exact LaTeX/document table label match
    label_hits = [p for p in tables if p['table'].get('label') == table_id]
    if len(label_hits) == 1:
        return label_hits[0]
    if len(label_hits) > 1:
        raise ValueError(f'表格标签 {table_id!r} 匹配多张表格，请指定精确段落 ID')

    # 3. Number / shorthand match ("T1", "Table 1", "表 1", "1")
    norm = table_id.strip().lower()
    alias_hits: list[dict[str, Any]] = []
    for para in tables:
        num = str(para['table'].get('number') or '').strip().lower()
        if not num:
            continue
        aliases = {num, f't{num}', f'table {num}', f'table{num}', f'表 {num}', f'表{num}'}
        if norm in aliases:
            alias_hits.append(para)

    if len(alias_hits) == 1:
        return alias_hits[0]
    if len(alias_hits) > 1:
        raise ValueError(f'表格标识 {table_id!r} 匹配多张表格，请使用精确段落 ID（如 {alias_hits[0]["id"]}）')
    raise ValueError(f'未找到目标表格：{table_id}')


def _find_occurrence(text: str, needle: str, *, occurrence: int | None = None,
                     start: int | None = None, end: int | None = None) -> int:
    if type(start) is int and type(end) is int and 0 <= start <= end <= len(text):
        if text[start:end] == needle:
            return start

    if occurrence is not None:
        if type(occurrence) is not int or occurrence < 1:
            raise ValueError('occurrence 必须为大于等于 1 的整数')
        pos = -1
        search_from = 0
        for _ in range(occurrence):
            pos = text.find(needle, search_from)
            if pos < 0:
                return -1
            search_from = pos + len(needle)
        return pos

    return text.find(needle)


def _apply_paragraph_edit(para: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    pid = para['id']
    target_quote = edit.get('target_quote')
    if not isinstance(target_quote, str) or not target_quote:
        raise ValueError(f'段落 {pid} 编辑缺少非空字符串 target_quote')

    replacement_text = edit.get('replacement_text')
    if not isinstance(replacement_text, str):
        raise ValueError(f'段落 {pid} 编辑的 replacement_text 必须为字符串')

    before_text = para['text']
    idx = _find_occurrence(
        before_text,
        target_quote,
        occurrence=edit.get('occurrence'),
        start=edit.get('start'),
        end=edit.get('end'),
    )
    if idx < 0:
        raise ValueError(f'段落 {pid} 中未找到逐字目标片段：{target_quote!r}')

    end_idx = idx + len(target_quote)
    after_text = before_text[:idx] + replacement_text + before_text[end_idx:]

    if para.get('kind') == TABLE_KIND and isinstance(para.get('table'), dict):
        delta = len(replacement_text) - len(target_quote)
        new_cells: list[list[list[int]]] = []
        for row in para['table']['cells']:
            new_row: list[list[int]] = []
            for a, b in row:
                if b <= idx:
                    new_row.append([a, b])
                elif a >= end_idx:
                    new_row.append([a + delta, b + delta])
                elif a <= idx and end_idx <= b:
                    if '\n' in replacement_text or '\r' in replacement_text:
                        raise ValueError(f'表格段落 {pid} 的单元格替换文本不能包含换行符')
                    new_row.append([a, b + delta])
                else:
                    raise ValueError(f'段落 {pid} 为结构化表格，替换范围跨越了单元格边界，请改用 table_cell 编辑')
            new_cells.append(new_row)
        para['text'] = after_text
        para['table']['cells'] = new_cells
        validate_table(para)
    else:
        para['text'] = after_text

    meta = _paragraph_source_meta(para)
    return {
        'target_type': 'paragraph',
        'paragraph_id': pid,
        'table_id': para['id'] if para.get('kind') == TABLE_KIND else None,
        'row': None,
        'col': None,
        'target_quote': target_quote,
        'replacement_text': replacement_text,
        'match_start': idx,
        'match_end': end_idx,
        'before_text': before_text,
        'after_text': after_text,
        **meta,
    }


def _apply_table_cell_edit(paragraphs: list[dict[str, Any]], edit: dict[str, Any]) -> dict[str, Any]:
    table_id = edit.get('table_id') or edit.get('paragraph_id')
    if not isinstance(table_id, str) or not table_id.strip():
        raise ValueError('table_cell 编辑必须提供非空字符串 table_id')

    row = edit.get('row')
    col = edit.get('col')
    if type(row) is not int or type(col) is not int:
        raise ValueError('table_cell 编辑的 row 与 col 必须为非负整数')

    replacement_text = edit.get('replacement_text')
    if not isinstance(replacement_text, str):
        raise ValueError('table_cell 编辑的 replacement_text 必须为字符串')
    if '\n' in replacement_text or '\r' in replacement_text:
        raise ValueError('table_cell 编辑的 replacement_text 不能包含换行符')

    para = _find_table_paragraph(paragraphs, table_id.strip())
    table = para['table']
    cells = table['cells']
    if not (0 <= row < len(cells)):
        raise ValueError(f'表格 {para["id"]} 的行号 row={row} 越界（共 {len(cells)} 行）')
    if not (0 <= col < len(cells[row])):
        raise ValueError(f'表格 {para["id"]} 的列号 col={col} 越界（共 {len(cells[row])} 列）')

    before_text = para['text']
    cell_start, cell_end = cells[row][col]
    current_cell = before_text[cell_start:cell_end]

    target_quote = edit.get('target_quote')
    if target_quote is not None and target_quote != '':
        if not isinstance(target_quote, str):
            raise ValueError('table_cell 编辑的 target_quote 必须为字符串')
        if target_quote not in current_cell:
            raise ValueError(
                f'表格 {para["id"]} 第 {row} 行第 {col} 列（当前值 {current_cell!r}）中未找到逐字目标片段：{target_quote!r}'
            )
        new_cell = current_cell.replace(target_quote, replacement_text, 1)
        effective_quote = target_quote
    else:
        new_cell = replacement_text
        effective_quote = current_cell

    after_text = before_text[:cell_start] + new_cell + before_text[cell_end:]
    delta = len(new_cell) - (cell_end - cell_start)

    new_cells: list[list[list[int]]] = []
    for r_cells in cells:
        new_row: list[list[int]] = []
        for a, b in r_cells:
            if a == cell_start and b == cell_end:
                new_row.append([cell_start, cell_start + len(new_cell)])
            elif b <= cell_start:
                new_row.append([a, b])
            elif a >= cell_end:
                new_row.append([a + delta, b + delta])
            else:
                raise ValueError(f'表格 {para["id"]} 存在重叠单元格区间，无法安全替换')
        new_cells.append(new_row)

    para['text'] = after_text
    table['cells'] = new_cells
    validate_table(para)

    meta = _paragraph_source_meta(para, row=row, col=col)
    return {
        'target_type': 'table_cell',
        'paragraph_id': para['id'],
        'table_id': table_id.strip(),
        'row': row,
        'col': col,
        'target_quote': effective_quote,
        'replacement_text': replacement_text,
        'cell_before': current_cell,
        'cell_after': new_cell,
        'match_start': cell_start,
        'match_end': cell_end,
        'before_text': before_text,
        'after_text': after_text,
        **meta,
    }


def _build_split_rows(before_text: str, after_text: str) -> list[dict[str, Any]]:
    before_lines = before_text.splitlines() or ['']
    after_lines = after_text.splitlines() or ['']
    matcher = difflib.SequenceMatcher(None, before_lines, after_lines)
    rows: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            for offset in range(i2 - i1):
                rows.append({
                    'type': 'context',
                    'before_line': i1 + offset + 1,
                    'after_line': j1 + offset + 1,
                    'before_text': before_lines[i1 + offset],
                    'after_text': after_lines[j1 + offset],
                })
        elif tag == 'replace':
            span = max(i2 - i1, j2 - j1)
            for offset in range(span):
                b_idx = i1 + offset if i1 + offset < i2 else None
                a_idx = j1 + offset if j1 + offset < j2 else None
                rows.append({
                    'type': 'replace' if b_idx is not None and a_idx is not None else ('del' if b_idx is not None else 'add'),
                    'before_line': b_idx + 1 if b_idx is not None else None,
                    'after_line': a_idx + 1 if a_idx is not None else None,
                    'before_text': before_lines[b_idx] if b_idx is not None else '',
                    'after_text': after_lines[a_idx] if a_idx is not None else '',
                })
        elif tag == 'delete':
            for b_idx in range(i1, i2):
                rows.append({
                    'type': 'del',
                    'before_line': b_idx + 1,
                    'after_line': None,
                    'before_text': before_lines[b_idx],
                    'after_text': '',
                })
        elif tag == 'insert':
            for a_idx in range(j1, j2):
                rows.append({
                    'type': 'add',
                    'before_line': None,
                    'after_line': a_idx + 1,
                    'before_text': '',
                    'after_text': after_lines[a_idx],
                })
    return rows


def _build_paragraph_diff_block(
    para_before: dict[str, Any],
    para_after: dict[str, Any],
    *,
    meta_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pid = para_after['id']
    meta = meta_override or _paragraph_source_meta(para_after)
    source_path = meta.get('source_path')
    line_start = meta.get('source_line_start')
    line_end = meta.get('source_line_end')

    file_label = source_path or f'manuscript/{pid}.txt'
    line_note = ''
    if line_start is not None:
        line_note = f':L{line_start}-{line_end}' if line_end is not None and line_end != line_start else f':L{line_start}'

    before_text = para_before['text']
    after_text = para_after['text']
    diff_lines = list(difflib.unified_diff(
        before_text.splitlines(),
        after_text.splitlines(),
        fromfile=f'a/{file_label}',
        tofile=f'b/{file_label}',
        fromfiledate=f'paragraph:{pid}{line_note}',
        tofiledate=f'paragraph:{pid}{line_note} (sandbox)',
        n=3,
        lineterm='',
    ))
    unified = ('\n'.join(diff_lines) + '\n') if diff_lines else ''

    return {
        'paragraph_id': pid,
        'source_path': source_path,
        'source_line_start': line_start,
        'source_line_end': line_end,
        'display_location': f'{file_label}{line_note}',
        'before_text': before_text,
        'after_text': after_text,
        'unified_diff': unified,
        'split_rows': _build_split_rows(before_text, after_text),
    }


def _finding_summary_entry(
    finding: dict[str, Any],
    *,
    status_before: str | None,
    status_after: str | None,
) -> dict[str, Any]:
    return {
        'id': finding.get('id'),
        'role': finding.get('role'),
        'severity': finding.get('severity'),
        'title': finding.get('title'),
        'detail': finding.get('detail'),
        'status_before': status_before,
        'status_after': status_after,
        'anchors': copy.deepcopy(finding.get('anchors') or []),
    }


def run_sandbox_patch_recheck(
    document: dict[str, Any],
    edits: list[dict[str, Any]],
    *,
    baseline_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply verbatim edits to an in-memory copy of `document` and re-run deterministic review.

    Never mutates `document`, `edits`, or `baseline_review`.
    Raises `ValueError` when inputs or edit targets are invalid or not found verbatim.
    """
    validate_input(document)
    if not isinstance(edits, list) or not edits:
        raise ValueError('edits 必须为非空数组，至少包含一条试修指令')
    if len(edits) > MAX_EDITS:
        raise ValueError(f'单次沙盒试修最多支持 {MAX_EDITS} 条编辑')

    if baseline_review is not None:
        if not isinstance(baseline_review, dict) or not isinstance(baseline_review.get('findings'), list):
            raise ValueError('baseline_review 必须为包含 findings 数组的审查结果对象')
        base_review = copy.deepcopy(baseline_review)
    else:
        base_review = run_deterministic_review(copy.deepcopy(document))

    sha256_before = digest(document)
    patched = copy.deepcopy(document)
    orig_paras = {p['id']: p for p in document['manuscript'].get('paragraphs', [])}
    patched_paras_list = patched['manuscript'].get('paragraphs', [])
    patched_paras = {p['id']: p for p in patched_paras_list}

    applied_edits: list[dict[str, Any]] = []
    touched_pids: list[str] = []
    touched_meta: dict[str, dict[str, Any]] = {}

    for index, raw_edit in enumerate(edits):
        if not isinstance(raw_edit, dict):
            raise ValueError(f'第 {index + 1} 条编辑必须为 JSON 对象')
        target_type = raw_edit.get('target_type')
        if target_type is None:
            target_type = 'table_cell' if ('table_id' in raw_edit and 'row' in raw_edit and 'col' in raw_edit) else 'paragraph'
        if target_type not in ('paragraph', 'table_cell'):
            raise ValueError(f'不支持的 target_type：{target_type!r}（仅支持 paragraph 或 table_cell）')

        if target_type == 'paragraph':
            pid = raw_edit.get('paragraph_id')
            if not isinstance(pid, str) or not pid.strip():
                raise ValueError(f'第 {index + 1} 条 paragraph 编辑缺少非空 paragraph_id')
            para = patched_paras.get(pid.strip())
            if para is None:
                raise ValueError(f'未找到目标段落：{pid}')
            record = _apply_paragraph_edit(para, raw_edit)
        else:
            record = _apply_table_cell_edit(patched_paras_list, raw_edit)

        record['index'] = index
        applied_edits.append(record)
        pid_key = record['paragraph_id']
        if pid_key not in touched_pids:
            touched_pids.append(pid_key)
        touched_meta[pid_key] = {
            'source_path': record.get('source_path'),
            'source_line_start': record.get('source_line_start'),
            'source_line_end': record.get('source_line_end'),
        }

    validate_input(patched)
    sha256_after = digest(patched)
    patched_review = run_deterministic_review(copy.deepcopy(patched))

    base_findings = list(base_review.get('findings') or [])
    patched_findings = list(patched_review.get('findings') or [])

    base_open = {f['id']: f for f in base_findings if isinstance(f, dict) and f.get('id') and _is_open_finding(f)}
    patched_open = {f['id']: f for f in patched_findings if isinstance(f, dict) and f.get('id') and _is_open_finding(f)}

    closed_findings: list[dict[str, Any]] = []
    for fid, old_f in base_open.items():
        if fid not in patched_open:
            closed_findings.append(_finding_summary_entry(
                old_f,
                status_before=_normalize_status(old_f.get('status')),
                status_after='resolved',
            ))

    persisted_findings: list[dict[str, Any]] = []
    for fid, cur_f in patched_open.items():
        if fid in base_open:
            st_before = _normalize_status(base_open[fid].get('status'))
            st_after = _normalize_status(cur_f.get('status'))
            entry = _finding_summary_entry(cur_f, status_before=st_before, status_after=st_after)
            entry['status_changed'] = st_before != st_after
            persisted_findings.append(entry)

    new_findings: list[dict[str, Any]] = []
    for fid, cur_f in patched_open.items():
        if fid not in base_open:
            new_findings.append(_finding_summary_entry(
                cur_f,
                status_before=None,
                status_after=_normalize_status(cur_f.get('status')),
            ))

    counts_before = _count_findings(base_findings)
    counts_after = _count_findings(patched_findings)

    diff_blocks: list[dict[str, Any]] = []
    patch_chunks: list[str] = []
    for pid in touched_pids:
        block = _build_paragraph_diff_block(
            orig_paras[pid],
            patched_paras[pid],
            meta_override=touched_meta.get(pid),
        )
        diff_blocks.append(block)
        if block['unified_diff']:
            patch_chunks.append(block['unified_diff'])

    unified_patch = '\n'.join(chunk.rstrip('\n') for chunk in patch_chunks)
    if unified_patch:
        unified_patch += '\n'

    title_slug = _safe_slug(document.get('manuscript', {}).get('title'))
    return {
        'ok': True,
        'sandbox_only': True,
        'original_workspace_mutated': False,
        'llm_called': False,
        'engine_mode': 'offline-rules',
        'honesty_notice': HONESTY_NOTICE,
        'changed': sha256_before != sha256_after,
        'sha256_before': sha256_before,
        'sha256_after': sha256_after,
        'counts_before': counts_before,
        'counts_after': counts_after,
        'delta': {
            'confirmed': counts_after['confirmed'] - counts_before['confirmed'],
            'needs_verification': counts_after['needs_verification'] - counts_before['needs_verification'],
            'total': counts_after['total'] - counts_before['total'],
            'closed': len(closed_findings),
            'persisted': len(persisted_findings),
            'new': len(new_findings),
        },
        'closed_findings': closed_findings,
        'persisted_findings': persisted_findings,
        'new_findings': new_findings,
        'applied_edits': applied_edits,
        'diff_blocks': diff_blocks,
        'unified_patch': unified_patch,
        'patch_filename': f'LunHeng-Sandbox-Patch-{title_slug}.patch',
        'baseline_summary': base_review.get('summary') or {},
        'patched_summary': patched_review.get('summary') or {},
    }


def _locate_table_cell_for_span(para: dict[str, Any], start: Any, end: Any) -> tuple[int, int] | None:
    if para.get('kind') != TABLE_KIND or not isinstance(para.get('table'), dict):
        return None
    if type(start) is not int or type(end) is not int or start > end:
        return None
    cells = para['table'].get('cells')
    if not isinstance(cells, list):
        return None
    for r_idx, row in enumerate(cells):
        if not isinstance(row, list):
            continue
        for c_idx, bounds in enumerate(row):
            if (
                isinstance(bounds, (list, tuple))
                and len(bounds) == 2
                and type(bounds[0]) is int
                and type(bounds[1]) is int
                and bounds[0] <= start
                and end <= bounds[1]
            ):
                return r_idx, c_idx
    return None


def _extract_anchor_target(
    anchor: dict[str, Any],
    para_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(anchor, dict):
        return None
    kind = str(anchor.get('kind') or '')
    pid = anchor.get('paragraph_id')
    if not (isinstance(pid, str) and pid in para_by_id):
        ref = anchor.get('ref')
        pid = ref if isinstance(ref, str) and ref in para_by_id and kind in ('paragraph', 'span', 'cell') else None
    if not pid:
        return None

    para = para_by_id[pid]
    text = para.get('text')
    if not isinstance(text, str) or not text:
        return None

    quote = anchor.get('quote') if isinstance(anchor.get('quote'), str) else ''
    start = anchor.get('start') if type(anchor.get('start')) is int else None
    end = anchor.get('end') if type(anchor.get('end')) is int else None

    if quote and start is not None and end is not None and text[start:end] == quote:
        verified_quote = quote
    elif quote and quote in text:
        verified_quote = quote
        start = text.find(quote)
        end = start + len(quote)
    elif kind == 'paragraph':
        # Extract the first concise verbatim sentence/segment without fabricating anything
        first_line = text.splitlines()[0].strip() if text.splitlines() else text.strip()
        if not first_line or first_line not in text:
            return None
        verified_quote = first_line[:120]
        if verified_quote not in text:
            return None
        start = text.find(verified_quote)
        end = start + len(verified_quote)
    else:
        return None

    is_table = para.get('kind') == TABLE_KIND and isinstance(para.get('table'), dict)
    cell_pos = _locate_table_cell_for_span(para, start, end) if is_table else None
    meta = _paragraph_source_meta(
        para,
        row=cell_pos[0] if cell_pos else None,
        col=cell_pos[1] if cell_pos else None,
    )
    if anchor.get('source_path') and not meta['source_path']:
        meta['source_path'] = str(anchor['source_path'])
    if type(anchor.get('source_line_start')) is int and meta['source_line_start'] is None:
        meta['source_line_start'] = anchor['source_line_start']
    if type(anchor.get('source_line_end')) is int and meta['source_line_end'] is None:
        meta['source_line_end'] = anchor['source_line_end']

    return {
        'target_type': 'table_cell' if cell_pos is not None else 'paragraph',
        'paragraph_id': pid,
        'table_id': pid if cell_pos is not None else None,
        'row': cell_pos[0] if cell_pos is not None else None,
        'col': cell_pos[1] if cell_pos is not None else None,
        'is_table': is_table,
        'target_quote': verified_quote,
        'start': start,
        'end': end,
        'paragraph_text': text,
        'anchor_label': str(anchor.get('label') or f'§{pid}'),
        **meta,
    }


def suggest_quick_edits(
    document: dict[str, Any],
    review: dict[str, Any],
    *,
    limit: int = 3,
    finding_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract up to `limit` (default 3) concrete verbatim editable targets from findings.

    Zero hallucination: only reads existing anchor spans verbatim from `document`.
    """
    if not isinstance(document, dict) or not isinstance(review, dict):
        return []
    manuscript = document.get('manuscript')
    paragraphs = manuscript.get('paragraphs') if isinstance(manuscript, dict) else None
    findings = review.get('findings')
    if not isinstance(paragraphs, list) or not isinstance(findings, list):
        return []

    para_by_id = {
        p['id']: p
        for p in paragraphs
        if isinstance(p, dict) and isinstance(p.get('id'), str) and isinstance(p.get('text'), str)
    }

    open_findings = [
        f for f in findings
        if isinstance(f, dict) and f.get('id') and _is_open_finding(f)
        and (finding_id is None or f.get('id') == finding_id)
    ]
    open_findings.sort(
        key=lambda f: (
            STATUS_RANK.get(str(f.get('status') or '').lower(), 9),
            SEVERITY_RANK.get(str(f.get('severity') or '').lower(), 9),
            str(f.get('id') or ''),
        )
    )

    max_items = max(0, min(int(limit), 10))
    suggestions: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for finding in open_findings:
        if len(suggestions) >= max_items:
            break
        raw_anchors = finding.get('anchors') if isinstance(finding.get('anchors'), list) else []
        candidates = [
            target
            for anchor in raw_anchors
            if (target := _extract_anchor_target(anchor, para_by_id)) is not None
        ]
        if not candidates:
            continue

        # Prefer editing prose paragraph anchors before table cells when both exist in a conflict.
        prose_candidates = [c for c in candidates if not c['is_table']]
        primary = prose_candidates[0] if prose_candidates else candidates[0]
        peers = [c for c in candidates if c is not primary]
        peer = peers[0] if peers else None

        dedup_key = (str(finding['id']), primary['paragraph_id'], primary['target_quote'])
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        # Only pre-fill a candidate replacement when a sibling verbatim span anchor exists in the same conflict.
        if peer is not None and peer['target_quote'] and peer['target_quote'] != primary['target_quote']:
            suggested_replacement = peer['target_quote']
            rationale = (
                f'读取自同工单另一处锚点（{peer["anchor_label"]}）的逐字值 {peer["target_quote"]!r}，'
                '仅供沙盒试修预演；程序不判定哪一处为实验真值。'
            )
        else:
            suggested_replacement = primary['target_quote']
            rationale = '已提取该工单的逐字原文锚点，请按真实实验记录手动修改后运行沙盒复算。'

        suggestions.append({
            'finding_id': str(finding['id']),
            'finding_title': str(finding.get('title') or finding['id']),
            'finding_status': _normalize_status(finding.get('status')),
            'finding_severity': str(finding.get('severity') or 'medium'),
            'target_type': primary['target_type'],
            'paragraph_id': primary['paragraph_id'],
            'table_id': primary['table_id'],
            'row': primary['row'],
            'col': primary['col'],
            'source_path': primary['source_path'],
            'source_line_start': primary['source_line_start'],
            'source_line_end': primary['source_line_end'],
            'anchor_label': primary['anchor_label'],
            'peer_anchor_label': peer['anchor_label'] if peer else None,
            'peer_quote': peer['target_quote'] if peer else None,
            'paragraph_text': primary['paragraph_text'],
            'target_quote': primary['target_quote'],
            'suggested_replacement': suggested_replacement,
            'rationale': rationale,
        })

    return suggestions
