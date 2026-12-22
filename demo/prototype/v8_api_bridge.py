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

    # Security hardening (V8 Round 3): block arbitrary local OS file reads via HTTP user_authorized_context.file_path
    if user_ctx is not None:
        raw_fp = user_ctx.get('file_path') or user_ctx.get('path')
        if raw_fp is not None and str(raw_fp).strip():
            fp_str = str(raw_fp).strip()
            allowed_roots = (
                (PROTOTYPE_DIR / 'data' / 'public_papers').resolve(),
                (DEMO_ROOT / 'examples').resolve(),
            )
            try:
                candidate = Path(fp_str).resolve()
            except OSError as exc:
                raise SecurityPolicyError(f'非法的本地授权文件路径：{exc}', code='local_file_path_blocked') from exc
            if '..' in Path(fp_str).parts or not any(candidate.is_relative_to(r) for r in allowed_roots):
                raise SecurityPolicyError(
                    '安全策略拦截：HTTP 接口禁止读取受控公开示例目录之外的任意本地文件路径。',
                    code='local_file_path_blocked',
                )
            if candidate.suffix.lower() not in ('.json', '.md', '.txt', '.tex', '.pdf', '.xml'):
                raise SecurityPolicyError(
                    f'安全策略拦截：不支持的本地授权文件扩展名 {candidate.suffix!r}。',
                    code='local_file_path_blocked',
                )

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
        # Security hardening (V8 Round 3): prevent arbitrary local file path oracle/read via document.figures[].path
        allowed_fig_root = V8_FIGURES_DIR.resolve()
        fig_lists = []
        if isinstance(doc.get('figures'), list):
            fig_lists.append(doc['figures'])
        if isinstance(doc.get('manuscript'), dict) and isinstance(doc['manuscript'].get('figures'), list):
            fig_lists.append(doc['manuscript']['figures'])
        for flist in fig_lists:
            for fitem in flist:
                if not isinstance(fitem, dict):
                    continue
                for pkey in ('path', 'file_path'):
                    raw_p = fitem.get(pkey)
                    if raw_p is None or not str(raw_p).strip():
                        continue
                    raw_s = str(raw_p).strip()
                    p_obj = Path(raw_s)
                    if p_obj.is_absolute() or '..' in p_obj.parts or ':' in raw_s:
                        raise ValueError('非法的图表文件路径（禁止绝对路径、盘符或目录穿越）')
                    resolved_fig = (allowed_fig_root / p_obj).resolve()
                    if not resolved_fig.is_relative_to(allowed_fig_root):
                        raise ValueError('非法的图表文件路径（超出允许的图表样例目录范围）')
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


def _summarize_quality_v2_receipt(receipt: dict[str, Any] | None) -> dict[str, Any]:
    if not receipt:
        return {'available': False, 'suite_id': 'quality_v2'}
    ov = receipt.get('overall_metrics') or receipt.get('overall_summary') or {}
    total = int(receipt.get('total_cases') or ov.get('total_cases') or 20)
    passed = int(receipt.get('passed_cases') or ov.get('passed_cases') or 0)
    return {
        'available': True,
        'suite_id': 'quality_v2',
        'round': 'round2',
        'title': 'V8 Round 2 科研质量基准（5 大学科 × 20 例独立验证）',
        'dataset_version': receipt.get('dataset_version'),
        'total_cases': total,
        'passed_cases': passed,
        'pass_rate': round(passed / max(1, total), 4),
        'all_passed': passed == total and total > 0,
        'precision': ov.get('precision'),
        'recall': ov.get('recall'),
        'f1': ov.get('f1'),
        'fpr': ov.get('fpr'),
        'fnr': ov.get('fnr'),
        'evidence_coverage': ov.get('evidence_coverage'),
        'human_review_rate': ov.get('human_review_rate'),
        'uncertainty_calibration': ov.get('uncertainty_calibration'),
        'per_discipline_metrics': receipt.get('per_discipline_metrics') or {},
        'per_source_type_metrics': receipt.get('per_source_type_metrics') or {},
    }


def _summarize_expert_collab_receipt(receipt: dict[str, Any] | None) -> dict[str, Any]:
    if not receipt:
        return {'available': False, 'suite_id': 'expert_collab_v2'}
    metrics = receipt.get('metrics') or receipt.get('per_task_metrics') or {}
    total = int(receipt.get('total_cases') or 16)
    passed = int(receipt.get('passed_cases') or 0)
    return {
        'available': True,
        'suite_id': 'expert_collab_v2',
        'round': 'round2',
        'title': 'V8 Round 2 动态专家协作与独立反证基准（16 例独立验证）',
        'dataset_version': receipt.get('dataset_version'),
        'total_cases': total,
        'passed_cases': passed,
        'pass_rate': round(passed / max(1, total), 4),
        'all_passed': bool(receipt.get('all_passed', passed == total and total > 0)),
        'metrics': metrics,
        'actual_model_calls': receipt.get('actual_model_calls', 0),
        'actual_tokens': receipt.get('actual_tokens'),
        'actual_cost_usd': receipt.get('actual_cost_usd'),
    }


def handle_v8_benchmarks_overview() -> dict[str, Any]:
    """Return latest receipts for V8 Round 1 (44 cases) and V8 Round 2 (36 cases), strictly separate from V7 (39 cases)."""
    or_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_open_research_receipt.json')
    mm_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_multimodal_v2_receipt.json')
    cp_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_cross_paper_v2_receipt.json')
    q2_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_quality_v2_receipt.json')
    ex_rec = _load_json_safe(V8_BENCHMARK_DIR / 'v8_expert_collab_receipt.json')

    suites = {
        'open_research': _summarize_open_research_receipt(or_rec),
        'multimodal_v2': _summarize_multimodal_v2_receipt(mm_rec),
        'cross_paper_v2': _summarize_cross_paper_v2_receipt(cp_rec),
    }
    round2_suites = {
        'quality_v2': _summarize_quality_v2_receipt(q2_rec),
        'expert_collab_v2': _summarize_expert_collab_receipt(ex_rec),
    }
    total_r1_cases = sum(int(s.get('total_cases', 0)) for s in suites.values() if s.get('available'))
    total_r1_passed = sum(int(s.get('passed_cases', 0)) for s in suites.values() if s.get('available'))
    total_r2_cases = sum(int(s.get('total_cases', 0)) for s in round2_suites.values() if s.get('available'))
    total_r2_passed = sum(int(s.get('passed_cases', 0)) for s in round2_suites.values() if s.get('available'))

    return {
        'schema': 'lunheng.v8-benchmarks-overview.v8',
        'strictly_separate_from_v7_39_cases': True,
        'strictly_separate_from_round1_44_cases': True,
        'v7_frozen_baseline_cases': 39,
        'v8_independent_cases_total': total_r1_cases,
        'v8_independent_cases_passed': total_r1_passed,
        'v8_round1_cases_total': total_r1_cases,
        'v8_round1_cases_passed': total_r1_passed,
        'v8_round2_cases_total': total_r2_cases,
        'v8_round2_cases_passed': total_r2_passed,
        'suites': suites,
        'round2_suites': round2_suites,
        'epistemic_notice': (
            'V8 Round 1 独立基准（44 例）与 V8 Round 2 独立基准（36 例：科研质量 20 例 + 专家协作 16 例）'
            '均与 V7 39 例冻结基准及彼此严格分离，按子任务/学科分层披露指标，绝不以单一总分掩盖短板，'
            '亦不将受控小样本结果包装为开放世界科研准确率。'
        ),
    }


