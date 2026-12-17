# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unified V8 API Bridge for LunHeng (论衡) Next Generation Round 1.

Connects all three V8 Round 1 core engines into HTTP (`server.py`) and CLI (`cli.py`)
with strict offline-first security, zero V7 mutation, and honest epistemic boundaries:
1. Direction A — Open Research Data Validation Engine
   (`open_research_provenance.py`, `open_research_adapter.py`, `open_dataset_benchmark.py`)
2. Direction B — Multimodal Scientific Figure Engine V2
   (`multimodal_figure_v2.py`, 11 chart types, 5-tier provenance, 5-stage joint reasoning,
    pure-stdlib lightweight portable PNG analyzer)
3. Direction C — Cross-Paper Scientific Evidence Network V2
   (`cross_paper_network_v2.py`, 8-layer entity graph, 6-class non-naïve conflict attribution,
    7-signal evidence independence with mandatory `独立性未确认`, progressive graph queries)
"""
from __future__ import annotations

import base64
from collections import Counter
import json
from pathlib import Path
import time
from typing import Any

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
V8_FIGURES_DIR = PROTOTYPE_DIR / 'data' / 'v8_figures'
V8_BENCHMARK_DIR = DEMO_ROOT / 'evidence' / 'benchmark'

V8_API_SCHEMA = 'lunheng.v8-api-bridge.v8'


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _get_open_research_router(cache_db_path: Path | None = None):
    from prototype.open_research_adapter import (
        DEFAULT_CACHE_DB_PATH,
        DEFAULT_SNAPSHOT_PATH,
        OpenResearchRouter,
    )
    return OpenResearchRouter(
        cache_db_path=cache_db_path or DEFAULT_CACHE_DB_PATH,
        snapshot_path=DEFAULT_SNAPSHOT_PATH,
    )


# ---------------------------------------------------------------------------
# Direction A: Open Research Data Validation & Provenance Governance
# ---------------------------------------------------------------------------

def handle_v8_open_research_provenance(
    query: dict[str, Any] | None = None,
    *,
    cache_db_path: Path | None = None,
) -> dict[str, Any]:
    """Return real live-harvested open-research corpus provenance & hash-chained WAL audit log."""
    from prototype.open_research_adapter import DEFAULT_SNAPSHOT_PATH
    from prototype.open_research_provenance import ALLOWED_OPEN_RESEARCH_HOSTS

    q = query or {}
    provider_filter = str(q.get('provider') or '').strip().lower() or None
    access_filter = str(q.get('access_level') or '').strip().lower() or None
    search_q = str(q.get('q') or '').strip().lower()
    audit_limit = max(1, min(200, int(q.get('audit_limit', 50))))

    snapshot = _load_json_safe(DEFAULT_SNAPSHOT_PATH) or {}
    raw_records = snapshot.get('records') if isinstance(snapshot.get('records'), list) else []

    by_provider: Counter[str] = Counter()
    by_access: Counter[str] = Counter()
    cards: list[dict[str, Any]] = []

    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        prov = rec.get('provenance') if isinstance(rec.get('provenance'), dict) else {}
        provider = str(rec.get('provider') or prov.get('provider') or 'unknown')
        access_level = str(prov.get('access_level') or rec.get('access_level') or 'unavailable_restricted')
        by_provider[provider] += 1
        by_access[access_level] += 1

        if provider_filter and provider.lower() != provider_filter:
            continue
        if access_filter and access_level.lower() != access_filter:
            continue

        title = str(rec.get('title') or '')
        cid = str(rec.get('canonical_id') or '')
        lic = str(prov.get('license') or 'unknown')
        if search_q and search_q not in f'{cid} {title} {provider} {lic} {access_level}'.lower():
            continue

        cards.append({
            'canonical_id': cid,
            'identifier_type': rec.get('identifier_type'),
            'provider': provider,
            'title': title,
            'authors': (rec.get('authors') or [])[:6],
            'year': rec.get('year'),
            'venue': rec.get('venue') or '',
            'version': rec.get('version'),
            'fetch_status': rec.get('fetch_status'),
            'http_status': rec.get('http_status'),
            'access_level': access_level,
            'license': lic,
            'license_category': prov.get('license_category'),
            'can_verify_fulltext': bool(prov.get('can_verify_fulltext', False)),
            'allows_redistribution': bool(prov.get('allows_redistribution', False)),
            'source_url': prov.get('source_url') or '',
            'fetched_at_utc': prov.get('fetched_at_utc') or '',
            'content_sha256': prov.get('content_sha256') or '',
            'abstract_preview': str(rec.get('abstract') or '')[:260],
            'fulltext_section_count': len(rec.get('fulltext_sections') or []),
            'harvest_label': rec.get('harvest_label') or '',
            'notes': (rec.get('notes') or [])[:3],
        })

    router = _get_open_research_router(cache_db_path)
    audit_entries = router.list_audit_log(limit=audit_limit, provider=provider_filter)
    chain_status = router.store.verify_audit_chain()

    return {
        'schema': 'lunheng.open-research-provenance-view.v8',
        'snapshot_path': str(DEFAULT_SNAPSHOT_PATH.name),
        'snapshot_sha256': snapshot.get('snapshot_sha256') or '',
        'harvested_at_utc': snapshot.get('harvest_finished_at_utc') or snapshot.get('harvested_at_utc') or snapshot.get('generated_at_utc') or '',
        'corpus_summary': {
            'total_records': len(raw_records),
            'filtered_records': len(cards),
            'by_provider': dict(sorted(by_provider.items())),
            'by_access_level': dict(sorted(by_access.items())),
        },
        'records': cards,
        'audit_log': {
            'total_checked': chain_status.get('checked', 0),
            'hash_chain_valid': bool(chain_status.get('valid', False)),
            'head_hash': chain_status.get('head_hash') or ('0' * 64),
            'entries': list(reversed(audit_entries[-audit_limit:])),
        },
        'security_policy': {
            'default_allow_network': False,
            'allowed_hosts': sorted(ALLOWED_OPEN_RESEARCH_HOSTS),
            'redirects_disabled': True,
            'paywall_bypass_blocked': True,
            'non_fulltext_cannot_verify_fulltext': True,
        },
        'epistemic_notice': (
            '本模块严格区分 open_fulltext、user_authorized_fulltext、abstract_only、metadata_only 与 unavailable_restricted；'
            '仅元数据或仅摘要记录的 can_verify_fulltext 恒为 False，默认离线（allow_network=False）绝不私自发起外网请求，'
            '且绝不绕过任何付费墙或登录限制。'
        ),
    }


def handle_v8_open_research_fetch(
    data: dict[str, Any],
    *,
    cache_db_path: Path | None = None,
) -> dict[str, Any]:
    """Fetch a single open-research record through the SSRF-guarded, offline-first OpenResearchRouter."""
    from prototype.open_research_provenance import SecurityPolicyError, validate_open_research_url

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    identifier = str(data.get('identifier') or '').strip()
    if not identifier:
        raise ValueError('缺少必填参数 identifier（支持 DOI、arXiv ID、PMCID 或 OpenAlex W-ID）')

    provider = str(data.get('provider') or '').strip() or None
    allow_network = bool(data.get('allow_network', False))
    bypass_cache = bool(data.get('bypass_cache', False))
    user_ctx = data.get('user_authorized_context') if isinstance(data.get('user_authorized_context'), dict) else None

    # Enforce strict SSRF guard on any raw URL-like identifier before routing
    lower_id = identifier.lower()
    if '://' in identifier or lower_id.startswith(('http:', 'https:', 'file:', 'ftp:', 'gopher:', 'javascript:')):
        if not lower_id.startswith(('https://doi.org/', 'http://doi.org/', 'https://arxiv.org/', 'https://openalex.org/')):
            validate_open_research_url(identifier)

    router = _get_open_research_router(cache_db_path)
    try:
        record = router.fetch_record(
            identifier,
            provider=provider,
            allow_network=allow_network,
            bypass_cache=bypass_cache,
            user_authorized_context=user_ctx,
        )
    except SecurityPolicyError:
        raise

    chain_status = router.store.verify_audit_chain()
    prov = record.get('provenance') if isinstance(record.get('provenance'), dict) else {}

    return {
        'schema': 'lunheng.open-research-fetch-response.v8',
        'allow_network_requested': allow_network,
        'record': record,
        'provenance': prov,
        'audit_chain': chain_status,
        'epistemic_notice': (
            '若 can_verify_fulltext 为 False（如 metadata_only / abstract_only / unavailable_restricted），'
            '仅表示已核验元数据或受限边界，严禁将引文主张标记为全文已验证。'
        ),
    }


# ---------------------------------------------------------------------------
# Direction B: Multimodal Scientific Figure Engine V2
# ---------------------------------------------------------------------------

def handle_v8_figures_v2_fixtures() -> dict[str, Any]:
    """List bundled V8 multimodal figure fixtures and their paired joint-reasoning scenarios."""
    from prototype.multimodal_figure_v2 import CHART_TYPES_V2, CONFLICT_CLASSES_V2, NUMERIC_PROVENANCE_TIERS

    cases_doc = _load_json_safe(V8_BENCHMARK_DIR / 'v8_multimodal_v2_cases.json') or {}
    cases = cases_doc.get('cases') if isinstance(cases_doc.get('cases'), list) else []

    case_by_fixture: dict[str, list[dict[str, Any]]] = {}
    scenarios: list[dict[str, Any]] = []
    for c in cases:
        if not isinstance(c, dict):
            continue
        fname = str(c.get('figure_path') or c.get('fixture_file') or c.get('fixture') or '')
        if not fname:
            doc_figs = (c.get('document') or {}).get('figures') if isinstance(c.get('document'), dict) else None
            for f in (doc_figs or c.get('figures') or []):
                if isinstance(f, dict) and (f.get('path') or f.get('fixture_file')):
                    fname = str(f.get('path') or f.get('fixture_file'))
                    break
        scenarios.append({
            'case_id': c.get('case_id'),
            'task_group': c.get('task_group'),
            'title': c.get('title') or '',
            'fixture_file': Path(fname).name if fname else '',
            'expected_chart_type': (c.get('expected') or {}).get('chart_type'),
            'expected_conflict_class': (c.get('expected') or {}).get('expected_conflict_class') or (c.get('expected') or {}).get('conflict_class'),
            'force_portable_stdlib': bool(c.get('force_portable_stdlib', False)),
            'has_manuscript': bool(c.get('document')),
        })
        if fname:
            case_by_fixture.setdefault(Path(fname).name, []).append(scenarios[-1])

    fixtures: list[dict[str, Any]] = []
    if V8_FIGURES_DIR.is_dir():
        for p in sorted(V8_FIGURES_DIR.iterdir()):
            if p.is_file():
                fixtures.append({
                    'filename': p.name,
                    'format': p.suffix.lstrip('.').lower(),
                    'size_bytes': p.stat().st_size,
                    'scenarios': case_by_fixture.get(p.name, []),
                })

    return {
        'schema': 'lunheng.multimodal-v2-fixtures.v8',
        'chart_types_supported': list(CHART_TYPES_V2),
        'provenance_tiers': list(NUMERIC_PROVENANCE_TIERS),
        'conflict_classes': list(CONFLICT_CLASSES_V2),
        'fixtures': fixtures,
        'scenarios': scenarios,
    }


def _find_multimodal_v2_case(case_id: str) -> dict[str, Any] | None:
    cases_doc = _load_json_safe(V8_BENCHMARK_DIR / 'v8_multimodal_v2_cases.json') or {}
    for c in (cases_doc.get('cases') or []):
        if isinstance(c, dict) and str(c.get('case_id') or '').upper() == case_id.upper():
            return c
    return None


def handle_v8_figures_v2_analyze(data: dict[str, Any]) -> dict[str, Any]:
    """Analyze a scientific figure (bundled fixture, base64 upload, or manuscript) with V8 Engine V2."""
    from prototype.multimodal_figure_v2 import (
        SCHEMA_V2,
        analyze_figure_v2,
        analyze_manuscript_figures_v2,
        assert_provenance_invariants,
        run_joint_figure_text_reasoning,
    )

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')

    t0 = time.perf_counter()
    force_portable = bool(data.get('force_portable_stdlib', False))
    case_id = str(data.get('case_id') or '').strip()
    fixture_filename = str(data.get('fixture_filename') or data.get('fixture_file') or '').strip()
    image_b64 = data.get('image_base64')
    doc = data.get('document') if isinstance(data.get('document'), dict) else None
    caption = str(data.get('caption') or '').strip()
    axis_hints = data.get('axis_hints') if isinstance(data.get('axis_hints'), dict) else None

    selected_case = _find_multimodal_v2_case(case_id) if case_id else None
    if selected_case is not None:
        if doc is None and isinstance(selected_case.get('document'), dict):
            doc = selected_case['document']
        if not fixture_filename:
            raw_fp = str(selected_case.get('figure_path') or selected_case.get('fixture_file') or '')
            if not raw_fp and isinstance(doc, dict):
                doc_figs = doc.get('figures') or []
                if doc_figs and isinstance(doc_figs[0], dict):
                    raw_fp = str(doc_figs[0].get('path') or doc_figs[0].get('fixture_file') or '')
                    if not caption:
                        caption = str(doc_figs[0].get('caption') or '')
            fixture_filename = Path(raw_fp).name if raw_fp else ''
        if not caption:
            caption = str(selected_case.get('caption') or '')
        if axis_hints is None and isinstance(selected_case.get('axis_hints'), dict):
            axis_hints = selected_case['axis_hints']
        if 'force_portable_stdlib' not in data and selected_case.get('force_portable_stdlib'):
            force_portable = True

    analyzed_figures: list[dict[str, Any]] = []
    joint_reasoning: dict[str, Any] | None = None
    source_mode = 'fixture'

    if isinstance(image_b64, str) and image_b64.strip():
        source_mode = 'uploaded_base64'
        cleaned = image_b64.strip()
        if ',' in cleaned and cleaned.lower().startswith('data:'):
            cleaned = cleaned.split(',', 1)[1]
        try:
            raw_bytes = base64.b64decode(cleaned, validate=True)
        except Exception as exc:
            raise ValueError(f'图表 base64 编码无效：{exc}') from None
        filename = Path(str(data.get('filename') or 'uploaded_figure.png').strip() or 'uploaded_figure.png').name
        fig = analyze_figure_v2(
            raw_bytes,
            filename=filename,
            caption=caption,
            figure_id=str(data.get('figure_id') or 'FIG-1'),
            figure_number=str(data.get('figure_number') or '1'),
            axis_hints=axis_hints,
            structured_table=data.get('structured_table') if isinstance(data.get('structured_table'), list) else None,
            force_portable_stdlib=force_portable,
        )
        analyzed_figures = [fig]
        if doc is not None:
            joint_reasoning = run_joint_figure_text_reasoning(analyzed_figures, doc)
    elif fixture_filename:
        source_mode = 'v8_fixture'
        safe_name = Path(fixture_filename).name
        if safe_name != fixture_filename or '..' in fixture_filename or '/' in fixture_filename or '\\' in fixture_filename:
            raise ValueError('非法的图表样例文件名（禁止路径穿越）')
        target = (V8_FIGURES_DIR / safe_name).resolve()
        if not str(target).startswith(str(V8_FIGURES_DIR.resolve())) or not target.is_file():
            raise ValueError(f'找不到 V8 图表样例：{safe_name}')
        fig = analyze_figure_v2(
            target,
            filename=safe_name,
            caption=caption,
            figure_id=str(data.get('figure_id') or (selected_case or {}).get('figure_id') or 'FIG-1'),
            figure_number=str(data.get('figure_number') or (selected_case or {}).get('figure_number') or '1'),
            source_path=str(safe_name),
            axis_hints=axis_hints,
            structured_table=(selected_case or {}).get('structured_table'),
            force_portable_stdlib=force_portable,
        )
        analyzed_figures = [fig]
        if doc is not None:
            joint_reasoning = run_joint_figure_text_reasoning(analyzed_figures, doc)
    elif doc is not None:
        source_mode = 'manuscript'
        res = analyze_manuscript_figures_v2(
            doc,
            base_dir=V8_FIGURES_DIR,
            force_portable_stdlib=force_portable,
        )
        analyzed_figures = list(res.get('figures') or [])
        joint_reasoning = res.get('joint_reasoning')
    else:
        # Default demonstrable V8 scenario: forest plot or portable PNG
        default_case = _find_multimodal_v2_case('MMV2-03') or _find_multimodal_v2_case('MMV2-02')
        if default_case is not None:
            return handle_v8_figures_v2_analyze({
                'case_id': default_case['case_id'],
                'force_portable_stdlib': force_portable,
            })
        raise ValueError('请提供 fixture_filename、case_id、image_base64 或 document')

    violations: list[str] = []
    points_checked = 0
    for fig in analyzed_figures:
        try:
            inv_res = assert_provenance_invariants(fig)
            if isinstance(inv_res, dict):
                points_checked += int(inv_res.get('points_checked', 0))
            elif isinstance(inv_res, list):
                violations.extend(str(x) for x in inv_res)
        except ValueError as exc:
            violations.append(str(exc))

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        'schema': SCHEMA_V2,
        'source_mode': source_mode,
        'case_id': selected_case.get('case_id') if selected_case else None,
        'case_title': selected_case.get('title') if selected_case else '',
        'force_portable_stdlib': force_portable,
        'latency_ms': elapsed_ms,
        'figures_count': len(analyzed_figures),
        'figures': analyzed_figures,
        'joint_reasoning': joint_reasoning or {
            'schema': 'lunheng.multimodal-joint-reasoning.v8',
            'stages': ['figure_evidence', 'manuscript_claim', 'results_paragraph', 'methods_description', 'conclusion'],
            'links': [],
            'conflicts': [],
            'summary': {'total_conflicts': 0, 'by_conflict_class': {}},
        },
        'provenance_invariant_audit': {
            'passed': len(violations) == 0,
            'points_checked': points_checked,
            'violations_count': len(violations),
            'violations': violations,
            'guarantee': 'pixel_estimated / ocr_extracted / model_inferred 严格禁止标记 is_raw_experimental_data=True',
        },
        'epistemic_notice': (
            '图像像素反推与 OCR 数值存在坐标映射误差，已显式标注估算误差区间与人工复核要求，'
            '绝不冒充原始实验数据。无法可靠识别的图表如实输出人工检查提示。'
        ),
    }


# ---------------------------------------------------------------------------
# Direction C: Cross-Paper Scientific Evidence Network V2
# ---------------------------------------------------------------------------

def _list_network_v2_presets() -> list[dict[str, Any]]:
    doc = _load_json_safe(V8_BENCHMARK_DIR / 'v8_cross_paper_v2_cases.json') or {}
    presets: list[dict[str, Any]] = []
    for c in (doc.get('cases') or []):
        if isinstance(c, dict):
            presets.append({
                'case_id': c.get('case_id'),
                'category': c.get('category') or c.get('task_group') or '',
                'title': c.get('title') or '',
                'description': c.get('description') or '',
            })
    return presets


def _load_network_v2_preset(case_id: str) -> dict[str, Any] | None:
    doc = _load_json_safe(V8_BENCHMARK_DIR / 'v8_cross_paper_v2_cases.json') or {}
    for c in (doc.get('cases') or []):
        if isinstance(c, dict) and str(c.get('case_id') or '').upper() == case_id.upper():
            return c
    return None


def handle_v8_evidence_network_v2(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build and progressively query the V8 8-layer Cross-Paper Scientific Evidence Network V2."""
    from prototype.cross_paper_network_v2 import (
        CONFLICT_CLASSES_V8,
        CONFLICT_CLASS_LABELS_ZH,
        DIFFERENT_RESULTS_NOTICE,
        EDGE_TYPES_V8,
        ENTITY_TYPES_V8,
        INDEPENDENCE_HONESTY_NOTICE,
        SCHEMA_NETWORK_V2,
        build_evidence_network_v2,
        query_evidence_network_v2,
    )

    payload = data if isinstance(data, dict) else {}
    t0 = time.perf_counter()
    presets = _list_network_v2_presets()

    case_id = str(payload.get('case_id') or payload.get('preset') or '').strip()
    selected_preset = _load_network_v2_preset(case_id) if case_id else None

    if isinstance(payload.get('papers'), list) and payload['papers']:
        bundle = {'papers': payload['papers']}
        source_label = 'custom_papers'
    elif isinstance(payload.get('document'), dict):
        bundle = payload['document']
        source_label = 'manuscript_document'
    else:
        if selected_preset is None:
            selected_preset = _load_network_v2_preset('V8-CPN-14') or _load_network_v2_preset('V8-CPN-01')
        if selected_preset is None:
            raise ValueError('请提供 papers、document 或有效的 V8 preset case_id')
        inp = (
            selected_preset.get('bundle')
            if isinstance(selected_preset.get('bundle'), dict)
            else (selected_preset.get('input') if isinstance(selected_preset.get('input'), dict) else selected_preset)
        )
        bundle = {'papers': inp.get('papers') or []}
        source_label = str(selected_preset.get('case_id') or 'preset')

    local_corpus = payload.get('local_corpus') if isinstance(payload.get('local_corpus'), (list, dict)) else None
    network = build_evidence_network_v2(bundle, local_corpus=local_corpus)

    raw_node_types = payload.get('node_types')
    node_types = raw_node_types if isinstance(raw_node_types, list) and raw_node_types else None
    raw_edge_types = payload.get('edge_types')
    edge_types = raw_edge_types if isinstance(raw_edge_types, list) and raw_edge_types else None
    conflict_only = bool(payload.get('conflict_only', False))
    expand_node_id = str(payload.get('expand_node_id') or '').strip() or None
    path_from = str(payload.get('path_from') or '').strip() or None
    path_to = str(payload.get('path_to') or '').strip() or None
    offset = max(0, int(payload.get('offset', 0)))
    limit = max(1, min(200, int(payload.get('limit', 40))))

    query_res = query_evidence_network_v2(
        network,
        node_types=node_types,
        edge_types=edge_types,
        conflict_only=conflict_only,
        expand_node_id=expand_node_id,
        path_from=path_from,
        path_to=path_to,
        offset=offset,
        limit=limit,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        'schema': SCHEMA_NETWORK_V2,
        'source_label': source_label,
        'preset_meta': {
            'case_id': selected_preset.get('case_id'),
            'title': selected_preset.get('title'),
            'description': selected_preset.get('description'),
        } if selected_preset else None,
        'elapsed_ms': elapsed_ms,
        'entity_types_taxonomy': list(ENTITY_TYPES_V8),
        'edge_types_taxonomy': list(EDGE_TYPES_V8),
        'conflict_classes_taxonomy': list(CONFLICT_CLASSES_V8),
        'conflict_class_labels_zh': dict(CONFLICT_CLASS_LABELS_ZH),
        'summary': network.get('summary') or {},
        'query_result': query_res,
        'conflicts': network.get('conflicts') or [],
        'version_shifts': (network.get('version_comparisons') or {}).get('shifts') or [],
        'meta_analysis_overlaps': network.get('meta_analysis_overlaps') or [],
        'independence_analysis': network.get('independence_analysis') or {},
        'available_presets': presets,
        'epistemic_notices': {
            'different_results': DIFFERENT_RESULTS_NOTICE,
            'independence': INDEPENDENCE_HONESTY_NOTICE,
        },
    }


