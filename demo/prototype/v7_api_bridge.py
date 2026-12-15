# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unified V7 API bridge connecting Multimodal Figures, Cross-Paper Evidence,
Deep Research Quality, Project Knowledge Space, 4-Suite Benchmarks & 12-Invariant Security
into HTTP server, CLI, and MCP tool surfaces without bloating server.py.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

PACKAGE = Path(__file__).resolve().parent
REAL_SOURCES_DIR = PACKAGE / 'data' / 'real_sources'
V7_FIGURES_DIR = PACKAGE / 'data' / 'v7_figures'

# Real bundled open-license arXiv archives (CC BY 4.0 / arXiv OA) mapped for fixture auto-resolution.
_BUNDLED_ARCHIVE_HINTS: tuple[tuple[str, Path], ...] = (
    ('2105-03011', REAL_SOURCES_DIR / 'dev' / '2105-03011' / 'original.zip'),
    ('qasper', REAL_SOURCES_DIR / 'dev' / '2105-03011' / 'original.zip'),
    ('information-seeking questions and answers', REAL_SOURCES_DIR / 'dev' / '2105-03011' / 'original.zip'),
    ('2403-00241', REAL_SOURCES_DIR / 'holdout' / '2403-00241' / 'original.zip'),
    ('casimir', REAL_SOURCES_DIR / 'holdout' / '2403-00241' / 'original.zip'),
    ('2401-04259', REAL_SOURCES_DIR / 'dev' / '2401-04259' / 'original.zip'),
    ('2409-13740', REAL_SOURCES_DIR / 'dev' / '2409-13740' / 'original.zip'),
    ('2004-14974', REAL_SOURCES_DIR / 'holdout' / '2004-14974' / 'original.zip'),
    ('2211-06651', REAL_SOURCES_DIR / 'holdout' / '2211-06651' / 'original.zip'),
    ('2306-12587', REAL_SOURCES_DIR / 'dev' / '2306-12587' / 'original.zip'),
    ('2406-16253', REAL_SOURCES_DIR / 'holdout' / '2406-16253' / 'original.zip'),
)


def _resolve_bundled_archive(document: dict[str, Any] | None, fixture_id: str | None) -> Path | None:
    haystacks: list[str] = []
    if fixture_id:
        haystacks.append(str(fixture_id).lower())
    if isinstance(document, dict):
        ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
        haystacks.append(str(ms.get('title') or '').lower())
        prov = document.get('provenance') if isinstance(document.get('provenance'), dict) else {}
        haystacks.append(str(prov.get('filename') or '').lower())
        haystacks.append(str(prov.get('source_path') or '').lower())
        for p in (ms.get('paragraphs') or [])[:6]:
            if isinstance(p, dict):
                haystacks.append(str(p.get('source_path') or '').lower())
                haystacks.append(str(p.get('text') or '')[:160].lower())
    blob = ' '.join(haystacks)
    for token, path in _BUNDLED_ARCHIVE_HINTS:
        if token in blob and path.is_file():
            return path
    return None


