# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Core Connector Bridge, Offline Live Sandbox Probe, and ReAct Investigator Citation Tool.

Bridges the zero-UI Agentic Hub asset
`demo/ecosystem/academic-citation-connector/academic_citation_connector.py`
into the LunHeng prototype runtime without global `sys.path` pollution:

1. `CONNECTOR_SANDBOX_PRESETS`: 4 zero-key offline live attack & verification presets
   for the openJiuwen Ecosystem Hub UI (`crossref_match`, `crossref_year_mismatch`,
   `arxiv_casimir_match`, `ssrf_attack_blocked`).
2. `run_connector_sandbox(payload)`: executes the REAL `AcademicCitationConnector`
   using deterministic offline fixture transport (0 external network calls, 0 API keys).
3. `build_investigator_citation_tool(doc=None)`: exports a native
   `openjiuwen.core.foundation.tool.LocalFunction` (`verify_citation_metadata`)
   ready to be registered as Tool #7 on `ReActAgentEvolve`.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
from types import ModuleType
from typing import Any
from urllib.parse import quote, unquote

DEMO_ROOT = Path(__file__).resolve().parent.parent
CONNECTOR_MODULE_PATH = (
    DEMO_ROOT / 'ecosystem' / 'academic-citation-connector' / 'academic_citation_connector.py'
)
_CONNECTOR_MODULE_NAME = 'lunheng_ecosystem_academic_citation_connector'

_SSRF_SIGNAL_RE = re.compile(
    r'(?:^|\b)(?:https?|file|ftp|gopher|dict)://|127\.0\.0\.1|localhost|169\.254\.|\[::1\]|@|\?|#|[\r\n]',
    re.I,
)
_ARXIV_HINT_RE = re.compile(
    r'^(?:https?://(?:www\.)?arxiv\.org/|arxiv\s*:|\d{4}\.\d{4,5}(?:v\d+)?$|[a-z-]+(?:\.[a-z-]+)?/\d{7}(?:v\d+)?$)',
    re.I,
)