# ---------------------------------------------------------------------------
# V8 Independent Stratified Benchmarks (Strictly Separate from V7 39 Cases)
# ---------------------------------------------------------------------------

def _summarize_open_research_receipt(receipt: dict[str, Any] | None) -> dict[str, Any]:
    if not receipt:
        return {'available': False, 'suite_id': 'open_research'}
    ov = receipt.get('overall_summary') or {}
    return {
        'available': True,
        'suite_id': 'open_research',
        'title': 'V8 开放科研数据验证基准（8 类任务分项）',
        'dataset_version': receipt.get('dataset_version'),
        'total_cases': ov.get('total_cases', 16),
        'passed_cases': ov.get('passed_cases', 0),
        'pass_rate': ov.get('pass_rate', 0.0),
        'all_passed': bool(ov.get('all_passed', False)),
        'min_task_f1': ov.get('min_task_f1'),
        'weakest_tasks': ov.get('weakest_tasks') or [],
        'unverifiable_rate': ov.get('overall_unverifiable_rate'),
        'human_review_rate': ov.get('overall_human_review_rate'),
        'evidence_localization_accuracy': ov.get('overall_evidence_localization_accuracy'),
        'external_network_calls': ov.get('external_network_calls', 0),
        'per_task_metrics': receipt.get('per_task_metrics') or {},
        'sample_size_and_limitations': receipt.get('sample_size_and_limitations') or {},
        'receipt_sha256': receipt.get('receipt_sha256') or '',
    }


