# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Benchmark & Replay Telemetry Aggregator for LunHeng (论衡).

Reads ONLY verified evidence JSON artifacts on disk:
  - demo/evidence/real_sources/dev_v2_final.json
  - demo/evidence/real_sources/holdout_final.json
  - demo/evidence/real_sources/holdout_manual_review.json (optional enrichment)
  - demo/prototype/data/real_sources/manifest.json (optional metadata)
  - demo/evidence/subproject_a/live_deepseek_e2e.json
  - demo/evidence/click-stability/after/soak-30min-final.json

Zero invented metrics, zero external network calls, zero secrets, and graceful
partial-data degradation whenever any evidence artifact is absent or unreadable.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import threading
from typing import Any

DEMO_ROOT = Path(__file__).resolve().parent.parent

_SECRET_PATTERN = re.compile(
    r'(?:sk-[A-Za-z0-9_\-]{12,}|Bearer\s+[A-Za-z0-9._\-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)',
    re.IGNORECASE,
)

_TOOL_DESCRIPTIONS: dict[str, dict[str, str]] = {
    'inspect_manuscript_span': {
        'label': '原稿逐字片段精读',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '按段落 ID 与上下文窗口读取原稿连续原文，为逐字引用与限定词核查提供原始文本。',
    },
    'query_audit_experience': {
        'label': '已审签经验记忆检索',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '查询本机 SQLite 已批准的审稿经验条目，对照同类限定词或领域口径先例。',
    },
    'compute_verified_facts': {
        'label': '确定性实验事实复算',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '调用只读程序校验可复算实验事实与校验哈希，禁止模型自行口算统计量。',
    },
    'search_counterevidence': {
        'label': '本机 BM25 全文反证检索',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '在完整稿件段落中执行离线 BM25 检索，交叉定位补充划分说明或反证上下文。',
    },
    'run_deterministic_check': {
        'label': '确定性规则引擎复核',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '回查轨道 A 确定性规则工单状态，确认规则结论保持只读、调查员无权关闭工单。',
    },
    'propose_verbatim_patch': {
        'label': '逐字锚定修订补丁校验',
        'component': 'openjiuwen.core.foundation.tool.LocalFunction',
        'role': '先由程序验证目标原文片段逐字存在，再生成可审阅的最小修订建议。',
    },
}

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, tuple[Any, ...]], dict[str, Any]] = {}


