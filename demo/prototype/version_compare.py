# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Cross-version deterministic audit comparator for LunHeng (论衡).

Compares any two saved audit sessions or review snapshots strictly from local
structured records (zero LLM calls, zero external network calls). Produces:
  - Exact finding deltas by stable finding ``id``:
    ``resolved_findings``, ``new_findings`` (regressions), ``persistent_findings``
  - Metric deltas with exact numerator/denominator anchor coverage (never a
    fabricated 0% when denominator is 0)
  - Source file SHA-256 diff across multi-file LaTeX projects or explicit maps
  - Ready-to-download Markdown audit evolution report (``markdown_report``)
  - One-click ``compare_qasper_demo_versions()`` running the real deterministic
    engine on built-in QASPER mutated.zip vs repaired.zip.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from prototype.engine import ROLE_NAMES, review as run_deterministic_review
from prototype.ingest import ingest_document
from prototype.session_store import valid_session_id

SCHEMA = 'lunheng.version_compare.v1'

DEMO_ROOT = Path(__file__).resolve().parent.parent
QASPER_DIR = DEMO_ROOT / 'prototype' / 'data' / 'real_sources' / 'dev' / '2105-03011'
QASPER_MUTATED_PATH = QASPER_DIR / 'mutated.zip'
QASPER_REPAIRED_PATH = QASPER_DIR / 'repaired.zip'
QASPER_MUTATED_FILENAME = 'qasper-2105-03011-mutated.zip'
QASPER_REPAIRED_FILENAME = 'qasper-2105-03011-repaired.zip'

ROLE_SHORT_LABELS: dict[str, str] = {
    'data': '数据完整性',
    'statistics': '统计复核',
    'scope': '主张边界',
    'references': '引文证据',
    'ledger': '数值一致性',
}

SEVERITY_RANK: dict[str, int] = {'high': 0, 'medium': 1, 'low': 2}
BUCKET_RANK: dict[str, int] = {'confirmed': 0, 'needs_verification': 1, 'resolved': 2, 'other': 3}

HONEST_SCOPE_NOTICE = (
    '本跨版本演进对比完全基于两份本机确定性审计快照计算（0 次模型调用，0 次外部联网）。'
    'SHA-256 指纹仅证明快照与源文件的内部一致性，不构成第三方可信时间戳或防篡改存证。'
    '工单在新版本中关闭或不再触发，仅说明对应确定性规则在当前提取文本下未发现冲突，'
    '不代表研究结论已被科学证实，也不预测期刊录用结果；“待核实”事项仍须作者结合原始记录人工判断。'
)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _status_bucket(status: Any) -> str:
    raw = str(status or '').strip().lower()
    if raw == 'confirmed':
        return 'confirmed'
    if raw in ('unverified', 'needs_verification', 'pending', 'pending_verification'):
        return 'needs_verification'
    if raw in ('resolved', 'clear', 'closed'):
        return 'resolved'
    return 'other'


def _is_open_bucket(bucket: str) -> bool:
    return bucket in ('confirmed', 'needs_verification')


def _status_label(status_or_bucket: str) -> str:
    key = str(status_or_bucket or '').strip().lower()
    labels = {
        'confirmed': '已确认',
        'unverified': '待核实',
        'needs_verification': '待核实',
        'resolved': '已解决',
        'clear': '已通过',
        'closed': '已关闭',
        'absent': '新版本已消除',
    }
    return labels.get(key, key or '未知')


def _severity_label(severity: Any) -> str:
    key = str(severity or '').strip().lower()
    return {'high': '高', 'medium': '中', 'low': '低'}.get(key, key or '未分级')


def _rule_paragraph_id(anchor: dict[str, Any]) -> str | None:
    kind = anchor.get('kind')
    if kind in ('span', 'cell'):
        pid = anchor.get('paragraph_id')
        ref = anchor.get('ref')
        if isinstance(pid, str) and pid.strip() and (ref is None or ref == pid):
            return pid
        return None
    if kind == 'paragraph':
        ref = anchor.get('ref') or anchor.get('paragraph_id')
        return ref if isinstance(ref, str) and ref.strip() else None
    if not kind:
        pid = anchor.get('paragraph_id')
        return pid.strip() if isinstance(pid, str) and pid.strip() else None
    return None


def _collect_source_files_from_map(raw: Any, target: dict[str, str]) -> None:
    if isinstance(raw, dict):
        for path, sha in raw.items():
            if isinstance(path, str) and path.strip() and isinstance(sha, str) and sha.strip():
                target[path.strip()] = sha.strip()
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            path = item.get('path') or item.get('source_path') or item.get('filename')
            sha = item.get('sha256') or item.get('source_sha256') or item.get('hash')
            if isinstance(path, str) and path.strip() and isinstance(sha, str) and sha.strip():
                target[path.strip()] = sha.strip()