def _summarize_multimodal_v2_receipt(receipt: dict[str, Any] | None) -> dict[str, Any]:
    if not receipt:
        return {'available': False, 'suite_id': 'multimodal_v2'}
    ov = receipt.get('overall_summary') or {}
    return {
        'available': True,
        'suite_id': 'multimodal_v2',
        'title': 'V8 多模态科研图表 V2 基准（11 类图表 + 5 级溯源 + 6 类联合冲突）',
        'dataset_version': receipt.get('dataset_version'),
        'total_cases': ov.get('total_cases', 14),
        'passed_cases': ov.get('passed_cases', 0),
        'pass_rate': ov.get('overall_pass_rate', 0.0),
        'all_passed': ov.get('passed_cases') == ov.get('total_cases') and ov.get('total_cases', 0) > 0,
        'llm_called': bool(receipt.get('llm_called', False)),
        'network_called': bool(receipt.get('network_called', False)),
        'runtime_capabilities': receipt.get('runtime_capabilities') or {},
        'per_task_metrics': receipt.get('per_task_metrics') or {},
        'sample_size_and_limitations': receipt.get('sample_size_and_limitations') or '',
    }


def _summarize_cross_paper_v2_receipt(receipt: dict[str, Any] | None) -> dict[str, Any]:
    if not receipt:
        return {'available': False, 'suite_id': 'cross_paper_v2'}
    total = int(receipt.get('total_cases', 14))
    passed = int(receipt.get('passed_cases', 0))
    return {
        'available': True,
        'suite_id': 'cross_paper_v2',
        'title': 'V8 跨论文科学证据网络 V2 基准（6 类非朴素冲突 + 7 信号独立性 + 8 层图）',
        'dataset_version': receipt.get('dataset_version'),
        'total_cases': total,
        'passed_cases': passed,
        'pass_rate': round(passed / max(1, total), 4),
        'all_passed': bool(receipt.get('all_passed', False)),
        'total_elapsed_ms': receipt.get('total_elapsed_ms'),
        'per_task_metrics': receipt.get('per_task_metrics') or {},
        'epistemic_notice': receipt.get('epistemic_notice') or '',
    }