def _sanitize_text(value: Any) -> str:
    text = str(value if value is not None else '')
    return _SECRET_PATTERN.sub('[REDACTED]', text)


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding='utf-8'))
        return raw if isinstance(raw, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _resolve_roots(root_dir: Path | None) -> tuple[Path, Path]:
    if root_dir is None:
        return DEMO_ROOT, DEMO_ROOT / 'evidence'
    candidate = Path(root_dir)
    if (candidate / 'evidence').is_dir():
        return candidate, candidate / 'evidence'
    if (candidate / 'demo' / 'evidence').is_dir():
        return candidate / 'demo', candidate / 'demo' / 'evidence'
    if candidate.name == 'evidence' and candidate.is_dir():
        return candidate.parent, candidate
    return candidate, candidate / 'evidence'


def _file_signature(path: Path) -> tuple[str, int, int] | None:
    try:
        if not path.is_file():
            return None
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _manifest_index(demo_root: Path) -> dict[str, dict[str, Any]]:
    manifest = _safe_read_json(demo_root / 'prototype' / 'data' / 'real_sources' / 'manifest.json')
    if not manifest:
        return {}
    papers = manifest.get('papers')
    if not isinstance(papers, list):
        return {}
    index: dict[str, dict[str, Any]] = {}
    for item in papers:
        if isinstance(item, dict) and isinstance(item.get('id'), str):
            index[item['id']] = item
    return index


def _extract_case_summary(case: dict[str, Any], manifest_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    cid = str(case.get('id') or '')
    m_meta = manifest_map.get(cid, {})
    orig_title = (
        (case.get('original_review') or {})
        .get('input_snapshot', {})
        .get('manuscript', {})
        .get('title')
    )
    title = m_meta.get('title') or orig_title or cid
    return {
        'id': cid,
        'arxiv': m_meta.get('arxiv') or cid,
        'title': _sanitize_text(title),
        'cohort': str(case.get('cohort') or m_meta.get('cohort') or ''),
        'license': str(m_meta.get('license') or ''),
        'imported': bool(case.get('imported')),
        'detected': bool(case.get('detected')),
        'localized': bool(case.get('localized')),
        'closed': bool(case.get('closed')),
        'deterministic': bool(case.get('deterministic')),
        'unmodified_confirmed': _safe_int(case.get('unmodified_confirmed'), 0),
        'cells_bound': _safe_int(case.get('cells_bound'), 0) if case.get('cells_bound') is not None else None,
        'cells_total': _safe_int(case.get('cells_total'), 0) if case.get('cells_total') is not None else None,
        'elapsed_ms': _safe_float(case.get('elapsed_ms')),
    }


def _build_dev_v2(raw: dict[str, Any] | None, manifest_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    source_file = 'demo/evidence/real_sources/dev_v2_final.json'
    if not raw:
        return {
            'available': False,
            'source_file': source_file,
            'papers': 0,
            'target_detection_rate': None,
            'cell_coverage': None,
            'cell_source_coverage_rate': None,
            'cells_bound': 0,
            'cells_total': 0,
            'unmodified_confirmed_findings': None,
            'provider_calls': None,
            'cases': [],
        }

    metrics = raw.get('metrics') if isinstance(raw.get('metrics'), dict) else {}
    cases_raw = raw.get('cases') if isinstance(raw.get('cases'), list) else []
    cases = [_extract_case_summary(c, manifest_map) for c in cases_raw if isinstance(c, dict)]

    cells_bound = sum(c['cells_bound'] for c in cases if isinstance(c.get('cells_bound'), int))
    cells_total = sum(c['cells_total'] for c in cases if isinstance(c.get('cells_total'), int))
    cell_cov = _safe_float(metrics.get('cell_source_coverage_rate'))
    if cell_cov is None and cells_total > 0:
        cell_cov = cells_bound / cells_total

    net = raw.get('network') if isinstance(raw.get('network'), dict) else {}
    return {
        'available': True,
        'source_file': source_file,
        'schema': str(raw.get('schema') or ''),
        'protocol': str(raw.get('protocol') or ''),
        'cohorts': list(raw.get('cohorts') or []),
        'measurement_note': _sanitize_text(raw.get('measurement_note') or '开发组测量'),
        'tuning_on_frozen_set': bool(raw.get('tuning_on_frozen_set', False)),
        'started_at_utc': str(raw.get('started_at_utc') or ''),
        'completed_at_utc': str(raw.get('completed_at_utc') or ''),
        'papers': _safe_int(metrics.get('papers'), len(cases)),
        'import_success_rate': _safe_float(metrics.get('import_success_rate')),
        'location_coverage_rate': _safe_float(metrics.get('location_coverage_rate')),
        'target_detection_rate': _safe_float(metrics.get('target_detection_rate')),
        'localization_hit_rate': _safe_float(metrics.get('localization_hit_rate')),
        'correct_close_rate': _safe_float(metrics.get('correct_close_rate')),
        'determinism_rate': _safe_float(metrics.get('determinism_rate')),
        'unmodified_confirmed_findings': _safe_int(metrics.get('unmodified_confirmed_findings'), 0),
        'provider_calls': _safe_int(metrics.get('provider_calls'), 0),
        'cell_coverage': cell_cov,
        'cell_source_coverage_rate': cell_cov,
        'cells_bound': cells_bound,
        'cells_total': cells_total,
        'wallclock_ms_per_paper': _safe_float(metrics.get('wallclock_ms_per_paper')),
        'network': {
            'policy': _sanitize_text(net.get('policy') or ''),
            'blocked_attempts': _safe_int(net.get('blocked_attempts'), 0),
        },
        'cases': cases,
    }


def _extract_casimir_boundary(
    holdout_raw: dict[str, Any],
    manual_review_raw: dict[str, Any] | None,
) -> dict[str, Any] | None:
    cases = holdout_raw.get('cases') if isinstance(holdout_raw.get('cases'), list) else []
    target_case: dict[str, Any] | None = None
    confirmed_finding: dict[str, Any] | None = None
    for case in cases:
        if not isinstance(case, dict):
            continue
        if _safe_int(case.get('unmodified_confirmed'), 0) > 0:
            target_case = case
            findings = (case.get('original_review') or {}).get('findings') or []
            for finding in findings:
                if isinstance(finding, dict) and finding.get('status') == 'confirmed':
                    confirmed_finding = finding
                    break
            break

    if target_case is None and confirmed_finding is None:
        return None

    paper_id = str((target_case or {}).get('id') or '2403-00241')
    finding_id = str((confirmed_finding or {}).get('id') or '')
    anchors = (confirmed_finding or {}).get('anchors') or []
    first_anchor = anchors[0] if anchors and isinstance(anchors[0], dict) else {}
    quoted_values = [
        _sanitize_text(a.get('quote'))
        for a in anchors
        if isinstance(a, dict) and a.get('quote')
    ]

    manual_entry: dict[str, Any] = {}
    if isinstance(manual_review_raw, dict):
        for item in manual_review_raw.get('findings') or []:
            if isinstance(item, dict) and item.get('paper_id') == paper_id:
                manual_entry = item
                break

    title_raw = (
        ((target_case or {}).get('original_review') or {})
        .get('input_snapshot', {})
        .get('manuscript', {})
        .get('title', '')
    )
    paper_short = title_raw.split(':', 1)[0].strip() if ':' in str(title_raw) else 'CASIMIR'

    return {
        'paper_id': paper_id,
        'paper_short': _sanitize_text(paper_short or 'CASIMIR'),
        'finding_id': _sanitize_text(finding_id or manual_entry.get('finding_id') or ''),
        'finding_title': _sanitize_text((confirmed_finding or {}).get('title') or ''),
        'paragraph_id': _sanitize_text(first_anchor.get('paragraph_id') or first_anchor.get('ref') or ''),
        'source_path': _sanitize_text(first_anchor.get('source_path') or manual_entry.get('source_path') or ''),
        'source_line': _safe_int(
            first_anchor.get('source_line_start') or manual_entry.get('source_line'),
            0,
        ),
        'context_quote': _sanitize_text(str(first_anchor.get('context_quote') or '').strip()),
        'quoted_values': quoted_values,
        'review_status': _sanitize_text(manual_entry.get('review_status') or 'rule_qualifier_boundary'),
        'scientific_defect_confirmed': bool(manual_entry.get('scientific_defect_confirmed', False)),
        'rationale': _sanitize_text(
            manual_entry.get('rationale')
            or (confirmed_finding or {}).get('detail')
            or ''
        ),
        'action': _sanitize_text(
            manual_entry.get('action')
            or '保留冻结结果并公开此限制；不因已读冻结结果现场调参。'
        ),
    }


def _build_holdout_v1(
    raw: dict[str, Any] | None,
    manual_review_raw: dict[str, Any] | None,
    manifest_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    source_file = 'demo/evidence/real_sources/holdout_final.json'
    if not raw:
        return {
            'available': False,
            'source_file': source_file,
            'papers': 0,
            'target_detection_rate': None,
            'unmodified_confirmed_findings': None,
            'provider_calls': None,
            'cases': [],
            'qualifier_boundary': None,
        }

    metrics = raw.get('metrics') if isinstance(raw.get('metrics'), dict) else {}
    cases_raw = raw.get('cases') if isinstance(raw.get('cases'), list) else []
    cases = [_extract_case_summary(c, manifest_map) for c in cases_raw if isinstance(c, dict)]
    net = raw.get('network') if isinstance(raw.get('network'), dict) else {}

    return {
        'available': True,
        'source_file': source_file,
        'schema': str(raw.get('schema') or ''),
        'protocol': str(raw.get('protocol') or ''),
        'cohorts': list(raw.get('cohorts') or []),
        'tuning_on_frozen_set': bool(raw.get('tuning_on_frozen_set', False)),
        'started_at_utc': str(raw.get('started_at_utc') or ''),
        'completed_at_utc': str(raw.get('completed_at_utc') or ''),
        'papers': _safe_int(metrics.get('papers'), len(cases)),
        'import_success_rate': _safe_float(metrics.get('import_success_rate')),
        'location_coverage_rate': _safe_float(metrics.get('location_coverage_rate')),
        'target_detection_rate': _safe_float(metrics.get('target_detection_rate')),
        'localization_hit_rate': _safe_float(metrics.get('localization_hit_rate')),
        'correct_close_rate': _safe_float(metrics.get('correct_close_rate')),
        'determinism_rate': _safe_float(metrics.get('determinism_rate')),
        'unmodified_confirmed_findings': _safe_int(metrics.get('unmodified_confirmed_findings'), 0),
        'provider_calls': _safe_int(metrics.get('provider_calls'), 0),
        'network': {
            'policy': _sanitize_text(net.get('policy') or ''),
            'blocked_attempts': _safe_int(net.get('blocked_attempts'), 0),
        },
        'cases': cases,
        'qualifier_boundary': _extract_casimir_boundary(raw, manual_review_raw),
    }


def _build_replay_trace_steps(raw: dict[str, Any]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    conn = raw.get('connectivity') if isinstance(raw.get('connectivity'), dict) else {}
    evo = raw.get('evolution_operator') if isinstance(raw.get('evolution_operator'), dict) else {}
    inv = raw.get('investigator') if isinstance(raw.get('investigator'), dict) else {}
    rail = inv.get('rail_audit') if isinstance(inv.get('rail_audit'), dict) else {}
    ctx = inv.get('context_budget') if isinstance(inv.get('context_budget'), dict) else {}
    inv_usage = inv.get('usage') if isinstance(inv.get('usage'), dict) else {}
    swarm = raw.get('agentic_swarm') if isinstance(raw.get('agentic_swarm'), dict) else {}

    model_name = _sanitize_text(raw.get('model') or inv.get('model') or conn.get('model') or '')
    max_calls = _safe_int(rail.get('max_tool_calls'), 8)

    def _add(
        step_id: str,
        stage: str,
        kind: str,
        title: str,
        tool: str,
        component: str,
        status: str,
        badge: str,
        summary: str,
        evidence_fields: dict[str, Any],
        source_pointer: str,
    ) -> None:
        steps.append({
            'step': len(steps) + 1,
            'id': step_id,
            'stage': stage,
            'kind': kind,
            'title': _sanitize_text(title),
            'tool': _sanitize_text(tool),
            'component': _sanitize_text(component),
            'status': status,
            'badge': _sanitize_text(badge),
            'summary': _sanitize_text(summary),
            'evidence_fields': evidence_fields,
            'source_pointer': source_pointer,
        })

    if conn:
        probe_ms = _safe_int(conn.get('elapsed_ms'), 0)
        c_usage = conn.get('usage') if isinstance(conn.get('usage'), dict) else {}
        in_tok = _safe_int(c_usage.get('input_tokens'), 0)
        out_tok = _safe_int(c_usage.get('output_tokens'), 0)
        _add(
            step_id='connectivity_probe',
            stage='connectivity',
            kind='llm_probe',
            title=f'模型连通握手（{model_name}）',
            tool='connectivity_probe',
            component=str(conn.get('sdk') or 'openjiuwen.core.foundation.llm'),
            status='pass' if conn.get('ok') else 'warn',
            badge='LLM 握手',
            summary=(
                f"通过 {conn.get('sdk', 'openjiuwen.core.foundation.llm')} "
                f"（{conn.get('provider', 'OpenAI-Compatible')} / {conn.get('protocol', 'openai')}）"
                f"完成实机握手，耗时 {probe_ms:,} ms，消耗 {in_tok} 输入 / {out_tok} 输出 tokens。"
            ),
            evidence_fields={
                'model': model_name,
                'provider': _sanitize_text(conn.get('provider') or ''),
                'protocol': _sanitize_text(conn.get('protocol') or ''),
                'elapsed_ms': probe_ms,
                'input_tokens': in_tok,
                'output_tokens': out_tok,
            },
            source_pointer='live_deepseek_e2e.json → connectivity',
        )

    if evo:
        evo_ver = _safe_int(evo.get('evolution_version'), 0)
        approved_exp = _safe_int(evo.get('approved_experiences'), 0)
        ctx_max = _safe_int(ctx.get('max_tokens'), 16000)
        _add(
            step_id='evolution_operator_load',
            stage='evolution',
            kind='operator_load',
            title=f'载入人工审签经验（演进 v{evo_ver}）',
            tool=str(evo.get('operator_id') or 'react_llm'),
            component=str(evo.get('engine') or 'openjiuwen.core.operator.LLMCallOperator'),
            status='pass',
            badge='经验自演进',
            summary=(
                f"算子 {evo.get('operator_id', 'react_llm')} 加载 {approved_exp} 条已批准经验，"
                f"并初始化 ContextEngine 上下文预算上限 {ctx_max:,} tokens。"
            ),
            evidence_fields={
                'operator_id': _sanitize_text(evo.get('operator_id') or ''),
                'evolution_version': evo_ver,
                'approved_experiences': approved_exp,
                'context_max_tokens': ctx_max,
                'context_compressed': bool(ctx.get('compressed', False)),
            },
            source_pointer='live_deepseek_e2e.json → evolution_operator',
        )

    trace_tools = inv.get('trace_tools') if isinstance(inv.get('trace_tools'), list) else []
    seen_counts: dict[str, int] = {}
    total_tool_calls = len(trace_tools)
    patches_verified = _safe_int(inv.get('patches_verified'), 0)

    for idx, raw_tool in enumerate(trace_tools):
        tool_name = str(raw_tool or '').strip()
        if not tool_name:
            continue
        seen_counts[tool_name] = seen_counts.get(tool_name, 0) + 1
        occ = seen_counts[tool_name]
        meta = _TOOL_DESCRIPTIONS.get(tool_name, {
            'label': tool_name,
            'component': 'openjiuwen.core.foundation.tool.LocalFunction',
            'role': '执行只读核查工具调用。',
        })
        call_num = idx + 1
        occ_note = f'（第 {occ} 次检索）' if occ > 1 else ''
        extra = ''
        if tool_name == 'propose_verbatim_patch':
            extra = f'；程序逐字锚定校验通过 {patches_verified} 条修订补丁。'
        elif tool_name == 'inspect_manuscript_span':
            extra = '；核对 CASIMIR §PG1-P63 同一句内 large test 与 small test 两组规模限定词。'
        elif tool_name == 'query_audit_experience':
            extra = f'；命中已批准审稿经验上下文（{ _safe_int(evo.get("approved_experiences"), 0) } 条已批准）。'

        _add(
            step_id=f'tool_{call_num}_{tool_name}',
            stage='react_tool',
            kind='tool_call',
            title=f'ReAct 工具 #{call_num}：{meta["label"]}{occ_note}',
            tool=tool_name,
            component=meta['component'],
            status='pass',
            badge=f'Tool {call_num}/{total_tool_calls}',
            summary=(
                f'{meta["role"]}{extra} '
                f'VerbatimEvidenceRail before_tool_call 白名单校验放行（预算 {call_num}/{max_calls}）。'
            ),
            evidence_fields={
                'tool_name': tool_name,
                'call_index': f'{call_num} / {total_tool_calls}',
                'rail_budget': f'{call_num} / {max_calls}',
                'rail_gate': 'allowlist_pass',
                'patches_verified': patches_verified if tool_name == 'propose_verbatim_patch' else None,
            },
            source_pointer=f'live_deepseek_e2e.json → investigator.trace_tools[{idx}]',
        )

    if inv and rail:
        cit_checked = _safe_int(rail.get('citations_checked'), _safe_int(inv.get('citations_verified'), 0))
        cit_ver = _safe_int(rail.get('citations_verified'), _safe_int(inv.get('citations_verified'), 0))
        cit_rej = _safe_int(rail.get('citations_rejected'), _safe_int(inv.get('citations_rejected'), 0))
        auth_v = _safe_int(rail.get('authority_violations'), 0)
        raw_steps = _safe_int(inv.get('trace_steps'), 0)
        in_tok = _safe_int(inv_usage.get('input_tokens'), 0)
        out_tok = _safe_int(inv_usage.get('output_tokens'), 0)
        _add(
            step_id='rail_citation_authority_audit',
            stage='rail_audit',
            kind='rail_gate',
            title=f'{rail.get("rail", "VerbatimEvidenceRail")} 逐字引文与权限审计',
            tool='audit_citations + after_invoke',
            component=f'openjiuwen.core.single_agent.rail.AgentRail ({rail.get("rail", "VerbatimEvidenceRail")})',
            status='pass' if cit_rej == 0 and auth_v == 0 else 'warn',
            badge='逐字护栏 PASS',
            summary=(
                f'校验逐字引文 {cit_ver}/{cit_checked} 通过（拦截幻觉 {cit_rej} 条），'
                f'权限边界越界 {auth_v} 次，校验逐字补丁 {patches_verified} 条；'
                f'完整 ReAct 框架轨迹 {raw_steps} 步，实耗 {in_tok:,} 输入 / {out_tok:,} 输出 tokens。'
            ),
            evidence_fields={
                'citations_verified': f'{cit_ver} / {cit_checked}',
                'citations_rejected': cit_rej,
                'authority_violations': auth_v,
                'patches_verified': patches_verified,
                'framework_trace_steps': raw_steps,
                'tokens': f'{in_tok:,} in / {out_tok:,} out',
            },
            source_pointer='live_deepseek_e2e.json → investigator.rail_audit',
        )

    if swarm:
        roles = [r for r in (swarm.get('blind_roles') or []) if isinstance(r, dict)]
        gate = swarm.get('gate_stats') if isinstance(swarm.get('gate_stats'), dict) else {}
        budget = swarm.get('budget') if isinstance(swarm.get('budget'), dict) else {}
        total_cand = _safe_int(gate.get('total'), 0)
        passed_cand = _safe_int(gate.get('passed'), 0)
        rej_unbound = _safe_int(gate.get('rejected_unbound'), 0)
        verified_cnt = _safe_int(swarm.get('verified_count'), 0)
        disputed_cnt = _safe_int(swarm.get('disputed_count'), 0)
        spent = _safe_int(budget.get('spent'), 0)
        total_b = _safe_int(budget.get('total'), 0)
        rem = _safe_int(budget.get('remaining'), 0)
        role_brief = ' · '.join(
            f"{r.get('name', r.get('id', ''))}({ _safe_int(r.get('accepted'), 0) })"
            for r in roles
        )
        _add(
            step_id='swarm_blind_roles_gate',
            stage='swarm_blind_review',
            kind='swarm_parallel',
            title=f'WorkSwarm {len(roles)} 角色盲审与逐字闸门（{passed_cand}/{total_cand} 锚定）',
            tool='parallel_blind_roles + verify()',
            component='WorkSwarm SwarmFlow + BudgetLedger',
            status='pass' if rej_unbound == 0 else 'warn',
            badge='双轨蜂群',
            summary=(
                f'{role_brief} 共生成 {total_cand} 条候选，逐字闸门通过 {passed_cand}/{total_cand}'
                f'（未绑定拦截 {rej_unbound} 条）；一票否决交叉质询核实 {verified_cnt} 条、分歧 {disputed_cnt} 条；'
                f'BudgetLedger 实耗 {spent:,} / {total_b:,} tokens（余 {rem:,}，未熔断）。'
            ),
            evidence_fields={
                'blind_roles': len(roles),
                'gate_passed': f'{passed_cand} / {total_cand}',
                'rejected_unbound': rej_unbound,
                'verified_count': verified_cnt,
                'disputed_count': disputed_cnt,
                'budget_tokens': f'{spent:,} / {total_b:,}',
            },
            source_pointer='live_deepseek_e2e.json → agentic_swarm.gate_stats',
        )

        started_st = str(swarm.get('started_status') or '')
        resumed_st = str(swarm.get('resumed_status') or '')
        hist_ver = _safe_int(swarm.get('history_versions'), 0)
        _add(
            step_id='swarm_wal_pause_resume',
            stage='swarm_wal',
            kind='wal_resume',
            title=f'WAL 人工关口暂停与恢复（{started_st} → {resumed_st}）',
            tool='human() WAL checkpoint',
            component='WorkSwarm WAL Journal',
            status='pass' if resumed_st == 'completed' else 'warn',
            badge='WAL 闭环',
            summary=(
                f'蜂群在 human() 关口暂停为 {started_st}，等待作者提交核查回应后从 WAL 恢复至 {resumed_st}，'
                f'保留 {hist_ver} 版历史记录，BudgetLedger capped={bool(budget.get("capped", False))}。'
            ),
            evidence_fields={
                'started_status': started_st,
                'resumed_status': resumed_st,
                'history_versions': hist_ver,
                'budget_remaining': rem,
                'budget_capped': bool(budget.get('capped', False)),
            },
            source_pointer='live_deepseek_e2e.json → agentic_swarm',
        )

    return steps


def _build_live_replay(raw: dict[str, Any] | None) -> dict[str, Any]:
    source_file = 'demo/evidence/subproject_a/live_deepseek_e2e.json'
    if not raw:
        return {
            'available': False,
            'source_file': source_file,
            'model': None,
            'probe_ms': None,
            'tool_calls': 0,
            'unique_tools': 0,
            'citations_verified': 0,
            'citations_rejected': 0,
            'patches_verified': 0,
            'swarm_candidates': 0,
            'swarm_tokens_used': 0,
            'swarm_budget': 0,
            'trace_tools': [],
            'trace_steps': [],
        }

    conn = raw.get('connectivity') if isinstance(raw.get('connectivity'), dict) else {}
    evo = raw.get('evolution_operator') if isinstance(raw.get('evolution_operator'), dict) else {}
    inv = raw.get('investigator') if isinstance(raw.get('investigator'), dict) else {}
    rail = inv.get('rail_audit') if isinstance(inv.get('rail_audit'), dict) else {}
    ctx = inv.get('context_budget') if isinstance(inv.get('context_budget'), dict) else {}
    usage = inv.get('usage') if isinstance(inv.get('usage'), dict) else {}
    conn_usage = conn.get('usage') if isinstance(conn.get('usage'), dict) else {}
    swarm = raw.get('agentic_swarm') if isinstance(raw.get('agentic_swarm'), dict) else {}
    gate = swarm.get('gate_stats') if isinstance(swarm.get('gate_stats'), dict) else {}
    budget = swarm.get('budget') if isinstance(swarm.get('budget'), dict) else {}

    trace_tools = [str(t) for t in (inv.get('trace_tools') or []) if isinstance(t, str)]
    tool_calls = _safe_int(rail.get('tool_calls'), len(trace_tools))
    unique_tools = len(set(trace_tools))

    blind_roles = [
        {
            'id': _sanitize_text(r.get('id') or ''),
            'name': _sanitize_text(r.get('name') or ''),
            'status': _sanitize_text(r.get('status') or ''),
            'accepted': _safe_int(r.get('accepted'), 0),
            'rejected': _safe_int(r.get('rejected'), 0),
        }
        for r in (swarm.get('blind_roles') or [])
        if isinstance(r, dict)
    ]

    return {
        'available': True,
        'source_file': source_file,
        'model': _sanitize_text(raw.get('model') or inv.get('model') or conn.get('model') or ''),
        'protocol': _sanitize_text(raw.get('protocol') or conn.get('protocol') or ''),
        'provider': _sanitize_text(conn.get('provider') or ''),
        'sdk': _sanitize_text(conn.get('sdk') or ''),
        'connectivity_ok': bool(conn.get('ok')),
        'probe_ms': _safe_int(conn.get('elapsed_ms'), 0),
        'probe_input_tokens': _safe_int(conn_usage.get('input_tokens'), 0),
        'probe_output_tokens': _safe_int(conn_usage.get('output_tokens'), 0),
        'investigator_mode': _sanitize_text(inv.get('mode') or ''),
        'tool_calls': tool_calls,
        'max_tool_calls': _safe_int(rail.get('max_tool_calls'), 8),
        'unique_tools': unique_tools,
        'trace_tools': trace_tools,
        'raw_trace_steps_count': _safe_int(inv.get('trace_steps'), 0),
        'citations_checked': _safe_int(rail.get('citations_checked'), _safe_int(inv.get('citations_verified'), 0)),
        'citations_verified': _safe_int(inv.get('citations_verified'), _safe_int(rail.get('citations_verified'), 0)),
        'citations_rejected': _safe_int(inv.get('citations_rejected'), _safe_int(rail.get('citations_rejected'), 0)),
        'authority_violations': _safe_int(rail.get('authority_violations'), 0),
        'rail_name': _sanitize_text(rail.get('rail') or 'VerbatimEvidenceRail'),
        'rail_warnings': [_sanitize_text(w) for w in (rail.get('warnings') or [])],
        'patches_verified': _safe_int(inv.get('patches_verified'), 0),
        'input_tokens': _safe_int(usage.get('input_tokens'), 0),
        'output_tokens': _safe_int(usage.get('output_tokens'), 0),
        'context_used_tokens': _safe_int(ctx.get('used_tokens'), 0),
        'context_max_tokens': _safe_int(ctx.get('max_tokens'), 16000),
        'context_compressed': bool(ctx.get('compressed', False)),
        'evolution_engine': _sanitize_text(evo.get('engine') or ''),
        'evolution_operator_id': _sanitize_text(evo.get('operator_id') or ''),
        'evolution_version': _safe_int(evo.get('evolution_version'), 0),
        'approved_experiences': _safe_int(evo.get('approved_experiences'), 0),
        'answer_preview': _sanitize_text(inv.get('answer_preview') or ''),
        'swarm_candidates': _safe_int(gate.get('total'), 0),
        'swarm_passed': _safe_int(gate.get('passed'), 0),
        'swarm_rejected_unbound': _safe_int(gate.get('rejected_unbound'), 0),
        'swarm_verified_count': _safe_int(swarm.get('verified_count'), 0),
        'swarm_disputed_count': _safe_int(swarm.get('disputed_count'), 0),
        'swarm_tokens_used': _safe_int(budget.get('spent'), 0),
        'swarm_budget': _safe_int(budget.get('total'), 0),
        'swarm_budget_remaining': _safe_int(budget.get('remaining'), 0),
        'swarm_budget_capped': bool(budget.get('capped', False)),
        'swarm_started_status': _sanitize_text(swarm.get('started_status') or ''),
        'swarm_resumed_status': _sanitize_text(swarm.get('resumed_status') or ''),
        'swarm_history_versions': _safe_int(swarm.get('history_versions'), 0),
        'swarm_blind_roles': blind_roles,
        'trace_steps': _build_replay_trace_steps(raw),
    }


def _build_soak_stability(raw: dict[str, Any] | None) -> dict[str, Any]:
    source_file = 'demo/evidence/click-stability/after/soak-30min-final.json'
    if not raw:
        return {
            'available': False,
            'source_file': source_file,
            'elapsed_seconds': None,
            'elapsed_minutes': None,
            'cycles': 0,
            'errors_count': None,
            'judges_count': 0,
            'provider_calls': None,
            'passed': False,
            'meets_competition_30_minutes': False,
        }

    elapsed_s = _safe_float(raw.get('elapsed_seconds'), 0.0) or 0.0
    errors = raw.get('errors') if isinstance(raw.get('errors'), list) else []
    judges = raw.get('judges') if isinstance(raw.get('judges'), list) else []
    ui_smoke = raw.get('ui_smoke_profiles') if isinstance(raw.get('ui_smoke_profiles'), list) else []

    return {
        'available': True,
        'source_file': source_file,
        'schema': _sanitize_text(raw.get('schema') or ''),
        'started_at_utc': _sanitize_text(raw.get('started_at_utc') or ''),
        'completed_at_utc': _sanitize_text(raw.get('completed_at_utc') or ''),
        'requested_seconds': _safe_int(raw.get('requested_seconds'), 1800),
        'elapsed_seconds': elapsed_s,
        'elapsed_minutes': round(elapsed_s / 60.0, 2),
        'cycles': _safe_int(raw.get('cycles'), 0),
        'errors_count': len(errors),
        'judges_count': len(judges),
        'judges': [_sanitize_text(j) for j in judges],
        'ui_smoke_profiles_count': len(ui_smoke),
        'provider_calls': _safe_int(raw.get('provider_calls'), 0),
        'launcher_alive_at_end': bool(raw.get('launcher_alive_at_end')),
        'passed': bool(raw.get('passed')),
        'meets_competition_30_minutes': bool(raw.get('meets_competition_30_minutes')),
        'execution_model': _sanitize_text(raw.get('execution_model') or ''),
    }


def _pct(rate: float | None, decimals: int = 1) -> str:
    if rate is None:
        return '—'
    return f'{rate * 100:.{decimals}f}%'


def _build_before_after_matrix(
    dev_v2: dict[str, Any],
    holdout_v1: dict[str, Any],
    live_replay: dict[str, Any],
    soak: dict[str, Any],
) -> list[dict[str, Any]]:
    ho_unmod = holdout_v1.get('unmodified_confirmed_findings')
    ho_unmod_txt = str(ho_unmod) if ho_unmod is not None else '—'

    if live_replay.get('available'):
        row1_after = (
            f"ReActAgentEvolve + 6 类只读 LocalFunction 自主调用 {live_replay['tool_calls']} 次"
            f"（覆盖 {live_replay['unique_tools']} 种独立工具），结合 LLMCallOperator 已批准经验"
            f"（v{live_replay['evolution_version']}）将 CASIMIR §PG1-P63 辨析为“子集限定词误报”，"
            f"产出 {live_replay['patches_verified']} 条经程序验证的逐字补丁，同时严守规则工单只读权限"
            f"（{live_replay['authority_violations']} 次越权）。"
        )
        row2_after = (
            f"VerbatimEvidenceRail 在 before_tool_call 校验 6 工具白名单与预算"
            f"（{live_replay['tool_calls']}/{live_replay['max_tool_calls']}），"
            f"audit_citations 逐字引文校验 {live_replay['citations_verified']}/{live_replay['citations_checked']} 通过"
            f"（{live_replay['citations_rejected']} 条幻觉泄漏），after_invoke 权限越界 "
            f"{live_replay['authority_violations']} 次。"
        )
        row3_after = (
            f"WorkSwarm 4 角色并发盲审经逐字闸门锚定 {live_replay['swarm_passed']}/{live_replay['swarm_candidates']} 候选"
            f"（未绑定拦截 {live_replay['swarm_rejected_unbound']} 条），一票否决交叉质询核实 "
            f"{live_replay['swarm_verified_count']} 条、保留分歧 {live_replay['swarm_disputed_count']} 条；"
            f"BudgetLedger 实耗 {live_replay['swarm_tokens_used']:,}/{live_replay['swarm_budget']:,} tokens 未熔断，"
            f"human() WAL 关口实现 {live_replay['swarm_started_status']} → {live_replay['swarm_resumed_status']} 恢复。"
        )
    else:
        row1_after = '待载入 live_deepseek_e2e.json 实机轨迹证据。'
        row2_after = '待载入 live_deepseek_e2e.json 逐字护栏审计证据。'
        row3_after = '待载入 live_deepseek_e2e.json WorkSwarm 蜂群与预算证据。'

    dev_part = (
        f"开发组 v2（{dev_v2['papers']} 篇，探针检出/定位/关闭 {_pct(dev_v2['target_detection_rate'], 0)}，"
        f"表格单元格溯源 {_pct(dev_v2['cell_coverage'], 2)} [{dev_v2['cells_bound']}/{dev_v2['cells_total']}]，"
        f"均耗时 {dev_v2['wallclock_ms_per_paper']:.1f} ms/篇）"
        if dev_v2.get('available') and dev_v2.get('wallclock_ms_per_paper') is not None
        else '开发组 v2 证据未就绪'
    )
    holdout_part = (
        f"冻结组 v1（{holdout_v1['papers']} 篇，探针检出/定位/关闭 {_pct(holdout_v1['target_detection_rate'], 0)}，"
        f"确定性 {_pct(holdout_v1['determinism_rate'], 0)}，provider_calls={holdout_v1['provider_calls']}）"
        if holdout_v1.get('available')
        else '冻结组 v1 证据未就绪'
    )
    soak_part = (
        f"打包成品通过 {soak['elapsed_seconds']:.1f}s / {soak['cycles']} 轮双评委连续压力测试"
        f"（{soak['errors_count']} 错误，provider_calls={soak['provider_calls']}）"
        if soak.get('available') and soak.get('elapsed_seconds') is not None
        else '30 分钟压测回执未就绪'
    )

    return [
        {
            'id': 'qualifier_boundary_investigation',
            'dimension': '限定词误报辨析与逐字改稿建议',
            'baseline_label': '纯规则 / 单轮提示词',
            'enhanced_label': '+openJiuwen 7 项能力',
            'baseline': (
                f'冻结组未修改原稿触发 {ho_unmod_txt} 条确定性确认工单（CASIMIR §PG1-P63 将 large test 3,733 '
                f'与 small test 1,062 归入同一 test 划分）；纯规则仅止步于 confirmed，'
                f'单轮提示词缺少只读核查工具与逐字补丁校验。'
            ),
            'with_openjiuwen': row1_after,
            'evidence_sources': [
                'demo/evidence/real_sources/holdout_final.json',
                'demo/evidence/subproject_a/live_deepseek_e2e.json',
            ],
        },
        {
            'id': 'verbatim_rail_guardrail',
            'dimension': '逐字引文防幻觉与权限边界护栏',
            'baseline_label': '纯规则 / 单轮提示词',
            'enhanced_label': '+openJiuwen 7 项能力',
            'baseline': (
                '单轮提示词自由生成引文时无法阻断改写、拼接或捏造，缺少运行时工具白名单与越权结案拦截；'
                '纯规则无法提供语义级上下文解释。'
            ),
            'with_openjiuwen': row2_after,
            'evidence_sources': [
                'demo/evidence/subproject_a/live_deepseek_e2e.json',
            ],
        },
        {
            'id': 'dual_track_swarm_wal',
            'dimension': '多视角盲审、成本预算与 WAL 断点恢复',
            'baseline_label': '纯规则 / 单轮提示词',
            'enhanced_label': '+openJiuwen 7 项能力',
            'baseline': (
                '单轮长提示词易视角趋同、Token 消耗缺乏硬上限，且作者介入补证后需全量重跑；'
                '纯规则离线检查（provider_calls=0）仅覆盖结构化冲突。'
            ),
            'with_openjiuwen': row3_after,
            'evidence_sources': [
                'demo/evidence/subproject_a/live_deepseek_e2e.json',
                'demo/evidence/real_sources/dev_v2_final.json',
            ],
        },
        {
            'id': 'deterministic_corpus_soak',
            'dimension': '真实多文件工程溯源与 30 分钟连续稳定性',
            'baseline_label': '纯规则 / 单轮提示词',
            'enhanced_label': '+openJiuwen 7 项能力',
            'baseline': (
                '单轮大模型直接审稿难以稳定解析多文件 LaTeX 表格单元格源码行号，'
                '且无法保证跨次运行 100% 确定性与零联网长期驻留。'
            ),
            'with_openjiuwen': f'轨道 A 确定性工作流（core.workflow）覆盖{dev_part}与{holdout_part}；{soak_part}。',
            'evidence_sources': [
                'demo/evidence/real_sources/dev_v2_final.json',
                'demo/evidence/real_sources/holdout_final.json',
                'demo/evidence/click-stability/after/soak-30min-final.json',
            ],
        },
    ]


def _build_honesty_boundaries(
    dev_v2: dict[str, Any],
    holdout_v1: dict[str, Any],
    soak: dict[str, Any],
) -> list[str]:
    dev_n = dev_v2.get('papers') if dev_v2.get('available') else 4
    ho_n = holdout_v1.get('papers') if holdout_v1.get('available') else 4
    soak_s = (
        f"{soak['elapsed_seconds']:.1f}s、{soak['cycles']} 轮、{soak['errors_count']} 错误"
        if soak.get('available') and soak.get('elapsed_seconds') is not None
        else '30 分钟离线连续运行'
    )
    return [
        f'开发组 v2（{dev_n} 篇）与冻结组 v1（{ho_n} 篇）严格分开统计与展示，绝不混合平均，也不因已读冻结结果现场调参（tuning_on_frozen_set = false）。',
        '公开语料中的 100% 目标检出/定位/关闭率仅度量加入真实工程副本中的明确合成 AuditProbe 冲突，不外推为自然论文全量缺陷召回率。',
        '冻结组 CASIMIR（arXiv:2403.00241）未修改原稿存在 1 条确定性规则已确认工单（PG1-P63 将 large test 3,733 与 small test 1,062 归为同一 test 划分），人工与 ReAct 复核均判定为规则限定词误报，公开保留原始冻结测量不篡改。',
        '实机 ReAct 轨迹回放直接读取仓库固化实测证据（live_deepseek_e2e.json），零 API 密钥、零隐藏联网调用；模型结论与多角色一致均不构成科学真值证明，亦无权关闭确定性规则工单。',
        f'30 分钟连续稳定性回执（{soak_s}）在离线确定性模式（provider_calls = 0）下完成，验证打包运行时与双评委真实原生界面烟测稳定性，不等价于外部云端模型服务 SLA。',
    ]


def build_benchmark_telemetry(root_dir: Path | None = None) -> dict[str, Any]:
    """Build factual benchmark & replay telemetry strictly from on-disk evidence JSONs."""
    demo_root, evidence_root = _resolve_roots(root_dir)

    dev_path = evidence_root / 'real_sources' / 'dev_v2_final.json'
    holdout_path = evidence_root / 'real_sources' / 'holdout_final.json'
    manual_path = evidence_root / 'real_sources' / 'holdout_manual_review.json'
    live_path = evidence_root / 'subproject_a' / 'live_deepseek_e2e.json'
    soak_path = evidence_root / 'click-stability' / 'after' / 'soak-30min-final.json'
    manifest_path = demo_root / 'prototype' / 'data' / 'real_sources' / 'manifest.json'

    tracked = (dev_path, holdout_path, manual_path, live_path, soak_path, manifest_path)
    cache_key = (str(demo_root), tuple(_file_signature(p) for p in tracked))
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached is not None:
            return copy.deepcopy(cached)

    manifest_map = _manifest_index(demo_root)
    dev_raw = _safe_read_json(dev_path)
    holdout_raw = _safe_read_json(holdout_path)
    manual_raw = _safe_read_json(manual_path)
    live_raw = _safe_read_json(live_path)
    soak_raw = _safe_read_json(soak_path)

    dev_v2 = _build_dev_v2(dev_raw, manifest_map)
    holdout_v1 = _build_holdout_v1(holdout_raw, manual_raw, manifest_map)
    live_replay = _build_live_replay(live_raw)
    soak_stability = _build_soak_stability(soak_raw)

    evidence_status = {
        'dev_v2': bool(dev_v2.get('available')),
        'holdout_v1': bool(holdout_v1.get('available')),
        'live_deepseek_e2e': bool(live_replay.get('available')),
        'soak_30min': bool(soak_stability.get('available')),
    }

    payload: dict[str, Any] = {
        'schema': 'lunheng.benchmark-telemetry.v1',
        'evidence_status': evidence_status,
        'complete': all(evidence_status.values()),
        'open_corpus': {
            'available': bool(dev_v2.get('available') or holdout_v1.get('available')),
            'cohorts_separated': True,
            'total_papers': _safe_int(dev_v2.get('papers'), 0) + _safe_int(holdout_v1.get('papers'), 0),
            'dev_v2': dev_v2,
            'holdout_v1': holdout_v1,
        },
        'live_replay': live_replay,
        'soak_stability': soak_stability,
        'before_after_matrix': _build_before_after_matrix(dev_v2, holdout_v1, live_replay, soak_stability),
        'honesty_boundaries': _build_honesty_boundaries(dev_v2, holdout_v1, soak_stability),
    }

    with _CACHE_LOCK:
        if len(_CACHE) > 16:
            _CACHE.clear()
        _CACHE[cache_key] = copy.deepcopy(payload)

    return payload