def handle_v7_figures_analyze(data: dict[str, Any]) -> dict[str, Any]:
    """Analyze manuscript figures, uploaded standalone images, or bundled real paper archives."""
    from prototype.multimodal_figure_engine import (
        analyze_manuscript_figures,
        extract_figure_from_standalone,
        merge_multimodal_graph,
    )

    doc = data.get('document') if isinstance(data.get('document'), dict) else None
    fixture_id = str(data.get('fixture_id') or '').strip() or None
    image_b64 = data.get('image_base64')
    raw_figures: list[dict[str, Any]] | None = None

    if isinstance(image_b64, str) and image_b64.strip():
        cleaned = image_b64.strip()
        if ',' in cleaned and cleaned.lower().startswith('data:'):
            cleaned = cleaned.split(',', 1)[1]
        try:
            raw_bytes = base64.b64decode(cleaned, validate=True)
        except Exception as exc:
            raise ValueError(f'图表 base64 编码无效：{exc}') from None
        filename = str(data.get('filename') or 'uploaded_figure.png').strip() or 'uploaded_figure.png'
        caption = str(data.get('caption') or '').strip()
        axis_hints = data.get('axis_hints') if isinstance(data.get('axis_hints'), dict) else None
        extracted = extract_figure_from_standalone(
            raw_bytes,
            filename=filename,
            caption=caption,
            figure_number=str(data.get('figure_number') or '1'),
            source_paper=str((doc or {}).get('manuscript', {}).get('title') or filename),
            axis_hints=axis_hints,
        )
        raw_figures = list(extracted.get('figures') or []) if isinstance(extracted, dict) else []

    archive_path: Path | None = None
    if raw_figures is None:
        archive_path = _resolve_bundled_archive(doc, fixture_id)

    effective_doc = doc if isinstance(doc, dict) else {
        'manuscript': {'title': str(data.get('filename') or '独立科研图表分析'), 'paragraphs': []},
        'experiment': {},
    }

    existing_graph = data.get('existing_graph') if isinstance(data.get('existing_graph'), dict) else None
    result = analyze_manuscript_figures(
        effective_doc,
        figures=raw_figures,
        archive_path=archive_path,
        existing_graph=existing_graph,
    )
    if existing_graph and isinstance(result.get('graph_extension'), dict):
        result['merged_knowledge_graph'] = merge_multimodal_graph(existing_graph, result['graph_extension'])
    for item in result.get('figures') or []:
        if isinstance(item, dict):
            rec = item.get('recognition') if isinstance(item.get('recognition'), dict) else {}
            item.setdefault('chart_type', rec.get('chart_type') or 'unknown')
            item.setdefault('recognition_status', rec.get('recognition_status') or 'unreliable')
            item.setdefault('honesty_message', rec.get('honesty_message') or '')
    result['schema_version'] = result.get('schema', 'lunheng.multimodal-figures.v7')
    result.setdefault('figure_claim_links', result.get('claim_consistency_checks') or [])
    result.setdefault('multimodal_graph_extension', result.get('graph_extension'))
    result['resolved_archive'] = archive_path.name if archive_path else None
    return result


def handle_v7_cross_paper_verify(data: dict[str, Any]) -> dict[str, Any]:
    """Verify citation claims against legally accessible open or user-authorized full text."""
    from prototype.cross_paper_evidence import verify_cross_paper_citations

    doc = data.get('document') if isinstance(data.get('document'), dict) else None
    if doc is None:
        raise ValueError('跨论文全文证据验证必须提供 document 对象')
    allow_network = bool(data.get('allow_network', False))
    local_corpus = data.get('local_corpus') if isinstance(data.get('local_corpus'), list) else None
    res = verify_cross_paper_citations(
        doc,
        local_corpus=local_corpus,
        use_bundled_real_sources=bool(data.get('use_bundled_real_sources', True)),
        allow_network=allow_network,
    )
    res['schema_version'] = res.get('schema', 'lunheng.cross-paper-evidence.v7')
    for v in res.get('verifications') or []:
        if isinstance(v, dict):
            v.setdefault('citation_ref', v.get('reference_id') or '')
    res.setdefault('disagreements', res.get('literature_disagreements') or [])
    res.setdefault('non_independent_clusters', (res.get('independent_source_analysis') or {}).get('non_independent_clusters') or [])
    res.setdefault('honesty_notice', res.get('epistemic_notice', ''))
    return res