def handle_v8_benchmarks_overview() -> dict[str, Any]:
    """Return latest receipts for all 3 independent V8 Round 1 benchmarks (44 cases, separate from V7)."""
    or_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_open_research_receipt.json')
    mm_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_multimodal_v2_receipt.json')
    cp_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_cross_paper_v2_receipt.json')

    suites = {
        'open_research': _summarize_open_research_receipt(or_rec),
        'multimodal_v2': _summarize_multimodal_v2_receipt(mm_rec),
        'cross_paper_v2': _summarize_cross_paper_v2_receipt(cp_rec),
    }
    total_v8_cases = sum(int(s.get('total_cases', 0)) for s in suites.values() if s.get('available'))
    total_v8_passed = sum(int(s.get('passed_cases', 0)) for s in suites.values() if s.get('available'))

    return {
        'schema': 'lunheng.v8-benchmarks-overview.v8',
        'strictly_separate_from_v7_39_cases': True,
        'v7_frozen_baseline_cases': 39,
        'v8_independent_cases_total': total_v8_cases,
        'v8_independent_cases_passed': total_v8_passed,
        'suites': suites,
        'epistemic_notice': (
            'V8 三个独立基准共 44 条新用例（开放科研 16 条 + 多模态 V2 14 条 + 跨论文网络 V2 14 条），'
            '与 V7 的 39 条冻结用例严格分离；按子任务分层披露指标，禁止以单一总分掩盖薄弱环节，'
            '且明确注明小样本受控边界，不作为开放世界通用科研准确率。'
        ),
    }