def _extract_source_files(
    session: dict[str, Any],
    payload: dict[str, Any],
    review: dict[str, Any],
    document: dict[str, Any],
    provenance: dict[str, Any],
    paragraphs: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> dict[str, str]:
    """Collect per-file SHA-256 fingerprints from paragraphs, anchors, and explicit maps."""
    files: dict[str, str] = {}

    # 1. Extract from paragraph locators, table source_cells, and finding anchors.
    for para in paragraphs:
        if isinstance(para.get('source_path'), str) and isinstance(para.get('source_sha256'), str):
            if para['source_path'].strip() and para['source_sha256'].strip():
                files[para['source_path'].strip()] = para['source_sha256'].strip()
        loc = _as_dict(para.get('locator'))
        if isinstance(loc.get('source_path'), str) and isinstance(loc.get('source_sha256'), str):
            if loc['source_path'].strip() and loc['source_sha256'].strip():
                files[loc['source_path'].strip()] = loc['source_sha256'].strip()
        table = _as_dict(para.get('table'))
        for row in _as_list(table.get('source_cells')):
            for cell in _as_list(row):
                if not isinstance(cell, dict):
                    continue
                sp = cell.get('source_path')
                sh = cell.get('source_sha256')
                if isinstance(sp, str) and sp.strip() and isinstance(sh, str) and sh.strip():
                    files[sp.strip()] = sh.strip()

    for finding in findings:
        for anchor in _as_list(finding.get('anchors')):
            if not isinstance(anchor, dict):
                continue
            sp = anchor.get('source_path')
            sh = anchor.get('source_sha256')
            if isinstance(sp, str) and sp.strip() and isinstance(sh, str) and sh.strip():
                files[sp.strip()] = sh.strip()

    # 2. Merge explicit source_files SHA-256 maps (explicit maps take precedence).
    latex_reading = _as_dict(provenance.get('latex_reading'))
    for container in (
        latex_reading.get('source_file_hashes'),
        latex_reading.get('source_files'),
        provenance.get('source_file_hashes'),
        provenance.get('source_files'),
        document.get('source_files'),
        review.get('source_files'),
        payload.get('source_files'),
        session.get('source_files'),
    ):
        _collect_source_files_from_map(container, files)

    # 3. Fallback for single-file provenance if no per-file map exists.
    if not files:
        fname = provenance.get('filename')
        fsha = provenance.get('sha256')
        if isinstance(fname, str) and fname.strip() and isinstance(fsha, str) and fsha.strip():
            files[fname.strip()] = fsha.strip()

    return files


def _summarize_anchors(finding: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for anchor in _as_list(finding.get('anchors')):
        if not isinstance(anchor, dict):
            continue
        item: dict[str, Any] = {
            'kind': str(anchor.get('kind') or ''),
            'ref': str(anchor.get('ref') or ''),
            'label': str(anchor.get('label') or ''),
        }
        if isinstance(anchor.get('paragraph_id'), str) and anchor['paragraph_id'].strip():
            item['paragraph_id'] = anchor['paragraph_id'].strip()
        if isinstance(anchor.get('quote'), str) and anchor['quote'].strip():
            item['quote'] = anchor['quote'].strip()[:200]
        if isinstance(anchor.get('source_path'), str) and anchor['source_path'].strip():
            item['source_path'] = anchor['source_path'].strip()
        if isinstance(anchor.get('source_line_start'), int):
            item['source_line_start'] = anchor['source_line_start']
        out.append(item)
    return out


def _compute_anchor_coverage(findings: list[dict[str, Any]], paragraph_ids: set[str]) -> dict[str, Any]:
    """Compute exact anchored-finding numerator/denominator; never fake 0% on 0 denominator."""
    denominator = len(findings)
    if denominator == 0:
        return {
            'numerator': 0,
            'denominator': 0,
            'ratio': None,
            'percent': None,
            'display': '0/0（无工单分母）',
            'reason': '工单总数为 0，不生成虚假百分比',
        }
    numerator = 0
    for finding in findings:
        resolved = False
        for anchor in _as_list(finding.get('anchors')):
            if not isinstance(anchor, dict):
                continue
            pid = _rule_paragraph_id(anchor)
            if pid is not None and pid in paragraph_ids:
                resolved = True
                break
        if resolved:
            numerator += 1
    ratio = round(numerator / denominator, 4)
    percent = round(100.0 * numerator / denominator, 1)
    return {
        'numerator': numerator,
        'denominator': denominator,
        'ratio': ratio,
        'percent': percent,
        'display': f'{numerator}/{denominator} ({percent:.1f}%)',
        'reason': None,
    }


def _compute_anchor_coverage_delta(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    num_delta = int(after['numerator']) - int(before['numerator'])
    den_delta = int(after['denominator']) - int(before['denominator'])
    if before['ratio'] is None or after['ratio'] is None:
        return {
            'ratio_delta': None,
            'percent_points': None,
            'numerator_delta': num_delta,
            'denominator_delta': den_delta,
            'display': '无法计算百分比差值（存在 0 分母）',
            'reason': '任一版本工单分母为 0，不计算虚假百分比差值',
        }
    ratio_delta = round(float(after['ratio']) - float(before['ratio']), 4)
    pp = round((float(after['ratio']) - float(before['ratio'])) * 100.0, 1)
    sign = '+' if pp > 0 else ''
    return {
        'ratio_delta': ratio_delta,
        'percent_points': pp,
        'numerator_delta': num_delta,
        'denominator_delta': den_delta,
        'display': f'{sign}{pp:.1f} pp（{before["numerator"]}/{before["denominator"]} → {after["numerator"]}/{after["denominator"]}）',
        'reason': None,
    }


def _normalize_snapshot(session: dict[str, Any], fallback_label: str) -> dict[str, Any]:
    if not isinstance(session, dict):
        raise ValueError(f'{fallback_label} 必须为 JSON 对象')

    raw_payload = session.get('payload')
    if isinstance(raw_payload, str):
        try:
            raw_payload = json.loads(raw_payload)
        except ValueError as exc:
            raise ValueError(f'{fallback_label} 的 payload JSON 解析失败') from exc
    payload = raw_payload if isinstance(raw_payload, dict) else session

    review = payload.get('review') if isinstance(payload.get('review'), dict) else payload
    if not isinstance(review, dict):
        raise ValueError(f'{fallback_label} 缺少有效的审查记录对象')

    document = (
        review.get('input_snapshot')
        if isinstance(review.get('input_snapshot'), dict)
        else payload.get('input_snapshot')
        if isinstance(payload.get('input_snapshot'), dict)
        else payload.get('document')
        if isinstance(payload.get('document'), dict)
        else payload
        if isinstance(payload.get('manuscript'), dict)
        else {}
    )
    provenance = (
        payload.get('provenance')
        if isinstance(payload.get('provenance'), dict)
        else review.get('provenance')
        if isinstance(review.get('provenance'), dict)
        else session.get('provenance')
        if isinstance(session.get('provenance'), dict)
        else {}
    )

    manuscript = _as_dict(document.get('manuscript'))
    has_manuscript_paragraphs = isinstance(manuscript.get('paragraphs'), list)
    paragraphs = [p for p in _as_list(manuscript.get('paragraphs')) if isinstance(p, dict)]
    paragraph_ids = {
        p['id'].strip()
        for p in paragraphs
        if isinstance(p.get('id'), str) and p['id'].strip()
    }
    if has_manuscript_paragraphs:
        paragraph_count = len(paragraphs)
    elif isinstance(provenance.get('paragraph_count'), int) and provenance['paragraph_count'] >= 0:
        paragraph_count = provenance['paragraph_count']
    else:
        paragraph_count = 0

    findings_raw = _as_list(review.get('findings'))
    findings: list[dict[str, Any]] = []
    findings_by_id: dict[str, dict[str, Any]] = {}
    for item in findings_raw:
        if not isinstance(item, dict):
            continue
        fid = item.get('id')
        if not isinstance(fid, str) or not fid.strip():
            continue
        fid = fid.strip()
        findings.append(item)
        findings_by_id[fid] = item

    integrity = _as_dict(review.get('integrity'))
    events = _as_list(review.get('events'))
    last_event = events[-1] if events and isinstance(events[-1], dict) else {}

    title = (
        session.get('label')
        or session.get('title')
        or manuscript.get('title')
        or provenance.get('filename')
        or fallback_label
    )
    title_str = str(title).strip() or fallback_label

    version = review.get('version')
    if version is None:
        version = payload.get('version', session.get('version'))

    saved_at = (
        session.get('saved_at')
        or payload.get('saved_at')
        or review.get('created_at')
        or last_event.get('timestamp')
        or ''
    )

    source_files = _extract_source_files(
        session, payload, review, document, provenance, paragraphs, findings
    )

    return {
        'session_id': str(session.get('id') or session.get('session_id') or '').strip(),
        'title': title_str,
        'version': version,
        'saved_at': str(saved_at) if saved_at else '',
        'input_hash': str(review.get('input_hash') or payload.get('input_hash') or '').strip(),
        'result_hash': str(integrity.get('result_hash') or '').strip(),
        'chain_head': str(integrity.get('chain_head') or last_event.get('hash') or '').strip(),
        'provenance_filename': str(provenance.get('filename') or '').strip(),
        'provenance_sha256': str(provenance.get('sha256') or '').strip(),
        'paragraph_count': paragraph_count,
        'paragraph_ids': paragraph_ids,
        'findings': findings,
        'findings_by_id': findings_by_id,
        'source_files': source_files,
    }


def _diff_source_files(left_files: dict[str, str], right_files: dict[str, str]) -> dict[str, Any]:
    all_paths = sorted(set(left_files) | set(right_files))
    modified: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []

    for path in all_paths:
        in_left = path in left_files
        in_right = path in right_files
        if in_left and in_right:
            if left_files[path] != right_files[path]:
                modified.append({
                    'path': path,
                    'status': 'modified',
                    'before_sha256': left_files[path],
                    'after_sha256': right_files[path],
                })
            else:
                unchanged.append({
                    'path': path,
                    'status': 'unchanged',
                    'before_sha256': left_files[path],
                    'after_sha256': right_files[path],
                })
        elif in_right:
            added.append({
                'path': path,
                'status': 'added',
                'before_sha256': None,
                'after_sha256': right_files[path],
            })
        else:
            removed.append({
                'path': path,
                'status': 'removed',
                'before_sha256': left_files[path],
                'after_sha256': None,
            })

    changed_count = len(modified) + len(added) + len(removed)
    return {
        'available': bool(all_paths),
        'total_before': len(left_files),
        'total_after': len(right_files),
        'changed_count': changed_count,
        'unchanged_count': len(unchanged),
        'modified': modified,
        'added': added,
        'removed': removed,
        'unchanged': unchanged,
    }


def _finding_sort_key(item: dict[str, Any]) -> tuple[int, int, str]:
    sev = SEVERITY_RANK.get(str(item.get('severity') or '').lower(), 9)
    bkt = BUCKET_RANK.get(str(item.get('bucket_after') or item.get('bucket_before') or ''), 9)
    return (sev, bkt, str(item.get('id') or ''))


def _build_verdict(
    resolved_count: int,
    new_count: int,
    confirmed_delta: int,
    needs_ver_delta: int,
    persistent_count: int,
) -> dict[str, str]:
    if new_count > 0 and resolved_count == 0:
        return {
            'code': 'regressed',
            'label': '出现新增回归',
            'summary': f'对比版本新增或重开 {new_count} 项未决工单，未关闭旧工单；建议优先复核新增问题。',
        }
    if new_count > 0 and resolved_count > 0:
        return {
            'code': 'mixed',
            'label': '部分关闭伴随回归',
            'summary': f'已关闭 {resolved_count} 项冲突，但同时新增/重开 {new_count} 项工单，仍需逐项核查。',
        }
    if resolved_count > 0 and new_count == 0:
        return {
            'code': 'improved',
            'label': '冲突收敛 · 零回归',
            'summary': (
                f'已关闭 {resolved_count} 项旧工单且未引入新增回归（已确认变化 {confirmed_delta:+d}）；'
                f'另有 {persistent_count} 项持续待核实/未决事项保持透明保留。'
            ),
        }
    if confirmed_delta != 0 or needs_ver_delta != 0:
        return {
            'code': 'mixed',
            'label': '工单状态迁移',
            'summary': f'未决工单集合未增减，但已确认变化 {confirmed_delta:+d}、待核实变化 {needs_ver_delta:+d}。',
        }
    return {
        'code': 'unchanged',
        'label': '规则工单无增减',
        'summary': f'两版之间无新增或关闭的规则工单，共 {persistent_count} 项保持原有未决状态。',
    }


def _signed(n: int) -> str:
    return f'+{n}' if n > 0 else str(n)


def _md_cell(value: Any) -> str:
    return str(value if value is not None else '—').replace('\r', ' ').replace('\n', ' ').replace('|', '\\|')


def _build_markdown_report(result: dict[str, Any]) -> str:
    left = result['left']
    right = result['right']
    m = result['metrics']
    sfc = result['source_file_changes']
    verdict = result['verdict']

    lines: list[str] = [
        '# 论衡（LunHeng）跨版本演进审计单',
        '',
        f'- **对比时间（UTC）**：`{result["compared_at"]}`',
        f'- **对比模式**：`{result["mode"]}`（本机确定性计算 · `LLM 调用: 0` · `外部联网: 0`）',
        f'- **演进结论**：**{verdict["label"]}** — {verdict["summary"]}',
        '',
        '## 一、版本身份与 SHA-256 指纹',
        '',
        '| 字段 | 基准版本 A（较早） | 对比版本 B（较新） |',
        '| --- | --- | --- |',
        f'| 稿件/版本名称 | {_md_cell(left["title"])} | {_md_cell(right["title"])} |',
        f'| 版本号 | v{left["version"] if left["version"] is not None else "—"} | v{right["version"] if right["version"] is not None else "—"} |',
        f'| 会话 ID | `{_md_cell(left["session_id"] or "—")}` | `{_md_cell(right["session_id"] or "—")}` |',
        f'| 材料输入哈希 (`input_hash`) | `{_md_cell(left["input_hash"] or "—")}` | `{_md_cell(right["input_hash"] or "—")}` |',
        f'| 规则结果哈希 (`result_hash`) | `{_md_cell(left["result_hash"] or "—")}` | `{_md_cell(right["result_hash"] or "—")}` |',
        f'| 审计链头 (`chain_head`) | `{_md_cell(left["chain_head"] or "—")}` | `{_md_cell(right["chain_head"] or "—")}` |',
        f'| 归档文件 SHA-256 | `{_md_cell(left["provenance_sha256"] or "—")}` | `{_md_cell(right["provenance_sha256"] or "—")}` |',
        f'| 提取段落数 | {left["paragraph_count"]} | {right["paragraph_count"]} |',
        '',
        '## 二、核心指标演进（KPI Delta）',
        '',
        '| 指标 | 基准版本 A | 对比版本 B | 变化量（Delta） |',
        '| --- | --- | --- | --- |',
        f'| 已确认问题 (`confirmed`) | {m["confirmed_before"]} | {m["confirmed_after"]} | {_signed(m["confirmed_delta"])} |',
        f'| 待核实事项 (`needs_verification`) | {m["needs_verification_before"]} | {m["needs_verification_after"]} | {_signed(m["needs_verification_delta"])} |',
        f'| 未决工单合计 (`open`) | {m["open_before"]} | {m["open_after"]} | {_signed(m["open_delta"])} |',
        f'| 本次已关闭冲突 (`resolved_findings`) | — | — | {m["resolved_count"]} 项 |',
        f'| 新增 / 重开回归 (`new_findings`) | — | — | {m["new_count"]} 项 |',
        f'| 持续未决事项 (`persistent_findings`) | — | — | {m["persistent_count"]} 项 |',
        f'| 锚点覆盖（分子/分母） | {m["anchor_coverage_before"]["display"]} | {m["anchor_coverage_after"]["display"]} | {m["anchor_coverage_delta"]["display"]} |',
        f'| 稿件段落数 | {m["paragraph_count_before"]} | {m["paragraph_count_after"]} | {_signed(m["paragraph_count_delta"])} |',
        '',
        f'## 三、已关闭冲突（Resolved Findings · {len(result["resolved_findings"])} 项）',
        '',
    ]

    if result['resolved_findings']:
        for item in result['resolved_findings']:
            lines.append(
                f'- **`{item["id"]}`**（{item["role_label"]} · 严重度：{_severity_label(item["severity"])} · '
                f'`{item["status_before"]}` → `{item["status_after"]}`）：{item["title"]}'
            )
            if item.get('detail'):
                lines.append(f'  - 详情：{item["detail"]}')
            if item.get('anchors_before'):
                anchor_labels = '；'.join(a['label'] or a['ref'] for a in item['anchors_before'][:4])
                lines.append(f'  - 原定位锚点：{anchor_labels}')
    else:
        lines.append('- 无已关闭工单（0 项）。')

    lines.extend([
        '',
        f'## 四、新增回归（New / Reopened Findings · {len(result["new_findings"])} 项）',
        '',
    ])
    if result['new_findings']:
        for item in result['new_findings']:
            tag = '重开' if item.get('regression_kind') == 'reopened' else '新增'
            lines.append(
                f'- **`{item["id"]}`**（[{tag}] {item["role_label"]} · 严重度：{_severity_label(item["severity"])} · '
                f'`{item["status_before"]}` → `{item["status_after"]}`）：{item["title"]}'
            )
            if item.get('detail'):
                lines.append(f'  - 详情：{item["detail"]}')
    else:
        lines.append('- 无新增回归工单（0 项）。')

    lines.extend([
        '',
        f'## 五、持续未决事项（Persistent Open Findings · {len(result["persistent_findings"])} 项）',
        '',
    ])
    if result['persistent_findings']:
        for item in result['persistent_findings']:
            lines.append(
                f'- **`{item["id"]}`**（{item["role_label"]} · 严重度：{_severity_label(item["severity"])} · '
                f'`{item["status_before"]}` → `{item["status_after"]}`）：{item["title"]}'
            )
    else:
        lines.append('- 无持续未决工单（0 项）。')

    lines.extend([
        '',
        '## 六、源文件 SHA-256 变更追踪',
        '',
    ])
    if not sfc['available']:
        lines.append('- 两份快照均未附带可比对的 `source_files` SHA-256 映射。')
    else:
        lines.append(
            f'- 共追踪源文件：基准版 {sfc["total_before"]} 个，对比版 {sfc["total_after"]} 个；'
            f'**发生变更 {sfc["changed_count"]} 个**（修改 {len(sfc["modified"])} / 新增 {len(sfc["added"])} / 移除 {len(sfc["removed"])}），'
            f'未变化 {sfc["unchanged_count"]} 个。'
        )
        lines.append('')
        if sfc['changed_count'] > 0:
            lines.append('| 文件路径 | 变更类型 | 基准版本 SHA-256 | 对比版本 SHA-256 |')
            lines.append('| --- | --- | --- | --- |')
            for entry in sfc['modified'] + sfc['added'] + sfc['removed']:
                b_sha = f'`{entry["before_sha256"]}`' if entry['before_sha256'] else '—'
                a_sha = f'`{entry["after_sha256"]}`' if entry['after_sha256'] else '—'
                lines.append(f'| `{entry["path"]}` | `{entry["status"]}` | {b_sha} | {a_sha} |')
        else:
            lines.append('- 所有已追踪源文件的 SHA-256 指纹完全一致，无文件内容变化。')

    lines.extend([
        '',
        '## 七、诚实边界声明（Honest Audit Scope & Limitations）',
        '',
        f'> {result["honest_scope"]}',
        '',
    ])
    return '\n'.join(lines)


def compare_audit_sessions(left_session: dict[str, Any], right_session: dict[str, Any]) -> dict[str, Any]:
    """Compare an earlier (``left_session``) and later (``right_session``) audit snapshot."""
    left = _normalize_snapshot(left_session, '基准版本 A')
    right = _normalize_snapshot(right_session, '对比版本 B')

    left_map = left['findings_by_id']
    right_map = right['findings_by_id']

    resolved_findings: list[dict[str, Any]] = []
    new_findings: list[dict[str, Any]] = []
    persistent_findings: list[dict[str, Any]] = []

    all_ids = sorted(set(left_map) | set(right_map))
    for fid in all_ids:
        lf = left_map.get(fid)
        rf = right_map.get(fid)
        lb = _status_bucket(lf.get('status')) if lf else 'absent'
        rb = _status_bucket(rf.get('status')) if rf else 'absent'
        left_open = _is_open_bucket(lb)
        right_open = _is_open_bucket(rb)

        if left_open and not right_open:
            assert lf is not None
            role = str(lf.get('role') or '')
            resolved_findings.append({
                'id': fid,
                'role': role,
                'role_label': ROLE_SHORT_LABELS.get(role) or ROLE_NAMES.get(role, role or '规则核查'),
                'severity': str(lf.get('severity') or 'medium'),
                'title': str(lf.get('title') or fid),
                'detail': str(lf.get('detail') or ''),
                'action': str(lf.get('action') or ''),
                'status_before': str(lf.get('status') or lb),
                'status_after': str(rf.get('status')) if rf else 'absent',
                'bucket_before': lb,
                'bucket_after': rb,
                'resolution_kind': 'marked_resolved' if rf is not None else 'absent_in_after',
                'anchors_before': _summarize_anchors(lf),
                'anchors_after': _summarize_anchors(rf) if rf else [],
            })
        elif not left_open and right_open:
            assert rf is not None
            role = str(rf.get('role') or '')
            new_findings.append({
                'id': fid,
                'role': role,
                'role_label': ROLE_SHORT_LABELS.get(role) or ROLE_NAMES.get(role, role or '规则核查'),
                'severity': str(rf.get('severity') or 'medium'),
                'title': str(rf.get('title') or fid),
                'detail': str(rf.get('detail') or ''),
                'action': str(rf.get('action') or ''),
                'status_before': str(lf.get('status')) if lf else 'absent',
                'status_after': str(rf.get('status') or rb),
                'bucket_before': lb,
                'bucket_after': rb,
                'regression_kind': 'reopened' if lf is not None else 'newly_introduced',
                'anchors_before': _summarize_anchors(lf) if lf else [],
                'anchors_after': _summarize_anchors(rf),
            })
        elif left_open and right_open:
            assert lf is not None and rf is not None
            role = str(rf.get('role') or lf.get('role') or '')
            persistent_findings.append({
                'id': fid,
                'role': role,
                'role_label': ROLE_SHORT_LABELS.get(role) or ROLE_NAMES.get(role, role or '规则核查'),
                'severity': str(rf.get('severity') or lf.get('severity') or 'medium'),
                'severity_before': str(lf.get('severity') or 'medium'),
                'severity_after': str(rf.get('severity') or 'medium'),
                'severity_changed': str(lf.get('severity') or '') != str(rf.get('severity') or ''),
                'title': str(rf.get('title') or lf.get('title') or fid),
                'detail': str(rf.get('detail') or lf.get('detail') or ''),
                'action': str(rf.get('action') or lf.get('action') or ''),
                'status_before': str(lf.get('status') or lb),
                'status_after': str(rf.get('status') or rb),
                'bucket_before': lb,
                'bucket_after': rb,
                'status_changed': lb != rb,
                'anchors_before': _summarize_anchors(lf),
                'anchors_after': _summarize_anchors(rf),
            })

    resolved_findings.sort(key=_finding_sort_key)
    new_findings.sort(key=_finding_sort_key)
    persistent_findings.sort(key=_finding_sort_key)

    confirmed_before = sum(1 for f in left['findings'] if _status_bucket(f.get('status')) == 'confirmed')
    confirmed_after = sum(1 for f in right['findings'] if _status_bucket(f.get('status')) == 'confirmed')
    confirmed_delta = confirmed_after - confirmed_before

    needs_ver_before = sum(1 for f in left['findings'] if _status_bucket(f.get('status')) == 'needs_verification')
    needs_ver_after = sum(1 for f in right['findings'] if _status_bucket(f.get('status')) == 'needs_verification')
    needs_ver_delta = needs_ver_after - needs_ver_before

    open_before = confirmed_before + needs_ver_before
    open_after = confirmed_after + needs_ver_after
    open_delta = open_after - open_before

    anchor_before = _compute_anchor_coverage(left['findings'], left['paragraph_ids'])
    anchor_after = _compute_anchor_coverage(right['findings'], right['paragraph_ids'])
    anchor_delta = _compute_anchor_coverage_delta(anchor_before, anchor_after)

    para_before = left['paragraph_count']
    para_after = right['paragraph_count']
    para_delta = para_after - para_before

    source_file_changes = _diff_source_files(left['source_files'], right['source_files'])
    verdict = _build_verdict(
        len(resolved_findings),
        len(new_findings),
        confirmed_delta,
        needs_ver_delta,
        len(persistent_findings),
    )

    result: dict[str, Any] = {
        'schema': SCHEMA,
        'mode': 'sessions',
        'compared_at': datetime.now(timezone.utc).isoformat(),
        'llm_called': False,
        'network_called': False,
        'left': {
            'session_id': left['session_id'],
            'title': left['title'],
            'version': left['version'],
            'saved_at': left['saved_at'],
            'input_hash': left['input_hash'],
            'result_hash': left['result_hash'],
            'chain_head': left['chain_head'],
            'provenance_filename': left['provenance_filename'],
            'provenance_sha256': left['provenance_sha256'],
            'paragraph_count': para_before,
            'findings_total': len(left['findings']),
            'source_file_count': len(left['source_files']),
        },
        'right': {
            'session_id': right['session_id'],
            'title': right['title'],
            'version': right['version'],
            'saved_at': right['saved_at'],
            'input_hash': right['input_hash'],
            'result_hash': right['result_hash'],
            'chain_head': right['chain_head'],
            'provenance_filename': right['provenance_filename'],
            'provenance_sha256': right['provenance_sha256'],
            'paragraph_count': para_after,
            'findings_total': len(right['findings']),
            'source_file_count': len(right['source_files']),
        },
        'resolved_findings': resolved_findings,
        'new_findings': new_findings,
        'persistent_findings': persistent_findings,
        'metrics': {
            'confirmed_before': confirmed_before,
            'confirmed_after': confirmed_after,
            'confirmed_delta': confirmed_delta,
            'needs_verification_before': needs_ver_before,
            'needs_verification_after': needs_ver_after,
            'needs_verification_delta': needs_ver_delta,
            'open_before': open_before,
            'open_after': open_after,
            'open_delta': open_delta,
            'resolved_count': len(resolved_findings),
            'new_count': len(new_findings),
            'persistent_count': len(persistent_findings),
            'total_findings_before': len(left['findings']),
            'total_findings_after': len(right['findings']),
            'anchor_coverage_before': anchor_before,
            'anchor_coverage_after': anchor_after,
            'anchor_coverage_delta': anchor_delta,
            'paragraph_count_before': para_before,
            'paragraph_count_after': para_after,
            'paragraph_count_delta': para_delta,
        },
        'source_file_changes': source_file_changes,
        'verdict': verdict,
        'honest_scope': HONEST_SCOPE_NOTICE,
    }
    result['markdown_report'] = _build_markdown_report(result)
    return result


def compare_qasper_demo_versions() -> dict[str, Any]:
    """Run the real deterministic audit on built-in QASPER mutated.zip vs repaired.zip.

    Executes zero LLM calls and zero external network calls, enabling instant
    demonstration of closed conflicts and SHA-256 source diffs even on an empty DB.
    """
    if not QASPER_MUTATED_PATH.is_file():
        raise FileNotFoundError(f'内置演示稿件缺失：{QASPER_MUTATED_PATH}')
    if not QASPER_REPAIRED_PATH.is_file():
        raise FileNotFoundError(f'内置修复稿件缺失：{QASPER_REPAIRED_PATH}')

    left_ingested = ingest_document(QASPER_MUTATED_FILENAME, QASPER_MUTATED_PATH.read_bytes())
    right_ingested = ingest_document(QASPER_REPAIRED_FILENAME, QASPER_REPAIRED_PATH.read_bytes())

    left_review = run_deterministic_review(left_ingested['document'])
    right_review = run_deterministic_review(right_ingested['document'])

    left_session = {
        'id': 'demo:qasper-2105-03011-mutated',
        'label': 'QASPER 实稿初稿（含 AuditProbe 冲突）',
        'title': left_ingested['document'].get('manuscript', {}).get('title') or QASPER_MUTATED_FILENAME,
        'review': left_review,
        'history': [left_review],
        'provenance': left_ingested.get('provenance'),
    }
    right_session = {
        'id': 'demo:qasper-2105-03011-repaired',
        'label': 'QASPER 修复稿（定向复核闭环）',
        'title': right_ingested['document'].get('manuscript', {}).get('title') or QASPER_REPAIRED_FILENAME,
        'review': right_review,
        'history': [right_review],
        'provenance': right_ingested.get('provenance'),
    }

    result = compare_audit_sessions(left_session, right_session)
    result['mode'] = 'qasper_demo'
    result['demo_metadata'] = {
        'paper': 'QASPER (arXiv:2105.03011)',
        'left_fixture': QASPER_MUTATED_FILENAME,
        'right_fixture': QASPER_REPAIRED_FILENAME,
        'llm_calls': 0,
        'network_calls': 0,
    }
    result['markdown_report'] = _build_markdown_report(result)
    return result


def compare_sessions_request(session_store: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Dispatch POST /api/sessions/compare payloads cleanly for server.py."""
    if not isinstance(body, dict):
        raise ValueError('版本对比请求必须为 JSON 对象')

    mode = str(body.get('mode') or '').strip().lower()
    if mode == 'qasper_demo':
        return compare_qasper_demo_versions()

    if 'left' in body and 'right' in body:
        if not isinstance(body['left'], dict) or not isinstance(body['right'], dict):
            raise ValueError('left 与 right 必须为有效的会话对象')
        return compare_audit_sessions(body['left'], body['right'])

    left_id = body.get('left_session_id') or body.get('left_id')
    right_id = body.get('right_session_id') or body.get('right_id')
    if not isinstance(left_id, str) or not isinstance(right_id, str):
        raise ValueError('请提供 mode="qasper_demo"，或同时指定 left_session_id 与 right_session_id。')
    left_id = left_id.strip()
    right_id = right_id.strip()
    if not valid_session_id(left_id) or not valid_session_id(right_id):
        raise ValueError('会话 ID 格式不正确')
    if left_id == right_id:
        raise ValueError('基准版本与对比版本不能为同一会话，请选择两个不同版本。')

    meta_by_id = {row['id']: row for row in session_store.list()}
    left_payload = session_store.get(left_id)
    right_payload = session_store.get(right_id)
    if left_payload is None or right_payload is None:
        raise ValueError('所选已保存会话不存在或已被移除，请刷新会话列表后重试。')

    left_meta = meta_by_id.get(left_id, {})
    right_meta = meta_by_id.get(right_id, {})
    left_wrapped = {
        'id': left_id,
        'title': left_meta.get('title'),
        'version': left_meta.get('version'),
        'saved_at': left_meta.get('saved_at'),
        'payload': left_payload,
    }
    right_wrapped = {
        'id': right_id,
        'title': right_meta.get('title'),
        'version': right_meta.get('version'),
        'saved_at': right_meta.get('saved_at'),
        'payload': right_payload,
    }
    return compare_audit_sessions(left_wrapped, right_wrapped)