def handle_v7_deep_quality(data: dict[str, Any], *, project_db_path: Path | None = None) -> dict[str, Any]:
    """Run V7 deep research quality audit (claim strength, stats boundary, repro gaps, delivery check)."""
    from prototype.deep_quality_engine import run_deep_quality_audit

    doc = data.get('document') or data.get('input')
    if not isinstance(doc, dict):
        raise ValueError('深度质量审查必须提供 document 对象')
    res = run_deep_quality_audit(
        doc,
        review=data.get('review') if isinstance(data.get('review'), dict) else None,
        figures_report=data.get('figures_report') if isinstance(data.get('figures_report'), dict) else None,
        venue_template_id=str(data.get('template_id') or data.get('venue_template_id') or 'generic_preprint_v1'),
        custom_template=data.get('custom_template') if isinstance(data.get('custom_template'), dict) else None,
        old_template=data.get('previous_template') if isinstance(data.get('previous_template'), dict) else None,
        submission_files=data.get('submission_files') if isinstance(data.get('submission_files'), list) else None,
        rebuttal_report=data.get('rebuttal_report') if isinstance(data.get('rebuttal_report'), dict) else None,
        project_id=str(data.get('project_id') or '') or None,
        db_path=project_db_path,
    )
    res['schema_version'] = res.get('schema', 'lunheng.deep-quality.v7')
    cs = res.get('claim_strength') if isinstance(res.get('claim_strength'), dict) else {}
    res.setdefault('claim_strength_risks', cs.get('risks') or cs.get('items') or [])
    res.setdefault('statistical_audit', res.get('statistical_reporting') or {})
    res.setdefault('pre_submission_consistency', res.get('consistency_12_areas') or {})
    res.setdefault('delivery_checklist', res.get('delivery_bundle') or {})
    return res


def handle_v7_benchmark_suite_info(benchmark_db_path: Path | None = None) -> dict[str, Any]:
    """Return catalog metadata for all 4 V7 benchmark suites + available model profiles (no secrets)."""
    from prototype.cross_paper_evidence import load_cross_paper_benchmark_cases
    from prototype.multimodal_figure_engine import DEFAULT_V7_CASES_PATH
    from prototype.v6_benchmark_suite import list_frozen_case_summaries
    from prototype.v7_model_eval import V7ModelEvalStore, list_model_profiles
    import json

    core_meta = list_frozen_case_summaries()
    mm_cases = json.loads(DEFAULT_V7_CASES_PATH.read_text(encoding='utf-8')).get('cases', []) if DEFAULT_V7_CASES_PATH.is_file() else []
    cp_cases = load_cross_paper_benchmark_cases().get('cases', [])
    profiles = list_model_profiles()
    history = V7ModelEvalStore(benchmark_db_path).list_evals(limit=20) if benchmark_db_path else []

    return {
        'schema_version': 'lunheng.v7-benchmark-suite.v1',
        'suites': [
            {
                'id': 'core',
                'label': '15 例核心+V7 Agent',
                'case_count': int(core_meta.get('case_count', 15)),
                'offline_ready': True,
                'description': '覆盖 15 类科研失效模式的冻结集（含 BENCH-10/12/13 通用根因修复验证与 WAL 0 重复恢复）。',
            },
            {
                'id': 'multimodal',
                'label': '12 例多模态图表',
                'case_count': len(mm_cases),
                'offline_ready': True,
                'description': '覆盖坐标轴、图例、多子图、误差棒、像素数值反推、图表-正文冲突、低清与显微拒识。',
            },
            {
                'id': 'cross_paper',
                'label': '12 例跨论文全文',
                'case_count': len(cp_cases),
                'offline_ready': True,
                'description': '覆盖开放全文支持/冲突、条件范围扩大警示、多文献分歧、同团队去重与付费墙诚实拒识。',
            },
            {
                'id': 'multi_model',
                'label': '多模型在线对照',
                'case_count': int(core_meta.get('case_count', 15)),
                'offline_ready': True,
                'live_capable': any(p.get('configured') for p in profiles),
                'description': '同集对照离线基线与用户显式授权后的真实在线模型（单 Agent vs WorkSwarm，含 95% CI 与成本延迟）。',
            },
        ],
        'model_profiles': profiles,
        'history': history,
        'privacy_default': {
            'allow_live_llm': False,
            'allow_external_transmission': False,
            'redact_sensitive': True,
        },
        'honesty_notice': (
            '离线零密钥基线（0 LLM / $0）与真实在线模型实测严格分列；未配置 API Key 的模型商保持 unconfigured 状态，绝不伪造在线调用。'
        ),
    }