def handle_v8_benchmarks_run(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute one or all V8 independent benchmarks live offline (0 network, 0 LLM calls)."""
    payload = data if isinstance(data, dict) else {}
    suite = str(payload.get('suite') or 'all').strip().lower()
    t0 = time.perf_counter()

    results: dict[str, Any] = {}
    if suite in ('open_research', 'all'):
        from prototype.open_dataset_benchmark import run_v8_open_research_benchmark
        rec = run_v8_open_research_benchmark(receipt_output_path=None)
        results['open_research'] = {
            'summary': _summarize_open_research_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'failure_cases': rec.get('failure_cases') or [],
            'case_results': rec.get('case_results') or [],
        }

    if suite in ('multimodal_v2', 'all'):
        from prototype.multimodal_figure_v2 import run_multimodal_benchmark_v2
        rec = run_multimodal_benchmark_v2()
        results['multimodal_v2'] = {
            'summary': _summarize_multimodal_v2_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'case_results': rec.get('per_case_results') or [],
        }

    if suite in ('cross_paper_v2', 'all'):
        from prototype.cross_paper_network_v2 import run_cross_paper_network_benchmark_v2
        rec = run_cross_paper_network_benchmark_v2(write_receipt_path=None)
        results['cross_paper_v2'] = {
            'summary': _summarize_cross_paper_v2_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'case_results': rec.get('case_results') or [],
        }

    if not results:
        raise ValueError('不支持的 V8 评测套件：请指定 open_research、multimodal_v2、cross_paper_v2 或 all')

    return {
        'schema': 'lunheng.v8-benchmarks-run.v8',
        'suite_requested': suite,
        'offline_deterministic': True,
        'external_network_calls': 0,
        'llm_calls': 0,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'results': results,
    }


__all__ = [
    'V8_API_SCHEMA',
    'handle_v8_open_research_provenance',
    'handle_v8_open_research_fetch',
    'handle_v8_figures_v2_fixtures',
    'handle_v8_figures_v2_analyze',
    'handle_v8_evidence_network_v2',
    'handle_v8_benchmarks_overview',
    'handle_v8_benchmarks_run',
]