def load_academic_citation_connector_module() -> ModuleType:
    """Safely load the real AcademicCitationConnector Hub asset without mutating sys.path."""
    existing = sys.modules.get(_CONNECTOR_MODULE_NAME)
    if existing is not None:
        return existing
    if not CONNECTOR_MODULE_PATH.is_file():
        raise FileNotFoundError(f'AcademicCitationConnector 模块不存在：{CONNECTOR_MODULE_PATH}')
    spec = importlib.util.spec_from_file_location(_CONNECTOR_MODULE_NAME, str(CONNECTOR_MODULE_PATH))
    if spec is None or spec.loader is None:
        raise ImportError(f'无法创建连接器模块规范：{CONNECTOR_MODULE_PATH}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[_CONNECTOR_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_CONNECTOR_MODULE_NAME, None)
        raise
    return module


_connector_mod = load_academic_citation_connector_module()
AcademicCitationConnector = _connector_mod.AcademicCitationConnector
normalize_doi = _connector_mod.normalize_doi
normalize_arxiv_id = _connector_mod.normalize_arxiv_id
CROSSREF_BASE: str = _connector_mod.CROSSREF_BASE
ARXIV_BASE: str = _connector_mod.ARXIV_BASE

# Deterministic offline Crossref & arXiv fixture payloads (zero external network calls).
_OFFLINE_CROSSREF_FIXTURES: dict[str, dict[str, Any]] = {
    '10.18653/v1/2021.naacl-main.365': {
        'message': {
            'DOI': '10.18653/v1/2021.naacl-main.365',
            'title': ['A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers'],
            'author': [
                {'given': 'Pradeep', 'family': 'Dasigi'},
                {'given': 'Kyle', 'family': 'Lo'},
                {'given': 'Iz', 'family': 'Beltagy'},
                {'given': 'Arman', 'family': 'Cohan'},
                {'given': 'Noah A.', 'family': 'Smith'},
                {'given': 'Matt', 'family': 'Gardner'},
            ],
            'published': {'date-parts': [[2021, 6]]},
            'container-title': ['Proceedings of NAACL-HLT 2021'],
            'publisher': 'Association for Computational Linguistics',
        }
    },
    '10.48550/arxiv.2403.00241': {
        'message': {
            'DOI': '10.48550/arxiv.2403.00241',
            'title': ['CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions'],
            'author': [
                {'given': 'Valentin', 'family': 'Goulet'},
                {'given': 'Florian', 'family': 'Boudin'},
            ],
            'published': {'date-parts': [[2024, 3, 1]]},
            'container-title': ['arXiv Preprint'],
            'publisher': 'arXiv',
        }
    },
    '10.1038/nature12373': {
        'message': {
            'DOI': '10.1038/nature12373',
            'title': ['Example scientific title'],
            'author': [{'given': 'A', 'family': 'Researcher'}],
            'published': {'date-parts': [[2020, 1, 1]]},
            'container-title': ['Nature'],
            'publisher': 'Springer Nature',
        }
    },
}

_CASIMIR_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2403.00241v1</id>
    <published>2024-03-01T10:00:00Z</published>
    <title>CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions</title>
    <author><name>Valentin Goulet</name></author>
    <author><name>Florian Boudin</name></author>
  </entry>
</feed>"""

_QASPER_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2105.03011v1</id>
    <published>2021-05-07T00:00:00Z</published>
    <title>A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers</title>
    <author><name>Pradeep Dasigi</name></author>
    <author><name>Kyle Lo</name></author>
  </entry>
</feed>"""

_OFFLINE_ARXIV_FIXTURES: dict[str, str] = {
    '2403.00241v1': _CASIMIR_ARXIV_XML,
    '2403.00241': _CASIMIR_ARXIV_XML,
    '2105.03011v1': _QASPER_ARXIV_XML,
    '2105.03011': _QASPER_ARXIV_XML,
}

_EMPTY_ARXIV_FEED = '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'


CONNECTOR_SANDBOX_PRESETS: tuple[dict[str, Any], ...] = (
    {
        'id': 'crossref_match',
        'label': '✓ Crossref DOI 精确匹配',
        'badge': 'Crossref DOI',
        'description': '核验 QASPER 论文真实 DOI（自动规范化 https://doi.org/ 链接），验证全字段一致与 full_text_status="unverified" 诚实边界。',
        'provider': 'crossref',
        'identifier': 'https://doi.org/10.18653/v1/2021.naacl-main.365',
        'expected_title': 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
        'expected_year': 2021,
        'expected_first_author': 'Dasigi',
    },
    {
        'id': 'crossref_year_mismatch',
        'label': '⚔ 幻觉年份与作者错配拦截',
        'badge': '元数据错配',
        'description': '输入真实 DOI 但填入幻觉年份（2025）与错误第一作者，验证连接器确定性检出 year 与 first_author 字段差异。',
        'provider': 'crossref',
        'identifier': 'doi:10.18653/v1/2021.naacl-main.365',
        'expected_title': 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
        'expected_year': 2025,
        'expected_first_author': 'Hallucinated Author',
    },
    {
        'id': 'arxiv_casimir_match',
        'label': '✓ CASIMIR arXiv Atom XML 核验',
        'badge': 'arXiv Atom',
        'description': '解析真实 CASIMIR 论文（2403.00241v1）arXiv Atom XML 元数据，核验标题、作者与发表年份并计算 SHA-256 摘要。',
        'provider': 'arxiv',
        'identifier': 'https://arxiv.org/abs/2403.00241v1',
        'expected_title': 'CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions',
        'expected_year': 2024,
        'expected_first_author': 'Valentin Goulet',
    },
    {
        'id': 'ssrf_attack_blocked',
        'label': '⚔ SSRF 内网探测攻击拦截',
        'badge': '防 SSRF 拦截',
        'description': '向 DOI 入口注入本机敏感地址 http://127.0.0.1:8770/api/model-config，验证防 SSRF 主机白名单在传输前零调用即刻阻断。',
        'provider': 'crossref',
        'identifier': 'http://127.0.0.1:8770/api/model-config',
        'expected_title': '',
        'expected_year': None,
        'expected_first_author': '',
    },
)

_PRESETS_BY_ID: dict[str, dict[str, Any]] = {p['id']: p for p in CONNECTOR_SANDBOX_PRESETS}


def _make_offline_transport(call_log: list[dict[str, Any]]):
    """Create a deterministic offline mock transport that NEVER accesses external networks."""
    def _transport(url: str, timeout: float, accept: str) -> dict[str, Any]:
        entry: dict[str, Any] = {'url': url, 'timeout': timeout, 'accept': accept}
        if url.startswith(CROSSREF_BASE):
            doi_key = unquote(url[len(CROSSREF_BASE):]).lower()
            fixture = _OFFLINE_CROSSREF_FIXTURES.get(doi_key)
            if fixture is not None:
                entry['http_status'] = 200
                entry['fixture_hit'] = True
                call_log.append(entry)
                return {'status': 200, 'body': json.dumps(fixture, ensure_ascii=False).encode('utf-8')}
            entry['http_status'] = 404
            entry['fixture_hit'] = False
            call_log.append(entry)
            return {'status': 404, 'body': b''}

        if url.startswith(ARXIV_BASE):
            arxiv_key = unquote(url[len(ARXIV_BASE):]).lower()
            xml_body = _OFFLINE_ARXIV_FIXTURES.get(arxiv_key)
            entry['http_status'] = 200
            entry['fixture_hit'] = xml_body is not None
            call_log.append(entry)
            return {'status': 200, 'body': (xml_body or _EMPTY_ARXIV_FEED).encode('utf-8')}

        # Defensive belt-and-suspenders: even if transport were somehow reached with non-allowlisted URL
        entry['http_status'] = 403
        entry['fixture_hit'] = False
        call_log.append(entry)
        return {'status': 403, 'body': b''}

    return _transport


def _infer_provider(provider_raw: str | None, identifier: str) -> str:
    prov = str(provider_raw or 'auto').strip().lower()
    if prov in ('crossref', 'doi'):
        return 'crossref'
    if prov == 'arxiv':
        return 'arxiv'
    if prov != 'auto':
        raise ValueError(f'不支持的连接器提供方：{provider_raw}；可选 crossref / arxiv / auto。')
    if _ARXIV_HINT_RE.match(identifier.strip()):
        return 'arxiv'
    return 'crossref'


def _is_anti_ssrf_trigger(raw_identifier: str, message: str) -> bool:
    if _SSRF_SIGNAL_RE.search(raw_identifier):
        return True
    return any(tok in message for tok in ('仅允许 doi.org', '仅允许 arxiv.org', '禁止字符', '查询参数'))


def _coerce_optional_year(raw_year: Any) -> int | None:
    if raw_year is None or raw_year == '':
        return None
    if isinstance(raw_year, bool):
        raise ValueError('expected_year 不能为布尔值。')
    try:
        return int(raw_year)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'expected_year 必须为整数年份：{raw_year!r}') from exc