def _normalize_core_result(raw: dict[str, Any]) -> dict[str, Any]:
    mode_metrics = raw.get('mode_metrics') or {}
    profiles = []
    case_results = []
    for mid, m in mode_metrics.items():
        if not isinstance(m, dict):
            continue
        f1 = float(m.get('f1', 0.0))
        profiles.append({
            'id': mid,
            'name': mid,
            'is_live_llm': False,
            'precision': float(m.get('precision', 0.0)),
            'recall': float(m.get('recall', 0.0)),
            'f1': f1,
            'f1_ci95': m.get('f1_ci95') or [f1, f1],
            'fpr': float(m.get('fpr', 0.0)),
            'latency_ms': float(m.get('avg_latency_ms', 0.0)),
            'cost_usd': 0.0,
            'profile_summary': (
                f"命中 {m.get('passed_cases', 0)}/{m.get('total_cases', 15)}，"
                f"Grounding {m.get('evidence_grounding_rate', 0)*100:.0f}%，"
                + (f"WAL恢复 {m.get('recovery_success_rate', 0)*100:.0f}%" if (m.get('recovery_attempted') or 0) > 0 else '确定性基线')
            ),
        })
        for cr in (raw.get('per_mode_cases') or {}).get(mid) or []:
            case_results.append({
                'case_id': cr.get('case_id'),
                'title': cr.get('title', ''),
                'mode_id': mid,
                'mode_name': mid,
                'expected': cr.get('expected_verdict'),
                'actual': cr.get('actual_verdict'),
                'passed': bool(cr.get('passed')),
                'reason': cr.get('reason', ''),
            })
    return {
        **raw,
        'suite': 'core',
        'live_llm_used': False,
        'case_count': raw.get('case_count', 15),
        'model_profiles': profiles,
        'case_results': case_results,
    }


def _normalize_multimodal_result(raw: dict[str, Any]) -> dict[str, Any]:
    m = raw.get('metrics') or {}
    overall = float(m.get('overall_pass_rate', raw.get('overall_pass_rate', 0.0)))
    profiles = [{
        'id': 'v7_multimodal_engine',
        'name': 'V7 多模态图表智能引擎（离线）',
        'is_live_llm': False,
        'precision': 1.0 - float(m.get('false_positive_rate', 0.0)),
        'recall': 1.0 - float(m.get('false_negative_rate', 0.0)),
        'f1': overall,
        'f1_ci95': [overall, overall],
        'fpr': float(m.get('false_positive_rate', 0.0)),
        'latency_ms': float(m.get('avg_latency_ms', 0.0)),
        'cost_usd': 0.0,
        'profile_summary': (
            f"结构识别 {m.get('structure_recognition_accuracy', 0)*100:.0f}%，"
            f"像素反推均误差 {m.get('mean_numeric_error_pct', 0):.2f}%，"
            f"诚实人工复核率 {m.get('human_review_rate', 0)*100:.0f}%"
        ),
    }]
    case_results = [
        {
            'case_id': c.get('case_id'),
            'title': c.get('title', ''),
            'mode_id': 'v7_multimodal_engine',
            'mode_name': 'V7 多模态图表引擎',
            'expected': c.get('expected_verdict') or c.get('expected_chart_type'),
            'actual': c.get('actual_verdict') or c.get('actual_chart_type'),
            'passed': bool(c.get('passed')),
            'reason': c.get('reason') or c.get('detail', ''),
        }
        for c in raw.get('per_case_results') or raw.get('cases') or raw.get('case_results') or []
    ]
    return {
        **raw,
        'suite': 'multimodal',
        'live_llm_used': False,
        'total_cases': int(m.get('total_cases', len(case_results))),
        'passed_cases': int(m.get('passed_cases', sum(1 for c in case_results if c['passed']))),
        'case_count': int(m.get('total_cases', len(case_results))),
        'model_profiles': profiles,
        'case_results': case_results,
    }