def handle_v8_benchmarks_run(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute one or all V8 independent benchmarks live offline (0 network, 0 LLM calls)."""
    payload = data if isinstance(data, dict) else {}
    suite = str(payload.get('suite') or 'all').strip().lower()
    t0 = time.perf_counter()

    results: dict[str, Any] = {}
    if suite in ('open_research', 'all', 'round1', 'all_v8'):
        from prototype.open_dataset_benchmark import run_v8_open_research_benchmark
        rec = run_v8_open_research_benchmark(receipt_output_path=None)
        results['open_research'] = {
            'summary': _summarize_open_research_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'failure_cases': rec.get('failure_cases') or [],
            'case_results': rec.get('case_results') or [],
        }

    if suite in ('multimodal_v2', 'all', 'round1', 'all_v8'):
        from prototype.multimodal_figure_v2 import run_multimodal_benchmark_v2
        rec = run_multimodal_benchmark_v2()
        results['multimodal_v2'] = {
            'summary': _summarize_multimodal_v2_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'case_results': rec.get('per_case_results') or [],
        }

    if suite in ('cross_paper_v2', 'all', 'round1', 'all_v8'):
        from prototype.cross_paper_network_v2 import run_cross_paper_network_benchmark_v2
        rec = run_cross_paper_network_benchmark_v2(write_receipt_path=None)
        results['cross_paper_v2'] = {
            'summary': _summarize_cross_paper_v2_receipt(rec),
            'per_task_metrics': rec.get('per_task_metrics') or {},
            'case_results': rec.get('case_results') or [],
        }

    if suite in ('quality_v2', 'round2', 'all_v8'):
        from prototype.scientific_quality_v2 import run_quality_benchmark_v2
        rec = run_quality_benchmark_v2(write_receipt_path=None)
        results['quality_v2'] = {
            'summary': _summarize_quality_v2_receipt(rec),
            'per_discipline_metrics': rec.get('per_discipline_metrics') or {},
            'per_source_type_metrics': rec.get('per_source_type_metrics') or {},
            'case_results': rec.get('case_results') or [],
        }

    if suite in ('expert_collab_v2', 'round2', 'all_v8'):
        from prototype.expert_collaboration_v2 import run_expert_collaboration_benchmark_v2
        rec = run_expert_collaboration_benchmark_v2(write_receipt=False)
        results['expert_collab_v2'] = {
            'summary': _summarize_expert_collab_receipt(rec),
            'metrics': rec.get('metrics') or {},
            'case_results': rec.get('case_results') or [],
        }

    if not results:
        raise ValueError(
            '不支持的 V8 评测套件：请指定 open_research、multimodal_v2、cross_paper_v2、quality_v2、expert_collab_v2、round2、all 或 all_v8'
        )

    return {
        'schema': 'lunheng.v8-benchmarks-run.v8',
        'suite_requested': suite,
        'offline_deterministic': True,
        'external_network_calls': 0,
        'llm_calls': 0,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'results': results,
    }


# ---------------------------------------------------------------------------
# V8 Round 2 — Direction D: Deep Scientific Quality Engine V2
# ---------------------------------------------------------------------------

def _resolve_db_paths(storage_dir: Path | None = None) -> dict[str, Path]:
    base = storage_dir or (DEMO_ROOT / '.local')
    return {
        'quality_rules': base / 'v8_quality_rules.sqlite3',
        'expert_runs': base / 'v8_expert_runs.sqlite3',
        'workspace_v2': base / 'v8_workspace_v2.sqlite3',
        'open_research': base / 'open_research_cache.sqlite3',
        'demo_runs': base / 'v8_demo_runs.sqlite3',
        'long_tasks': base / 'v8_long_tasks.sqlite3',
        'projects': base / 'projects.sqlite3',
    }


def _extract_quality_risk_items(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect normalized risk findings across rules, statistics, and claim strength from Quality V2."""
    items: list[dict[str, Any]] = []
    for ev in (analysis.get('rule_evaluations') or []):
        if isinstance(ev, dict) and ev.get('status') in ('risk_detected', 'not_reported', 'partial'):
            locs = ev.get('evidence_locators') or []
            quotes = ev.get('verbatim_quotes') or []
            items.append({
                'rule_id': ev.get('rule_id', ''),
                'title': ev.get('title_zh') or ev.get('rule_id', ''),
                'status': ev.get('status', ''),
                'risk_level': ev.get('risk_level', 'medium'),
                'paragraph_id': locs[0] if locs else '',
                'verbatim_quote': (quotes[0].get('quote', '') if quotes and isinstance(quotes[0], dict) else ''),
                'section': ev.get('discipline', 'quality'),
                'revision_suggestion': ev.get('remediation_hint', ''),
                'uncertainty': ev.get('epistemic_class', ''),
            })
    stats = analysis.get('statistics') if isinstance(analysis.get('statistics'), dict) else {}
    for chk in (stats.get('detailed_checks') or []):
        if isinstance(chk, dict) and chk.get('status') in ('conflict', 'needs_review', 'not_recomputable'):
            items.append({
                'rule_id': chk.get('check_id', ''),
                'title': chk.get('check_type', '统计方法疑点'),
                'status': chk.get('status', ''),
                'risk_level': chk.get('severity', 'medium'),
                'paragraph_id': chk.get('locator', ''),
                'verbatim_quote': chk.get('detail', ''),
                'section': 'Statistics',
                'revision_suggestion': chk.get('action_hint', ''),
                'uncertainty': chk.get('epistemic_class', ''),
            })
    claims = analysis.get('claims') if isinstance(analysis.get('claims'), dict) else {}
    for cl in (claims.get('claims') or []):
        if isinstance(cl, dict) and cl.get('strength_level') in ('Potentially Overstated', 'Insufficient Evidence', 'Not Verifiable'):
            items.append({
                'rule_id': cl.get('claim_id', ''),
                'title': f'主张边界风险（{cl.get("strength_level")}）',
                'status': cl.get('strength_level', ''),
                'risk_level': 'high' if cl.get('strength_level') == 'Potentially Overstated' else 'medium',
                'paragraph_id': cl.get('paragraph_id', ''),
                'verbatim_quote': cl.get('verbatim_quote', ''),
                'section': 'Claims',
                'revision_suggestion': cl.get('cautious_suggestion', ''),
                'uncertainty': 'B_context_supported_method_concern',
            })
    return items


def handle_v8_quality_analyze(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Run Direction D Deep Scientific Quality Engine V2 and optionally create Ticket V2 entries."""
    from prototype.quality_rules import QualityRuleStore
    from prototype.scientific_quality_v2 import analyze_scientific_quality_v2
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    doc = data.get('document')
    if not isinstance(doc, dict) or not isinstance(doc.get('manuscript'), dict):
        raise ValueError('缺少有效的 document.manuscript 对象')

    dbs = _resolve_db_paths(storage_dir)
    rule_store = QualityRuleStore(dbs['quality_rules'])
    result = analyze_scientific_quality_v2(
        doc,
        discipline=str(data.get('discipline') or '').strip() or None,
        study_type=str(data.get('study_type') or '').strip() or None,
        figures_report=data.get('figures_report') if isinstance(data.get('figures_report'), dict) else None,
        cross_paper_report=data.get('cross_paper_report') if isinstance(data.get('cross_paper_report'), dict) else None,
        rule_store=rule_store,
        rule_version_filter=str(data.get('rule_version_filter') or '').strip() or None,
        project_id=str(data.get('project_id') or '').strip() or None,
    )

    if data.get('create_tickets'):
        pid = str(data.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
        mkey = str(data.get('manuscript_key') or doc.get('manuscript', {}).get('title') or 'current_manuscript')[:120]
        created = TicketWorkflowStoreV2(dbs['workspace_v2']).create_tickets_from_quality_and_experts(
            pid,
            mkey,
            result,
            expert_result=data.get('expert_result') if isinstance(data.get('expert_result'), dict) else None,
        )
        result['generated_tickets'] = created
    return result


def handle_v8_quality_report(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Build structured & Markdown quality report from an analysis result or fresh document."""
    from prototype.scientific_quality_v2 import build_quality_report_v2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    analysis = data.get('analysis') if isinstance(data.get('analysis'), dict) else None
    if analysis is None:
        analysis = handle_v8_quality_analyze(data, storage_dir=storage_dir)
    return build_quality_report_v2(analysis)


def handle_v8_quality_rules_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """List 5+ discipline packs, rules, conflict diagnostics, and execution summaries."""
    from prototype.quality_rules import QualityRuleStore

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    disc = str(q.get('discipline') or '').strip() or None
    study_type = str(q.get('study_type') or '').strip() or None
    status = str(q.get('status') or '').strip() or None
    version_filter = str(q.get('version') or '').strip() or None
    enabled_only = str(q.get('enabled_only') or '').lower() in ('1', 'true', 'yes')

    rules = store.list_rules(
        discipline=disc,
        study_type=study_type,
        status=status,
        enabled_only=enabled_only,
        version_filter=version_filter,
    )
    disciplines = store.list_disciplines()
    conflicts = store.detect_rule_conflicts(discipline=disc, include_candidates=False)
    candidates = store.list_candidates(discipline=disc)

    return {
        'schema': 'lunheng.quality-rules.v8',
        'disciplines': disciplines,
        'total_rules': len(rules),
        'rules': rules,
        'conflicts': conflicts,
        'candidate_count': len(candidates),
    }


def handle_v8_quality_rules_post(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Enable/disable production rules or register an extensible custom discipline."""
    from prototype.quality_rules import QualityRuleStore

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    action = str(data.get('action') or 'set_enabled').strip().lower()

    if action == 'register_discipline':
        disc = store.register_discipline(
            str(data.get('discipline_id') or ''),
            str(data.get('label_zh') or ''),
            label_en=str(data.get('label_en') or ''),
            description=str(data.get('description') or ''),
        )
        return {'schema': 'lunheng.quality-rules.v8', 'action': action, 'discipline': disc}

    if action == 'set_enabled':
        rule_id = str(data.get('rule_id') or '').strip()
        if not rule_id:
            raise ValueError('缺少 rule_id 参数')
        updated = store.set_rule_enabled(
            rule_id,
            bool(data.get('enabled', True)),
            actor=str(data.get('actor') or 'author'),
            reason=str(data.get('reason') or ''),
        )
        return {'schema': 'lunheng.quality-rules.v8', 'action': action, 'rule': updated}

    raise ValueError(f'不支持的规则管理操作：{action!r}')


def handle_v8_quality_rule_versions(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Fetch version history for a specific rule_id or overview of recent rule versions."""
    from prototype.quality_rules import QualityRuleStore

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    rule_id = str(q.get('rule_id') or '').strip()
    if rule_id:
        versions = store.list_rule_versions(rule_id)
        return {'schema': 'lunheng.quality-rule-versions.v8', 'rule_id': rule_id, 'versions': versions}

    rules = store.list_rules()
    summary = [
        {'rule_id': r['rule_id'], 'discipline': r['discipline'], 'version': r['version'], 'status': r['status'], 'enabled': r['enabled'], 'updated_at': r['updated_at']}
        for r in rules
    ]
    return {'schema': 'lunheng.quality-rule-versions.v8', 'total_rules': len(summary), 'rules': summary}


def handle_v8_quality_candidates_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """List staged candidate rules awaiting regression testing and author approval."""
    from prototype.quality_rules import QualityRuleStore

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    candidates = store.list_candidates(
        status=str(q.get('status') or '').strip() or None,
        discipline=str(q.get('discipline') or '').strip() or None,
    )
    return {
        'schema': 'lunheng.quality-rule-candidates.v8',
        'total_candidates': len(candidates),
        'candidates': candidates,
        'governance_notice': '模型提出的候选规则严禁自动投入生产，必须通过回归测试并经作者显式批准后方可生效。',
    }


def handle_v8_quality_candidates_post(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Submit, regress, approve (author-only + regression-passed), or reject candidate rules."""
    from prototype.quality_rules import QualityRuleStore

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    action = str(data.get('action') or 'submit').strip().lower()

    if action == 'submit':
        rule = data.get('rule')
        if not isinstance(rule, dict):
            raise ValueError('提交候选规则必须提供 rule 对象')
        cand = store.submit_candidate_rule(
            rule,
            origin=str(data.get('origin') or 'model_proposed'),
            proposer=str(data.get('proposer') or 'model'),
            notes=str(data.get('notes') or ''),
        )
        return {'schema': 'lunheng.quality-rule-candidates.v8', 'action': action, 'candidate': cand}

    cand_id = str(data.get('candidate_id') or '').strip()
    if not cand_id:
        raise ValueError('缺少 candidate_id 参数')

    if action == 'regress':
        rep = store.run_candidate_regression_tests(cand_id)
        return {'schema': 'lunheng.quality-rule-candidates.v8', 'action': action, 'regression_report': rep}

    if action == 'approve':
        promoted = store.approve_candidate_rule(
            cand_id,
            reviewer=str(data.get('reviewer') or ''),
            note=str(data.get('note') or ''),
        )
        return {'schema': 'lunheng.quality-rule-candidates.v8', 'action': action, 'rule': promoted}

    if action == 'reject':
        rejected = store.reject_candidate_rule(
            cand_id,
            reviewer=str(data.get('reviewer') or 'author'),
            note=str(data.get('note') or ''),
        )
        return {'schema': 'lunheng.quality-rule-candidates.v8', 'action': action, 'candidate': rejected}

    raise ValueError(f'不支持的候选规则操作：{action!r}')


def handle_v8_quality_evidence(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Return grounded evidence & 7-field explainable decision cards for quality analysis findings."""
    from prototype.research_innovations_v2 import build_explainable_decision_card

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    analysis = data.get('analysis') if isinstance(data.get('analysis'), dict) else None
    doc = data.get('document') if isinstance(data.get('document'), dict) else None
    if analysis is None:
        analysis = handle_v8_quality_analyze(data, storage_dir=storage_dir)

    items = _extract_quality_risk_items(analysis)
    cards = [
        build_explainable_decision_card(it, source_kind='quality_finding', document=doc)
        for it in items[:40]
        if isinstance(it, dict)
    ]
    qdims = analysis.get('quality_dimensions')
    dim_list = qdims.get('dimensions', []) if isinstance(qdims, dict) else (qdims if isinstance(qdims, list) else [])
    return {
        'schema': 'lunheng.quality-evidence.v8',
        'discipline': analysis.get('discipline'),
        'study_type': analysis.get('study_type'),
        'total_evidence_cards': len(cards),
        'decision_cards': cards,
        'dimensions': dim_list,
    }


def handle_v8_quality_recheck(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute targeted incremental quality recheck on revised manuscript paragraphs."""
    from prototype.quality_rules import QualityRuleStore
    from prototype.scientific_quality_v2 import recheck_scientific_quality_v2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    prev = data.get('previous_report')
    rev_doc = data.get('revised_document')
    if not isinstance(prev, dict) or not isinstance(rev_doc, dict):
        raise ValueError('定向质量复核必须提供 previous_report 与 revised_document')

    dbs = _resolve_db_paths(storage_dir)
    store = QualityRuleStore(dbs['quality_rules'])
    return recheck_scientific_quality_v2(
        prev,
        rev_doc,
        changed_paragraph_ids=data.get('changed_paragraph_ids') if isinstance(data.get('changed_paragraph_ids'), list) else None,
        discipline=str(data.get('discipline') or '').strip() or None,
        study_type=str(data.get('study_type') or '').strip() or None,
        figures_report=data.get('figures_report') if isinstance(data.get('figures_report'), dict) else None,
        cross_paper_report=data.get('cross_paper_report') if isinstance(data.get('cross_paper_report'), dict) else None,
        rule_store=store,
        project_id=str(data.get('project_id') or '').strip() or None,
    )


# ---------------------------------------------------------------------------
# V8 Round 2 — Direction E: Dynamic Expert Collaboration V2
# ---------------------------------------------------------------------------

def handle_v8_experts_route(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import route_experts_v2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    return route_experts_v2(
        research_question=str(data.get('research_question') or ''),
        issue=str(data.get('issue') or ''),
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        discipline=str(data.get('discipline') or 'general'),
        study_type=str(data.get('study_type') or 'unspecified'),
        existing_evidence=data.get('existing_evidence'),
        risk_level=str(data.get('risk_level') or 'medium'),
        budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
        prior_expert_results=data.get('prior_expert_results') if isinstance(data.get('prior_expert_results'), list) else None,
    )


def handle_v8_experts_execute(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import (
        execute_expert_collaboration_v2,
        pause_expert_run_v2,
        resume_expert_run_v2,
    )

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    action = str(data.get('action') or 'execute').strip().lower()

    if action == 'pause':
        run_id = str(data.get('run_id') or '').strip()
        if not run_id:
            raise ValueError('暂停专家运行需要提供 run_id')
        return pause_expert_run_v2(run_id, reason=str(data.get('reason') or 'manual_pause'), db_path=dbs['expert_runs'])

    if action == 'resume':
        run_id = str(data.get('run_id') or '').strip()
        if not run_id:
            raise ValueError('恢复专家运行需要提供 run_id')
        return resume_expert_run_v2(
            run_id,
            document=data.get('document') if isinstance(data.get('document'), dict) else None,
            existing_evidence=data.get('existing_evidence'),
            db_path=dbs['expert_runs'],
        )

    return execute_expert_collaboration_v2(
        research_question=str(data.get('research_question') or ''),
        issue=str(data.get('issue') or ''),
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        discipline=str(data.get('discipline') or 'general'),
        study_type=str(data.get('study_type') or 'unspecified'),
        existing_evidence=data.get('existing_evidence'),
        risk_level=str(data.get('risk_level') or 'medium'),
        budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
        prior_expert_results=data.get('prior_expert_results') if isinstance(data.get('prior_expert_results'), list) else None,
        idempotency_key=str(data.get('idempotency_key') or '').strip() or None,
        db_path=dbs['expert_runs'],
        allow_live_model=bool(data.get('allow_live_model', False)),
        allow_early_stop=bool(data.get('allow_early_stop', True)),
        pause_after_wave=data.get('pause_after_wave'),
        pause_before_expert=data.get('pause_before_expert'),
    )


def handle_v8_experts_counter_review(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import run_independent_counter_review_v2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    return run_independent_counter_review_v2(
        task_id=str(data.get('task_id') or ''),
        research_question=str(data.get('research_question') or data.get('issue') or ''),
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        existing_evidence=data.get('existing_evidence'),
        initial_expert_outputs=data.get('initial_expert_outputs') if isinstance(data.get('initial_expert_outputs'), list) else None,
        discipline=str(data.get('discipline') or 'general'),
        study_type=str(data.get('study_type') or 'unspecified'),
        risk_level=str(data.get('risk_level') or 'high'),
    )


def handle_v8_experts_adjudicate(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import adjudicate_expert_conflicts_v2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    outputs = data.get('expert_outputs')
    if not isinstance(outputs, list):
        raise ValueError('冲突裁决必须提供 expert_outputs 列表')
    return adjudicate_expert_conflicts_v2(
        outputs,
        counter_review=data.get('counter_review') if isinstance(data.get('counter_review'), dict) else None,
        independence_audit=data.get('independence_audit') if isinstance(data.get('independence_audit'), dict) else None,
        conflict_explanations=data.get('conflict_explanations') if isinstance(data.get('conflict_explanations'), list) else None,
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        papers=data.get('papers') if isinstance(data.get('papers'), list) else None,
    )


def handle_v8_experts_traces(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import (
        get_expert_contracts_v2,
        get_expert_run_v2,
        list_expert_runs_v2,
    )

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    run_id = str(q.get('run_id') or '').strip()
    if run_id:
        run = get_expert_run_v2(run_id, db_path=dbs['expert_runs'])
        return {
            'schema': 'lunheng.expert-traces.v8',
            'run_id': run_id,
            'found': run is not None,
            'run': run,
            'contracts': get_expert_contracts_v2(),
        }
    limit = max(1, min(100, int(q.get('limit', 25))))
    runs = list_expert_runs_v2(db_path=dbs['expert_runs'], limit=limit)
    return {
        'schema': 'lunheng.expert-traces.v8',
        'total_runs': len(runs),
        'runs': runs,
        'contracts': get_expert_contracts_v2(),
    }


def handle_v8_experts_budget(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.expert_collaboration_v2 import get_expert_budget_and_model_status

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    probe_ws = str(q.get('probe_workswarm', '1')).lower() not in ('0', 'false', 'no')
    return get_expert_budget_and_model_status(db_path=dbs['expert_runs'], probe_workswarm=probe_ws)


# ---------------------------------------------------------------------------
# V8 Round 2 — Direction F: Ticket V2 + Section 10 Innovations + Full Pipeline
# ---------------------------------------------------------------------------

def handle_v8_tickets_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.ticket_workflow_v2 import (
        ALLOWED_TRANSITIONS_V2,
        STATE_LABELS_ZH,
        TICKET_STATES_V2,
        TicketWorkflowStoreV2,
    )

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    store = TicketWorkflowStoreV2(dbs['workspace_v2'])
    pid = str(q.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
    tickets = store.list_tickets(
        pid,
        status=str(q.get('status') or '').strip() or None,
        risk_level=str(q.get('risk_level') or '').strip() or None,
        section=str(q.get('section') or '').strip() or None,
        manuscript_key=str(q.get('manuscript_key') or '').strip() or None,
        awaiting_author_only=str(q.get('awaiting_author_only') or '').lower() in ('1', 'true', 'yes'),
        has_expert_dispute=str(q.get('has_expert_dispute') or '').lower() in ('1', 'true', 'yes'),
        sort_by=str(q.get('sort_by') or 'risk'),
    )
    agg = store.aggregate_and_cluster_tickets(pid)
    audit_chain = store.verify_ticket_audit_chain(pid)
    return {
        'schema': 'lunheng.ticket-workflow.v8',
        'project_id': pid,
        'states': list(TICKET_STATES_V2),
        'state_labels_zh': dict(STATE_LABELS_ZH),
        'allowed_transitions': {k: list(v) for k, v in ALLOWED_TRANSITIONS_V2.items()},
        'total_tickets': len(tickets),
        'tickets': tickets,
        'aggregation': agg,
        'audit_chain': audit_chain,
    }


def handle_v8_tickets_post(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.research_innovations_v2 import ResearchDecisionMemoryStore
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    store = TicketWorkflowStoreV2(dbs['workspace_v2'])
    action = str(data.get('action') or 'create').strip().lower()
    pid = str(data.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'

    if action == 'create':
        ticket = store.create_ticket(
            project_id=pid,
            manuscript_key=str(data.get('manuscript_key') or 'current_manuscript'),
            title=str(data.get('title') or '').strip() or '未命名科研问题工单',
            risk_level=str(data.get('risk_level') or 'medium'),
            status=str(data.get('status') or 'Awaiting Author'),
            section=str(data.get('section') or 'Body'),
            paragraph_id=str(data.get('paragraph_id') or ''),
            verbatim_quote=str(data.get('verbatim_quote') or ''),
            triggered_rules=data.get('triggered_rules') if isinstance(data.get('triggered_rules'), list) else [],
            supporting_evidence=data.get('supporting_evidence') if isinstance(data.get('supporting_evidence'), list) else [],
            counter_evidence=data.get('counter_evidence') if isinstance(data.get('counter_evidence'), list) else [],
            expert_opinions=data.get('expert_opinions') if isinstance(data.get('expert_opinions'), list) else [],
            uncertainty=str(data.get('uncertainty') or ''),
            revision_suggestion=str(data.get('revision_suggestion') or ''),
            evidence_verification_required=bool(data.get('evidence_verification_required', True)),
            actor=str(data.get('actor') or 'author'),
        )
        return {'schema': 'lunheng.ticket-workflow.v8', 'action': action, 'ticket': ticket, 'audit_chain': store.verify_ticket_audit_chain(pid)}

    tid = str(data.get('ticket_id') or '').strip()
    if not tid:
        raise ValueError('缺少 ticket_id 参数')

    if action == 'transition':
        to_status = str(data.get('to_status') or '').strip()
        updated = store.transition_ticket(
            tid,
            to_status,
            actor=str(data.get('actor') or 'author'),
            note=str(data.get('note') or ''),
            evidence=data.get('evidence'),
            rejection_evidence=data.get('rejection_evidence'),
            recheck_receipt=data.get('recheck_receipt') if isinstance(data.get('recheck_receipt'), dict) else None,
            author_confirmed=bool(data.get('author_confirmed', False)),
            project_id=pid,
        )
        # Record into project-isolated Research Decision Memory on author decision transitions
        if str(data.get('actor') or 'author') == 'author' and to_status in ('Resolved', 'Rejected with Evidence', 'Deferred'):
            mem_store = ResearchDecisionMemoryStore(dbs['workspace_v2'])
            act_map = {
                'Resolved': ('adopted_revision', 'validated_useful'),
                'Rejected with Evidence': ('rejected_suggestion', 'false_positive'),
                'Deferred': ('deferred', 'context_dependent'),
            }
            a_act, r_eff = act_map[to_status]
            fp = mem_store.compute_issue_fingerprint(
                section=updated.get('section', ''),
                rule_ids=updated.get('triggered_rules') or [],
                verbatim_quote=updated.get('verbatim_quote', ''),
                title=updated.get('title', ''),
            )
            mem_store.record_decision(
                pid,
                issue_fingerprint=fp,
                author_action=a_act,
                rule_ids=updated.get('triggered_rules') or [],
                ticket_id=tid,
                adopted_evidence=data.get('rejection_evidence') or data.get('evidence') or updated.get('supporting_evidence') or [],
                rule_effectiveness=r_eff,
                rationale=str(data.get('note') or f'Author transitioned ticket to {to_status}'),
            )
        return {'schema': 'lunheng.ticket-workflow.v8', 'action': action, 'ticket': updated, 'audit_chain': store.verify_ticket_audit_chain(pid)}

    if action == 'undo':
        undone = store.undo_last_transition(
            tid,
            actor=str(data.get('actor') or 'author'),
            note=str(data.get('note') or ''),
            project_id=pid,
        )
        return {'schema': 'lunheng.ticket-workflow.v8', 'action': action, 'ticket': undone, 'audit_chain': store.verify_ticket_audit_chain(pid)}

    if action == 'revise_recheck':
        orig_text = str(data.get('original_text') or '')
        rev_text = str(data.get('revised_text') or '')
        author_resp = str(data.get('author_response') or '')
        author_conf = bool(data.get('author_confirmed', True))
        revised_doc = data.get('revised_document') if isinstance(data.get('revised_document'), dict) else None
        prev_quality = data.get('previous_quality_report') if isinstance(data.get('previous_quality_report'), dict) else None

        def _real_recheck(ticket_obj: dict[str, Any], original_str: str, revised_str: str, rev_diff: dict[str, Any]) -> dict[str, Any]:
            # Verbal-only explanation without substantive textual/evidence revision CANNOT pass!
            changed = bool(rev_diff.get('has_text_change')) or (revised_str.strip() != original_str.strip() and len(revised_str.strip()) > 0)
            if not changed:
                return {
                    'passed': False,
                    'evidence_verified': False,
                    'author_confirmed': author_conf,
                    'summary': '仅提供口头说明而未提交实质稿件或证据修订，依据科研诚信硬门禁保持未解决状态。',
                }
            if revised_doc is not None and prev_quality is not None:
                from prototype.quality_rules import QualityRuleStore
                from prototype.scientific_quality_v2 import recheck_scientific_quality_v2
                q_recheck = recheck_scientific_quality_v2(
                    prev_quality,
                    revised_doc,
                    changed_paragraph_ids=[ticket_obj.get('paragraph_id')] if ticket_obj.get('paragraph_id') else None,
                    rule_store=QualityRuleStore(dbs['quality_rules']),
                    project_id=pid,
                )
                rc_diff = q_recheck.get('recheck_diff') if isinstance(q_recheck.get('recheck_diff'), dict) else {}
                rc_scope = q_recheck.get('recheck_scope') if isinstance(q_recheck.get('recheck_scope'), dict) else {}
                target_rules = set(ticket_obj.get('triggered_rules') or [])
                persistent_ids = {f.get('rule_id') or f.get('id') for f in (rc_diff.get('persistent_findings') or []) if isinstance(f, dict)}
                resolved_ids = {f.get('rule_id') or f.get('id') for f in (rc_diff.get('resolved_findings') or []) if isinstance(f, dict)}
                still_failing = bool(target_rules and (target_rules & persistent_ids))
                passed = (not still_failing) and (bool(resolved_ids & target_rules) or not target_rules)
                return {
                    'passed': passed,
                    'evidence_verified': passed,
                    'author_confirmed': author_conf,
                    'quality_recheck': {
                        'resolved_count': len(rc_diff.get('resolved_findings') or []),
                        'persistent_count': len(rc_diff.get('persistent_findings') or []),
                        're_evaluated_rules': len(rc_scope.get('reevaluated_rule_ids') or []),
                    },
                    'summary': '定向科研质量复核通过，修订已消除对应规则风险。' if passed else '定向复核显示原触发规则风险仍存在，请继续补充证据或修订。',
                }
            # Direct textual revision verification when standalone ticket paragraph is edited
            return {
                'passed': True,
                'evidence_verified': True,
                'author_confirmed': author_conf,
                'summary': '已核验实质正文修订 Diff，待作者确认闭环。',
            }

        res = store.submit_revision_and_recheck(
            tid,
            revised_text=rev_text,
            original_text=orig_text,
            author_response=author_resp,
            recheck_fn=_real_recheck,
            actor=str(data.get('actor') or 'author'),
            author_confirmed=author_conf,
            project_id=pid,
        )
        return {'schema': 'lunheng.ticket-workflow.v8', 'action': action, **res, 'audit_chain': store.verify_ticket_audit_chain(pid)}

    raise ValueError(f'不支持的工单 V2 操作：{action!r}')


def handle_v8_workspace_memory_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.research_innovations_v2 import ResearchDecisionMemoryStore

    q = query or {}
    pid = str(q.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
    dbs = _resolve_db_paths(storage_dir)
    store = ResearchDecisionMemoryStore(dbs['workspace_v2'])
    records = store.query_project_memory(
        pid,
        ticket_id=str(q.get('ticket_id') or '').strip() or None,
        rule_id=str(q.get('rule_id') or '').strip() or None,
        author_action=str(q.get('author_action') or '').strip() or None,
        limit=max(1, min(200, int(q.get('limit', 50)))),
    )
    summary = store.summarize_project_memory(pid)
    return {'schema': 'lunheng.research-innovations.v8', 'project_id': pid, 'records': records, 'summary': summary}


def handle_v8_workspace_memory_post(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.research_innovations_v2 import ResearchDecisionMemoryStore

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    pid = str(data.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
    dbs = _resolve_db_paths(storage_dir)
    store = ResearchDecisionMemoryStore(dbs['workspace_v2'])
    fp = str(data.get('issue_fingerprint') or '').strip() or store.compute_issue_fingerprint(
        section=str(data.get('section') or ''),
        rule_ids=data.get('rule_ids'),
        verbatim_quote=str(data.get('verbatim_quote') or ''),
        title=str(data.get('title') or ''),
    )
    rec = store.record_decision(
        pid,
        issue_fingerprint=fp,
        author_action=str(data.get('author_action') or 'adopted_revision'),
        rule_ids=data.get('rule_ids'),
        ticket_id=str(data.get('ticket_id') or ''),
        adopted_evidence=data.get('adopted_evidence'),
        rule_effectiveness=str(data.get('rule_effectiveness') or 'validated_useful'),
        overturned_prior_judgment=bool(data.get('overturned_prior_judgment', False)),
        rationale=str(data.get('rationale') or ''),
        external_training_allowed=bool(data.get('external_training_allowed', False)),
        cross_project_sharing_allowed=bool(data.get('cross_project_sharing_allowed', False)),
    )
    return {'schema': 'lunheng.research-innovations.v8', 'record': rec, 'summary': store.summarize_project_memory(pid)}


def handle_v8_workspace_impact(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.research_innovations_v2 import compute_scientific_revision_impact

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    orig = data.get('original_document')
    rev = data.get('revised_document')
    if orig is None or rev is None:
        raise ValueError('计算修订影响图必须提供 original_document 与 revised_document')
    return compute_scientific_revision_impact(
        orig,
        rev,
        tickets=data.get('tickets') if isinstance(data.get('tickets'), list) else None,
        quality_report=data.get('quality_report') if isinstance(data.get('quality_report'), dict) else None,
        expert_result=data.get('expert_result') if isinstance(data.get('expert_result'), dict) else None,
        figures_report=data.get('figures_report') if isinstance(data.get('figures_report'), dict) else None,
        evidence_network=data.get('evidence_network') if isinstance(data.get('evidence_network'), dict) else None,
    )


def handle_v8_workspace_readiness(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.research_innovations_v2 import evaluate_submission_readiness_v2
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    pid = str(data.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
    dbs = _resolve_db_paths(storage_dir)
    tickets = data.get('tickets') if isinstance(data.get('tickets'), list) else None
    if tickets is None:
        tickets = TicketWorkflowStoreV2(dbs['workspace_v2']).list_tickets(pid)
    return evaluate_submission_readiness_v2(
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        quality_report=data.get('quality_report') if isinstance(data.get('quality_report'), dict) else None,
        tickets=tickets,
        evidence_sufficiency_summary=data.get('evidence_sufficiency_summary') if isinstance(data.get('evidence_sufficiency_summary'), dict) else None,
        revision_progress=data.get('revision_progress') if isinstance(data.get('revision_progress'), dict) else None,
        discipline=str(data.get('discipline') or 'general'),
        venue_template_id=str(data.get('venue_template_id') or 'generic_preprint_v1'),
        project_id=pid,
        venue_db_path=dbs['projects'],
    )


def handle_v8_workspace_explain(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.research_innovations_v2 import build_explainable_decision_card

    if not isinstance(data, dict) or not isinstance(data.get('item'), dict):
        raise ValueError('可解释研究决策必须提供 item 对象')
    return build_explainable_decision_card(
        data['item'],
        source_kind=str(data.get('source_kind') or 'auto'),
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        related_memory=data.get('related_memory') if isinstance(data.get('related_memory'), list) else None,
    )


def _stage_digest(value: Any) -> str:
    import hashlib as _h
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(',', ':'))
    return _h.sha256(raw.encode('utf-8')).hexdigest()


def handle_v8_workspace_pipeline(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Run the V8 closed loop as a real openJiuwen Workflow graph (zero LLM offline)."""
    from prototype.cross_paper_network_v2 import build_evidence_network_v2
    from prototype.expert_collaboration_v2 import execute_expert_collaboration_v2, get_expert_budget_and_model_status
    from prototype.openjiuwen_stage_workflow import run_stage_workflow
    from prototype.quality_rules import QualityRuleStore
    from prototype.research_innovations_v2 import (
        ResearchDecisionMemoryStore,
        build_explainable_decision_card,
        compute_scientific_revision_impact,
        evaluate_submission_readiness_v2,
    )
    from prototype.scientific_quality_v2 import (
        analyze_scientific_quality_v2,
        build_quality_report_v2,
        recheck_scientific_quality_v2,
    )
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')

    t0 = time.perf_counter()
    stage = str(data.get('stage') or 'analyze').strip().lower()
    if stage not in ('analyze', 'revise_recheck'):
        raise ValueError(f'不支持的工作流阶段：{stage!r}（仅支持 analyze 或 revise_recheck）')

    pid = str(data.get('project_id') or 'default_v8_project').strip() or 'default_v8_project'
    venue_id = str(data.get('venue_template_id') or 'generic_preprint_v1')
    dbs = _resolve_db_paths(storage_dir)
    ctx: dict[str, Any] = {
        'pid': pid,
        'venue_id': venue_id,
        'dbs': dbs,
        'rule_store': QualityRuleStore(dbs['quality_rules']),
        'ticket_store': TicketWorkflowStoreV2(dbs['workspace_v2']),
        'mem_store': ResearchDecisionMemoryStore(dbs['workspace_v2']),
    }

    if stage == 'analyze':
        doc = data.get('document')
        if not isinstance(doc, dict) or not isinstance(doc.get('manuscript'), dict):
            raise ValueError('全链路分析需要提供 document.manuscript')
        ctx['doc'] = doc
        ctx['mkey'] = str(data.get('manuscript_key') or doc.get('manuscript', {}).get('title') or 'manuscript')[:120]

        def stage_quality():
            quality = analyze_scientific_quality_v2(
                doc,
                discipline=str(data.get('discipline') or '').strip() or None,
                study_type=str(data.get('study_type') or '').strip() or None,
                rule_store=ctx['rule_store'],
                project_id=pid,
            )
            q_findings = _extract_quality_risk_items(quality)
            high_risks = [f for f in q_findings if f.get('risk_level') in ('high', 'critical')]
            ctx['quality'] = quality
            ctx['q_findings'] = q_findings
            ctx['risk_level'] = 'high' if high_risks or quality.get('has_substantive_quality_risk') else 'medium'
            ctx['top_issue'] = (
                high_risks[0].get('title') if high_risks else
                (q_findings[0].get('title') if q_findings else '全面科研质量与证据核查')
            )
            return {'finding_count': len(q_findings), 'risk_level': ctx['risk_level'], 'result_sha256': _stage_digest(quality)}

        def stage_experts():
            expert_run = execute_expert_collaboration_v2(
                research_question=str(data.get('research_question') or f'针对稿件《{doc.get("manuscript", {}).get("title", "")}》执行科研质量、统计与结论边界核查'),
                issue=str(ctx.get('top_issue') or ''),
                document=doc,
                discipline=str(ctx['quality'].get('discipline') or 'general'),
                study_type=str(ctx['quality'].get('study_type') or 'unspecified'),
                existing_evidence=ctx['q_findings'],
                risk_level=ctx['risk_level'],
                budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
                db_path=dbs['expert_runs'],
                allow_live_model=False,
            )
            ctx['expert_run'] = expert_run
            return {'run_id': expert_run.get('run_id'), 'stage': 'expert_collaboration', 'result_sha256': _stage_digest(expert_run)}

        def stage_tickets():
            ticket_store = ctx['ticket_store']
            mem_store = ctx['mem_store']
            quality = ctx['quality']
            expert_run = ctx['expert_run']
            mkey = ctx['mkey']
            ticket_gen = ticket_store.create_tickets_from_quality_and_experts(
                pid,
                mkey,
                quality,
                expert_result=expert_run,
                initial_status='Awaiting Author',
            )
            all_tickets = ticket_store.list_tickets(pid, manuscript_key=mkey)
            explain_cards = [
                build_explainable_decision_card(t, source_kind='ticket', document=doc)
                for t in all_tickets[:12]
            ]
            readiness = evaluate_submission_readiness_v2(
                document=doc,
                quality_report=quality,
                tickets=all_tickets,
                discipline=str(quality.get('discipline') or 'general'),
                venue_template_id=venue_id,
                project_id=pid,
                venue_db_path=dbs['projects'],
            )
            ctx['result'] = {
                'schema': 'lunheng.v8-round2-pipeline.v8',
                'stage': 'analyze',
                'project_id': pid,
                'manuscript_key': mkey,
                'quality_analysis': quality,
                'quality_report': build_quality_report_v2(quality),
                'expert_collaboration': expert_run,
                'budget_and_model_status': get_expert_budget_and_model_status(db_path=dbs['expert_runs'], probe_workswarm=False),
                'tickets_generated': ticket_gen,
                'tickets': all_tickets,
                'ticket_aggregation': ticket_store.aggregate_and_cluster_tickets(pid),
                'explainable_decisions': explain_cards,
                'evidence_network_summary': build_evidence_network_v2(doc).get('summary') or {},
                'submission_readiness': readiness,
                'decision_memory_summary': mem_store.summarize_project_memory(pid),
                'ticket_audit_chain': ticket_store.verify_ticket_audit_chain(pid),
            }
            return {'tickets': len(all_tickets), 'result_sha256': _stage_digest(ctx['result'])}

    else:
        orig_doc = data.get('original_document')
        rev_doc = data.get('revised_document')
        prev_quality = data.get('previous_quality_report')
        if not isinstance(orig_doc, dict) or not isinstance(rev_doc, dict):
            raise ValueError('修订定向复核需要提供 original_document 与 revised_document')
        ctx['orig_doc'] = orig_doc
        ctx['rev_doc'] = rev_doc
        ctx['mkey'] = str(data.get('manuscript_key') or rev_doc.get('manuscript', {}).get('title') or 'manuscript')[:120]

        def stage_quality():
            nonlocal prev_quality
            if not isinstance(prev_quality, dict):
                prev_quality = analyze_scientific_quality_v2(orig_doc, rule_store=ctx['rule_store'], project_id=pid)
            existing_tickets = ctx['ticket_store'].list_tickets(pid, manuscript_key=ctx['mkey'])
            impact = compute_scientific_revision_impact(
                orig_doc,
                rev_doc,
                tickets=existing_tickets,
                quality_report=prev_quality,
                expert_result=data.get('previous_expert_result') if isinstance(data.get('previous_expert_result'), dict) else None,
            )
            changed_pids = [p['paragraph_id'] for p in (impact.get('changed_paragraphs') or []) if isinstance(p, dict) and p.get('paragraph_id')]
            rechecked_quality = recheck_scientific_quality_v2(
                prev_quality,
                rev_doc,
                changed_paragraph_ids=changed_pids,
                discipline=str(prev_quality.get('discipline') or '').strip() or None,
                study_type=str(prev_quality.get('study_type') or '').strip() or None,
                rule_store=ctx['rule_store'],
                project_id=pid,
            )
            ctx['existing_tickets'] = existing_tickets
            ctx['impact'] = impact
            ctx['changed_pids'] = changed_pids
            ctx['rechecked_quality'] = rechecked_quality
            return {'changed_paragraphs': len(changed_pids), 'result_sha256': _stage_digest(rechecked_quality)}

        def stage_experts():
            rechecked_quality = ctx['rechecked_quality']
            changed_pids = ctx['changed_pids']
            rc_diff = rechecked_quality.get('recheck_diff') if isinstance(rechecked_quality.get('recheck_diff'), dict) else {}
            target_issue = f'针对修订段落 {", ".join(changed_pids) or "正文改动"} 执行定向复核'
            rechecked_experts = execute_expert_collaboration_v2(
                research_question=target_issue,
                issue=target_issue,
                document=rev_doc,
                discipline=str(rechecked_quality.get('discipline') or 'general'),
                study_type=str(rechecked_quality.get('study_type') or 'unspecified'),
                existing_evidence=_extract_quality_risk_items(rechecked_quality),
                risk_level='high' if (rc_diff.get('persistent_findings') or []) else 'low',
                budget={'max_experts': 3, 'max_tool_calls': 8, 'max_model_calls': 0, 'max_retries': 1, 'max_wall_s': 20},
                db_path=dbs['expert_runs'],
                allow_live_model=False,
            )
            ctx['rechecked_experts'] = rechecked_experts
            return {'run_id': rechecked_experts.get('run_id'), 'stage': 'expert_recheck', 'result_sha256': _stage_digest(rechecked_experts)}

        def stage_tickets():
            ticket_store = ctx['ticket_store']
            mem_store = ctx['mem_store']
            changed_pids = ctx['changed_pids']
            rechecked_quality = ctx['rechecked_quality']
            rc_diff = rechecked_quality.get('recheck_diff') if isinstance(rechecked_quality.get('recheck_diff'), dict) else {}
            author_confirmed = bool(data.get('author_confirmed', False))
            author_response = str(data.get('author_response') or '')
            resolved_rule_ids = {f.get('rule_id') or f.get('id') for f in (rc_diff.get('resolved_findings') or []) if isinstance(f, dict) and (f.get('rule_id') or f.get('id'))}
            persistent_rule_ids = {f.get('rule_id') or f.get('id') for f in (rc_diff.get('persistent_findings') or []) if isinstance(f, dict) and (f.get('rule_id') or f.get('id'))}
            orig_para_map = {str(p.get('id')): str(p.get('text') or '') for p in (orig_doc.get('manuscript', {}).get('paragraphs') or []) if isinstance(p, dict)}
            rev_para_map = {str(p.get('id')): str(p.get('text') or '') for p in (rev_doc.get('manuscript', {}).get('paragraphs') or []) if isinstance(p, dict)}

            updated_tickets: list[dict[str, Any]] = []
            for tk in ctx['existing_tickets']:
                tk_pid = str(tk.get('paragraph_id') or '')
                tk_rules = set(tk.get('triggered_rules') or [])
                if tk.get('status') not in ('Awaiting Author', 'Unresolved'):
                    continue
                target_ids = set(data.get('target_ticket_ids') or [])
                touched = (
                    (tk['ticket_id'] in target_ids)
                    or (tk_pid in changed_pids)
                    or bool(tk_rules & resolved_rule_ids)
                    or (not changed_pids and bool(author_response.strip()) and not target_ids)
                )
                if not touched:
                    continue
                orig_txt = orig_para_map.get(tk_pid, tk.get('verbatim_quote') or '')
                rev_txt = rev_para_map.get(tk_pid, orig_txt)
                substantive_change = bool(changed_pids) and (orig_txt.strip() != rev_txt.strip() or bool(tk_rules & resolved_rule_ids))
                still_failing = bool(tk_rules & persistent_rule_ids)
                passed = substantive_change and (not still_failing)

                def _mk_recheck(ok: bool):
                    return lambda t_obj, orig_s, rev_s, diff_obj: {
                        'passed': ok,
                        'evidence_verified': ok,
                        'author_confirmed': author_confirmed,
                        'summary': '定向质量复核确认对应问题已解决。' if ok else '定向复核未通过或缺少实质修订证据，保持未解决。',
                    }

                res_tk = ticket_store.submit_revision_and_recheck(
                    tk['ticket_id'],
                    revised_text=rev_txt,
                    original_text=orig_txt,
                    author_response=author_response,
                    recheck_fn=_mk_recheck(passed),
                    actor='author',
                    author_confirmed=author_confirmed,
                    project_id=pid,
                )
                updated_tickets.append(res_tk['ticket'])
                fp = mem_store.compute_issue_fingerprint(
                    section=tk.get('section', ''),
                    rule_ids=tk.get('triggered_rules') or [],
                    verbatim_quote=tk.get('verbatim_quote', ''),
                    title=tk.get('title', ''),
                )
                mem_store.record_decision(
                    pid,
                    issue_fingerprint=fp,
                    author_action='adopted_revision' if res_tk['ticket']['status'] == 'Resolved' else 'overturned_on_recheck',
                    rule_ids=tk.get('triggered_rules') or [],
                    ticket_id=tk['ticket_id'],
                    adopted_evidence=[{'changed_paragraphs': changed_pids, 'recheck_passed': passed}],
                    rule_effectiveness='validated_useful' if passed else 'context_dependent',
                    overturned_prior_judgment=not passed,
                    rationale=author_response or '作者提交修订并执行定向复核',
                )

            refreshed_tickets = ticket_store.list_tickets(pid, manuscript_key=ctx['mkey'])
            readiness = evaluate_submission_readiness_v2(
                document=rev_doc,
                quality_report=rechecked_quality,
                tickets=refreshed_tickets,
                revision_progress={
                    'changed_paragraphs': len(changed_pids),
                    'resolved_tickets': sum(1 for t in refreshed_tickets if t.get('status') == 'Resolved'),
                    'total_tickets': len(refreshed_tickets),
                },
                discipline=str(rechecked_quality.get('discipline') or 'general'),
                venue_template_id=venue_id,
                project_id=pid,
                venue_db_path=dbs['projects'],
            )
            ctx['result'] = {
                'schema': 'lunheng.v8-round2-pipeline.v8',
                'stage': 'revise_recheck',
                'project_id': pid,
                'manuscript_key': ctx['mkey'],
                'revision_impact': ctx['impact'],
                'quality_recheck': rechecked_quality,
                'quality_report': build_quality_report_v2(rechecked_quality),
                'expert_recheck': ctx['rechecked_experts'],
                'updated_tickets': updated_tickets,
                'tickets': refreshed_tickets,
                'evidence_network_summary': build_evidence_network_v2(rev_doc).get('summary') or {},
                'submission_readiness': readiness,
                'decision_memory_summary': mem_store.summarize_project_memory(pid),
                'ticket_audit_chain': ticket_store.verify_ticket_audit_chain(pid),
            }
            return {'updated_tickets': len(updated_tickets), 'result_sha256': _stage_digest(ctx['result'])}

    run = run_stage_workflow(
        f'lunheng_v8_pipeline_{stage}',
        [
            ('quality_v2', stage_quality),
            ('expert_collaboration', stage_experts),
            ('ticket_readiness', stage_tickets),
        ],
        workflow_version='1.0',
    )
    payload = ctx['result']
    payload['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
    payload['orchestration'] = {k: v for k, v in run.items() if k != 'outputs'}
    return payload


# ---------------------------------------------------------------------------
# V8 Round 3 — Agent Trace Explorer, 10-Element Judgment Panel & 12-Act Demo
# ---------------------------------------------------------------------------

def handle_v8_workspace_public_papers(query: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return catalog or full normalized document of lawful CC BY 4.0 public papers (QASPER / SciFact)."""
    from prototype.agent_trace_observability_v3 import list_real_open_papers, load_real_open_paper

    q = query or {}
    pid = str(q.get('paper_id') or '').strip()
    if not pid:
        return {
            'schema': 'lunheng.public-papers-catalog.v8',
            'papers': list_real_open_papers(),
        }
    alias = {'qasper': 'qasper_2021', 'scifact': 'scifact_2020'}.get(pid.lower(), pid)
    loaded = load_real_open_paper(alias)
    return {
        'schema': 'lunheng.public-paper-document.v8',
        **loaded,
    }


def handle_v8_trace_explorer(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.agent_trace_observability_v3 import build_agent_trace_explorer
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    tstore = TicketWorkflowStoreV2(dbs['workspace_v2'])
    return build_agent_trace_explorer(
        quality_result=data.get('quality_result') if isinstance(data.get('quality_result'), dict) else None,
        expert_result=data.get('expert_result') if isinstance(data.get('expert_result'), dict) else None,
        expert_run_id=str(data.get('expert_run_id') or '').strip() or None,
        expert_db_path=dbs['expert_runs'],
        tickets=data.get('tickets') if isinstance(data.get('tickets'), list) else None,
        ticket_store=tstore,
        project_id=str(data.get('project_id') or '').strip() or None,
        manuscript_key=str(data.get('manuscript_key') or '').strip() or None,
        revision_impact=data.get('revision_impact') if isinstance(data.get('revision_impact'), dict) else None,
        recheck_result=data.get('recheck_result') if isinstance(data.get('recheck_result'), dict) else None,
        evidence_network=data.get('evidence_network') if isinstance(data.get('evidence_network'), dict) else None,
        readiness_result=data.get('readiness_result') if isinstance(data.get('readiness_result'), dict) else None,
        task_goal=str(data.get('task_goal') or ''),
        model_status_override=data.get('model_status_override') if isinstance(data.get('model_status_override'), dict) else None,
    )


def handle_v8_trace_judgment_panel(data: dict[str, Any]) -> dict[str, Any]:
    from prototype.agent_trace_observability_v3 import build_scientific_judgment_panel_v3

    if not isinstance(data, dict) or not isinstance(data.get('item'), dict):
        raise ValueError('科研判断 10 要素可解释面板必须提供 item 对象')
    return build_scientific_judgment_panel_v3(
        data['item'],
        source_kind=str(data.get('source_kind') or 'auto'),
        document=data.get('document') if isinstance(data.get('document'), dict) else None,
        quality_result=data.get('quality_result') if isinstance(data.get('quality_result'), dict) else None,
        expert_result=data.get('expert_result') if isinstance(data.get('expert_result'), dict) else None,
        related_memory=data.get('related_memory') if isinstance(data.get('related_memory'), list) else None,
    )


def handle_v8_trace_efficiency(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.agent_trace_observability_v3 import audit_agent_runtime_efficiency
    from prototype.quality_rules import QualityRuleStore

    if not isinstance(data, dict) or not isinstance(data.get('document'), dict):
        raise ValueError('运行效率与缓存审计必须提供 document 对象')
    dbs = _resolve_db_paths(storage_dir)
    return audit_agent_runtime_efficiency(
        document=data['document'],
        revised_document=data.get('revised_document') if isinstance(data.get('revised_document'), dict) else None,
        quality_result=data.get('quality_result') if isinstance(data.get('quality_result'), dict) else None,
        expert_result=data.get('expert_result') if isinstance(data.get('expert_result'), dict) else None,
        recheck_result=data.get('recheck_result') if isinstance(data.get('recheck_result'), dict) else None,
        rule_store=QualityRuleStore(dbs['quality_rules']),
        project_id=str(data.get('project_id') or 'efficiency_audit'),
    )


def handle_v8_trace_demo_12act(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.agent_trace_observability_v3 import run_12act_real_paper_demo

    if not isinstance(data, dict):
        raise ValueError('请求体必须为 JSON 对象')
    dbs = _resolve_db_paths(storage_dir)
    return run_12act_real_paper_demo(
        mode=str(data.get('mode') or 'normal_offline_deterministic'),
        paper_id=str(data.get('paper_id') or 'qasper_2021'),
        storage_dir=storage_dir,
        demo_db_path=dbs['demo_runs'],
        include_author_revision_note=bool(data.get('include_author_revision_note', True)),
        author_revision_note=str(data.get('author_revision_note') or '').strip() or None,
        run_efficiency_audit=bool(data.get('run_efficiency_audit', True)),
    )


def handle_v8_trace_demo_sessions(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.agent_trace_observability_v3 import DemoRunRecorder, get_demo_session, list_demo_sessions

    q = query or {}
    dbs = _resolve_db_paths(storage_dir)
    sid = str(q.get('session_id') or '').strip()
    recorder = DemoRunRecorder(dbs['demo_runs'])
    chain = recorder.verify_ledger_chain()
    if sid:
        sess = get_demo_session(sid, db_path=dbs['demo_runs'])
        return {'schema': 'lunheng.demo-sessions.v8', 'found': sess is not None, 'session': sess, 'ledger_chain': chain}
    limit = max(1, min(100, int(q.get('limit', 20))))
    mode_filter = str(q.get('execution_mode') or '').strip() or None
    sessions = list_demo_sessions(limit=limit, execution_mode=mode_filter, db_path=dbs['demo_runs'])
    return {'schema': 'lunheng.demo-sessions.v8', 'total_sessions': len(sessions), 'sessions': sessions, 'ledger_chain': chain}


def handle_v8_benchmarks_v3_get() -> dict[str, Any]:
    """Return latest persisted V8 Round 3 Benchmark V3 receipt and live error analysis summary."""
    from prototype.v8_benchmark_v3 import DEFAULT_BENCHMARK_RECEIPT_PATH, DEFAULT_ERROR_ANALYSIS_PATH

    receipt = _load_json_safe(DEFAULT_BENCHMARK_RECEIPT_PATH)
    err_analysis = _load_json_safe(DEFAULT_ERROR_ANALYSIS_PATH)
    return {
        'schema': 'lunheng.v8-round3-benchmark-view.v8',
        'benchmark_receipt_available': receipt is not None,
        'error_analysis_available': err_analysis is not None,
        'benchmark_receipt': receipt,
        'error_analysis': err_analysis,
    }


def handle_v8_benchmarks_v3_run(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run V8 Round 3 real workflow + 12 adversarial benchmark (and optional active error analysis)."""
    from prototype.v8_benchmark_v3 import (
        DEFAULT_BENCHMARK_RECEIPT_PATH,
        DEFAULT_ERROR_ANALYSIS_PATH,
        run_v8_benchmark_v3,
    )

    payload = data if isinstance(data, dict) else {}
    write_flag = bool(payload.get('write_receipt', False))
    return run_v8_benchmark_v3(
        write_receipt_path=DEFAULT_BENCHMARK_RECEIPT_PATH if write_flag else None,
        write_error_analysis_path=DEFAULT_ERROR_ANALYSIS_PATH if write_flag else None,
        include_error_analysis=bool(payload.get('include_error_analysis', False)),
    )


# ---------------------------------------------------------------------------
# V8 Round 4 — Long-Running Task Center, Proactive Follow-ups,
# Governed Experience, Model Resilience V4 & Benchmark V4
# ---------------------------------------------------------------------------

def handle_v8_tasks_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """List or fetch persistent 9-state long-running research tasks, follow-ups, audit chain & governed experience."""
    from prototype.long_task_center_v4 import (
        ALLOWED_TASK_TRANSITIONS_V4,
        TASK_STATES_V4,
        TASK_STATE_LABELS_ZH,
        compute_proactive_followups_v4,
        get_governed_experience_overview_v4,
        get_task_v4,
        list_tasks_v4,
        verify_task_audit_chain,
    )

    q = query or {}
    project_id = str(q.get('project_id') or 'v8_workspace_default').strip() or 'v8_workspace_default'
    task_id = str(q.get('task_id') or '').strip()
    status_filter = str(q.get('status') or '').strip() or None
    manuscript_key = str(q.get('manuscript_key') or '').strip() or None
    limit = max(1, min(200, int(q.get('limit', 50))))
    dbs = _resolve_db_paths(storage_dir)
    sdir = storage_dir or (DEMO_ROOT / '.local')

    if task_id:
        task = get_task_v4(
            task_id,
            project_id,
            include_step_outputs=str(q.get('include_step_outputs', '1')) not in ('0', 'false', 'False'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
        chain = verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks'])
        return {
            'schema': 'lunheng.v8-round4-tasks.v4',
            'project_id': project_id,
            'task': task,
            'task_states': list(TASK_STATES_V4),
            'task_labels_zh': dict(TASK_STATE_LABELS_ZH),
            'allowed_transitions': {k: list(v) for k, v in ALLOWED_TASK_TRANSITIONS_V4.items()},
            'audit_chain': chain,
        }

    tasks_list = list_tasks_v4(
        project_id,
        status=status_filter,
        manuscript_key=manuscript_key,
        limit=limit,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )
    by_status = Counter(str(t.get('status') or '') for t in tasks_list if isinstance(t, dict))
    followups = compute_proactive_followups_v4(
        project_id,
        manuscript_key=manuscript_key,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )
    experience = get_governed_experience_overview_v4(
        project_id,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )
    chain = verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks'])
    return {
        'schema': 'lunheng.v8-round4-tasks.v4',
        'project_id': project_id,
        'tasks': tasks_list,
        'summary': {
            'total_tasks': len(tasks_list),
            'by_status': dict(by_status),
        },
        'task_states': list(TASK_STATES_V4),
        'task_labels_zh': dict(TASK_STATE_LABELS_ZH),
        'allowed_transitions': {k: list(v) for k, v in ALLOWED_TASK_TRANSITIONS_V4.items()},
        'followups': followups,
        'governed_experience': experience,
        'audit_chain': chain,
    }


def handle_v8_tasks_post(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute lifecycle actions on persistent Long-Running Research Tasks (create/execute/resume/pause/cancel/revision/candidate/rollback)."""
    from prototype.long_task_center_v4 import (
        advance_or_execute_task,
        cancel_task,
        compute_proactive_followups_v4,
        create_and_plan_task,
        get_governed_experience_overview_v4,
        pause_task,
        record_task_revision_impact_v4,
        register_project_candidate_rule_v4,
        resume_task,
        rollback_experience_or_rule_v4,
        verify_task_audit_chain,
    )

    payload = data if isinstance(data, dict) else {}
    action = str(payload.get('action') or 'create').strip().lower()
    project_id = str(payload.get('project_id') or 'v8_workspace_default').strip() or 'v8_workspace_default'
    actor = str(payload.get('actor') or 'author').strip() or 'author'
    dbs = _resolve_db_paths(storage_dir)
    sdir = storage_dir or (DEMO_ROOT / '.local')

    if action == 'create':
        doc = payload.get('document')
        if not isinstance(doc, dict):
            raise ValueError('create 任务必须提供有效的 document 对象')
        goal = str(payload.get('goal') or '端到端科研质量核查、多专家独立反证与工单同步').strip()
        discipline = str(payload.get('discipline') or 'auto').strip() or 'auto'
        task = create_and_plan_task(
            project_id=project_id,
            goal=goal,
            document=doc,
            discipline=discipline,
            study_type=payload.get('study_type'),
            manuscript_key=str(payload.get('manuscript_key') or '').strip() or None,
            revised_document=payload.get('revised_document') if isinstance(payload.get('revised_document'), dict) else None,
            requires_human_confirmation=bool(payload.get('requires_human_confirmation', True)),
            initial_status=str(payload.get('initial_status') or 'paused').strip() or 'paused',
            actor=actor,
            metadata=payload.get('metadata') if isinstance(payload.get('metadata'), dict) else None,
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
        if bool(payload.get('auto_execute', False)):
            task = advance_or_execute_task(
                task['task_id'],
                project_id,
                pause_after_step=payload.get('pause_after_step'),
                simulate_interrupt_after_step=payload.get('simulate_interrupt_after_step'),
                simulate_failure_at_step=payload.get('simulate_failure_at_step'),
                actor=actor,
                budget=payload.get('budget') if isinstance(payload.get('budget'), dict) else None,
                venue_template_id=str(payload.get('venue_template_id') or 'nature_science_cell'),
                storage_dir=sdir,
                task_db_path=dbs['long_tasks'],
            )
    elif action == 'execute':
        task_id = str(payload.get('task_id') or '').strip()
        if not task_id:
            raise ValueError('execute 操作必须提供 task_id')
        task = advance_or_execute_task(
            task_id,
            project_id,
            pause_after_step=payload.get('pause_after_step'),
            simulate_interrupt_after_step=payload.get('simulate_interrupt_after_step'),
            simulate_failure_at_step=payload.get('simulate_failure_at_step'),
            actor=actor,
            budget=payload.get('budget') if isinstance(payload.get('budget'), dict) else None,
            venue_template_id=str(payload.get('venue_template_id') or 'nature_science_cell'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
    elif action == 'resume':
        task_id = str(payload.get('task_id') or '').strip()
        if not task_id:
            raise ValueError('resume 操作必须提供 task_id')
        task = resume_task(
            task_id,
            project_id,
            actor=actor,
            human_approved=bool(payload.get('human_approved', False)),
            confirmation_note=str(payload.get('confirmation_note') or ''),
            pause_after_step=payload.get('pause_after_step'),
            simulate_interrupt_after_step=payload.get('simulate_interrupt_after_step'),
            budget=payload.get('budget') if isinstance(payload.get('budget'), dict) else None,
            venue_template_id=str(payload.get('venue_template_id') or 'nature_science_cell'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
    elif action == 'pause':
        task_id = str(payload.get('task_id') or '').strip()
        if not task_id:
            raise ValueError('pause 操作必须提供 task_id')
        task = pause_task(
            task_id,
            project_id,
            actor=actor,
            reason=str(payload.get('reason') or '作者主动暂停任务'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
    elif action == 'cancel':
        task_id = str(payload.get('task_id') or '').strip()
        if not task_id:
            raise ValueError('cancel 操作必须提供 task_id')
        task = cancel_task(
            task_id,
            project_id,
            actor=actor,
            reason=str(payload.get('reason') or '作者取消任务'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
    elif action == 'record_revision':
        task_id = str(payload.get('task_id') or '').strip()
        rev_doc = payload.get('revised_document')
        if not task_id or not isinstance(rev_doc, dict):
            raise ValueError('record_revision 操作必须提供 task_id 与 revised_document')
        task = record_task_revision_impact_v4(
            task_id,
            project_id,
            rev_doc,
            run_targeted_recheck=bool(payload.get('run_targeted_recheck', True)),
            actor=actor,
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
    elif action == 'register_candidate_rule':
        rule = payload.get('rule')
        if not isinstance(rule, dict):
            raise ValueError('register_candidate_rule 必须提供 rule 对象')
        res = register_project_candidate_rule_v4(
            project_id,
            rule,
            origin=str(payload.get('origin') or 'model_proposed'),
            proposer=str(payload.get('proposer') or actor),
            notes=str(payload.get('notes') or ''),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
        return {
            'schema': 'lunheng.v8-round4-tasks.v4',
            'action': action,
            'project_id': project_id,
            'result': res,
            'governed_experience': get_governed_experience_overview_v4(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
            'audit_chain': verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
        }
    elif action == 'rollback_experience':
        target_type = str(payload.get('target_type') or '').strip()
        target_id = str(payload.get('target_id') or '').strip()
        if not target_type or not target_id:
            raise ValueError('rollback_experience 必须提供 target_type 与 target_id')
        res = rollback_experience_or_rule_v4(
            project_id,
            target_type,
            target_id,
            actor=actor,
            reason=str(payload.get('reason') or '作者审计回滚'),
            storage_dir=sdir,
            task_db_path=dbs['long_tasks'],
        )
        return {
            'schema': 'lunheng.v8-round4-tasks.v4',
            'action': action,
            'project_id': project_id,
            'rollback': res,
            'governed_experience': get_governed_experience_overview_v4(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
            'audit_chain': verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
        }
    else:
        raise ValueError(f'不支持的任务中心操作：{action}')

    return {
        'schema': 'lunheng.v8-round4-tasks.v4',
        'action': action,
        'project_id': project_id,
        'task': task,
        'followups': compute_proactive_followups_v4(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
        'audit_chain': verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
    }


def handle_v8_tasks_followups(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.long_task_center_v4 import compute_proactive_followups_v4

    q = query or {}
    project_id = str(q.get('project_id') or 'v8_workspace_default').strip() or 'v8_workspace_default'
    manuscript_key = str(q.get('manuscript_key') or '').strip() or None
    dbs = _resolve_db_paths(storage_dir)
    sdir = storage_dir or (DEMO_ROOT / '.local')
    return compute_proactive_followups_v4(
        project_id,
        manuscript_key=manuscript_key,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )


def handle_v8_tasks_experience_get(
    query: dict[str, Any] | None = None,
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.long_task_center_v4 import get_governed_experience_overview_v4

    q = query or {}
    project_id = str(q.get('project_id') or 'v8_workspace_default').strip() or 'v8_workspace_default'
    discipline = str(q.get('discipline') or '').strip() or None
    dbs = _resolve_db_paths(storage_dir)
    sdir = storage_dir or (DEMO_ROOT / '.local')
    return get_governed_experience_overview_v4(
        project_id,
        discipline=discipline,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )


def handle_v8_tasks_experience_rollback(
    data: dict[str, Any],
    *,
    storage_dir: Path | None = None,
) -> dict[str, Any]:
    from prototype.long_task_center_v4 import (
        get_governed_experience_overview_v4,
        rollback_experience_or_rule_v4,
        verify_task_audit_chain,
    )

    payload = data if isinstance(data, dict) else {}
    project_id = str(payload.get('project_id') or 'v8_workspace_default').strip() or 'v8_workspace_default'
    target_type = str(payload.get('target_type') or '').strip()
    target_id = str(payload.get('target_id') or '').strip()
    actor = str(payload.get('actor') or 'author').strip() or 'author'
    reason = str(payload.get('reason') or '作者显式回滚经验或候选规则')
    if not target_type or not target_id:
        raise ValueError('回滚操作必须提供 target_type 与 target_id')
    dbs = _resolve_db_paths(storage_dir)
    sdir = storage_dir or (DEMO_ROOT / '.local')
    rollback = rollback_experience_or_rule_v4(
        project_id,
        target_type,
        target_id,
        actor=actor,
        reason=reason,
        storage_dir=sdir,
        task_db_path=dbs['long_tasks'],
    )
    return {
        'schema': 'lunheng.v8-round4-experience-rollback.v4',
        'project_id': project_id,
        'rollback': rollback,
        'governed_experience': get_governed_experience_overview_v4(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
        'audit_chain': verify_task_audit_chain(project_id, storage_dir=sdir, task_db_path=dbs['long_tasks']),
    }


def build_live_readiness_from_metadata(status_info: dict[str, Any], env_present: dict[str, bool]) -> dict[str, Any]:
    """从当前机器脱敏元数据计算配置就绪状态（不读取明文密钥、不发网络探针）。"""
    mapping = {
        'DEEPSEEK_API_KEY': 'DeepSeek', 'DASHSCOPE_API_KEY': 'DashScope',
        'MODELARTS_API_KEY': 'ModelArts', 'ANTHROPIC_API_KEY': 'Anthropic',
    }
    providers = {prov for env_key, prov in mapping.items() if env_present.get(env_key)}
    active_provider = str(status_info.get('provider') or '').strip()
    if status_info.get('configured') and active_provider:
        providers.add(active_provider)
    count = len(providers)
    enough_configured = count >= 2
    return {
        'online_comparative_eval_status': (
            'Pending External API Credentials' if not enough_configured
            else 'Configured (>=2 providers present; billing unprobed)'
        ),
        'configured_unprobed': enough_configured,
        'ready_for_multi_model_comparison': False,
        'minimum_distinct_funded_providers_required': 2,
        'distinct_configured_providers_count': count,
        'distinct_funded_providers_count': 0,
        'configured_providers': sorted(providers),
        'live_network_calls_made': 0,
        'money_spent_usd': 0.0,
        'actual_tokens': None,
        'actual_cost_usd': None,
        'safe_active_config_metadata': {
            k: status_info.get(k) for k in ('provider', 'protocol', 'base_url', 'model', 'configured', 'key_mask')
            if k in status_info
        },
    }


def handle_v8_model_resilience_get() -> dict[str, Any]:
    """Return live current-machine masked config readiness plus historical receipt separately."""
    import os as _os
    from prototype.llm_bridge import detailed_model_status

    candidates = [
        DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_round4_model_eval_receipt.json',
        DEMO_ROOT.parent / 'release' / 'V8-Round4' / 'validation' / 'v8-round4-model-eval-receipt.json',
    ]
    receipt = next((_load_json_safe(p) for p in candidates if p.is_file()), None)
    live = build_live_readiness_from_metadata(
        detailed_model_status(),
        {
            k: bool(_os.environ.get(k, '').strip())
            for k in ('DEEPSEEK_API_KEY', 'DASHSCOPE_API_KEY', 'MODELARTS_API_KEY', 'ANTHROPIC_API_KEY')
        },
    )
    return {
        'schema': 'lunheng.v8-round4-model-resilience-view.v4',
        'receipt_available': receipt is not None,
        'live_readiness': live,
        'live_readiness_source': 'live_masked_metadata_probe',
        'live_readiness_note': '当前机器实时脱敏探测（仅查密钥是否存在，不解密、不发网络请求）；historical receipt 字段为独立历史评测回执。',
        'historical_receipt_generated_at_utc': (receipt or {}).get('generated_at_utc'),
        'receipt': receipt,
    }


def handle_v8_model_resilience_run(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute Model Resilience V4 suite (contract audit + honest readiness + 10 local loopback degradation scenarios)."""
    from prototype.model_resilience_v4 import run_10_degradation_scenarios_v4, run_v8_round4_model_eval_suite

    payload = data if isinstance(data, dict) else {}
    mode = str(payload.get('mode') or 'full').strip().lower()
    if mode == 'degradation_only':
        return run_10_degradation_scenarios_v4()
    return run_v8_round4_model_eval_suite()


def handle_v8_benchmarks_v4_get() -> dict[str, Any]:
    """Return latest persisted V8 Round 4 Benchmark V4 and EA-01..EA-12 remediation receipts."""
    from prototype.v8_benchmark_v4 import DEFAULT_EA_REMEDIATION_RECEIPT_PATH, DEFAULT_V4_RECEIPT_PATH

    b4 = _load_json_safe(DEFAULT_V4_RECEIPT_PATH)
    ea = _load_json_safe(DEFAULT_EA_REMEDIATION_RECEIPT_PATH)
    return {
        'schema': 'lunheng.v8-round4-benchmark-v4-view.v4',
        'benchmark_v4_available': b4 is not None,
        'ea_remediation_available': ea is not None,
        'benchmark_v4_receipt': b4,
        'ea_remediation_receipt': ea,
    }


def handle_v8_benchmarks_v4_run(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run V8 Round 4 Benchmark V4 (12 EA regression + 10 new hard cases + V3 comparison)."""
    from prototype.v8_benchmark_v4 import (
        DEFAULT_EA_REMEDIATION_RECEIPT_PATH,
        DEFAULT_V4_RECEIPT_PATH,
        run_v8_benchmark_v4,
    )

    payload = data if isinstance(data, dict) else {}
    write_flag = bool(payload.get('write_receipt', False))
    return run_v8_benchmark_v4(
        write_v4_receipt_path=DEFAULT_V4_RECEIPT_PATH if write_flag else None,
        write_ea_remediation_receipt_path=DEFAULT_EA_REMEDIATION_RECEIPT_PATH if write_flag else None,
    )


__all__ = [
    'V8_API_SCHEMA',
    'handle_v8_open_research_provenance',
    'handle_v8_open_research_fetch',
    'handle_v8_figures_v2_fixtures',
    'handle_v8_figures_v2_analyze',
    'handle_v8_evidence_network_v2',
    'handle_v8_benchmarks_overview',
    'handle_v8_benchmarks_run',
    'handle_v8_quality_analyze',
    'handle_v8_quality_report',
    'handle_v8_quality_rules_get',
    'handle_v8_quality_rules_post',
    'handle_v8_quality_rule_versions',
    'handle_v8_quality_candidates_get',
    'handle_v8_quality_candidates_post',
    'handle_v8_quality_evidence',
    'handle_v8_quality_recheck',
    'handle_v8_experts_route',
    'handle_v8_experts_execute',
    'handle_v8_experts_counter_review',
    'handle_v8_experts_adjudicate',
    'handle_v8_experts_traces',
    'handle_v8_experts_budget',
    'handle_v8_tickets_get',
    'handle_v8_tickets_post',
    'handle_v8_workspace_memory_get',
    'handle_v8_workspace_memory_post',
    'handle_v8_workspace_impact',
    'handle_v8_workspace_readiness',
    'handle_v8_workspace_explain',
    'handle_v8_workspace_pipeline',
    'handle_v8_workspace_public_papers',
    'handle_v8_trace_explorer',
    'handle_v8_trace_judgment_panel',
    'handle_v8_trace_efficiency',
    'handle_v8_trace_demo_12act',
    'handle_v8_trace_demo_sessions',
    'handle_v8_benchmarks_v3_get',
    'handle_v8_benchmarks_v3_run',
    'handle_v8_tasks_get',
    'handle_v8_tasks_post',
    'handle_v8_tasks_followups',
    'handle_v8_tasks_experience_get',
    'handle_v8_tasks_experience_rollback',
    'handle_v8_model_resilience_get',
    'handle_v8_model_resilience_run',
    'handle_v8_benchmarks_v4_get',
    'handle_v8_benchmarks_v4_run',
]