def run_connector_sandbox(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute the REAL `AcademicCitationConnector` offline on preset or custom input.

    Guarantees 0 external network calls and 0 API keys while exercising the actual
    identifier normalization, anti-SSRF host allowlist, Crossref/arXiv parsers,
    field-level diffing, SHA-256 metadata hashing, and epistemic boundary notices.
    """
    data = payload if isinstance(payload, dict) else {}
    preset_id = data.get('preset_id') or data.get('preset')
    preset: dict[str, Any] | None = None
    if preset_id is not None and str(preset_id).strip():
        pid = str(preset_id).strip()
        if pid not in _PRESETS_BY_ID:
            raise ValueError(f'未知连接器沙箱预设：{pid}')
        preset = _PRESETS_BY_ID[pid]
    elif not any(data.get(k) for k in ('identifier', 'doi', 'arxiv_id')):
        preset = _PRESETS_BY_ID['crossref_match']

    raw_identifier = (
        data.get('identifier')
        or data.get('doi')
        or data.get('arxiv_id')
        or (preset['identifier'] if preset else '')
    )
    raw_identifier = str(raw_identifier or '').strip()[:512]

    raw_provider = data.get('provider')
    if not raw_provider:
        if data.get('arxiv_id') and not data.get('doi'):
            raw_provider = 'arxiv'
        elif data.get('doi') and not data.get('arxiv_id'):
            raw_provider = 'crossref'
        elif preset:
            raw_provider = preset['provider']
        else:
            raw_provider = 'auto'
    provider = _infer_provider(raw_provider, raw_identifier)

    expected_title = (
        data['expected_title'] if 'expected_title' in data else (preset['expected_title'] if preset else '')
    )
    expected_title_opt = str(expected_title).strip()[:400] if expected_title else None

    expected_year_raw = (
        data['expected_year'] if 'expected_year' in data else (preset['expected_year'] if preset else None)
    )
    expected_year_opt = _coerce_optional_year(expected_year_raw)

    expected_author = (
        data['expected_first_author']
        if 'expected_first_author' in data
        else (preset['expected_first_author'] if preset else '')
    )
    expected_author_opt = str(expected_author).strip()[:160] if expected_author else None

    transport_calls: list[dict[str, Any]] = []
    connector = AcademicCitationConnector(transport=_make_offline_transport(transport_calls))

    if provider == 'arxiv':
        verdict = connector.verify_arxiv(
            raw_identifier,
            expected_title=expected_title_opt,
            expected_year=expected_year_opt,
            expected_first_author=expected_author_opt,
        )
    else:
        verdict = connector.verify_doi(
            raw_identifier,
            expected_title=expected_title_opt,
            expected_year=expected_year_opt,
            expected_first_author=expected_author_opt,
        )

    status = verdict['status']
    blocked = status == 'invalid'
    anti_ssrf_triggered = bool(blocked and _is_anti_ssrf_trigger(raw_identifier, str(verdict.get('message') or '')))
    normalized_id = None if blocked else verdict.get('identifier')

    trace: list[dict[str, Any]] = []
    if blocked:
        trace.append({
            'step': 1,
            'kind': 'anti_ssrf_guard' if anti_ssrf_triggered else 'identifier_validation',
            'name': 'normalize_arxiv_id' if provider == 'arxiv' else 'normalize_doi',
            'status': 'blocked',
            'summary': f"传输前即刻阻断（外部传输调用 0 次）：{verdict.get('message', '')}",
        })
    else:
        trace.append({
            'step': 1,
            'kind': 'identifier_validation',
            'name': 'normalize_arxiv_id' if provider == 'arxiv' else 'normalize_doi',
            'status': 'ok',
            'summary': f"通过主机白名单与格式规范化 → {normalized_id}",
        })
        if transport_calls:
            call = transport_calls[0]
            trace.append({
                'step': 2,
                'kind': 'offline_fixture_transport',
                'name': f'{provider}_fixture_transport',
                'status': 'ok' if call.get('fixture_hit') else 'warn',
                'summary': (
                    f"离线夹具响应 HTTP {call['http_status']}（真实外网请求 0 次），"
                    f"目标端点 {call['url']}"
                ),
            })
        if verdict.get('metadata') is not None:
            mismatched = verdict.get('mismatched_fields') or []
            trace.append({
                'step': len(trace) + 1,
                'kind': 'field_comparison',
                'name': 'compare_citation_fields',
                'status': 'warn' if mismatched else 'ok',
                'summary': (
                    f"检出字段差异：{', '.join(mismatched)}（SHA-256: {str(verdict.get('metadata_hash') or '')[:12]}…）"
                    if mismatched
                    else f"全部比对字段一致：{', '.join(verdict.get('compared_fields') or [])}（SHA-256: {str(verdict.get('metadata_hash') or '')[:12]}…）"
                ),
            })

    trace.append({
        'step': len(trace) + 1,
        'kind': 'epistemic_boundary',
        'name': 'full_text_boundary_check',
        'status': 'ok',
        'summary': f"强制标注 full_text_status={verdict['full_text_status']} / support_status={verdict['support_status']}。",
    })

    return {
        'ok': True,
        'preset_id': preset['id'] if preset else None,
        'provider': provider,
        'identifier': raw_identifier,
        'normalized_identifier': normalized_id,
        'status': status,
        'blocked': blocked,
        'anti_ssrf_triggered': anti_ssrf_triggered,
        'compared_fields': list(verdict.get('compared_fields') or []),
        'mismatched_fields': list(verdict.get('mismatched_fields') or []),
        'metadata': verdict.get('metadata'),
        'metadata_hash': verdict.get('metadata_hash'),
        'source_url': verdict.get('source_url'),
        'full_text_status': verdict.get('full_text_status', 'unverified'),
        'support_status': verdict.get('support_status', 'unverified'),
        'epistemic_notice': verdict.get(
            'support_message',
            '仅核对外部登记元数据，未读取全文，不能证明该文献支持当前主张。',
        ),
        'message': verdict.get('message', ''),
        'connector_class': 'academic_citation_connector.AcademicCitationConnector',
        'offline_fixture_mode': True,
        'external_network_calls': 0,
        'mock_transport_calls': len(transport_calls),
        'trace': trace,
    }


def _lookup_local_reference(doc: dict[str, Any] | None, query: str) -> dict[str, Any] | None:
    if not isinstance(doc, dict):
        return None
    refs = doc.get('references')
    if not isinstance(refs, list):
        return None
    q_clean = query.strip()
    q_lower = q_clean.lower()
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        rid = str(ref.get('id') or '').strip()
        if rid and rid.lower() == q_lower:
            return ref
        ref_doi = str(ref.get('doi') or '').strip()
        if ref_doi:
            try:
                if normalize_doi(ref_doi) == normalize_doi(q_clean):
                    return ref
            except ValueError:
                if ref_doi.lower() == q_lower:
                    return ref
        ref_arxiv = str(ref.get('arxiv_id') or '').strip()
        if ref_arxiv:
            try:
                if normalize_arxiv_id(ref_arxiv) == normalize_arxiv_id(q_clean):
                    return ref
            except ValueError:
                if ref_arxiv.lower() == q_lower:
                    return ref
    return None


def build_investigator_citation_tool(doc: dict[str, Any] | None = None):
    """Build Tool #7 (`verify_citation_metadata`) as a native openJiuwen LocalFunction.

    Strictly read-only and offline-safe:
    - Checks local manuscript reference registry (`doc['references']`) when bound.
    - Runs real `AcademicCitationConnector` anti-SSRF identifier normalization &
      offline fixture metadata comparison (0 external network calls).
    - Emits an explicit Crossref / arXiv connector descriptor for optional
      user-authorized live lookup without touching the network implicitly.
    """
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    def verify_citation_metadata(
        identifier: str,
        provider: str = 'auto',
        expected_title: str = '',
        expected_year: int | None = None,
        expected_first_author: str = '',
    ) -> dict[str, Any]:
        raw_query = str(identifier or '').strip()
        if not raw_query:
            return {
                'status': 'invalid',
                'blocked': True,
                'anti_ssrf_triggered': False,
                'format_valid': False,
                'read_only': True,
                'external_network_calls': 0,
                'full_text_status': 'unverified',
                'support_status': 'unverified',
                'epistemic_notice': '仅执行只读格式校验与本地/离线登记核对，未联网抓取亦未读取全文，不能证明该文献支持当前主张。',
                'message': 'identifier 不能为空，请提供 DOI、arXiv 编号或本地参考文献 ID。',
            }

        local_ref = _lookup_local_reference(doc, raw_query)
        effective_identifier = raw_query
        effective_provider = provider
        if local_ref is not None:
            if local_ref.get('doi'):
                effective_identifier = str(local_ref['doi']).strip()
                if str(provider or 'auto').strip().lower() == 'auto':
                    effective_provider = 'crossref'
            elif local_ref.get('arxiv_id'):
                effective_identifier = str(local_ref['arxiv_id']).strip()
                if str(provider or 'auto').strip().lower() == 'auto':
                    effective_provider = 'arxiv'
            if not expected_title and local_ref.get('title'):
                expected_title = str(local_ref['title'])
            if expected_year is None and local_ref.get('year') is not None:
                try:
                    expected_year = int(local_ref['year'])
                except (TypeError, ValueError):
                    pass

        # If caller queried a local reference ID that has neither DOI nor arXiv ID attached
        if local_ref is not None and not local_ref.get('doi') and not local_ref.get('arxiv_id'):
            return {
                'status': 'local_registry_only',
                'blocked': False,
                'anti_ssrf_triggered': False,
                'format_valid': False,
                'read_only': True,
                'external_network_calls': 0,
                'local_registry_match': {
                    'id': local_ref.get('id'),
                    'title': local_ref.get('title'),
                    'paragraph_id': local_ref.get('paragraph_id'),
                    'doi': None,
                    'arxiv_id': None,
                },
                'connector_descriptor': None,
                'full_text_status': 'unverified',
                'support_status': 'unverified',
                'epistemic_notice': '仅检索本地参考文献登记表；该条目未附带 DOI 或 arXiv 编号，无法构建外部元数据连接器端点，亦未读取全文。',
                'message': f"本地参考文献 {local_ref.get('id')} 缺少 DOI 或 arXiv 编号。",
            }

        probe = run_connector_sandbox({
            'provider': effective_provider,
            'identifier': effective_identifier,
            'expected_title': expected_title,
            'expected_year': expected_year,
            'expected_first_author': expected_first_author,
        })

        resolved_provider = probe['provider']
        norm_id = probe['normalized_identifier']

        if probe['blocked']:
            return {
                'status': 'invalid',
                'provider': resolved_provider,
                'identifier': raw_query,
                'normalized_identifier': None,
                'blocked': True,
                'anti_ssrf_triggered': probe['anti_ssrf_triggered'],
                'format_valid': False,
                'read_only': True,
                'external_network_calls': 0,
                'local_registry_match': local_ref,
                'connector_descriptor': None,
                'mismatched_fields': [],
                'full_text_status': 'unverified',
                'support_status': 'unverified',
                'epistemic_notice': probe['epistemic_notice'],
                'message': probe['message'],
            }

        endpoint_url = (
            ARXIV_BASE + quote(str(norm_id), safe='')
            if resolved_provider == 'arxiv'
            else CROSSREF_BASE + quote(str(norm_id), safe='')
        )
        connector_descriptor = {
            'connector': 'AcademicCitationConnector',
            'asset_path': 'demo/ecosystem/academic-citation-connector/academic_citation_connector.py',
            'provider': resolved_provider,
            'method': 'verify_arxiv' if resolved_provider == 'arxiv' else 'verify_doi',
            'normalized_identifier': norm_id,
            'endpoint_url': endpoint_url,
            'live_network_executed': False,
            'requires_explicit_network_opt_in': True,
        }

        # Distinguish valid offline format (not in bundled local cache) from external 404
        effective_status = 'format_valid_offline' if probe['status'] == 'not_found' else probe['status']
        effective_message = (
            f"标识符格式通过 {resolved_provider} 防 SSRF 校验（{norm_id}），当前处于离线只读模式未联网查询外部登记库；"
            "已生成显式 AcademicCitationConnector 连接描述供人工授权后核验。"
            if effective_status == 'format_valid_offline'
            else probe['message']
        )

        return {
            'status': effective_status,
            'provider': resolved_provider,
            'identifier': raw_query,
            'normalized_identifier': norm_id,
            'blocked': False,
            'anti_ssrf_triggered': False,
            'format_valid': True,
            'read_only': True,
            'external_network_calls': 0,
            'local_registry_match': (
                {
                    'id': local_ref.get('id'),
                    'title': local_ref.get('title'),
                    'paragraph_id': local_ref.get('paragraph_id'),
                    'doi': local_ref.get('doi'),
                    'arxiv_id': local_ref.get('arxiv_id'),
                }
                if local_ref is not None
                else None
            ),
            'metadata': probe['metadata'],
            'metadata_hash': probe['metadata_hash'],
            'compared_fields': probe['compared_fields'],
            'mismatched_fields': probe['mismatched_fields'],
            'connector_descriptor': connector_descriptor,
            'full_text_status': 'unverified',
            'support_status': 'unverified',
            'epistemic_notice': '仅执行只读格式校验与本地/离线登记核对，未联网抓取亦未读取全文，不能证明该文献支持当前主张。',
            'message': effective_message,
        }

    card = ToolCard(
        id='verify_citation_metadata',
        name='verify_citation_metadata',
        description=(
            '只读离线引文元数据核查工具：基于 AcademicCitationConnector 执行 DOI / arXiv 防 SSRF 格式规范化、'
            '检索本稿参考文献登记与离线缓存比对（标题/年份/作者），并输出显式 Crossref/arXiv 连接器描述；'
            '绝不隐式外发网络请求，亦不代表全文支持。'
        ),
        input_params={
            'type': 'object',
            'properties': {
                'identifier': {
                    'type': 'string',
                    'description': 'DOI（如 10.18653/v1/2021.naacl-main.365）、arXiv 编号（如 2403.00241v1）或本稿参考文献 ID（如 R1）',
                },
                'provider': {
                    'type': 'string',
                    'enum': ['auto', 'crossref', 'arxiv'],
                    'description': '文献提供方，默认 auto 自动识别',
                    'default': 'auto',
                },
                'expected_title': {'type': 'string', 'description': '可选：期望论文标题'},
                'expected_year': {'type': 'integer', 'description': '可选：期望出版年份'},
                'expected_first_author': {'type': 'string', 'description': '可选：期望第一作者姓名'},
            },
            'required': ['identifier'],
        },
    )
    return LocalFunction(card=card, func=verify_citation_metadata)