def _normalize_cross_paper_result(raw: dict[str, Any]) -> dict[str, Any]:
    m = raw.get('metrics') or {}
    f1 = float(m.get('f1', 0.0))
    profiles = [{
        'id': 'v7_cross_paper_engine',
        'name': 'V7 跨论文全文证据引擎（离线）',
        'is_live_llm': False,
        'precision': float(m.get('precision', 0.0)),
        'recall': float(m.get('recall', 0.0)),
        'f1': f1,
        'f1_ci95': [f1, f1],
        'fpr': float(m.get('false_positive_rate', 0.0)),
        'latency_ms': float(m.get('avg_latency_ms', 0.0)),
        'cost_usd': 0.0,
        'profile_summary': (
            f"引文支持准确 {m.get('citation_support_accuracy', 0)*100:.0f}%，"
            f"条件范围识别 {m.get('scope_mismatch_detection_rate', 0)*100:.0f}%，"
            f"同团队去重 {m.get('non_independent_dedup_accuracy', 0)*100:.0f}%"
        ),
    }]
    case_results = [
        {
            'case_id': c.get('case_id'),
            'title': c.get('title', ''),
            'mode_id': 'v7_cross_paper_engine',
            'mode_name': 'V7 跨论文全文引擎',
            'expected': c.get('expected_verdict'),
            'actual': c.get('actual_verdict'),
            'passed': bool(c.get('passed')),
            'reason': c.get('reason') or c.get('detail', ''),
        }
        for c in raw.get('cases') or raw.get('case_results') or []
    ]
    return {
        **raw,
        'suite': 'cross_paper',
        'live_llm_used': False,
        'case_count': raw.get('total_cases', len(case_results)),
        'model_profiles': profiles,
        'case_results': case_results,
    }


def handle_v7_benchmark_run(data: dict[str, Any], *, benchmark_store: Any = None) -> dict[str, Any]:
    """Execute any V7 benchmark suite cleanly with strict offline vs live-LLM separation."""
    raw_suite = str(data.get('suite') or 'core').strip().lower()
    suite_map = {
        'core': 'core', 'core_v7': 'core', 'core_15': 'core',
        'multimodal': 'multimodal', 'multimodal_figures': 'multimodal',
        'cross_paper': 'cross_paper', 'cross_paper_fulltext': 'cross_paper',
        'multi_model': 'multi_model', 'multi_model_live': 'multi_model',
    }
    suite = suite_map.get(raw_suite, raw_suite)
    repeats = max(1, min(5, int(data.get('repeats', 1))))
    allow_live = bool(data.get('allow_live_llm', False))
    allow_tx = bool(data.get('allow_external_transmission', False))

    if suite == 'core':
        from prototype.v6_benchmark_suite import run_v6_benchmark
        modes = data.get('modes') if isinstance(data.get('modes'), list) else [
            'pure_rules_v5', 'v5_consistency_stack', 'v6_evidence_intel', 'v7_agent_planner'
        ]
        raw = run_v6_benchmark(modes=modes, repeats=repeats, store=benchmark_store, save=bool(data.get('save', True)), label=data.get('label') or 'v7_core')
        return _normalize_core_result(raw)

    if suite == 'multimodal':
        from prototype.multimodal_figure_engine import run_multimodal_benchmark
        return _normalize_multimodal_result(run_multimodal_benchmark())

    if suite == 'cross_paper':
        from prototype.cross_paper_evidence import run_cross_paper_benchmark
        return _normalize_cross_paper_result(run_cross_paper_benchmark())

    if suite == 'multi_model':
        from prototype.v7_model_eval import run_v7_multi_model_eval
        db_path = getattr(benchmark_store, 'path', None)
        effective_tx = bool(allow_live and allow_tx)
        raw = run_v7_multi_model_eval(
            offline_modes=data.get('offline_modes') if isinstance(data.get('offline_modes'), list) else ('pure_rules_v5', 'v5_consistency_stack', 'v6_evidence_intel', 'v7_agent_planner'),
            online_profiles=data.get('model_configs') if isinstance(data.get('model_configs'), list) else (['minimax_flash_single_low', 'minimax_flash_single_medium', 'minimax_flash_workswarm_multi', 'deepseek_chat', 'qwen_plus'] if effective_tx else ['minimax_flash_single_low', 'deepseek_chat', 'qwen_plus']),
            case_ids=data.get('case_ids') if isinstance(data.get('case_ids'), list) else None,
            repeats=repeats,
            allow_external_transmission=effective_tx,
            redact_sensitive=bool(data.get('redact_sensitive', True)),
            db_path=db_path,
            save=bool(data.get('save', True)),
            label=str(data.get('label') or 'v7_multi_model'),
        )
        profiles = []
        offline_block = (raw.get('offline_baselines') or {}).get('mode_metrics') or raw.get('offline_results') or {}
        for pid, entry in offline_block.items():
            if not isinstance(entry, dict):
                continue
            f1 = float(entry.get('f1', 0.0))
            profiles.append({
                'id': pid,
                'name': pid,
                'is_live_llm': False,
                'precision': float(entry.get('precision', 0.0)),
                'recall': float(entry.get('recall', 0.0)),
                'f1': f1,
                'f1_ci95': entry.get('f1_ci95') or [f1, f1],
                'fpr': float(entry.get('fpr', 0.0)),
                'latency_ms': float(entry.get('avg_latency_ms', 0.0)),
                'cost_usd': 0.0,
                'profile_summary': f"离线确定性基线（命中 {entry.get('passed_cases', 0)}/{entry.get('total_cases', 15)}）",
            })
        online_block = raw.get('online_evaluations') or raw.get('online_results') or {}
        if isinstance(online_block, list):
            online_iter = [(item.get('profile_id') or f'online_{i}', item) for i, item in enumerate(online_block) if isinstance(item, dict)]
        else:
            online_iter = list(online_block.items())
        for pid, entry in online_iter:
            if not isinstance(entry, dict):
                continue
            st = entry.get('status')
            m = entry.get('metrics') or entry.get('summary_metrics') or {}
            def _mval(k: str) -> float:
                v = m.get(k, 0.0)
                return float(v.get('mean', 0.0)) if isinstance(v, dict) else float(v or 0.0)
            f1 = _mval('f1')
            ci = m.get('f1', {}).get('ci95') if isinstance(m.get('f1'), dict) else None
            profiles.append({
                'id': pid,
                'name': entry.get('label') or entry.get('model') or pid,
                'is_live_llm': st == 'completed',
                'status': st,
                'precision': _mval('precision'),
                'recall': _mval('recall'),
                'f1': f1,
                'f1_ci95': ci or [f1, f1],
                'fpr': _mval('fpr'),
                'latency_ms': float((entry.get('latency_ms') or {}).get('p50', 0.0)),
                'cost_usd': entry.get('estimated_cost_usd'),
                'profile_summary': entry.get('reason') or entry.get('status_note') or f"状态：{st}",
            })
        return {
            **raw,
            'suite': 'multi_model',
            'live_llm_used': bool(raw.get('execution_mode') == 'live_online_llm' or any(p.get('is_live_llm') for p in profiles)),
            'model_profiles': profiles,
            'case_results': raw.get('failure_cases') or [],
        }

    raise ValueError('不支持的 V7 评测套件：仅支持 core、multimodal、cross_paper 或 multi_model。')
