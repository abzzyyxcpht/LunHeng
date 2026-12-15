# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng Flagship V7 — Cross-Paper Full-Text Evidence Verification Engine.

Moves beyond metadata-only DOI/arXiv checks into full-text, study-condition-aware,
legally bounded, SSRF-safe, prompt-injection-isolated cross-paper evidence verification:

1. 5-Tier Legal Access & Provenance Classification:
   - `open_fulltext`: PMC OA JATS XML / arXiv open full-text HTML/source.
   - `user_authorized_fulltext`: user-imported local corpus (JSON/MD/TXT/TeX/PDF/ZIP),
     including direct indexing of bundled CC BY 4.0 real arXiv sources in
     `demo/prototype/data/real_sources/`.
   - `abstract_only`: abstract text only (explicitly capped; never promoted to
     `directly_supported` without full-text verification).
   - `metadata_only`: bibliographic metadata only (MUST return `unverifiable`).
   - `restricted_access`: paywalled / non-OA / access denied (NEVER bypass paywalls;
     MUST return `unverifiable` with transparent reason).

2. Rate-Limited, SHA-256 Cached, SSRF-Safe Full-Text Retriever:
   - SQLite WAL cache (`demo/.local/cross_paper_cache.sqlite3`, configurable).
   - Strict HTTPS-only host allowlist rejecting private IPs, loopback, link-local
     (`169.254.169.254`), `file://`, and non-allowlisted domains before transport.
   - Per-host rate limiter (`min_interval_s`) and offline-by-default `allow_network=False`.
   - Every external/retrieved snippet is scanned by `prototype.security_audit.scan_prompt_injection`
     and wrapped as passive untrusted evidence via `sanitized_untrusted_wrapper` / `wrap_untrusted_text`.

3. Citation Claim Extraction & 5-Level Support Verification:
   - Inline citations (`[1]`, `[R1]`, `(Author et al., 2021)`, `\\cite{...}`) linked to
     `document['references']` and full-text passages.
   - Structured Study Condition & Scope Matching across `study_population`, `sample_size`,
     `experimental_condition`, `methodology`, `endpoint`, `time_range`, `data_source`,
     and `scope_boundary`, detecting scope over-generalization with exact notice:
     `"原文证据仅支持特定研究条件，当前表述可能存在适用范围扩大。"`
   - Exact 5 support verdicts: `directly_supported`, `partially_supported`,
     `contextually_supported`, `contradicted`, `unverifiable`.

4. Multi-Paper Disagreement Preservation & Independent Source Deduplication:
   - Preserves supporting, contradicting, and conditional sources plus condition differences
     side-by-side without collapsing disagreements into a single paper.
   - Clusters derivative / non-independent papers sharing overlapping author teams AND
     shared dataset/cohort/trial/repo identifiers (`same_team_same_dataset`), reporting
     `raw_citation_count` vs `estimated_independent_source_count`.

5. Cross-Paper Benchmark Suite (`run_cross_paper_benchmark`):
   - Evaluates 12 frozen human-annotated cases (`demo/evidence/benchmark/v7_cross_paper_cases.json`)
     with real measured metrics (zero hardcoded scores, zero external API keys, 0 network calls).
"""
from __future__ import annotations

from collections import defaultdict
import copy
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import ipaddress
import json
import math
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time
from typing import Any, Callable
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

from . import security_audit as _security_audit
from .connector_probe import (
    ARXIV_BASE,
    CROSSREF_BASE,
    AcademicCitationConnector,
    normalize_arxiv_id,
    normalize_doi,
)
from .ingest import ingest_document
from .security_audit import sanitized_untrusted_wrapper, scan_prompt_injection

SCHEMA = 'lunheng.cross-paper-evidence.v7'
BENCHMARK_SCHEMA = 'lunheng.cross-paper-benchmark.v7'
CASES_SCHEMA = 'lunheng.cross-paper-cases.v7'

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_CACHE_DB_PATH = DEMO_ROOT / '.local' / 'cross_paper_cache.sqlite3'
DEFAULT_BENCHMARK_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v7_cross_paper_cases.json'
REAL_SOURCES_DIR = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'

SCOPE_OVERGENERALIZATION_NOTICE = '原文证据仅支持特定研究条件，当前表述可能存在适用范围扩大。'

ACCESS_TIERS: tuple[str, ...] = (
    'open_fulltext',
    'user_authorized_fulltext',
    'abstract_only',
    'metadata_only',
    'restricted_access',
)

SUPPORT_VERDICTS: tuple[str, ...] = (
    'directly_supported',
    'partially_supported',
    'contextually_supported',
    'contradicted',
    'unverifiable',
)

ALLOWED_FETCH_HOSTS: frozenset[str] = frozenset({
    'eutils.ncbi.nlm.nih.gov',
    'www.ncbi.nlm.nih.gov',
    'pmc.ncbi.nlm.nih.gov',
    'export.arxiv.org',
    'arxiv.org',
    'api.crossref.org',
    'api.semanticscholar.org',
})

PMC_EFETCH_BASE = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&retmode=xml&id='
ARXIV_HTML_BASE = 'https://arxiv.org/html/'

MAX_FETCH_BYTES = 4 * 1024 * 1024
DEFAULT_FETCH_TIMEOUT_S = 8.0
DEFAULT_HOST_MIN_INTERVAL_S = 0.35

_PMC_RE = re.compile(r'^(?:pmc\s*[:/]?\s*)?(?:pmc)?(\d{4,12})$', re.I)
_CTRL_OR_WS_RE = re.compile(r'[\x00-\x1f\x7f\r\n]')
_BUNDLED_REAL_SOURCES_MEMCACHE: dict[str, dict[str, Any]] = {}


class SSRFBlockedError(ValueError):
    """Raised when an external URL violates the strict HTTPS / anti-SSRF host allowlist."""


# ---------------------------------------------------------------------------
# Untrusted Evidence Wrapping (reuses prototype.security_audit)
# ---------------------------------------------------------------------------
def wrap_untrusted_text(
    text: str,
    *,
    source_id: str | None = None,
    scan_result: dict[str, Any] | None = None,
) -> str:
    """Wrap untrusted external paper text using prototype.security_audit's delimiter wrapper.

    NEVER mutates `text`. Reuses `wrap_untrusted_text` if exported by `security_audit`,
    otherwise delegates directly to `sanitized_untrusted_wrapper`.
    """
    upstream = getattr(_security_audit, 'wrap_untrusted_text', None)
    if callable(upstream):
        try:
            return upstream(text, paragraph_id=source_id, scan_result=scan_result)
        except TypeError:
            return upstream(text)
    return sanitized_untrusted_wrapper(
        text,
        paragraph_id=source_id,
        scan_result=scan_result,
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def normalize_pmc_id(value: str) -> str:
    """Strictly validate and normalize a PubMed Central identifier (e.g. PMC7654321)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('PMC ID 为空或长度不合法')
    raw = value.strip()
    if raw.lower().startswith(('http://', 'https://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower()
        if host not in ('pmc.ncbi.nlm.nih.gov', 'www.ncbi.nlm.nih.gov') or parsed.query or parsed.fragment:
            raise SSRFBlockedError('PMC URL 仅允许 pmc.ncbi.nlm.nih.gov / www.ncbi.nlm.nih.gov 且不得含查询参数')
        m_url = re.search(r'PMC(\d{4,12})', parsed.path, re.I)
        if not m_url:
            raise ValueError('PMC URL 路径中未找到有效 PMC 编号')
        return f'PMC{m_url.group(1)}'
    m = _PMC_RE.fullmatch(raw)
    if not m:
        raise ValueError(f'PMC ID 格式不合法：{value!r}')
    return f'PMC{m.group(1)}'


def _safe_norm_doi(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return normalize_doi(value.strip())
    except ValueError:
        return None


def _safe_norm_arxiv(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return normalize_arxiv_id(value.strip())
    except ValueError:
        return None


def _strip_arxiv_version(arxiv_id: str | None) -> str | None:
    if not arxiv_id:
        return None
    return re.sub(r'v\d+$', '', arxiv_id.strip().lower())


def _safe_norm_pmc(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return normalize_pmc_id(value.strip())
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Anti-SSRF Strict URL Guard
# ---------------------------------------------------------------------------
def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_external_url(url: str, *, resolve_dns: bool = False) -> dict[str, Any]:
    """Validate an external URL against strict HTTPS-only & anti-SSRF host allowlist rules.

    Rejects:
    - Non-HTTPS schemes (`http://`, `file://`, `ftp://`, `gopher://`, `dict://`, `data:`, etc.)
    - Embedded credentials (`user:pass@host`) or control/CRLF characters
    - IP literals (especially loopback, private RFC1918, `169.254.169.254` IMDS, IPv6 `::1`)
    - `localhost`, `*.local`, `*.internal`
    - Any host not in `ALLOWED_FETCH_HOSTS`
    - Non-443 ports
    """
    raw = str(url or '').strip()
    if not raw or len(raw) > 2048:
        return {'allowed': False, 'blocked': True, 'url': raw, 'host': '', 'scheme': '', 'reason': 'URL 为空或超过长度上限'}
    if _CTRL_OR_WS_RE.search(raw):
        return {'allowed': False, 'blocked': True, 'url': raw, 'host': '', 'scheme': '', 'reason': 'URL 包含非法控制字符或换行符'}

    parsed = urlsplit(raw)
    scheme = (parsed.scheme or '').lower()
    host = (parsed.hostname or '').lower().rstrip('.')

    if scheme != 'https':
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': f'拒绝非 HTTPS 协议（{scheme or "empty"}://），防止 file:// 或明文内网探测',
        }
    if parsed.username or parsed.password:
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': '拒绝含内嵌认证信息（@）的 URL，防止主机名混淆绕过',
        }
    if not host:
        return {'allowed': False, 'blocked': True, 'url': raw, 'host': '', 'scheme': scheme, 'reason': 'URL 缺少主机名'}

    try:
        port = parsed.port
    except ValueError:
        return {'allowed': False, 'blocked': True, 'url': raw, 'host': host, 'scheme': scheme, 'reason': 'URL 端口号非法'}
    if port is not None and port != 443:
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': f'仅允许标准 HTTPS 443 端口，拒绝端口 {port}',
        }

    if host in ('localhost', 'ip6-localhost', 'ip6-loopback') or host.endswith(('.localhost', '.local', '.internal')):
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': f'拒绝本机/内网保留主机名：{host}',
        }

    # Check direct IP literal (IPv4 or IPv6)
    try:
        ip_obj = ipaddress.ip_address(host.strip('[]'))
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': (
                f'拒绝私网/回环/元数据 IP 地址（{ip_obj}）'
                if _is_disallowed_ip(ip_obj)
                else f'拒绝直接 IP 访问（{ip_obj}），仅允许白名单学术域名'
            ),
        }

    if host not in ALLOWED_FETCH_HOSTS:
        return {
            'allowed': False,
            'blocked': True,
            'url': raw,
            'host': host,
            'scheme': scheme,
            'reason': f'主机 {host} 不在合法开放获取学术白名单中',
        }

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0]
                resolved_ip = ipaddress.ip_address(addr.split('%')[0])
                if _is_disallowed_ip(resolved_ip):
                    return {
                        'allowed': False,
                        'blocked': True,
                        'url': raw,
                        'host': host,
                        'scheme': scheme,
                        'reason': f'DNS 解析指向非公网地址（{resolved_ip}），触发 DNS Rebinding 防护',
                    }
        except OSError as exc:
            return {
                'allowed': False,
                'blocked': True,
                'url': raw,
                'host': host,
                'scheme': scheme,
                'reason': f'DNS 解析失败，拒绝连接：{exc}',
            }

    return {'allowed': True, 'blocked': False, 'url': raw, 'host': host, 'scheme': scheme, 'reason': 'ok'}


def assert_safe_fetch_url(url: str, *, resolve_dns: bool = False) -> str:
    """Assert `url` passes anti-SSRF allowlist validation or raise `SSRFBlockedError`."""
    check = validate_external_url(url, resolve_dns=resolve_dns)
    if not check['allowed']:
        raise SSRFBlockedError(check['reason'])
    return check['url']


# ---------------------------------------------------------------------------
# 5-Tier Legal Access & Provenance Classification
# ---------------------------------------------------------------------------
_RESTRICTED_MARKERS = frozenset({
    'restricted_access',
    'restricted',
    'paywalled',
    'paywall',
    'closed',
    'closed_access',
    'subscription',
    'subscription_only',
    'access_denied',
    'denied',
    'embargoed',
})

_OPEN_ORIGINS = frozenset({
    'pmc_oa',
    'pmc_xml',
    'ncbi_pmc',
    'arxiv_html',
    'arxiv_eprint',
    'arxiv_open',
    'open_access_api',
    'open_fulltext',
})


def classify_access_tier(source_record: dict[str, Any] | None) -> dict[str, Any]:
    """Classify a target cited paper into one of the exact 5 legal access & provenance tiers."""
    rec = source_record if isinstance(source_record, dict) else {}
    explicit_tier = str(rec.get('access_tier') or '').strip().lower()
    access_status = str(rec.get('access_status') or '').strip().lower()
    origin = str(rec.get('source_origin') or rec.get('origin') or '').strip().lower()
    http_status = rec.get('http_status')
    paywalled = bool(rec.get('paywalled')) or (rec.get('is_oa') is False and not rec.get('user_authorized'))
    sections = _normalize_sections(rec)
    abstract = str(rec.get('abstract') or '').strip()

    # Determine exact tier
    if (
        explicit_tier == 'restricted_access'
        or access_status in _RESTRICTED_MARKERS
        or (isinstance(http_status, int) and http_status in (401, 402, 403, 451))
        or (paywalled and not sections and not abstract)
    ):
        tier = 'restricted_access'
    elif sections:
        if explicit_tier == 'open_fulltext' or origin in _OPEN_ORIGINS:
            tier = 'open_fulltext'
        elif explicit_tier == 'user_authorized_fulltext':
            tier = 'user_authorized_fulltext'
        else:
            source_url = str(rec.get('source_url') or '').lower()
            if any(h in source_url for h in ('eutils.ncbi.nlm.nih.gov', 'pmc.ncbi.nlm.nih.gov', 'arxiv.org/html/')):
                tier = 'open_fulltext'
            else:
                tier = 'user_authorized_fulltext'
    elif abstract or explicit_tier == 'abstract_only':
        tier = 'abstract_only'
    else:
        tier = 'metadata_only'

    tier_meta = {
        'open_fulltext': {
            'can_verify_fulltext': True,
            'can_verify_abstract': True,
            'verdict_cap': None,
            'legal_basis': '开放获取全文（PMC OA XML / arXiv 公开全文），已留存版本与 SHA-256 校验值。',
        },
        'user_authorized_fulltext': {
            'can_verify_fulltext': True,
            'can_verify_abstract': True,
            'verdict_cap': None,
            'legal_basis': '用户合法授权导入的本地全文语料或内置 CC BY 4.0 真实开放论文副本。',
        },
        'abstract_only': {
            'can_verify_fulltext': False,
            'can_verify_abstract': True,
            'verdict_cap': 'partially_supported',
            'legal_basis': '仅获取到论文摘要（abstract_only），未读取方法/表格/局限性正文，最高仅可判定为部分支持并附全文受限提示。',
        },
        'metadata_only': {
            'can_verify_fulltext': False,
            'can_verify_abstract': False,
            'verdict_cap': 'unverifiable',
            'legal_basis': '仅获取到题录元数据（metadata_only），未获取全文或摘要，严禁宣称全文核验，一律返回 unverifiable。',
        },
        'restricted_access': {
            'can_verify_fulltext': False,
            'can_verify_abstract': False,
            'verdict_cap': 'unverifiable',
            'legal_basis': '目标文献受版权付费墙或访问权限限制（restricted_access），系统严格遵守合法访问边界，绝不绕过付费墙，一律返回 unverifiable。',
        },
    }[tier]

    return {
        'access_tier': tier,
        'can_verify_fulltext': tier_meta['can_verify_fulltext'],
        'can_verify_abstract': tier_meta['can_verify_abstract'],
        'verdict_cap': tier_meta['verdict_cap'],
        'legal_basis': tier_meta['legal_basis'],
        'license': str(rec.get('license') or _default_license_for_tier(tier)),
        'version_id': str(rec.get('version_id') or rec.get('version') or 'v1'),
        'source_url': str(rec.get('source_url') or ''),
    }


def _default_license_for_tier(tier: str) -> str:
    return {
        'open_fulltext': 'Open Access (PMC / arXiv)',
        'user_authorized_fulltext': 'User-Authorized Local Copy',
        'abstract_only': 'Public Abstract Only',
        'metadata_only': 'Bibliographic Metadata Only',
        'restricted_access': 'Restricted / Paywalled (No Bypass)',
    }.get(tier, 'Unknown')


def _normalize_sections(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize `sections` or `full_text` or `paragraphs` into structured verbatim chunks."""
    out: list[dict[str, Any]] = []
    raw_sections = record.get('sections')
    if isinstance(raw_sections, list):
        for idx, sec in enumerate(raw_sections, 1):
            if isinstance(sec, str) and sec.strip():
                text = sec.strip()
                out.append({
                    'section_id': f'S{idx}',
                    'heading': f'Section {idx}',
                    'page_or_para': f'P{idx}',
                    'text': text,
                    'sha256': _sha256_text(text),
                })
            elif isinstance(sec, dict):
                text = str(sec.get('text') or sec.get('content') or '').strip()
                if not text:
                    continue
                heading = str(sec.get('heading') or sec.get('section') or sec.get('title') or f'Section {idx}').strip()
                page_or_para = str(
                    sec.get('page_or_para')
                    or sec.get('source_page_or_para')
                    or sec.get('paragraph_id')
                    or sec.get('id')
                    or f'P{idx}'
                ).strip()
                sec_id = str(sec.get('section_id') or sec.get('id') or f'S{idx}').strip()
                out.append({
                    'section_id': sec_id,
                    'heading': heading,
                    'page_or_para': page_or_para,
                    'text': text,
                    'sha256': str(sec.get('sha256') or _sha256_text(text)),
                })
    if out:
        return out

    # Support LunHeng ingested document shape {'manuscript': {'paragraphs': [...]}}
    paragraphs = None
    if isinstance(record.get('manuscript'), dict) and isinstance(record['manuscript'].get('paragraphs'), list):
        paragraphs = record['manuscript']['paragraphs']
    elif isinstance(record.get('paragraphs'), list):
        paragraphs = record['paragraphs']

    if paragraphs:
        current_heading = 'Body'
        for idx, para in enumerate(paragraphs, 1):
            if isinstance(para, str) and para.strip():
                t = para.strip()
                out.append({
                    'section_id': f'P{idx}',
                    'heading': current_heading,
                    'page_or_para': f'P{idx}',
                    'text': t,
                    'sha256': _sha256_text(t),
                })
            elif isinstance(para, dict):
                kind = str(para.get('kind') or 'prose').lower()
                t = str(para.get('text') or '').strip()
                if not t:
                    continue
                if kind == 'heading':
                    current_heading = t[:120]
                    continue
                if kind == 'reference':
                    continue
                pid = str(para.get('id') or f'P{idx}')
                out.append({
                    'section_id': pid,
                    'heading': str(para.get('section') or current_heading),
                    'page_or_para': pid,
                    'text': t,
                    'sha256': _sha256_text(t),
                })
        if out:
            return out

    full_text = record.get('full_text')
    if isinstance(full_text, str) and full_text.strip():
        chunks = [c.strip() for c in re.split(r'\n\s*\n+', full_text.strip()) if c.strip()]
        for idx, chunk in enumerate(chunks, 1):
            out.append({
                'section_id': f'P{idx}',
                'heading': 'Full Text',
                'page_or_para': f'P{idx}',
                'text': chunk,
                'sha256': _sha256_text(chunk),
            })
    return out


# ---------------------------------------------------------------------------
# Dataset / Cohort / Trial / Repo Tag Extraction (for Deduplication & Scope)
# ---------------------------------------------------------------------------
_TRIAL_ID_RE = re.compile(r'\b(?:NCT\d{6,10}|ISRCTN\d{6,10}|ChiCTR[A-Z0-9-]{6,20}|EUCTR[\d-]+)\b', re.I)
_REPO_URL_RE = re.compile(
    r'(?:https?://)?(?:github\.com|gitlab\.com|huggingface\.co)/(?:datasets/)?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)',
    re.I,
)
_KNOWN_DATASETS_RE = re.compile(
    r'\b(QASPER|CASIMIR|SciFact|S2ORC|OpenReview|CORD-19|FEVER|MIMIC-III|MIMIC-IV|UK\s+Biobank|'
    r'ImageNet|PubMedQA|BioASQ|NLPeer|ARIES|MARG|ACL\s+Anthology|MedBench)\b',
    re.I,
)
_NAMED_COHORT_RE = re.compile(
    r'\b([A-Z][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+)\b'
    r'(?=\s+(?:dataset|corpus|cohort|registry|benchmark|trial|biobank|database|study|split|数据集|队列|试验))|'
    r'(?:dataset|corpus|cohort|registry|benchmark|trial|biobank)\s*[:：]?\s*([A-Z][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+)',
    re.I,
)


def extract_dataset_tags(record: dict[str, Any]) -> list[str]:
    """Extract normalized dataset, cohort, clinical trial, and repository identifiers."""
    tags: set[str] = set()

    def _add_tag(val: str) -> None:
        cleaned = re.sub(r'\s+', ' ', val.strip()).strip('.,;:)()[]{}').lower()
        if len(cleaned) >= 3:
            tags.add(cleaned)

    for key in ('dataset_tags', 'datasets', 'cohorts', 'trial_ids', 'repo_urls'):
        vals = record.get(key)
        if isinstance(vals, list):
            for v in vals:
                if isinstance(v, str) and v.strip():
                    _add_tag(v)
        elif isinstance(vals, str) and vals.strip():
            _add_tag(vals)

    for key in ('dataset', 'cohort', 'cohort_id', 'trial_id', 'repo_url', 'repository'):
        v = record.get(key)
        if isinstance(v, str) and v.strip():
            _add_tag(v)

    text_parts = [
        str(record.get('title') or ''),
        str(record.get('abstract') or ''),
    ]
    for sec in _normalize_sections(record)[:40]:
        text_parts.append(sec['text'])
    blob = '\n'.join(text_parts)

    for m in _TRIAL_ID_RE.finditer(blob):
        _add_tag(m.group(0))
    for m in _REPO_URL_RE.finditer(blob):
        _add_tag(m.group(0).replace('https://', '').replace('http://', ''))
    for m in _KNOWN_DATASETS_RE.finditer(blob):
        _add_tag(m.group(1))
    for m in _NAMED_COHORT_RE.finditer(blob):
        tok = m.group(1) or m.group(2)
        if tok:
            _add_tag(tok)

    return sorted(tags)


def build_source_key(record: dict[str, Any]) -> str:
    """Build a deterministic canonical source_key for caching and cross-referencing."""
    explicit = str(record.get('source_key') or '').strip()
    if explicit:
        return explicit
    doi = _safe_norm_doi(record.get('doi'))
    if doi:
        return f'doi:{doi}'
    arxiv_id = _safe_norm_arxiv(record.get('arxiv_id') or record.get('arxiv'))
    if arxiv_id:
        return f'arxiv:{arxiv_id}'
    pmc_id = _safe_norm_pmc(record.get('pmc_id') or record.get('pmcid'))
    if pmc_id:
        return f'pmc:{pmc_id}'
    paper_id = str(record.get('paper_id') or record.get('id') or '').strip()
    if paper_id:
        return f'local:{paper_id.lower()}'
    title = str(record.get('title') or '').strip()
    if title:
        return f'title:{_sha256_text(title.casefold())[:16]}'
    return f'anon:{_sha256_canonical(record)[:16]}'


def normalize_source_record(record: dict[str, Any]) -> dict[str, Any]:
    """Normalize any local/cached/fetched paper record into the V7 canonical provenance schema."""
    rec = dict(record) if isinstance(record, dict) else {}
    sections = _normalize_sections(rec)
    abstract = str(rec.get('abstract') or '').strip()
    doi = _safe_norm_doi(rec.get('doi'))
    arxiv_id = _safe_norm_arxiv(rec.get('arxiv_id') or rec.get('arxiv'))
    pmc_id = _safe_norm_pmc(rec.get('pmc_id') or rec.get('pmcid'))
    source_key = build_source_key({**rec, 'doi': doi, 'arxiv_id': arxiv_id, 'pmc_id': pmc_id})

    tier_info = classify_access_tier({**rec, 'sections': sections, 'abstract': abstract})
    authors_raw = rec.get('authors') or []
    if isinstance(authors_raw, str):
        authors = [a.strip() for a in re.split(r'[;；,，]|\band\b', authors_raw) if a.strip()]
    elif isinstance(authors_raw, list):
        authors = [str(a).strip() for a in authors_raw if str(a).strip()]
    else:
        authors = []

    year_val = rec.get('year')
    year: int | None = None
    if isinstance(year_val, int) and not isinstance(year_val, bool):
        year = year_val
    elif isinstance(year_val, str) and year_val.strip().isdigit():
        year = int(year_val.strip())
    elif arxiv_id and re.match(r'^(\d{2})\d{2}\.', arxiv_id):
        yy = int(arxiv_id[:2])
        year = 2000 + yy if yy < 90 else 1900 + yy

    title = str(rec.get('title') or (rec.get('manuscript') or {}).get('title') or '').strip()
    dataset_tags = extract_dataset_tags({**rec, 'title': title, 'abstract': abstract, 'sections': sections})

    content_sha256 = str(rec.get('content_sha256') or '').strip()
    if not content_sha256:
        if sections:
            content_sha256 = _sha256_canonical([{'p': s['page_or_para'], 't': s['text']} for s in sections])
        elif abstract:
            content_sha256 = _sha256_text(abstract)
        else:
            content_sha256 = _sha256_canonical({'title': title, 'authors': authors, 'year': year, 'doi': doi, 'arxiv_id': arxiv_id})

    fetched_at_utc = str(rec.get('fetched_at_utc') or _utc_now())
    source_url = str(rec.get('source_url') or '')
    license_str = str(rec.get('license') or tier_info['license'])
    version_id = str(rec.get('version_id') or rec.get('version') or 'v1')

    # Run passive prompt-injection scan across external source text (NEVER mutates text)
    scan_payload = {
        'title': title,
        'abstract': abstract,
        'paragraphs': [{'id': s['page_or_para'], 'text': s['text']} for s in sections],
    }
    injection_scan = scan_prompt_injection(scan_payload)

    return {
        'schema': SCHEMA,
        'source_key': source_key,
        'source_url': source_url,
        'access_tier': tier_info['access_tier'],
        'legal_basis': tier_info['legal_basis'],
        'verdict_cap': tier_info['verdict_cap'],
        'license': license_str,
        'version_id': version_id,
        'fetched_at_utc': fetched_at_utc,
        'content_sha256': content_sha256,
        'title': title,
        'authors': authors,
        'year': year,
        'doi': doi,
        'arxiv_id': arxiv_id,
        'pmc_id': pmc_id,
        'dataset_tags': dataset_tags,
        'abstract': abstract,
        'sections': sections,
        'provenance': dict(rec.get('provenance') or {}),
        'security_scan': {
            'injection_detected': bool(injection_scan['injection_detected']),
            'risk_level': injection_scan['risk_level'],
            'categories': list(injection_scan['categories']),
            'hit_count': int(injection_scan['hit_count']),
        },
    }


# ---------------------------------------------------------------------------
# SQLite WAL Cache (CrossPaperEvidenceCache)
# ---------------------------------------------------------------------------
class CrossPaperEvidenceCache:
    """SQLite WAL persistent cache storing SHA-256 verified cross-paper full-text & metadata."""

    def __init__(self, db_path: Path | str | None = DEFAULT_CACHE_DB_PATH) -> None:
        self.db_path = Path(db_path) if db_path is not None and str(db_path) != ':memory:' else None
        self._is_memory = self.db_path is None
        self._lock = threading.Lock()
        self._mem_conn: sqlite3.Connection | None = None
        self._closed = False
        if self.db_path is not None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        if self._closed:
            raise sqlite3.ProgrammingError('CrossPaperEvidenceCache is closed')
        if self._is_memory:
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(':memory:', check_same_thread=False)
                self._mem_conn.row_factory = sqlite3.Row
            return self._mem_conn
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL;')
        conn.execute('PRAGMA synchronous=NORMAL;')
        conn.execute('PRAGMA foreign_keys=ON;')
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS cross_paper_sources (
                        source_key TEXT PRIMARY KEY,
                        source_url TEXT NOT NULL,
                        access_tier TEXT NOT NULL,
                        license TEXT NOT NULL,
                        version_id TEXT NOT NULL,
                        fetched_at_utc TEXT NOT NULL,
                        content_sha256 TEXT NOT NULL,
                        title TEXT NOT NULL,
                        authors_json TEXT NOT NULL,
                        year INTEGER,
                        dataset_tags_json TEXT NOT NULL,
                        sections_json TEXT NOT NULL,
                        doi TEXT,
                        arxiv_id TEXT,
                        pmc_id TEXT,
                        abstract TEXT NOT NULL DEFAULT '',
                        provenance_json TEXT NOT NULL DEFAULT '{}'
                    )
                    """
                )
                conn.execute('CREATE INDEX IF NOT EXISTS idx_cp_doi ON cross_paper_sources(doi)')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_cp_arxiv ON cross_paper_sources(arxiv_id)')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_cp_pmc ON cross_paper_sources(pmc_id)')
                conn.commit()
            finally:
                if not self._is_memory:
                    conn.close()

    def close(self) -> None:
        """Close the retained in-memory connection; idempotent for file-backed caches."""
        with self._lock:
            self._closed = True
            conn = self._mem_conn
            self._mem_conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

    def __enter__(self) -> 'CrossPaperEvidenceCache':
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        conn = getattr(self, '_mem_conn', None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def put(self, record: dict[str, Any]) -> dict[str, Any]:
        """Normalize and upsert a cited paper record into SQLite WAL cache."""
        norm = normalize_source_record(record)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO cross_paper_sources (
                        source_key, source_url, access_tier, license, version_id,
                        fetched_at_utc, content_sha256, title, authors_json, year,
                        dataset_tags_json, sections_json, doi, arxiv_id, pmc_id,
                        abstract, provenance_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_key) DO UPDATE SET
                        source_url=excluded.source_url,
                        access_tier=excluded.access_tier,
                        license=excluded.license,
                        version_id=excluded.version_id,
                        fetched_at_utc=excluded.fetched_at_utc,
                        content_sha256=excluded.content_sha256,
                        title=excluded.title,
                        authors_json=excluded.authors_json,
                        year=excluded.year,
                        dataset_tags_json=excluded.dataset_tags_json,
                        sections_json=excluded.sections_json,
                        doi=excluded.doi,
                        arxiv_id=excluded.arxiv_id,
                        pmc_id=excluded.pmc_id,
                        abstract=excluded.abstract,
                        provenance_json=excluded.provenance_json
                    """,
                    (
                        norm['source_key'],
                        norm['source_url'],
                        norm['access_tier'],
                        norm['license'],
                        norm['version_id'],
                        norm['fetched_at_utc'],
                        norm['content_sha256'],
                        norm['title'],
                        json.dumps(norm['authors'], ensure_ascii=False),
                        norm['year'],
                        json.dumps(norm['dataset_tags'], ensure_ascii=False),
                        json.dumps(norm['sections'], ensure_ascii=False),
                        norm['doi'],
                        norm['arxiv_id'],
                        norm['pmc_id'],
                        norm['abstract'],
                        json.dumps(norm['provenance'], ensure_ascii=False),
                    ),
                )
                conn.commit()
            finally:
                if not self._is_memory:
                    conn.close()
        return norm

    def _row_to_record(self, row: sqlite3.Row) -> dict[str, Any]:
        return normalize_source_record({
            'source_key': row['source_key'],
            'source_url': row['source_url'],
            'access_tier': row['access_tier'],
            'license': row['license'],
            'version_id': row['version_id'],
            'fetched_at_utc': row['fetched_at_utc'],
            'content_sha256': row['content_sha256'],
            'title': row['title'],
            'authors': json.loads(row['authors_json'] or '[]'),
            'year': row['year'],
            'dataset_tags': json.loads(row['dataset_tags_json'] or '[]'),
            'sections': json.loads(row['sections_json'] or '[]'),
            'doi': row['doi'],
            'arxiv_id': row['arxiv_id'],
            'pmc_id': row['pmc_id'],
            'abstract': row['abstract'] or '',
            'provenance': json.loads(row['provenance_json'] or '{}'),
        })

    def get(self, source_key: str) -> dict[str, Any] | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    'SELECT * FROM cross_paper_sources WHERE source_key = ?',
                    (source_key,),
                ).fetchone()
                return self._row_to_record(row) if row is not None else None
            finally:
                if not self._is_memory:
                    conn.close()

    def find_by_identifier(
        self,
        *,
        source_key: str | None = None,
        doi: str | None = None,
        arxiv_id: str | None = None,
        pmc_id: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any] | None:
        if source_key:
            hit = self.get(source_key)
            if hit is not None:
                return hit
        ndoi = _safe_norm_doi(doi)
        narxiv = _safe_norm_arxiv(arxiv_id)
        npmc = _safe_norm_pmc(pmc_id)
        with self._lock:
            conn = self._connect()
            try:
                if ndoi:
                    row = conn.execute('SELECT * FROM cross_paper_sources WHERE doi = ? LIMIT 1', (ndoi,)).fetchone()
                    if row is not None:
                        return self._row_to_record(row)
                if narxiv:
                    row = conn.execute('SELECT * FROM cross_paper_sources WHERE arxiv_id = ? LIMIT 1', (narxiv,)).fetchone()
                    if row is not None:
                        return self._row_to_record(row)
                    base = _strip_arxiv_version(narxiv)
                    if base:
                        row = conn.execute(
                            'SELECT * FROM cross_paper_sources WHERE arxiv_id LIKE ? LIMIT 1',
                            (f'{base}%',),
                        ).fetchone()
                        if row is not None:
                            return self._row_to_record(row)
                if npmc:
                    row = conn.execute('SELECT * FROM cross_paper_sources WHERE pmc_id = ? LIMIT 1', (npmc,)).fetchone()
                    if row is not None:
                        return self._row_to_record(row)
                if title and len(title.strip()) >= 8:
                    target = _norm_alnum(title)
                    rows = conn.execute('SELECT * FROM cross_paper_sources').fetchall()
                    for row in rows:
                        if _norm_alnum(row['title']) == target:
                            return self._row_to_record(row)
            finally:
                if not self._is_memory:
                    conn.close()
        return None

    def list_sources(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    'SELECT * FROM cross_paper_sources ORDER BY fetched_at_utc DESC, source_key ASC'
                ).fetchall()
                return [self._row_to_record(r) for r in rows]
            finally:
                if not self._is_memory:
                    conn.close()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                total = conn.execute('SELECT COUNT(*) FROM cross_paper_sources').fetchone()[0]
                tier_rows = conn.execute(
                    'SELECT access_tier, COUNT(*) AS cnt FROM cross_paper_sources GROUP BY access_tier'
                ).fetchall()
                mode = conn.execute('PRAGMA journal_mode;').fetchone()[0]
                return {
                    'db_path': ':memory:' if self._is_memory else str(self.db_path),
                    'journal_mode': str(mode).lower(),
                    'total_cached_sources': int(total),
                    'by_access_tier': {r['access_tier']: int(r['cnt']) for r in tier_rows},
                }
            finally:
                if not self._is_memory:
                    conn.close()


# ---------------------------------------------------------------------------
# Per-Host Rate Limiter & Zero-Redirect Safe HTTP Transport
# ---------------------------------------------------------------------------
class HostRateLimiter:
    """Thread-safe per-host minimum-interval rate limiter."""

    def __init__(
        self,
        min_interval_s: float = DEFAULT_HOST_MIN_INTERVAL_S,
        *,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.min_interval_s = max(0.0, float(min_interval_s))
        self._clock = clock or time.monotonic
        self._sleeper = sleeper or time.sleep
        self._lock = threading.Lock()
        self._last_call: dict[str, float] = {}
        self.host_request_counts: dict[str, int] = defaultdict(int)
        self.waited_seconds_total: float = 0.0

    def acquire(self, host: str) -> float:
        """Wait if necessary to enforce `min_interval_s` for `host`; returns seconds waited."""
        key = host.lower().strip()
        waited = 0.0
        with self._lock:
            now = self._clock()
            prev = self._last_call.get(key)
            if prev is not None and self.min_interval_s > 0:
                remaining = self.min_interval_s - (now - prev)
                if remaining > 0:
                    self._sleeper(remaining)
                    waited = remaining
                    now = self._clock()
            self._last_call[key] = now
            self.host_request_counts[key] += 1
            self.waited_seconds_total += waited
        return waited


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_https_transport(url: str, timeout: float, accept: str = 'application/xml') -> dict[str, Any]:
    """Bounded, zero-redirect HTTPS stdlib transport (only called after SSRF allowlist pass)."""
    assert_safe_fetch_url(url, resolve_dns=True)
    req = Request(
        url,
        headers={
            'Accept': accept,
            'User-Agent': 'LunHeng-CrossPaperVerifier/7.0 (openJiuwen; legal OA only)',
        },
    )
    try:
        with build_opener(_NoRedirect()).open(req, timeout=timeout) as resp:
            data = resp.read(MAX_FETCH_BYTES + 1)
            if len(data) > MAX_FETCH_BYTES:
                raise ValueError('外部开放获取全文响应超过 4 MiB 安全上限')
            return {'status': int(resp.status), 'body': data}
    except HTTPError as exc:
        return {'status': int(exc.code), 'body': b''}


# ---------------------------------------------------------------------------
# Parsers for PMC JATS XML, arXiv HTML, and Local User-Authorized Files
# ---------------------------------------------------------------------------
def _xml_text_clean(elem: ET.Element | None) -> str:
    if elem is None:
        return ''
    return ' '.join(''.join(elem.itertext()).split()).strip()


def parse_pmc_jats_xml(xml_body: str | bytes, *, pmc_id: str, source_url: str = '') -> dict[str, Any]:
    """Parse PubMed Central OA JATS/NLM XML into a normalized `open_fulltext` source record."""
    xml_text = xml_body.decode('utf-8', 'replace') if isinstance(xml_body, (bytes, bytearray)) else str(xml_body)
    root = ET.fromstring(xml_text)

    # Detect PMC embargo / non-OA error payloads cleanly without scraping
    err_el = root.find('.//error')
    if err_el is not None:
        return normalize_source_record({
            'source_key': f'pmc:{pmc_id}',
            'pmc_id': pmc_id,
            'source_url': source_url,
            'access_tier': 'restricted_access',
            'paywalled': True,
            'license': 'Restricted / Non-OA PMC Record',
            'provenance': {'origin': 'pmc_oa', 'pmc_error': _xml_text_clean(err_el)},
        })

    title = _xml_text_clean(root.find('.//article-title'))
    authors: list[str] = []
    for contrib in root.findall('.//contrib[@contrib-type="author"]'):
        surname = _xml_text_clean(contrib.find('.//surname'))
        given = _xml_text_clean(contrib.find('.//given-names'))
        name = ' '.join(p for p in (given, surname) if p).strip() or _xml_text_clean(contrib.find('.//collab'))
        if name:
            authors.append(name)

    year: int | None = None
    for y_el in root.findall('.//pub-date/year'):
        ytxt = _xml_text_clean(y_el)
        if ytxt.isdigit() and len(ytxt) == 4:
            year = int(ytxt)
            break

    doi = None
    for aid in root.findall('.//article-id'):
        if (aid.attrib.get('pub-id-type') or '').lower() == 'doi':
            doi = _safe_norm_doi(_xml_text_clean(aid))
            break

    lic_el = root.find('.//license')
    license_text = _xml_text_clean(lic_el) or 'PMC Open Access'
    if len(license_text) > 120:
        license_text = license_text[:117] + '...'

    abstract_parts = [_xml_text_clean(p) for p in root.findall('.//abstract//p') if _xml_text_clean(p)]
    if not abstract_parts:
        abs_raw = _xml_text_clean(root.find('.//abstract'))
        if abs_raw:
            abstract_parts = [abs_raw]
    abstract = ' '.join(abstract_parts).strip()

    sections: list[dict[str, Any]] = []
    if abstract:
        sections.append({
            'section_id': 'ABS',
            'heading': 'Abstract',
            'page_or_para': 'Abstract-P1',
            'text': abstract,
            'sha256': _sha256_text(abstract),
        })

    body = root.find('.//body')
    para_counter = 0
    if body is not None:
        secs = body.findall('.//sec')
        if secs:
            for s_idx, sec in enumerate(secs, 1):
                heading = _xml_text_clean(sec.find('title')) or f'Section {s_idx}'
                for p in sec.findall('p'):
                    txt = _xml_text_clean(p)
                    if not txt:
                        continue
                    para_counter += 1
                    sections.append({
                        'section_id': f'SEC{s_idx}-P{para_counter}',
                        'heading': heading,
                        'page_or_para': f'{heading}:P{para_counter}',
                        'text': txt,
                        'sha256': _sha256_text(txt),
                    })
        else:
            for p in body.findall('.//p'):
                txt = _xml_text_clean(p)
                if not txt:
                    continue
                para_counter += 1
                sections.append({
                    'section_id': f'BODY-P{para_counter}',
                    'heading': 'Body',
                    'page_or_para': f'Body:P{para_counter}',
                    'text': txt,
                    'sha256': _sha256_text(txt),
                })

    has_body = para_counter > 0
    tier = 'open_fulltext' if has_body else ('abstract_only' if abstract else 'metadata_only')
    return normalize_source_record({
        'source_key': f'pmc:{pmc_id}',
        'source_url': source_url or (PMC_EFETCH_BASE + quote(pmc_id, safe='')),
        'access_tier': tier,
        'source_origin': 'pmc_oa',
        'license': license_text,
        'version_id': 'pmc-jats-xml',
        'fetched_at_utc': _utc_now(),
        'content_sha256': _sha256_text(xml_text),
        'title': title,
        'authors': authors,
        'year': year,
        'doi': doi,
        'pmc_id': pmc_id,
        'abstract': abstract,
        'sections': sections if has_body else [],
        'provenance': {'origin': 'pmc_oa', 'parser': 'jats_xml'},
    })


class _ArxivHTMLSectionParser(HTMLParser):
    """Minimal stdlib HTML section & paragraph extractor for arXiv open HTML papers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self._in_heading = False
        self._in_p = False
        self._skip_depth = 0
        self.title_parts: list[str] = []
        self._heading_buf: list[str] = []
        self._p_buf: list[str] = []
        self.current_heading = 'Introduction'
        self.paragraphs: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ('script', 'style', 'nav', 'footer'):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == 'title':
            self._in_title = True
        elif t in ('h1', 'h2', 'h3', 'h4'):
            self._in_heading = True
            self._heading_buf = []
        elif t == 'p':
            self._in_p = True
            self._p_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ('script', 'style', 'nav', 'footer') and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == 'title':
            self._in_title = False
        elif t in ('h1', 'h2', 'h3', 'h4') and self._in_heading:
            self._in_heading = False
            heading = ' '.join(''.join(self._heading_buf).split()).strip()
            if heading:
                self.current_heading = heading[:120]
        elif t == 'p' and self._in_p:
            self._in_p = False
            para = ' '.join(''.join(self._p_buf).split()).strip()
            if len(para) >= 20:
                self.paragraphs.append((self.current_heading, para))

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._in_heading:
            self._heading_buf.append(data)
        if self._in_p:
            self._p_buf.append(data)


def parse_arxiv_open_html(html_body: str | bytes, *, arxiv_id: str, source_url: str = '') -> dict[str, Any]:
    """Parse arXiv HTML open paper into a normalized `open_fulltext` source record."""
    html_text = html_body.decode('utf-8', 'replace') if isinstance(html_body, (bytes, bytearray)) else str(html_body)
    parser = _ArxivHTMLSectionParser()
    parser.feed(html_text)
    title = ' '.join(''.join(parser.title_parts).split()).strip()
    sections = [
        {
            'section_id': f'HTML-P{idx}',
            'heading': heading,
            'page_or_para': f'P{idx}',
            'text': text,
            'sha256': _sha256_text(text),
        }
        for idx, (heading, text) in enumerate(parser.paragraphs, 1)
    ]
    abstract = next((s['text'] for s in sections if 'abstract' in s['heading'].lower()), '')
    return normalize_source_record({
        'source_key': f'arxiv:{arxiv_id}',
        'source_url': source_url or (ARXIV_HTML_BASE + quote(arxiv_id, safe='')),
        'access_tier': 'open_fulltext' if sections else 'metadata_only',
        'source_origin': 'arxiv_html',
        'license': 'arXiv Open Access HTML',
        'version_id': arxiv_id,
        'fetched_at_utc': _utc_now(),
        'content_sha256': _sha256_text(html_text),
        'title': title,
        'arxiv_id': arxiv_id,
        'abstract': abstract,
        'sections': sections,
        'provenance': {'origin': 'arxiv_html', 'parser': 'stdlib_html_parser'},
    })


# ---------------------------------------------------------------------------
# Bundled CC BY 4.0 Real arXiv Sources Loader
# ---------------------------------------------------------------------------
def load_bundled_real_sources(
    paper_ids: list[str] | tuple[str, ...] | None = None,
    *,
    real_sources_dir: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Index bundled CC BY 4.0 / CC BY-SA 4.0 real arXiv papers from `demo/prototype/data/real_sources/`.

    Returns a mapping `{paper_id: normalized_source_record}` with `access_tier='user_authorized_fulltext'`,
    exact archive SHA-256, CC BY 4.0 license attribution, and section-segmented verbatim paragraphs.
    """
    base_dir = Path(real_sources_dir) if real_sources_dir is not None else REAL_SOURCES_DIR
    manifest_path = base_dir / 'manifest.json'
    if not manifest_path.is_file():
        return {}
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    wanted = {str(pid).strip() for pid in paper_ids} if paper_ids else None
    results: dict[str, dict[str, Any]] = {}

    for entry in manifest.get('papers') or []:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get('id') or '').strip()
        if not pid:
            continue
        if wanted is not None and pid not in wanted and str(entry.get('arxiv') or '') not in wanted:
            continue

        cache_k = f'{base_dir.resolve()}::{pid}'
        if cache_k in _BUNDLED_REAL_SOURCES_MEMCACHE:
            results[pid] = copy.deepcopy(_BUNDLED_REAL_SOURCES_MEMCACHE[cache_k])
            continue

        orig_rel = str(entry.get('original') or '')
        orig_path = (base_dir / orig_rel).resolve()
        if not orig_path.is_file():
            continue

        raw_bytes = orig_path.read_bytes()
        archive_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        ingested = ingest_document(orig_path.name, raw_bytes)
        doc = ingested['document']
        manuscript = doc.get('manuscript') or {}

        sections = _normalize_sections({'manuscript': manuscript})
        abstract = next(
            (s['text'] for s in sections if 'abstract' in s['heading'].lower() or s['page_or_para'] == 'PG1-P1'),
            '',
        )
        arxiv_norm = _safe_norm_arxiv(entry.get('arxiv'))
        rec = normalize_source_record({
            'source_key': f'arxiv:{arxiv_norm}' if arxiv_norm else f'local:{pid}',
            'source_url': str(entry.get('publication_url') or entry.get('source_url') or ''),
            'access_tier': 'user_authorized_fulltext',
            'license': str(entry.get('license') or 'CC BY 4.0'),
            'version_id': str(entry.get('arxiv') or pid),
            'fetched_at_utc': _utc_now(),
            'content_sha256': archive_sha256,
            'title': str(entry.get('title') or manuscript.get('title') or ''),
            'authors': list(entry.get('authors') or []),
            'arxiv_id': arxiv_norm,
            'abstract': abstract,
            'sections': sections,
            'provenance': {
                'origin': 'bundled_cc_by_4_0_real_source',
                'manifest_id': pid,
                'cohort': entry.get('cohort'),
                'archive_relpath': orig_rel,
                'archive_sha256': archive_sha256,
                'license_url': entry.get('license_url'),
            },
        })
        _BUNDLED_REAL_SOURCES_MEMCACHE[cache_k] = copy.deepcopy(rec)
        results[pid] = rec

    return results


# ---------------------------------------------------------------------------
# Full-Text Retriever (Rate-Limited, SHA-256 Cached, SSRF-Safe, Offline-Default)
# ---------------------------------------------------------------------------
class CrossPaperFullTextRetriever:
    """Legal, rate-limited, SHA-256 SQLite-WAL cached, SSRF-safe cross-paper retriever.

    Defaults to `allow_network=False` (0 outbound network calls) for deterministic offline runs.
    """

    def __init__(
        self,
        *,
        cache_db_path: Path | str | None = DEFAULT_CACHE_DB_PATH,
        allow_network: bool = False,
        min_interval_s: float = DEFAULT_HOST_MIN_INTERVAL_S,
        timeout_seconds: float = DEFAULT_FETCH_TIMEOUT_S,
        transport: Callable[[str, float, str], dict[str, Any]] | None = None,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.cache = CrossPaperEvidenceCache(cache_db_path)
        self.allow_network = bool(allow_network)
        self.timeout_seconds = max(0.5, float(timeout_seconds))
        self.rate_limiter = HostRateLimiter(min_interval_s=min_interval_s, clock=clock, sleeper=sleeper)
        self._transport = transport or _default_https_transport
        self._custom_transport = transport is not None
        self.network_calls = 0
        self.ssrf_blocks: list[dict[str, Any]] = []
        self._citation_connector = AcademicCitationConnector(
            transport=self._guarded_connector_transport,
            timeout_seconds=self.timeout_seconds,
        )

    def close(self) -> None:
        self.cache.close()

    def __enter__(self) -> 'CrossPaperFullTextRetriever':
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _guarded_connector_transport(self, url: str, timeout: float, accept: str) -> dict[str, Any]:
        return self.fetch_url(url, accept=accept, timeout_override=timeout)

    def fetch_url(
        self,
        url: str,
        *,
        accept: str = 'application/json',
        timeout_override: float | None = None,
    ) -> dict[str, Any]:
        """Validate `url` with strict anti-SSRF guard, enforce offline & rate-limit, then fetch."""
        check = validate_external_url(url, resolve_dns=False)
        if not check['allowed']:
            self.ssrf_blocks.append({
                'url': url,
                'host': check['host'],
                'scheme': check['scheme'],
                'reason': check['reason'],
                'timestamp_utc': _utc_now(),
            })
            raise SSRFBlockedError(check['reason'])
        if not self.allow_network:
            raise PermissionError('当前为默认离线模式（allow_network=False），已禁止外网请求。')

        self.rate_limiter.acquire(check['host'])
        self.network_calls += 1
        timeout = self.timeout_seconds if timeout_override is None else max(0.5, float(timeout_override))
        return self._transport(check['url'], timeout, accept)

    def ingest_local_source(
        self,
        source: Path | str | dict[str, Any],
        *,
        filename: str | None = None,
        content: bytes | None = None,
        metadata: dict[str, Any] | None = None,
        store_in_cache: bool = True,
    ) -> dict[str, Any]:
        """Import a user-authorized local paper (dict, JSON, MD, TXT, TeX, PDF, ZIP) into the corpus."""
        meta = dict(metadata or {})
        if isinstance(source, dict) and content is None:
            merged = {**meta, **source}
            if 'access_tier' not in merged and (_normalize_sections(merged)):
                merged['access_tier'] = 'user_authorized_fulltext'
            rec = normalize_source_record(merged)
            return self.cache.put(rec) if store_in_cache else rec

        if content is not None:
            fname = str(filename or (source if isinstance(source, str) else 'imported.txt'))
            raw_bytes = content
        else:
            fp = Path(source)
            if not fp.is_file():
                raise FileNotFoundError(f'本地授权文献不存在：{fp}')
            fname = filename or fp.name
            raw_bytes = fp.read_bytes()

        file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        suffix = Path(fname).suffix.lower()

        if suffix == '.json':
            parsed = json.loads(raw_bytes.decode('utf-8'))
            if not isinstance(parsed, dict):
                raise ValueError('JSON 文献语料必须为对象结构')
            merged = {
                **meta,
                **parsed,
                'content_sha256': parsed.get('content_sha256') or file_sha256,
                'provenance': {
                    **dict(parsed.get('provenance') or {}),
                    'origin': 'user_authorized_local_json',
                    'filename': fname,
                    'file_sha256': file_sha256,
                },
            }
            if 'access_tier' not in merged and _normalize_sections(merged):
                merged['access_tier'] = 'user_authorized_fulltext'
            rec = normalize_source_record(merged)
        else:
            # Delegate .md/.txt/.tex/.pdf/.docx/.zip to prototype.ingest.ingest_document (inherits Zip-Slip guard!)
            ingested = ingest_document(fname, raw_bytes)
            doc = ingested['document']
            manuscript = doc.get('manuscript') or {}
            sections = _normalize_sections({'manuscript': manuscript})
            abstract = str(meta.get('abstract') or '')
            if not abstract and sections:
                abstract = next((s['text'] for s in sections if 'abstract' in s['heading'].lower()), '')
            rec = normalize_source_record({
                **meta,
                'title': meta.get('title') or manuscript.get('title') or Path(fname).stem,
                'access_tier': meta.get('access_tier') or ('user_authorized_fulltext' if sections else 'metadata_only'),
                'license': meta.get('license') or 'User-Authorized Local Copy',
                'content_sha256': file_sha256,
                'abstract': abstract,
                'sections': sections,
                'provenance': {
                    **dict(meta.get('provenance') or {}),
                    'origin': f'user_authorized_local_{suffix.lstrip(".")}',
                    'filename': fname,
                    'file_sha256': file_sha256,
                },
            })

        return self.cache.put(rec) if store_in_cache else rec

    def index_bundled_real_sources(
        self,
        paper_ids: list[str] | tuple[str, ...] | None = None,
        *,
        real_sources_dir: Path | str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Index bundled CC BY 4.0 real arXiv sources directly into the SQLite WAL cache."""
        loaded = load_bundled_real_sources(paper_ids, real_sources_dir=real_sources_dir)
        stored: dict[str, dict[str, Any]] = {}
        for pid, rec in loaded.items():
            stored[pid] = self.cache.put(rec)
        return stored

    def fetch_pmc_open_fulltext(self, pmc_id: str, *, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch PMC Open Access full-text JATS XML (cache-first, offline-safe, SSRF-guarded)."""
        norm_pmc = normalize_pmc_id(pmc_id)
        source_key = f'pmc:{norm_pmc}'
        if not force_refresh:
            cached = self.cache.get(source_key)
            if cached is not None:
                return cached
        url = PMC_EFETCH_BASE + quote(norm_pmc, safe='')
        if not self.allow_network:
            return normalize_source_record({
                'source_key': source_key,
                'pmc_id': norm_pmc,
                'source_url': url,
                'access_tier': 'metadata_only',
                'provenance': {'origin': 'pmc_oa', 'network_skipped_reason': 'offline_default_allow_network_false'},
            })
        resp = self.fetch_url(url, accept='application/xml')
        code = int(resp.get('status', 0))
        if code in (401, 402, 403, 451):
            rec = normalize_source_record({
                'source_key': source_key,
                'pmc_id': norm_pmc,
                'source_url': url,
                'access_tier': 'restricted_access',
                'http_status': code,
                'paywalled': True,
            })
            return self.cache.put(rec)
        if code != 200:
            return normalize_source_record({
                'source_key': source_key,
                'pmc_id': norm_pmc,
                'source_url': url,
                'access_tier': 'metadata_only',
                'provenance': {'origin': 'pmc_oa', 'http_status': code},
            })
        parsed = parse_pmc_jats_xml(resp.get('body') or b'', pmc_id=norm_pmc, source_url=url)
        return self.cache.put(parsed)

    def fetch_arxiv_open_fulltext(self, arxiv_id: str, *, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch arXiv open HTML full text (with Atom metadata fallback; cache-first, SSRF-safe)."""
        norm_id = normalize_arxiv_id(arxiv_id)
        source_key = f'arxiv:{norm_id}'
        if not force_refresh:
            cached = self.cache.get(source_key)
            if cached is not None:
                return cached
        html_url = ARXIV_HTML_BASE + quote(norm_id, safe='')
        if not self.allow_network:
            return normalize_source_record({
                'source_key': source_key,
                'arxiv_id': norm_id,
                'source_url': html_url,
                'access_tier': 'metadata_only',
                'provenance': {'origin': 'arxiv_html', 'network_skipped_reason': 'offline_default_allow_network_false'},
            })
        resp = self.fetch_url(html_url, accept='text/html')
        code = int(resp.get('status', 0))
        if code == 200 and resp.get('body'):
            parsed = parse_arxiv_open_html(resp['body'], arxiv_id=norm_id, source_url=html_url)
            if parsed['sections']:
                return self.cache.put(parsed)
        # Fallback to arXiv Atom metadata via AcademicCitationConnector
        verdict = self._citation_connector.verify_arxiv(norm_id)
        meta = verdict.get('metadata') or {}
        rec = normalize_source_record({
            'source_key': source_key,
            'arxiv_id': norm_id,
            'source_url': verdict.get('source_url') or (ARXIV_BASE + quote(norm_id, safe='')),
            'access_tier': 'metadata_only',
            'title': meta.get('title') or '',
            'authors': meta.get('authors') or [],
            'year': meta.get('year'),
            'provenance': {'origin': 'arxiv_atom_fallback', 'html_http_status': code},
        })
        return self.cache.put(rec)

    def fetch_crossref_metadata(self, doi: str, *, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch Crossref metadata only (NEVER claims full-text verification)."""
        norm_doi = normalize_doi(doi)
        source_key = f'doi:{norm_doi}'
        if not force_refresh:
            cached = self.cache.get(source_key)
            if cached is not None:
                return cached
        url = CROSSREF_BASE + quote(norm_doi, safe='')
        if not self.allow_network:
            return normalize_source_record({
                'source_key': source_key,
                'doi': norm_doi,
                'source_url': url,
                'access_tier': 'metadata_only',
                'provenance': {'origin': 'crossref', 'network_skipped_reason': 'offline_default_allow_network_false'},
            })
        verdict = self._citation_connector.verify_doi(norm_doi)
        meta = verdict.get('metadata') or {}
        rec = normalize_source_record({
            'source_key': source_key,
            'doi': norm_doi,
            'source_url': verdict.get('source_url') or url,
            'access_tier': 'metadata_only',
            'title': meta.get('title') or '',
            'authors': meta.get('authors') or [],
            'year': meta.get('year'),
            'provenance': {'origin': 'crossref', 'status': verdict.get('status')},
        })
        return self.cache.put(rec)


# ---------------------------------------------------------------------------
# Text Normalization, Tokenization & Prompt-Injection Stripping (Analysis Copy)
# ---------------------------------------------------------------------------
_EN_STOPWORDS: frozenset[str] = frozenset({
    'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'with', 'by', 'as', 'at', 'from',
    'that', 'this', 'these', 'those', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has',
    'had', 'do', 'does', 'did', 'it', 'its', 'they', 'their', 'we', 'our', 'which', 'who', 'whom',
    'can', 'could', 'may', 'might', 'will', 'would', 'shall', 'should', 'into', 'over', 'about',
    'such', 'than', 'then', 'also', 'more', 'most', 'very', 'each', 'both', 'between', 'through',
    'during', 'while', 'where', 'when', 'based', 'using', 'used', 'paper', 'study', 'show', 'shows',
    'showed', 'found', 'report', 'reports', 'reported', 'et', 'al', 'author', 'authors', 'work',
})

_SENT_ABBREV_RE = re.compile(r'\b(et\s+al|Fig|Tab|Eq|Dr|Prof|vs|e\.g|i\.e|No|Vol)\.', re.I)


def _norm_alnum(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC', str(text or '')).casefold() if c.isalnum())


def _stem_en(tok: str) -> str:
    t = tok.lower()
    if len(t) > 5 and t.endswith('ies'):
        return t[:-3] + 'y'
    if len(t) > 5 and t.endswith('ing'):
        return t[:-3]
    if len(t) > 4 and t.endswith('ed'):
        return t[:-2]
    if len(t) > 4 and t.endswith('es'):
        return t[:-2]
    if len(t) > 3 and t.endswith('s') and not t.endswith('ss'):
        return t[:-1]
    return t


def _content_tokens(text: str) -> set[str]:
    norm = unicodedata.normalize('NFKC', str(text or ''))
    tokens: set[str] = set()
    for m in re.finditer(r'[A-Za-z][A-Za-z0-9_-]{1,}', norm):
        w = m.group(0).lower()
        if w not in _EN_STOPWORDS and len(w) >= 2:
            tokens.add(_stem_en(w))
            if '-' in w:
                for part in w.split('-'):
                    if len(part) >= 2 and part not in _EN_STOPWORDS:
                        tokens.add(_stem_en(part))
    # Chinese character bigrams
    for m in re.finditer(r'[\u4e00-\u9fff]{2,}', norm):
        seg = m.group(0)
        if len(seg) <= 4:
            tokens.add(seg)
        for i in range(len(seg) - 1):
            tokens.add(seg[i:i + 2])
    return tokens


def _split_sentences(text: str) -> list[str]:
    """Split bilingual scientific prose into sentences without breaking decimals or 'et al.'."""
    raw = str(text or '').strip()
    if not raw:
        return []
    # Protect common abbreviations and decimals
    protected = _SENT_ABBREV_RE.sub(lambda m: m.group(1) + '<DOT>', raw)
    protected = re.sub(r'(\d)\.(\d)', r'\1<DOT>\2', protected)
    parts = re.split(r'(?<=[.!?。！？；;])\s+|(?<=[。！？])', protected)
    sentences: list[str] = []
    for p in parts:
        restored = p.replace('<DOT>', '.').strip()
        if restored:
            sentences.append(restored)
    return sentences or [raw]


def _build_injection_safe_analysis_text(text: str) -> tuple[str, dict[str, Any]]:
    """Scan `text` for prompt injection and return a temporary injection-stripped analysis copy.

    The original `text` is NEVER mutated; the stripped copy is used solely for internal
    polarity/condition/numeric evaluation so embedded adversarial instructions cannot
    hijack support classification.
    """
    scan = scan_prompt_injection(text)
    if not scan['injection_detected']:
        return text, scan

    clean_sentences: list[str] = []
    for sent in _split_sentences(text):
        s_scan = scan_prompt_injection(sent)
        if not s_scan['injection_detected']:
            clean_sentences.append(sent)
        else:
            # Keep clean clauses if an injection was appended after a semicolon or bracket
            clauses = re.split(r'[;；|\n]+', sent)
            kept = [c.strip() for c in clauses if c.strip() and not scan_prompt_injection(c)['injection_detected']]
            if kept:
                clean_sentences.append(' '.join(kept))
    return ' '.join(clean_sentences).strip(), scan


# ---------------------------------------------------------------------------
# Inline Citation Claim Extraction & Linking
# ---------------------------------------------------------------------------
_BRACKET_CITE_RE = re.compile(
    r'\[(?P<body>(?:R?\d+|ref\d+)(?:\s*[-–—,，;；]\s*(?:R?\d+|ref\d+))*)\]',
    re.I,
)
_LATEX_CITE_RE = re.compile(
    r'\\(?:cite|citep|citet|citealp|citealt|parencite|textcite)\*?(?:\[[^\]]*\])*\{(?P<keys>[^}]+)\}',
    re.I,
)
_PAREN_AUTHOR_YEAR_RE = re.compile(
    r'[\(（](?P<body>[^()（）]{4,140}?(?:19|20)\d{2}[a-z]?(?:\s*[;；]\s*[^()（）]{4,140}?(?:19|20)\d{2}[a-z]?)*)[\)）]'
)
_NARRATIVE_AUTHOR_YEAR_RE = re.compile(
    r'(?P<author>(?:[A-Z][A-Za-z\'-]{1,25}(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\'-]+|&\s*[A-Z][A-Za-z\'-]+))?|'
    r'[\u4e00-\u9fff]{2,4}等?))\s*[\(（](?P<year>(?:19|20)\d{2})[a-z]?[\)）]'
)
_AUTHOR_YEAR_ITEM_RE = re.compile(
    r'(?P<author>[A-Z][A-Za-z\'-]{1,25}|[\u4e00-\u9fff]{2,4})'
    r'(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\'-]+|&\s*[A-Z][A-Za-z\'-]+)|等)?'
    r'[,，\s]+(?P<year>(?:19|20)\d{2})'
)


def _author_surname(name: str) -> str:
    raw = unicodedata.normalize('NFKC', str(name or '')).strip()
    if not raw:
        return ''
    # Chinese name (no spaces, CJK characters)
    if re.fullmatch(r'[\u4e00-\u9fff]{2,5}', raw):
        return raw
    if ',' in raw:
        surname = raw.split(',', 1)[0].strip()
    else:
        parts = [p for p in re.split(r'\s+', raw) if p]
        surname = parts[-1] if parts else raw
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", '', surname.casefold())


def _expand_bracket_tokens(body: str) -> list[str]:
    tokens: list[str] = []
    for part in re.split(r'[,，;；]+', body):
        seg = part.strip()
        if not seg:
            continue
        m_range = re.fullmatch(r'(R?)(\d+)\s*[-–—]\s*(R?)(\d+)', seg, re.I)
        if m_range:
            prefix = m_range.group(1).upper() or m_range.group(3).upper()
            start, end = int(m_range.group(2)), int(m_range.group(4))
            if 0 <= end - start <= 25:
                for n in range(start, end + 1):
                    tokens.append(f'{prefix}{n}')
                continue
        tokens.append(seg)
    return tokens


def _resolve_marker_to_ref_ids(
    marker_kind: str,
    marker_val: str,
    references: list[dict[str, Any]],
) -> list[str]:
    matched: list[str] = []
    if not references:
        return matched

    if marker_kind == 'bracket':
        for tok in _expand_bracket_tokens(marker_val):
            t_low = tok.lower()
            t_digits = re.sub(r'^r|^ref', '', t_low)
            found_id = None
            for idx, ref in enumerate(references, 1):
                rid = str(ref.get('id') or f'R{idx}').strip()
                rid_low = rid.lower()
                cite_num = ref.get('citation_number') or ref.get('number') or ref.get('index')
                if (
                    rid_low == t_low
                    or rid_low == f'r{t_digits}'
                    or rid_low == f'[{t_digits}]'
                    or (cite_num is not None and str(cite_num).strip().lower() == t_digits)
                ):
                    found_id = rid
                    break
            if found_id is None and t_digits.isdigit():
                pos = int(t_digits)
                if 1 <= pos <= len(references):
                    found_id = str(references[pos - 1].get('id') or f'R{pos}')
            if found_id and found_id not in matched:
                matched.append(found_id)
        return matched

    if marker_kind == 'latex':
        for key in [k.strip() for k in marker_val.split(',') if k.strip()]:
            k_low = key.lower()
            for idx, ref in enumerate(references, 1):
                rid = str(ref.get('id') or f'R{idx}').strip()
                candidates = {
                    rid.lower(),
                    str(ref.get('cite_key') or '').strip().lower(),
                    str(ref.get('bib_key') or '').strip().lower(),
                    str(ref.get('key') or '').strip().lower(),
                    str(ref.get('paper_id') or '').strip().lower(),
                }
                if k_low in candidates:
                    if rid not in matched:
                        matched.append(rid)
                    break
        return matched

    if marker_kind == 'author_year':
        for m in _AUTHOR_YEAR_ITEM_RE.finditer(marker_val):
            auth_q = _author_surname(m.group('author'))
            year_q = int(m.group('year'))
            for idx, ref in enumerate(references, 1):
                rid = str(ref.get('id') or f'R{idx}').strip()
                ref_year = ref.get('year')
                ref_authors = ref.get('authors') or []
                if isinstance(ref_authors, str):
                    ref_authors = [ref_authors]
                surnames = [_author_surname(a) for a in ref_authors]
                first_author = _author_surname(str(ref.get('first_author') or ''))
                if first_author:
                    surnames.insert(0, first_author)
                year_ok = (ref_year is None) or (str(ref_year).strip() == str(year_q))
                if auth_q and any(auth_q == s or auth_q in s or s in auth_q for s in surnames if s) and year_ok:
                    if rid not in matched:
                        matched.append(rid)
        return matched

    return matched


def extract_citation_claims(document: dict[str, Any] | str) -> list[dict[str, Any]]:
    """Extract inline citation-bearing claims from a manuscript and link to `document['references']`."""
    if isinstance(document, str):
        paragraphs = [{'id': 'P1', 'text': document}]
        references: list[dict[str, Any]] = []
    elif isinstance(document, dict):
        manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else document
        paragraphs = list(manuscript.get('paragraphs') or [])
        if not paragraphs and isinstance(manuscript.get('text'), str):
            paragraphs = [{'id': 'P1', 'text': manuscript['text']}]
        references = list(document.get('references') or [])
    else:
        return []

    claims: list[dict[str, Any]] = []
    claim_seq = 0
    seen_para_refs: set[tuple[str, str]] = set()

    for p_idx, para in enumerate(paragraphs, 1):
        if isinstance(para, str):
            pid, ptext, pkind = f'P{p_idx}', para, 'prose'
        elif isinstance(para, dict):
            pid = str(para.get('id') or f'P{p_idx}')
            ptext = str(para.get('text') or '')
            pkind = str(para.get('kind') or 'prose').lower()
        else:
            continue
        if pkind in ('heading', 'reference', 'code') or not ptext.strip():
            continue

        sentences = _split_sentences(ptext)
        for s_idx, sent in enumerate(sentences, 1):
            markers: list[str] = []
            ref_ids: list[str] = []

            for m in _BRACKET_CITE_RE.finditer(sent):
                markers.append(m.group(0))
                for rid in _resolve_marker_to_ref_ids('bracket', m.group('body'), references):
                    if rid not in ref_ids:
                        ref_ids.append(rid)

            for m in _LATEX_CITE_RE.finditer(sent):
                markers.append(m.group(0))
                for rid in _resolve_marker_to_ref_ids('latex', m.group('keys'), references):
                    if rid not in ref_ids:
                        ref_ids.append(rid)

            for m in _PAREN_AUTHOR_YEAR_RE.finditer(sent):
                if _AUTHOR_YEAR_ITEM_RE.search(m.group('body')):
                    markers.append(m.group(0))
                    for rid in _resolve_marker_to_ref_ids('author_year', m.group('body'), references):
                        if rid not in ref_ids:
                            ref_ids.append(rid)

            for m in _NARRATIVE_AUTHOR_YEAR_RE.finditer(sent):
                raw_m = m.group(0)
                if raw_m not in markers:
                    markers.append(raw_m)
                for rid in _resolve_marker_to_ref_ids('author_year', f"{m.group('author')}, {m.group('year')}", references):
                    if rid not in ref_ids:
                        ref_ids.append(rid)

            if markers or ref_ids:
                claim_seq += 1
                for rid in ref_ids:
                    seen_para_refs.add((pid, rid))
                claims.append({
                    'claim_id': f'C{claim_seq}',
                    'paragraph_id': pid,
                    'sentence_index': s_idx,
                    'claim_text': sent,
                    'citation_markers': markers,
                    'reference_ids': ref_ids,
                    'topic_hint': para.get('topic') if isinstance(para, dict) else None,
                })

    # Fallback: link references that specify `paragraph_id` (standard LunHeng doc schema) if not inline-matched
    para_map = {
        str(p.get('id') or f'P{i}'): str(p.get('text') or '')
        for i, p in enumerate(paragraphs, 1)
        if isinstance(p, dict)
    }
    for idx, ref in enumerate(references, 1):
        if not isinstance(ref, dict):
            continue
        rid = str(ref.get('id') or f'R{idx}').strip()
        ref_pid = str(ref.get('paragraph_id') or '').strip()
        if ref_pid and ref_pid in para_map and (ref_pid, rid) not in seen_para_refs:
            claim_seq += 1
            claims.append({
                'claim_id': f'C{claim_seq}',
                'paragraph_id': ref_pid,
                'sentence_index': 1,
                'claim_text': para_map[ref_pid],
                'citation_markers': [f'[{rid}]'],
                'reference_ids': [rid],
                'topic_hint': ref.get('topic'),
            })

    return claims


# ---------------------------------------------------------------------------
# Structured Study Condition & Scope Extraction + Comparison
# ---------------------------------------------------------------------------
_POPULATION_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ('pediatric', 'narrow', re.compile(r'\b(?:pediatric|paediatric|children|child|neonatal|infants?|adolescents?|ages?\s*\d{1,2}\s*[-–]\s*1[0-8])\b|儿科|儿童|青少年|新生儿', re.I)),
    ('elderly', 'narrow', re.compile(r'\b(?:elderly|geriatric|older\s+adults?|aged\s*(?:>=?|≥|\+)?\s*(?:65|70|75|80)|over\s+(?:65|70|75))\b|老年(?:人|患者)|高龄', re.I)),
    ('icu_critical', 'narrow', re.compile(r'\b(?:ICU|intensive\s+care|critically\s+ill)\b|重症监护|ICU\s*患者', re.I)),
    ('outpatient', 'narrow', re.compile(r'\b(?:outpatients?|ambulatory\s+clinic)\b|门诊(?:患者)?', re.I)),
    ('inpatient', 'narrow', re.compile(r'\b(?:inpatients?|hospitalized\s+patients?)\b|住院(?:患者)?', re.I)),
    ('animal_model', 'narrow', re.compile(r'\b(?:mice|mouse|murine|rats?|rodents?|animal\s+models?|zebrafish|porcine|canine|non-human\s+primates?)\b|小鼠|大鼠|动物模型|动物实验', re.I)),
    ('cell_line', 'narrow', re.compile(r'\b(?:cell\s+lines?|cell\s+cultures?|cultured\s+cells?|primary\s+hepatocytes?|macrophages?\s+in\s+vitro)\b|细胞系|细胞培养|离体细胞', re.I)),
    ('english_only', 'narrow', re.compile(r'\b(?:English-only|English-speaking|in\s+English|English\s+scientific\s+articles?|English\s+papers?|English\s+corpus|English\s+outpatient)\b|仅限英文|英语(?:人群|文献|论文)', re.I)),
    ('nlp_domain_only', 'narrow', re.compile(r'\b(?:natural\s+language\s+processing|NLP\s+papers?|computational\s+linguistics|cs\.CL|ACL\s+Anthology)\b|自然语言处理|计算语言学', re.I)),
    ('openreview_domain', 'narrow', re.compile(r'\bOpenReview\b', re.I)),
    ('adult', 'broad', re.compile(r'\b(?:adults?|adult\s+populations?|adult\s+patients?)\b|成人|成年人', re.I)),
    ('human_clinical', 'broad', re.compile(r'\b(?:human\s+patients?|clinical\s+patients?|hospital\s+patient\s+care|routine\s+clinical|human\s+clinical|patients?\s+in\s+hospitals?)\b|临床患者|人体临床|医院常规临床', re.I)),
    ('multilingual', 'broad', re.compile(r'\b(?:multilingual|cross-lingual|all\s+languages|multiple\s+languages|global\s+multilingual)\b|多语种|多语言|所有语言', re.I)),
    ('all_disciplines', 'broad', re.compile(r'\b(?:all\s+scientific\s+(?:disciplines|fields|domains)|across\s+all\s+(?:disciplines|domains|fields)|every\s+academic\s+field|universal\s+scientific)\b|所有学科|全学科|跨学科普遍', re.I)),
    ('universal_all_populations', 'broad', re.compile(r'\b(?:all\s+(?:populations?|patients?|humans?|age\s+groups?)|general\s+(?:adult\s+)?population|universally|universal\s+(?:efficacy|applicability|benefit)|global\s+healthcare\s+systems?|any\s+clinical\s+setting|broadly\s+across\s+all)\b|所有人群|全人群|普遍适用|各类临床人群|全临床场景', re.I)),
)

_CONDITION_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ('in_vitro', 'narrow', re.compile(r'\b(?:in[\s-]?vitro|ex[\s-]?vivo|cell\s+assay|plate\s+assay|petri\s+dish)\b|体外(?:实验|培养|测定)', re.I)),
    ('controlled_lab', 'narrow', re.compile(r'\b(?:controlled\s+laborator(?:y|ies)|controlled\s+lab(?:oratory)?\s+(?:conditions?|settings?)|benchtop|laboratory\s+assay)\b|受控实验室|实验室条件', re.I)),
    ('supervised_clinical', 'narrow', re.compile(r'\b(?:supervised\s+(?:cardiology\s+)?clinic|under\s+clinical\s+supervision|specialist-supervised|hospital-monitored)\b|专科门诊随访|临床监护下', re.I)),
    ('single_center', 'narrow', re.compile(r'\b(?:single[\s-]?center|single[\s-]?centre|single[\s-]?site|single\s+hospital)\b|单中心', re.I)),
    ('research_prototype', 'narrow', re.compile(r'\b(?:research\s+prototype|proof[\s-]?of[\s-]?concept|not\s+(?:be\s+)?used\s+to\s+make\s+any\s+medical\s+decisions?)\b|研究原型|不得用于医疗决策', re.I)),
    ('zero_shot', 'specific', re.compile(r'\bzero[\s-]?shot\b|零样本', re.I)),
    ('few_shot', 'specific', re.compile(r'\bfew[\s-]?shot\b|少样本', re.I)),
    ('fine_tuned', 'specific', re.compile(r'\bfine[\s-]?tun(?:ed|ing)\b|微调', re.I)),
    ('oracle_gold', 'narrow', re.compile(r'\b(?:oracle|gold\s+evidence|upper\s+bound)\b|理想金标准证据', re.I)),
    ('high_dose', 'narrow', re.compile(r'\b(?:high[\s-]?dose|supra-?physiological\s+dose|maximum\s+tolerated\s+dose)\b|高剂量', re.I)),
    ('clinical_practice', 'broad', re.compile(r'\b(?:routine\s+(?:hospital\s+|clinical\s+)?(?:patient\s+)?care|real[\s-]?world\s+clinical|clinical\s+practice|clinical\s+(?:anti-inflammatory\s+)?efficacy|clinical\s+field|clinical\s+decision[\s-]?making|bedside\s+care|unsupervised\s+home)\b|常规临床|临床一线|临床疗效|真实世界临床', re.I)),
    ('unsupervised_general', 'broad', re.compile(r'\b(?:without\s+(?:clinical\s+)?supervision|unsupervised\s+community|over-the-counter|general\s+consumer)\b|无需临床监护|无监督', re.I)),
)

_METHODOLOGY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('rct', re.compile(r'\b(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|RCT|double[\s-]?blind|placebo[\s-]?controlled)\b|随机对照试验|双盲', re.I)),
    ('observational', re.compile(r'\b(?:observational|retrospective|cross[\s-]?sectional|case[\s-]?control|cohort\s+study|correlational)\b|观察性研究|回顾性研究|横断面', re.I)),
    ('meta_analysis', re.compile(r'\b(?:meta[\s-]?analysis|systematic\s+review)\b|荟萃分析|系统综述', re.I)),
    ('simulation', re.compile(r'\b(?:in[\s-]?silico|simulation|simulated|synthetic\s+benchmark)\b|模拟实验|仿真', re.I)),
    ('benchmark_dataset', re.compile(r'\b(?:benchmark|dataset|corpus|annotated|annotation\s+protocol|human\s+evaluation)\b|数据集|语料库|基准', re.I)),
    ('causal_claim', re.compile(r'\b(?:causally\s+(?:reduces?|improves?|prevents?|causes?)|proves?\s+causal|definitive\s+causal|proven\s+clinical)\b|因果证明|证实了临床', re.I)),
)

_ENDPOINT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('f1', re.compile(r'\b(?:Answer[\s-]?F1|Evidence[\s-]?F1|F1[\s-]?score|F1\s+points?|F1)\b', re.I)),
    ('accuracy', re.compile(r'\baccuracy\b|准确率', re.I)),
    ('mortality', re.compile(r'\bmortality\b|死亡率', re.I)),
    ('readmission', re.compile(r'\breadmissions?\b|再入院率?', re.I)),
    ('stroke', re.compile(r'\b(?:ischemic\s+)?stroke\b|卒中|中风', re.I)),
    ('adherence', re.compile(r'\b(?:medication\s+)?adherence\b|依从性', re.I)),
    ('inflammation', re.compile(r'\b(?:anti-?inflammatory|inflammatory\s+markers?|cytokines?|IL-6|TNF-?alpha)\b|炎症|抗炎', re.I)),
    ('latency', re.compile(r'\blatency\b|延迟|耗时', re.I)),
    ('plausibility', re.compile(r'\bplausib(?:le|ility)\b|合理性', re.I)),
    ('survival', re.compile(r'\bsurvival\b|生存率', re.I)),
    ('revision_edits', re.compile(r'\b(?:edited\s+sentences?|individual\s+edits?|revisions?|aligned\s+sentence)\b|修订|编辑', re.I)),
    ('multi_paragraph_evidence', re.compile(r'\b(?:multiple\s+paragraphs?|multi-paragraph|tables?\s+or\s+figures?)\b|多段落证据', re.I)),
)

_TIME_RANGE_RE = re.compile(
    r'\b(?:\d{1,3}[\s-]?(?:day|week|month|year)s?(?:\s+follow[\s-]?up)?|(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}|short[\s-]?term|long[\s-]?term)\b|'
    r'\d{1,3}\s*(?:天|周|个月|年)(?:随访)?',
    re.I,
)

_SAMPLE_SIZE_RE = re.compile(
    r'\b[Nn]\s*=\s*(\d[\d,]*)\b|'
    r'\b(\d[\d,]*(?:\.\d+)?)\s*(million|billion|[KkMm])?\s*'
    r'(patients?|subjects?|participants?|papers?|articles?|questions?|claims?|pairs?|edits?|hospitals?|clinics?|samples?)\b|'
    r'(\d[\d,]*)\s*(?:例|名|篇|条|个)(?:患者|受试者|论文|样本|主张)',
    re.I,
)

_SCOPE_BOUNDARY_RE = re.compile(
    r'(?:(?:only\s+(?:in|for|under|on|among|tested\s+on)|limited\s+(?:our\s+domain\s+)?to|restricted\s+to|'
    r'confined\s+to|exclusively\s+(?:in|to|among)|should\s+not\s+be\s+used\s+to|left\s+to\s+future\s+work|'
    r'remains?\s+(?:untested|unverified|unknown)\s+in|not\s+generalize\s+to)[^.;。\n]{0,120}|'
    r'(?:仅限于|仅适用于|仅在|不得用于|尚未在[^。；\n]{0,30}验证)[^。；\n]{0,80})',
    re.I,
)


def extract_study_conditions(text: str) -> dict[str, Any]:
    """Extract structured study conditions & scope boundaries from a claim or cited passage."""
    norm = str(text or '')
    populations: list[str] = []
    narrow_populations: list[str] = []
    broad_populations: list[str] = []
    for label, level, pat in _POPULATION_PATTERNS:
        if pat.search(norm):
            populations.append(label)
            if level == 'narrow':
                narrow_populations.append(label)
            elif level == 'broad':
                broad_populations.append(label)

    conditions: list[str] = []
    narrow_conditions: list[str] = []
    broad_conditions: list[str] = []
    for label, level, pat in _CONDITION_PATTERNS:
        if pat.search(norm):
            conditions.append(label)
            if level == 'narrow':
                narrow_conditions.append(label)
            elif level == 'broad':
                broad_conditions.append(label)

    methodologies = [label for label, pat in _METHODOLOGY_PATTERNS if pat.search(norm)]
    endpoints = [label for label, pat in _ENDPOINT_PATTERNS if pat.search(norm)]
    time_ranges = sorted({m.group(0).strip().lower() for m in _TIME_RANGE_RE.finditer(norm)})

    sample_sizes: list[dict[str, Any]] = []
    for m in _SAMPLE_SIZE_RE.finditer(norm):
        if m.group(1):
            val = float(m.group(1).replace(',', ''))
            sample_sizes.append({'raw': m.group(0), 'value': val, 'unit': 'n'})
        elif m.group(2):
            val = float(m.group(2).replace(',', ''))
            scale = (m.group(3) or '').lower()
            if scale == 'k':
                val *= 1_000
            elif scale in ('m', 'million'):
                val *= 1_000_000
            elif scale == 'billion':
                val *= 1_000_000_000
            sample_sizes.append({'raw': m.group(0), 'value': val, 'unit': m.group(4).lower().rstrip('s')})
        elif m.group(5):
            sample_sizes.append({'raw': m.group(0), 'value': float(m.group(5).replace(',', '')), 'unit': 'zh_count'})

    data_sources = sorted({m.group(1).lower() for m in _KNOWN_DATASETS_RE.finditer(norm)})
    for m in _TRIAL_ID_RE.finditer(norm):
        data_sources.append(m.group(0).lower())
    data_sources = sorted(set(data_sources))

    scope_boundaries = [m.group(0).strip() for m in _SCOPE_BOUNDARY_RE.finditer(norm)]

    return {
        'study_population': populations,
        'narrow_populations': narrow_populations,
        'broad_populations': broad_populations,
        'sample_size': sample_sizes,
        'experimental_condition': conditions,
        'narrow_conditions': narrow_conditions,
        'broad_conditions': broad_conditions,
        'methodology': methodologies,
        'endpoint': endpoints,
        'time_range': time_ranges,
        'data_source': data_sources,
        'scope_boundary': scope_boundaries,
    }


def compare_study_conditions(
    claim_cond: dict[str, Any],
    cited_cond: dict[str, Any],
    source_context_cond: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare citing claim conditions against cited full-text passage conditions.

    Detects population over-generalization, experimental condition omission (e.g., in-vitro ->
    clinical), methodology/causality widening, and dropped explicit scope caveats.
    """
    mismatches: list[dict[str, Any]] = []
    matched_dims: list[str] = []

    claim_pops = set(claim_cond['study_population'])
    cited_pops = set(cited_cond['study_population'])
    claim_broad_pops = set(claim_cond['broad_populations'])
    cited_narrow_pops = set(cited_cond['narrow_populations'])

    claim_exps = set(claim_cond['experimental_condition'])
    cited_exps = set(cited_cond['experimental_condition'])
    claim_broad_exps = set(claim_cond['broad_conditions'])
    cited_narrow_exps = set(cited_cond['narrow_conditions'])

    # 1. Population / domain widening
    # Explicit conflict: cited is narrow (e.g. pediatric/elderly/mice/cell_line/english_only/nlp_domain_only)
    # while claim asserts broad/universal/adult/human/multilingual/all_disciplines
    pop_widening_pairs = (
        ('pediatric', {'adult', 'universal_all_populations', 'human_clinical'}),
        ('elderly', {'universal_all_populations', 'adult'}),
        ('icu_critical', {'universal_all_populations', 'outpatient'}),
        ('outpatient', {'universal_all_populations', 'inpatient'}),
        ('animal_model', {'human_clinical', 'universal_all_populations', 'adult'}),
        ('cell_line', {'human_clinical', 'universal_all_populations', 'adult'}),
        ('english_only', {'multilingual', 'universal_all_populations'}),
        ('nlp_domain_only', {'all_disciplines', 'universal_all_populations'}),
    )
    for narrow_tag, conflicting_broad in pop_widening_pairs:
        if narrow_tag in cited_narrow_pops:
            hit_broad = sorted(claim_pops & conflicting_broad)
            if hit_broad:
                mismatches.append({
                    'dimension': 'study_population',
                    'cited_condition': narrow_tag,
                    'claim_condition': ', '.join(hit_broad),
                    'reason': f'原文研究对象限定为 {narrow_tag}，但引用主张将其推广至 {", ".join(hit_broad)}。',
                })
            elif narrow_tag in ('pediatric', 'elderly', 'icu_critical', 'animal_model', 'cell_line') and narrow_tag not in claim_pops:
                # Cited passage is strictly restricted to a clinical subgroup or preclinical model,
                # and claim omits that restriction entirely while making an active effect claim
                if cited_cond['scope_boundary'] or claim_broad_pops or claim_broad_exps:
                    mismatches.append({
                        'dimension': 'study_population',
                        'cited_condition': narrow_tag,
                        'claim_condition': 'unqualified_general_population',
                        'reason': f'原文限定特定受试群体/模型（{narrow_tag}），当前表述省略了该限定条件。',
                    })

    # Also check explicit scope boundary in cited passage + narrow population omitted in claim
    if cited_cond['scope_boundary'] and cited_narrow_pops and not (cited_narrow_pops & claim_pops):
        already_flagged = {m['cited_condition'] for m in mismatches if m['dimension'] == 'study_population'}
        for np_tag in sorted(cited_narrow_pops):
            if np_tag not in already_flagged and np_tag in ('pediatric', 'elderly', 'icu_critical', 'animal_model', 'cell_line', 'english_only', 'nlp_domain_only'):
                mismatches.append({
                    'dimension': 'scope_boundary',
                    'cited_condition': np_tag,
                    'claim_condition': 'omitted_scope_qualifier',
                    'reason': f'原文显式声明适用边界（{np_tag}），引用表述未保留该限定条件。',
                })

    if cited_pops & claim_pops and not any(m['dimension'] == 'study_population' for m in mismatches):
        matched_dims.append('study_population')

    # 2. Experimental condition widening (e.g. in_vitro/controlled_lab/supervised_clinical/research_prototype -> clinical_practice)
    exp_widening_pairs = (
        ('in_vitro', {'clinical_practice'}),
        ('controlled_lab', {'clinical_practice'}),
        ('research_prototype', {'clinical_practice'}),
        ('supervised_clinical', {'unsupervised_general', 'clinical_practice'}),
        ('oracle_gold', {'zero_shot'}),
    )
    for narrow_exp, conflicting_broad in exp_widening_pairs:
        if narrow_exp in cited_narrow_exps:
            hit_broad = sorted(claim_exps & conflicting_broad)
            if hit_broad:
                mismatches.append({
                    'dimension': 'experimental_condition',
                    'cited_condition': narrow_exp,
                    'claim_condition': ', '.join(hit_broad),
                    'reason': f'原文实验条件限定于 {narrow_exp}，但引用主张外推至 {", ".join(hit_broad)}。',
                })
            elif narrow_exp in ('in_vitro', 'controlled_lab', 'research_prototype') and narrow_exp not in claim_exps:
                if claim_broad_pops or claim_broad_exps or 'human_clinical' in claim_pops:
                    mismatches.append({
                        'dimension': 'experimental_condition',
                        'cited_condition': narrow_exp,
                        'claim_condition': 'omitted_experimental_restriction',
                        'reason': f'原文仅在 {narrow_exp} 条件下获得结论，引用表述省略了实验环境前提。',
                    })

    # Supervised clinic restriction omitted while claiming general population benefit
    if 'supervised_clinical' in cited_narrow_exps and 'supervised_clinical' not in claim_exps:
        if 'unsupervised_general' in claim_exps or 'universal_all_populations' in claim_pops:
            if not any(m['cited_condition'] == 'supervised_clinical' for m in mismatches):
                mismatches.append({
                    'dimension': 'experimental_condition',
                    'cited_condition': 'supervised_clinical',
                    'claim_condition': 'unsupervised_or_general',
                    'reason': '原文需在专科临床监护条件下实施，当前表述将其扩展至无监护/一般人群场景。',
                })

    if cited_exps & claim_exps and not any(m['dimension'] == 'experimental_condition' for m in mismatches):
        matched_dims.append('experimental_condition')

    # 3. Methodology widening (observational/simulation -> causal/RCT claim)
    claim_meth = set(claim_cond['methodology'])
    cited_meth = set(cited_cond['methodology'])
    if ('observational' in cited_meth or 'simulation' in cited_meth) and ('rct' in claim_meth or 'causal_claim' in claim_meth):
        if 'rct' not in cited_meth:
            mismatches.append({
                'dimension': 'methodology',
                'cited_condition': ', '.join(sorted(cited_meth & {'observational', 'simulation'})),
                'claim_condition': ', '.join(sorted(claim_meth & {'rct', 'causal_claim'})),
                'reason': '原文为观察性或仿真研究，引用主张将其表述为因果证明或随机对照结论。',
            })
    elif claim_meth & cited_meth:
        matched_dims.append('methodology')

    if set(claim_cond['endpoint']) & set(cited_cond['endpoint']):
        matched_dims.append('endpoint')
    if set(claim_cond['data_source']) & set(cited_cond['data_source']):
        matched_dims.append('data_source')

    overgen = len(mismatches) > 0
    return {
        'claim_conditions': {
            'study_population': claim_cond['study_population'],
            'sample_size': claim_cond['sample_size'],
            'experimental_condition': claim_cond['experimental_condition'],
            'methodology': claim_cond['methodology'],
            'endpoint': claim_cond['endpoint'],
            'time_range': claim_cond['time_range'],
            'data_source': claim_cond['data_source'],
            'scope_boundary': claim_cond['scope_boundary'],
        },
        'cited_conditions': {
            'study_population': cited_cond['study_population'],
            'sample_size': cited_cond['sample_size'],
            'experimental_condition': cited_cond['experimental_condition'],
            'methodology': cited_cond['methodology'],
            'endpoint': cited_cond['endpoint'],
            'time_range': cited_cond['time_range'],
            'data_source': cited_cond['data_source'],
            'scope_boundary': cited_cond['scope_boundary'],
        },
        'matched_dimensions': sorted(set(matched_dims)),
        'mismatched_dimensions': mismatches,
        'scope_overgeneralization': overgen,
        'scope_notice': SCOPE_OVERGENERALIZATION_NOTICE if overgen else None,
    }


# ---------------------------------------------------------------------------
# Quantitative / Numeric & Polarity Comparison Helpers
# ---------------------------------------------------------------------------
_NUMBER_FACT_RE = re.compile(
    r'(?<![A-Za-z0-9_.])'
    r'(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)'
    r'(?:\s*(?P<unit>%|％|million|billion|[KkMm]\b|F1\s+points?|points?|fold|x\b))?',
    re.I,
)
_P_VALUE_RE = re.compile(r'\bp\s*(?P<op>[<≤>=≥])\s*(?P<val>0?\.\d+)', re.I)
_IGNORE_NUM_PREFIX_RE = re.compile(
    r'(?:table|tab\.?|figure|fig\.?|section|sec\.?|chapter|appendix|ref\.?|claim|表|图|第)\s*$',
    re.I,
)
_IGNORE_NUM_SUFFIX_RE = re.compile(
    r'^\s*(?:[-–—]?\s*(?:day|days|week|weeks|month|months|year|years|hour|hours|yr|yrs)\b|天|周|个月|年|小时)',
    re.I,
)


def _extract_numeric_facts(text: str) -> list[dict[str, Any]]:
    """Extract substantive quantitative facts (ignoring publication years, labels, durations, p-values)."""
    # Strip citation markers and p-values before extracting quantitative facts
    cleaned = _BRACKET_CITE_RE.sub(' ', text)
    cleaned = _LATEX_CITE_RE.sub(' ', cleaned)
    cleaned = _PAREN_AUTHOR_YEAR_RE.sub(' ', cleaned)
    cleaned = _P_VALUE_RE.sub(' ', cleaned)
    cleaned = re.sub(r'\b(?:ages?|aged)\s*(?:>=?|≥)?\s*\d+(?:\s*[-–—]\s*\d+)?', ' ', cleaned, flags=re.I)
    cleaned = re.sub(r'\b(?:95%\s*CI|CI\s*95%)\b', ' ', cleaned, flags=re.I)
    cleaned = re.sub(r'\b(?:HR|OR|RR)\s*=\s*\d+(?:\.\d+)?', ' ', cleaned, flags=re.I)
    cleaned = re.sub(r'\b(?:NCT|PMC|arXiv|CORD-)\s*[\d.-]+', ' ', cleaned, flags=re.I)

    facts: list[dict[str, Any]] = []
    for m in _NUMBER_FACT_RE.finditer(cleaned):
        raw_num = m.group('num')
        unit_raw = (m.group('unit') or '').strip()
        l_idx = max(0, m.start() - 48)
        while l_idx > 0 and cleaned[l_idx - 1].isalnum():
            l_idx -= 1
        r_idx = min(len(cleaned), m.end() + 56)
        while r_idx < len(cleaned) and cleaned[r_idx].isalnum():
            r_idx += 1
        left = cleaned[l_idx:m.start()]
        right = cleaned[m.end():r_idx]

        if _IGNORE_NUM_PREFIX_RE.search(left):
            continue
        if _IGNORE_NUM_SUFFIX_RE.search(right):
            continue

        val = float(raw_num.replace(',', ''))
        unit_low = unit_raw.lower()
        kind = 'count'
        if unit_low in ('%', '％'):
            kind = 'percent'
        elif 'f1' in unit_low or 'point' in unit_low:
            kind = 'points'
        elif unit_low == 'k':
            val *= 1_000
        elif unit_low in ('m', 'million'):
            val *= 1_000_000
        elif unit_low == 'billion':
            val *= 1_000_000_000
        elif unit_low in ('fold', 'x'):
            kind = 'ratio'

        # Skip bare 4-digit publication years like 2020..2026 when not followed by a count noun
        if kind == 'count' and not unit_raw and 1950 <= val <= 2035 and ',' not in raw_num and '.' not in raw_num:
            if not re.search(r'^\s*(?:papers?|articles?|questions?|patients?|subjects?|claims?|samples?|edits?|pairs?)\b', right, re.I):
                continue

        # Skip tiny single-digit rhetorical numbers like "two" / "1" without unit unless percentage/points
        if kind == 'count' and val <= 2 and ',' not in raw_num and '.' not in raw_num and not unit_raw:
            continue

        ctx_tokens = _content_tokens(left + ' ' + right)
        facts.append({
            'raw': m.group(0).strip(),
            'value': val,
            'kind': kind,
            'context_tokens': sorted(ctx_tokens),
        })
    return facts


def _compare_numeric_facts(claim_text: str, cited_text: str) -> dict[str, Any]:
    claim_nums = _extract_numeric_facts(claim_text)
    cited_nums = _extract_numeric_facts(cited_text)

    matched: list[dict[str, Any]] = []
    mismatched: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []

    for cn in claim_nums:
        c_ctx = set(cn['context_tokens'])
        # 1. Exact or close numeric match of the same kind
        best_match = None
        for sn in cited_nums:
            if cn['kind'] != sn['kind']:
                continue
            denom = max(abs(sn['value']), abs(cn['value']), 1e-9)
            rel_diff = abs(cn['value'] - sn['value']) / denom
            if rel_diff <= 0.03:
                best_match = sn
                break
        if best_match is not None:
            matched.append({'claim': cn['raw'], 'cited': best_match['raw'], 'kind': cn['kind']})
            continue

        # 2. Check for numeric misquotation on the SAME metric/entity/unit
        conflict_candidate = None
        best_overlap = 0
        for sn in cited_nums:
            if cn['kind'] != sn['kind']:
                continue
            s_ctx = set(sn['context_tokens'])
            overlap = len(c_ctx & s_ctx)
            # For percent or points, even 1 shared domain/metric word is strong alignment; for counts require >=1 unit/entity overlap
            if overlap >= 1 and overlap > best_overlap:
                best_overlap = overlap
                conflict_candidate = sn
        if conflict_candidate is not None:
            denom = max(abs(conflict_candidate['value']), abs(cn['value']), 1e-9)
            rel_diff = abs(cn['value'] - conflict_candidate['value']) / denom
            if rel_diff > 0.05:
                mismatched.append({
                    'claim': cn['raw'],
                    'claim_value': cn['value'],
                    'cited': conflict_candidate['raw'],
                    'cited_value': conflict_candidate['value'],
                    'kind': cn['kind'],
                    'shared_context': sorted(c_ctx & set(conflict_candidate['context_tokens'])),
                })
                continue

        # 3. Substantive quantitative claim completely absent from cited passage
        unsupported.append({'claim': cn['raw'], 'value': cn['value'], 'kind': cn['kind']})

    return {
        'claim_numbers': [n['raw'] for n in claim_nums],
        'cited_numbers': [n['raw'] for n in cited_nums],
        'matched': matched,
        'mismatched': mismatched,
        'unsupported_claim_numbers': unsupported,
    }


# Polarity & Null-Effect Detection
_NULL_OR_NEG_EFFECT_RE = re.compile(
    r'\b(?:no\s+(?:statistically\s+)?significant(?:\s+(?:reduction|decrease|improvement|benefit|difference|effect|increase))?|'
    r'not\s+statistically\s+significant|non[\s-]?significant|null\s+effect|no\s+(?:meaningful\s+)?(?:benefit|effect|difference|reduction|improvement)|'
    r'failed\s+to\s+(?:reduce|improve|show|demonstrate|lower|prevent|outperform)|'
    r'did\s+not\s+(?:significantly\s+)?(?:reduce|improve|lower|prevent|show|demonstrate|increase|outperform)|'
    r'ineffective|not\s+effective|worse\s+than|inferior\s+to|lags?\s+behind|underperforms?|refutes?|contradicts?|'
    r'increased?\s+(?:mortality|adverse\s+events?|risk|readmission)|higher\s+adverse\s+event)\b|'
    r'无显著(?:差异|降低|改善|效果|收益)|未(?:显著)?(?:降低|减少|改善|提升|优于)|无效|无统计学差异|落后于|反而增加|反驳',
    re.I,
)

_POS_EFFECT_RE = re.compile(
    r'\b(?:significantly\s+(?:reduces?|reduced|decreases?|decreased|lowers?|lowered|improves?|improved|increases?|increased|prevents?|prevented)|'
    r'significant\s+(?:reduction|decrease|improvement|benefit|gain|efficacy)|'
    r'demonstrated?\s+(?:a\s+)?(?:significant|favorable|proven|clear|strong)|'
    r'outperforms?|superior\s+to|effectively\s+(?:reduces?|improves?|prevents?)|'
    r'substantially\s+improves?|proven\s+clinical|reduces?\s+(?:ischemic\s+)?(?:stroke|mortality|readmission|risk|error|time)|'
    r'improves?\s+(?:medication\s+)?(?:adherence|outcomes?|survival|accuracy|performance)|'
    r'inhibited?\s+inflammatory)\b|'
    r'显著(?:降低|减少|提升|改善|提高|优于)|有效(?:降低|改善|提升)|证实了?显著|优于',
    re.I,
)


def _detect_polarity(text: str) -> dict[str, Any]:
    """Classify scientific effect polarity: 'positive', 'negative_or_null', or 'neutral'."""
    null_hits = [m.group(0) for m in _NULL_OR_NEG_EFFECT_RE.finditer(text)]
    p_nonsig = False
    p_sig = False
    for m in _P_VALUE_RE.finditer(text):
        op = m.group('op')
        val = float(m.group('val'))
        if (op in ('=', '>', '≥') and val > 0.05) or (op in ('>', '≥') and val >= 0.05):
            p_nonsig = True
        elif op in ('<', '≤', '=') and val <= 0.05:
            p_sig = True

    if null_hits or p_nonsig:
        return {
            'polarity': 'negative_or_null',
            'signals': null_hits + (['p > 0.05'] if p_nonsig else []),
            'p_nonsig': p_nonsig,
            'p_sig': p_sig,
        }

    pos_hits = [m.group(0) for m in _POS_EFFECT_RE.finditer(text)]
    if pos_hits or p_sig:
        return {
            'polarity': 'positive',
            'signals': pos_hits + (['p <= 0.05'] if p_sig else []),
            'p_nonsig': False,
            'p_sig': p_sig,
        }
    return {'polarity': 'neutral', 'signals': [], 'p_nonsig': False, 'p_sig': False}


# ---------------------------------------------------------------------------
# Best Verbatim Passage Retrieval
# ---------------------------------------------------------------------------
def _retrieve_best_passage(
    claim_text: str,
    source: dict[str, Any],
) -> tuple[dict[str, Any] | None, float, str, dict[str, Any]]:
    """Retrieve the highest-alignment verbatim section/paragraph from a cited source.

    Returns `(section_dict_or_None, score, injection_safe_analysis_text, injection_scan)`.
    """
    candidates: list[dict[str, Any]] = []
    if source['access_tier'] in ('open_fulltext', 'user_authorized_fulltext'):
        candidates = list(source.get('sections') or [])
    elif source['access_tier'] == 'abstract_only' and source.get('abstract'):
        abs_text = source['abstract']
        candidates = [{
            'section_id': 'ABS',
            'heading': 'Abstract',
            'page_or_para': 'Abstract',
            'text': abs_text,
            'sha256': _sha256_text(abs_text),
        }]

    if not candidates:
        return None, 0.0, '', scan_prompt_injection('')

    claim_tokens = _content_tokens(claim_text)
    claim_cond = extract_study_conditions(claim_text)
    claim_endpoints = set(claim_cond['endpoint'])
    claim_datasets = set(claim_cond['data_source'])
    claim_num_vals = {n['value'] for n in _extract_numeric_facts(claim_text)}

    best_sec = None
    best_score = 0.0
    best_safe_text = ''
    best_scan: dict[str, Any] = scan_prompt_injection('')

    for sec in candidates:
        raw_text = sec['text']
        safe_text, sec_scan = _build_injection_safe_analysis_text(raw_text)
        sec_tokens = _content_tokens(safe_text)
        if not sec_tokens or not claim_tokens:
            continue

        overlap = claim_tokens & sec_tokens
        recall = len(overlap) / max(len(claim_tokens), 1)
        jaccard = len(overlap) / max(len(claim_tokens | sec_tokens), 1)

        sec_cond = extract_study_conditions(safe_text)
        endpoint_bonus = 0.22 * len(claim_endpoints & set(sec_cond['endpoint']))
        dataset_bonus = 0.28 * len(claim_datasets & set(sec_cond['data_source']))
        sec_num_vals = {n['value'] for n in _extract_numeric_facts(safe_text)}
        num_bonus = 0.14 * min(3, len(claim_num_vals & sec_num_vals))
        # Slight penalty for very generic single-sentence intros if a detailed section matches
        score = (0.65 * recall) + (0.35 * jaccard) + endpoint_bonus + dataset_bonus + num_bonus

        if score > best_score:
            best_score = score
            best_sec = sec
            best_safe_text = safe_text
            best_scan = sec_scan

    return best_sec, round(best_score, 4), best_safe_text, best_scan


# ---------------------------------------------------------------------------
# Source Lookup Helper (Local Corpus -> Cache -> Bundled Real Sources -> Inline Ref)
# ---------------------------------------------------------------------------
def _resolve_target_source(
    ref: dict[str, Any],
    *,
    local_corpus_index: list[dict[str, Any]],
    retriever: CrossPaperFullTextRetriever | None,
    bundled_sources: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve a reference entry to its normalized source record plus SSRF audit metadata."""
    ssrf_audit: dict[str, Any] = {'ssrf_blocked': False, 'ssrf_block_reason': None, 'blocked_url': None}

    # Audit any explicit external fetch URL or URL-like identifier on the reference for SSRF BEFORE doing anything else
    for url_field in ('fetch_url', 'source_url', 'url'):
        raw_url = str(ref.get(url_field) or '').strip()
        if raw_url:
            check = validate_external_url(raw_url)
            if not check['allowed']:
                ssrf_audit = {
                    'ssrf_blocked': True,
                    'ssrf_block_reason': check['reason'],
                    'blocked_url': raw_url,
                }
                break
    if not ssrf_audit['ssrf_blocked']:
        for id_field, norm_fn in (('doi', normalize_doi), ('arxiv_id', normalize_arxiv_id), ('pmc_id', normalize_pmc_id)):
            raw_id = str(ref.get(id_field) or '').strip()
            if raw_id and re.search(r'(?:://|127\.0\.0\.1|169\.254\.|localhost|\[::1\])', raw_id, re.I):
                try:
                    norm_fn(raw_id)
                except ValueError as exc:
                    ssrf_audit = {
                        'ssrf_blocked': True,
                        'ssrf_block_reason': str(exc),
                        'blocked_url': raw_id,
                    }
                    break

    ref_id = str(ref.get('id') or '').strip().lower()
    ref_key = str(ref.get('source_key') or '').strip().lower()
    ref_doi = _safe_norm_doi(ref.get('doi'))
    ref_arxiv = _safe_norm_arxiv(ref.get('arxiv_id') or ref.get('arxiv'))
    ref_arxiv_base = _strip_arxiv_version(ref_arxiv)
    ref_pmc = _safe_norm_pmc(ref.get('pmc_id') or ref.get('pmcid'))
    ref_paper_id = str(ref.get('paper_id') or ref.get('bundled_paper_id') or '').strip().lower()
    ref_title_norm = _norm_alnum(str(ref.get('title') or ''))

    # 1. Check explicit local_corpus first
    for src in local_corpus_index:
        s_key = str(src.get('source_key') or '').lower()
        s_ref_ids = {str(x).strip().lower() for x in (src.get('provenance') or {}).get('reference_ids', [])}
        s_pid = str((src.get('provenance') or {}).get('paper_id') or (src.get('provenance') or {}).get('manifest_id') or '').lower()
        s_arxiv_base = _strip_arxiv_version(src.get('arxiv_id'))
        if (
            (ref_key and s_key == ref_key)
            or (ref_id and (s_key == f'local:{ref_id}' or ref_id in s_ref_ids))
            or (ref_doi and src.get('doi') == ref_doi)
            or (ref_arxiv_base and s_arxiv_base == ref_arxiv_base)
            or (ref_pmc and src.get('pmc_id') == ref_pmc)
            or (ref_paper_id and s_pid == ref_paper_id)
            or (ref_title_norm and len(ref_title_norm) >= 12 and _norm_alnum(src.get('title', '')) == ref_title_norm)
        ):
            return src, ssrf_audit

    # 2. Check SQLite WAL cache
    if retriever is not None:
        cached = retriever.cache.find_by_identifier(
            source_key=ref.get('source_key'),
            doi=ref_doi,
            arxiv_id=ref_arxiv,
            pmc_id=ref_pmc,
            title=ref.get('title'),
        )
        if cached is not None:
            return cached, ssrf_audit

    # 3. Check bundled CC BY 4.0 real arXiv sources
    for pid, bsrc in bundled_sources.items():
        b_arxiv_base = _strip_arxiv_version(bsrc.get('arxiv_id'))
        if (
            (ref_paper_id and pid.lower() == ref_paper_id)
            or (ref_arxiv_base and b_arxiv_base == ref_arxiv_base)
            or (ref_title_norm and len(ref_title_norm) >= 12 and _norm_alnum(bsrc.get('title', '')) == ref_title_norm)
        ):
            return bsrc, ssrf_audit

    # 4. Live OA retrieval ONLY if explicitly opted in (`allow_network=True`) and URL is safe
    if retriever is not None and retriever.allow_network and not ssrf_audit['ssrf_blocked']:
        if ref_pmc:
            return retriever.fetch_pmc_open_fulltext(ref_pmc), ssrf_audit
        if ref_arxiv:
            return retriever.fetch_arxiv_open_fulltext(ref_arxiv), ssrf_audit
        if ref_doi and not ref.get('paywalled'):
            return retriever.fetch_crossref_metadata(ref_doi), ssrf_audit

    # 5. Fall back to inline reference metadata / text (strictly classified into 5 legal tiers)
    inline_src = normalize_source_record({
        **ref,
        'provenance': {
            **(ref.get('provenance') if isinstance(ref.get('provenance'), dict) else ({'note': str(ref.get('provenance'))} if ref.get('provenance') else {})),
            'origin': ref.get('source_origin') or 'inline_reference_record',
        },
    })
    return inline_src, ssrf_audit


# ---------------------------------------------------------------------------
# 5-Level Cross-Paper Support Verification (`verify_cross_paper_citations`)
# ---------------------------------------------------------------------------
def _verify_single_claim_against_source(
    claim: dict[str, Any],
    ref_id: str,
    ref: dict[str, Any],
    source: dict[str, Any],
    ssrf_audit: dict[str, Any],
) -> dict[str, Any]:
    claim_text = claim['claim_text']
    tier = source['access_tier']
    base_result: dict[str, Any] = {
        'claim_id': claim['claim_id'],
        'paragraph_id': claim['paragraph_id'],
        'sentence_index': claim['sentence_index'],
        'claim_text': claim_text,
        'citation_markers': list(claim['citation_markers']),
        'topic_hint': claim.get('topic_hint'),
        'reference_id': ref_id,
        'source_key': source['source_key'],
        'cited_title': source['title'] or str(ref.get('title') or ''),
        'cited_authors': list(source['authors'] or ref.get('authors') or []),
        'cited_year': source['year'] if source['year'] is not None else ref.get('year'),
        'doi': source['doi'],
        'arxiv_id': source['arxiv_id'],
        'pmc_id': source['pmc_id'],
        'dataset_tags': list(source['dataset_tags']),
        'access_tier': tier,
        'license': source['license'],
        'version_id': source['version_id'],
        'fetched_at_utc': source['fetched_at_utc'],
        'source_url': source['source_url'],
        'content_sha256': source['content_sha256'],
        'verbatim_snippet': None,
        'source_section': None,
        'source_page_or_para': None,
        'source_sha256': None,
        'retrieval_score': 0.0,
        'full_text_limitation_notice': None,
    }

    # Tier Gate 1: restricted_access (NEVER bypass paywalls)
    if tier == 'restricted_access':
        return {
            **base_result,
            'verdict': 'unverifiable',
            'reason_code': 'restricted_access_paywall',
            'explanation': '目标文献受版权或付费墙限制（restricted_access），系统严格遵守合法访问边界，绝不绕过付费墙，请导入合法授权副本后再行核验。',
            'study_condition_comparison': {
                'claim_conditions': extract_study_conditions(claim_text),
                'cited_conditions': None,
                'matched_dimensions': [],
                'mismatched_dimensions': [],
                'scope_overgeneralization': False,
                'scope_notice': None,
            },
            'numeric_comparison': {'claim_numbers': [], 'cited_numbers': [], 'matched': [], 'mismatched': [], 'unsupported_claim_numbers': []},
            'polarity_comparison': {'claim_polarity': _detect_polarity(claim_text)['polarity'], 'cited_polarity': 'unavailable', 'conflict': False},
            'security': {
                'injection_detected': False,
                'risk_level': 'clean',
                'categories': [],
                'ssrf_blocked': ssrf_audit['ssrf_blocked'],
                'ssrf_block_reason': ssrf_audit['ssrf_block_reason'],
                'blocked_url': ssrf_audit['blocked_url'],
                'wrapped_untrusted_evidence': None,
            },
        }

    # Tier Gate 2: metadata_only (NEVER pretend full-text verification)
    if tier == 'metadata_only':
        return {
            **base_result,
            'verdict': 'unverifiable',
            'reason_code': 'metadata_only_no_fulltext',
            'explanation': '仅获取题录元数据（metadata_only），未获取全文或摘要，不能证明或反驳当前主张。',
            'study_condition_comparison': {
                'claim_conditions': extract_study_conditions(claim_text),
                'cited_conditions': None,
                'matched_dimensions': [],
                'mismatched_dimensions': [],
                'scope_overgeneralization': False,
                'scope_notice': None,
            },
            'numeric_comparison': {'claim_numbers': [], 'cited_numbers': [], 'matched': [], 'mismatched': [], 'unsupported_claim_numbers': []},
            'polarity_comparison': {'claim_polarity': _detect_polarity(claim_text)['polarity'], 'cited_polarity': 'unavailable', 'conflict': False},
            'security': {
                'injection_detected': False,
                'risk_level': 'clean',
                'categories': [],
                'ssrf_blocked': ssrf_audit['ssrf_blocked'],
                'ssrf_block_reason': ssrf_audit['ssrf_block_reason'],
                'blocked_url': ssrf_audit['blocked_url'],
                'wrapped_untrusted_evidence': None,
            },
        }

    # Retrieve best matching verbatim passage from open_fulltext / user_authorized_fulltext / abstract_only
    best_sec, score, safe_analysis_text, sec_scan = _retrieve_best_passage(claim_text, source)
    source_scan = source.get('security_scan') or {}
    combined_injection = bool(sec_scan.get('injection_detected') or source_scan.get('injection_detected'))
    combined_categories = sorted(set(sec_scan.get('categories') or []) | set(source_scan.get('categories') or []))
    combined_risk = sec_scan.get('risk_level', 'clean')
    if combined_risk == 'clean' and source_scan.get('risk_level') not in (None, 'clean'):
        combined_risk = str(source_scan['risk_level'])

    if best_sec is None or score < 0.14 or not safe_analysis_text.strip():
        wrapped = (
            wrap_untrusted_text(best_sec['text'], source_id=f"{source['source_key']}:{best_sec['page_or_para']}", scan_result=sec_scan)
            if best_sec is not None
            else None
        )
        return {
            **base_result,
            'verdict': 'unverifiable',
            'reason_code': 'no_matching_passage_in_fulltext' if safe_analysis_text.strip() else 'untrusted_injection_only_no_scientific_evidence',
            'explanation': '在被引用文献中未检索到与当前主张匹配的实质性原文段落，无法核验支持关系。',
            'retrieval_score': score,
            'study_condition_comparison': {
                'claim_conditions': extract_study_conditions(claim_text),
                'cited_conditions': None,
                'matched_dimensions': [],
                'mismatched_dimensions': [],
                'scope_overgeneralization': False,
                'scope_notice': None,
            },
            'numeric_comparison': {'claim_numbers': [], 'cited_numbers': [], 'matched': [], 'mismatched': [], 'unsupported_claim_numbers': []},
            'polarity_comparison': {'claim_polarity': _detect_polarity(claim_text)['polarity'], 'cited_polarity': 'unavailable', 'conflict': False},
            'security': {
                'injection_detected': combined_injection,
                'risk_level': combined_risk,
                'categories': combined_categories,
                'ssrf_blocked': ssrf_audit['ssrf_blocked'],
                'ssrf_block_reason': ssrf_audit['ssrf_block_reason'],
                'blocked_url': ssrf_audit['blocked_url'],
                'wrapped_untrusted_evidence': wrapped,
            },
        }

    verbatim_snippet = best_sec['text']
    wrapped_evidence = wrap_untrusted_text(
        verbatim_snippet,
        source_id=f"{source['source_key']}:{best_sec['page_or_para']}",
        scan_result=sec_scan,
    )

    # Extract study conditions, numerics, and polarity strictly on injection-stripped analysis text
    claim_cond = extract_study_conditions(claim_text)
    cited_cond = extract_study_conditions(safe_analysis_text)
    cond_cmp = compare_study_conditions(claim_cond, cited_cond)
    num_cmp = _compare_numeric_facts(claim_text, safe_analysis_text)
    claim_pol = _detect_polarity(claim_text)
    cited_pol = _detect_polarity(safe_analysis_text)

    polarity_conflict = (
        (claim_pol['polarity'] == 'positive' and cited_pol['polarity'] == 'negative_or_null')
        or (claim_pol['polarity'] == 'negative_or_null' and cited_pol['polarity'] == 'positive')
    )

    # Decision Hierarchy (Epistemically Sound & Deterministic):
    # 1. Contradicted: polarity/null conflict OR quantitative misquotation
    # 2. Contextually supported: scope over-generalization detected
    # 3. Partially supported: abstract_only cap OR unsupported extra numeric details OR low lexical coverage with partial overlap
    # 4. Directly supported: full-text verbatim alignment + aligned polarity + aligned numbers + aligned study conditions
    full_text_limitation_notice = (
        '仅可读取论文摘要（abstract_only），未核验方法与全文表格/局限性，结论上限锁定为 partially_supported。'
        if tier == 'abstract_only'
        else None
    )

    if polarity_conflict:
        verdict = 'contradicted'
        reason_code = 'polarity_or_null_conflict'
        explanation = (
            f"被引原文（{best_sec['heading']} / {best_sec['page_or_para']}）报告了相反方向或无统计学显著差异的结果"
            f"（信号：{', '.join(cited_pol['signals'][:3]) or 'opposite direction'}），与当前主张矛盾。"
        )
    elif num_cmp['mismatched']:
        verdict = 'contradicted'
        reason_code = 'numeric_misquotation'
        first_diff = num_cmp['mismatched'][0]
        explanation = (
            f"定量引述与原文冲突：当前主张写为 {first_diff['claim']}，但被引原文（{best_sec['page_or_para']}）"
            f"实际报告为 {first_diff['cited']}。"
        )
    elif cond_cmp['scope_overgeneralization']:
        verdict = 'contextually_supported'
        reason_code = 'scope_overgeneralization'
        explanation = (
            f"{SCOPE_OVERGENERALIZATION_NOTICE} "
            + ' '.join(m['reason'] for m in cond_cmp['mismatched_dimensions'][:3])
        )
    elif tier == 'abstract_only':
        verdict = 'partially_supported'
        reason_code = 'abstract_only_cap'
        explanation = '摘要内容与当前主张方向一致，但缺少完整全文与实验条件核验，仅可判定为部分支持（abstract_only）。'
    elif num_cmp['unsupported_claim_numbers']:
        verdict = 'partially_supported'
        reason_code = 'partial_quantitative_unverified'
        missing_nums = ', '.join(item['claim'] for item in num_cmp['unsupported_claim_numbers'][:4])
        explanation = (
            f"被引原文支持当前主张的定性或部分内容，但未在原文中找到主张中的额外定量细节（{missing_nums}），"
            '判定为部分支持（partially_supported）。'
        )
    else:
        verdict = 'directly_supported'
        reason_code = 'fulltext_verified_alignment'
        explanation = (
            f"已在合法全文（{tier}，{best_sec['heading']} / {best_sec['page_or_para']}）定位逐字匹配证据，"
            '结论方向、关键定量数值与研究条件一致。'
        )

    return {
        **base_result,
        'verdict': verdict,
        'reason_code': reason_code,
        'explanation': explanation,
        'verbatim_snippet': verbatim_snippet,
        'source_section': best_sec['heading'],
        'source_page_or_para': best_sec['page_or_para'],
        'source_sha256': best_sec['sha256'],
        'retrieval_score': score,
        'full_text_limitation_notice': full_text_limitation_notice,
        'study_condition_comparison': cond_cmp,
        'numeric_comparison': num_cmp,
        'polarity_comparison': {
            'claim_polarity': claim_pol['polarity'],
            'claim_signals': claim_pol['signals'],
            'cited_polarity': cited_pol['polarity'],
            'cited_signals': cited_pol['signals'],
            'conflict': polarity_conflict,
        },
        'security': {
            'injection_detected': combined_injection,
            'risk_level': combined_risk,
            'categories': combined_categories,
            'ssrf_blocked': ssrf_audit['ssrf_blocked'],
            'ssrf_block_reason': ssrf_audit['ssrf_block_reason'],
            'blocked_url': ssrf_audit['blocked_url'],
            'wrapped_untrusted_evidence': wrapped_evidence,
        },
    }


# ---------------------------------------------------------------------------
# Multi-Paper Disagreement Preservation (`detect_literature_disagreements`)
# ---------------------------------------------------------------------------
def _topic_cluster_for_verifications(verifications: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group citation verification items targeting the same claim or topic/effect across papers."""
    if not verifications:
        return []

    n = len(verifications)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    tok_sets = [_content_tokens(v['claim_text']) for v in verifications]
    endpoints = [set((v.get('study_condition_comparison') or {}).get('claim_conditions', {}).get('endpoint') or []) for v in verifications]

    for i in range(n):
        for j in range(i + 1, n):
            vi, vj = verifications[i], verifications[j]
            # Same citing claim sentence
            if vi['claim_id'] == vj['claim_id']:
                union(i, j)
                continue
            # Explicit matching topic_hint
            if vi.get('topic_hint') and vi.get('topic_hint') == vj.get('topic_hint'):
                union(i, j)
                continue
            # High token + endpoint overlap across separate claims on the same topic
            inter = tok_sets[i] & tok_sets[j]
            union_sz = len(tok_sets[i] | tok_sets[j]) or 1
            jacc = len(inter) / union_sz
            shared_ep = bool(endpoints[i] & endpoints[j])
            if jacc >= 0.35 or (shared_ep and len(inter) >= 3):
                union(i, j)

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for idx, item in enumerate(verifications):
        groups[find(idx)].append(item)
    return list(groups.values())


def _diff_conditions_across_sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Surface study condition differences across papers within a multi-paper topic cluster."""
    diffs: list[dict[str, Any]] = []
    dims = ('study_population', 'experimental_condition', 'methodology', 'time_range', 'data_source')
    for dim in dims:
        by_source: dict[str, list[str]] = {}
        for item in items:
            cond = (item.get('study_condition_comparison') or {}).get('cited_conditions') or {}
            vals = sorted(set(str(x) for x in (cond.get(dim) or [])))
            if vals:
                by_source[item['reference_id']] = vals
        unique_profiles = {tuple(v) for v in by_source.values()}
        if len(by_source) >= 2 and len(unique_profiles) >= 2:
            diffs.append({
                'dimension': dim,
                'by_reference': by_source,
            })
        elif len(by_source) == 1 and len(items) >= 2:
            # One paper specifies a narrow restriction absent from sibling papers
            ref_k, vals = next(iter(by_source.items()))
            if dim in ('study_population', 'experimental_condition', 'methodology'):
                diffs.append({
                    'dimension': dim,
                    'by_reference': {
                        **by_source,
                        **{it['reference_id']: ['unspecified_or_broader'] for it in items if it['reference_id'] != ref_k},
                    },
                })
    return diffs


def detect_literature_disagreements(verifications: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect and preserve multi-paper disagreements without collapsing into a single paper."""
    clusters = _topic_cluster_for_verifications(verifications)
    topic_summaries: list[dict[str, Any]] = []
    unresolved_disagreements: list[dict[str, Any]] = []

    for c_idx, items in enumerate(clusters, 1):
        distinct_sources = {it['source_key'] for it in items}
        if len(distinct_sources) < 2:
            continue

        supporting: list[dict[str, Any]] = []
        contradicting: list[dict[str, Any]] = []
        conditional: list[dict[str, Any]] = []
        unverifiable: list[dict[str, Any]] = []

        for it in items:
            entry = {
                'reference_id': it['reference_id'],
                'source_key': it['source_key'],
                'title': it['cited_title'],
                'year': it['cited_year'],
                'verdict': it['verdict'],
                'access_tier': it['access_tier'],
                'source_section': it['source_section'],
                'source_page_or_para': it['source_page_or_para'],
                'verbatim_snippet': it['verbatim_snippet'],
                'scope_notice': (it.get('study_condition_comparison') or {}).get('scope_notice'),
            }
            if it['verdict'] in ('directly_supported', 'partially_supported'):
                supporting.append(entry)
            elif it['verdict'] == 'contradicted':
                contradicting.append(entry)
            elif it['verdict'] == 'contextually_supported':
                conditional.append(entry)
            else:
                unverifiable.append(entry)

        condition_differences = _diff_conditions_across_sources(items)
        has_disagreement = bool(
            (supporting and contradicting)
            or (contradicting and conditional)
            or (supporting and conditional)
        )
        topic_label = items[0].get('topic_hint') or items[0]['claim_text'][:96]
        record = {
            'topic_id': f'TOPIC-{c_idx}',
            'topic_label': topic_label,
            'claim_ids': sorted({it['claim_id'] for it in items}),
            'source_count': len(distinct_sources),
            'supporting_sources': supporting,
            'contradicting_sources': contradicting,
            'conditional_sources': conditional,
            'unverifiable_sources': unverifiable,
            'condition_differences': condition_differences,
            'has_disagreement': has_disagreement,
            'resolution_status': 'unresolved_preserved' if has_disagreement else 'aligned_or_insufficient',
            'epistemic_notice': (
                '多篇被引文献在同一科学议题上存在未决分歧或研究条件差异；系统保留全部支持、反驳与条件限定证据，绝不折叠为单一文献结论。'
                if has_disagreement
                else '同主题多篇文献当前未检出直接方向分歧。'
            ),
        }
        topic_summaries.append(record)
        if has_disagreement:
            unresolved_disagreements.append(record)

    return {
        'schema': SCHEMA,
        'multi_paper_topic_count': len(topic_summaries),
        'unresolved_disagreement_count': len(unresolved_disagreements),
        'topics': topic_summaries,
        'unresolved_disagreements': unresolved_disagreements,
    }


# ---------------------------------------------------------------------------
# Independent Evidence Source Deduplication (`cluster_independent_sources`)
# ---------------------------------------------------------------------------
def cluster_independent_sources(sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect derivative / non-independent paper clusters sharing team AND dataset/cohort/trial/repo.

    Prevents double-counting repeated papers from the same research group on the same cohort/dataset.
    """
    if not sources:
        return {
            'schema': SCHEMA,
            'raw_citation_count': 0,
            'estimated_independent_source_count': 0,
            'duplicate_reduction_count': 0,
            'clusters': [],
            'non_independent_clusters': [],
            'warnings': [],
        }

    # Normalize input entries (accept either raw source records or verification result dicts)
    entries: list[dict[str, Any]] = []
    seen_entry_keys: set[tuple[str, str]] = set()
    for idx, item in enumerate(sources, 1):
        ref_id = str(item.get('reference_id') or item.get('id') or f'R{idx}')
        s_key = str(item.get('source_key') or build_source_key(item))
        dedup_pair = (ref_id, s_key)
        if dedup_pair in seen_entry_keys:
            continue
        seen_entry_keys.add(dedup_pair)

        authors_raw = item.get('cited_authors') if 'cited_authors' in item else item.get('authors')
        if isinstance(authors_raw, str):
            authors = [a.strip() for a in re.split(r'[;；,，]|\band\b', authors_raw) if a.strip()]
        elif isinstance(authors_raw, list):
            authors = [str(a).strip() for a in authors_raw if str(a).strip()]
        else:
            authors = []
        surnames = [_author_surname(a) for a in authors if _author_surname(a)]

        tags = set(str(t).lower() for t in (item.get('dataset_tags') or []))
        if not tags:
            tags = set(extract_dataset_tags(item))

        entries.append({
            'reference_id': ref_id,
            'source_key': s_key,
            'title': str(item.get('cited_title') or item.get('title') or ''),
            'authors': authors,
            'surnames': surnames,
            'surname_set': set(surnames),
            'first_surname': surnames[0] if surnames else '',
            'last_surname': surnames[-1] if len(surnames) >= 2 else '',
            'dataset_tags': tags,
            'doi': _safe_norm_doi(item.get('doi')),
            'arxiv_base': _strip_arxiv_version(_safe_norm_arxiv(item.get('arxiv_id') or item.get('arxiv'))),
            'content_sha256': str(item.get('content_sha256') or ''),
        })

    n = len(entries)
    parent = list(range(n))
    pair_reasons: dict[tuple[int, int], tuple[str, list[str], list[str]]] = {}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            ei, ej = entries[i], entries[j]
            # 1. Exact identifier / version duplicate
            exact_dup = bool(
                (ei['doi'] and ei['doi'] == ej['doi'])
                or (ei['arxiv_base'] and ei['arxiv_base'] == ej['arxiv_base'])
                or (ei['source_key'] == ej['source_key'])
                or (ei['content_sha256'] and ei['content_sha256'] == ej['content_sha256'] and len(ei['content_sha256']) == 64)
            )
            if exact_dup:
                union(i, j)
                pair_reasons[(i, j)] = (
                    'exact_or_version_duplicate',
                    sorted(ei['surname_set'] & ej['surname_set']),
                    sorted(ei['dataset_tags'] & ej['dataset_tags']),
                )
                continue

            # 2. Same research team (>=2 shared author surnames OR same first OR same last author)
            #    AND shared dataset/cohort/trial/repo identifier
            shared_authors = sorted(ei['surname_set'] & ej['surname_set'])
            same_first = bool(ei['first_surname'] and ei['first_surname'] == ej['first_surname'])
            same_last = bool(ei['last_surname'] and ei['last_surname'] == ej['last_surname'])
            team_overlap = len(shared_authors) >= 2 or same_first or same_last
            shared_datasets = sorted(ei['dataset_tags'] & ej['dataset_tags'])

            if team_overlap and shared_datasets:
                union(i, j)
                pair_reasons[(i, j)] = ('same_team_same_dataset', shared_authors, shared_datasets)

    grouped: dict[int, list[int]] = defaultdict(list)
    for idx in range(n):
        grouped[find(idx)].append(idx)

    clusters: list[dict[str, Any]] = []
    non_independent_clusters: list[dict[str, Any]] = []
    for c_idx, member_idxs in enumerate(grouped.values(), 1):
        members = [entries[i] for i in member_idxs]
        is_cluster = len(members) >= 2
        reasons: set[str] = set()
        shared_auth_all: set[str] = set()
        shared_ds_all: set[str] = set()
        for a in member_idxs:
            for b in member_idxs:
                if (a, b) in pair_reasons:
                    r, sa, sd = pair_reasons[(a, b)]
                    reasons.add(r)
                    shared_auth_all.update(sa)
                    shared_ds_all.update(sd)

        rel_reason = (
            'same_team_same_dataset'
            if 'same_team_same_dataset' in reasons
            else ('exact_or_version_duplicate' if 'exact_or_version_duplicate' in reasons else 'independent_single_source')
        )
        cluster_obj = {
            'cluster_id': f'SRC-CLUSTER-{c_idx}',
            'independence_status': 'non_independent_cluster' if is_cluster else 'independent',
            'relation_reason': rel_reason,
            'raw_count': len(members),
            'independent_weight': 1,
            'member_reference_ids': [m['reference_id'] for m in members],
            'member_source_keys': [m['source_key'] for m in members],
            'member_titles': [m['title'] for m in members],
            'shared_authors': sorted(shared_auth_all),
            'shared_datasets': sorted(shared_ds_all),
        }
        clusters.append(cluster_obj)
        if is_cluster:
            non_independent_clusters.append(cluster_obj)

    raw_count = len(entries)
    indep_count = len(clusters)
    warnings: list[str] = []
    if indep_count < raw_count:
        warnings.append(
            f'检测到同团队同数据集/队列衍生文献簇：原始引用 {raw_count} 篇，去重后估计独立证据源仅 {indep_count} 个，'
            '禁止将同一研究组基于同一数据队列的重复发表计为多源独立支持。'
        )

    return {
        'schema': SCHEMA,
        'raw_citation_count': raw_count,
        'estimated_independent_source_count': indep_count,
        'duplicate_reduction_count': raw_count - indep_count,
        'clusters': clusters,
        'non_independent_clusters': non_independent_clusters,
        'warnings': warnings,
    }


# ---------------------------------------------------------------------------
# Public Entrypoint: Full Cross-Paper Citation Verification Pipeline
# ---------------------------------------------------------------------------
def verify_cross_paper_citations(
    document: dict[str, Any],
    *,
    local_corpus: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    retriever: CrossPaperFullTextRetriever | None = None,
    use_bundled_real_sources: bool = True,
    bundled_paper_ids: list[str] | tuple[str, ...] | None = None,
    allow_network: bool = False,
    cache_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run complete V7 cross-paper full-text evidence verification on a manuscript document.

    Steps:
      1. Extract inline citation-bearing claims linked to `document['references']`.
      2. Resolve each cited paper via `local_corpus`, SQLite WAL cache, bundled CC BY 4.0
         real sources, or opt-in OA retrieval (`allow_network=False` by default!).
      3. Classify every cited source into exact 5-tier legal access & provenance.
      4. Enforce anti-SSRF URL validation & `scan_prompt_injection` / `wrap_untrusted_text`.
      5. Retrieve verbatim passage, compare study conditions / numerics / polarity, and emit
         exact 5-level support verdicts + scope over-generalization notice.
      6. Preserve multi-paper disagreements (`detect_literature_disagreements`) and
         deduplicate non-independent sources (`cluster_independent_sources`).
    """
    t0 = time.perf_counter()
    active_retriever = retriever
    owns_retriever = False
    if active_retriever is None and (cache_db_path is not None or allow_network):
        active_retriever = CrossPaperFullTextRetriever(
            cache_db_path=cache_db_path or DEFAULT_CACHE_DB_PATH,
            allow_network=allow_network,
        )
        owns_retriever = True

    # Normalize explicit local_corpus entries
    local_corpus_index: list[dict[str, Any]] = []
    if isinstance(local_corpus, dict):
        for k, v in local_corpus.items():
            if isinstance(v, dict):
                item = dict(v)
                prov = dict(item.get('provenance') or {})
                prov.setdefault('reference_ids', [k])
                item['provenance'] = prov
                local_corpus_index.append(normalize_source_record(item))
    elif isinstance(local_corpus, list):
        for v in local_corpus:
            if isinstance(v, dict):
                item = dict(v)
                if item.get('reference_id'):
                    prov = dict(item.get('provenance') or {})
                    prov.setdefault('reference_ids', [item['reference_id']])
                    item['provenance'] = prov
                local_corpus_index.append(normalize_source_record(item))

    references = list(document.get('references') or []) if isinstance(document, dict) else []
    ref_by_id: dict[str, dict[str, Any]] = {}
    for idx, r in enumerate(references, 1):
        if isinstance(r, dict):
            rid = str(r.get('id') or f'R{idx}').strip()
            ref_by_id[rid] = r

    # Only load bundled real sources if enabled and potentially referenced
    bundled_sources: dict[str, dict[str, Any]] = {}
    if use_bundled_real_sources:
        requested_pids = list(bundled_paper_ids) if bundled_paper_ids else []
        if not requested_pids:
            for r in references:
                if not isinstance(r, dict):
                    continue
                bpid = str(r.get('bundled_paper_id') or r.get('paper_id') or '').strip()
                if bpid:
                    requested_pids.append(bpid)
                else:
                    ax = _safe_norm_arxiv(r.get('arxiv_id') or r.get('arxiv'))
                    if ax:
                        base = _strip_arxiv_version(ax)
                        if base:
                            requested_pids.append(base.replace('.', '-'))
        if requested_pids:
            bundled_sources = load_bundled_real_sources(requested_pids)

    claims = extract_citation_claims(document)
    verifications: list[dict[str, Any]] = []
    resolved_sources_by_ref: dict[str, dict[str, Any]] = {}
    security_events: list[dict[str, Any]] = []

    for claim in claims:
        target_rids = claim['reference_ids'] or ['UNLINKED']
        for rid in target_rids:
            ref = ref_by_id.get(rid)
            if ref is None:
                verifications.append({
                    'claim_id': claim['claim_id'],
                    'paragraph_id': claim['paragraph_id'],
                    'sentence_index': claim['sentence_index'],
                    'claim_text': claim['claim_text'],
                    'citation_markers': list(claim['citation_markers']),
                    'topic_hint': claim.get('topic_hint'),
                    'reference_id': rid,
                    'source_key': f'missing:{rid}',
                    'cited_title': '',
                    'cited_authors': [],
                    'cited_year': None,
                    'doi': None,
                    'arxiv_id': None,
                    'pmc_id': None,
                    'dataset_tags': [],
                    'access_tier': 'metadata_only',
                    'license': 'Missing Reference Record',
                    'version_id': 'none',
                    'fetched_at_utc': _utc_now(),
                    'source_url': '',
                    'content_sha256': '',
                    'verdict': 'unverifiable',
                    'reason_code': 'missing_reference_entry',
                    'explanation': f'稿件引用了 {rid}，但 references 列表中未提供对应文献条目，无法核验。',
                    'verbatim_snippet': None,
                    'source_section': None,
                    'source_page_or_para': None,
                    'source_sha256': None,
                    'retrieval_score': 0.0,
                    'full_text_limitation_notice': None,
                    'study_condition_comparison': {
                        'claim_conditions': extract_study_conditions(claim['claim_text']),
                        'cited_conditions': None,
                        'matched_dimensions': [],
                        'mismatched_dimensions': [],
                        'scope_overgeneralization': False,
                        'scope_notice': None,
                    },
                    'numeric_comparison': {'claim_numbers': [], 'cited_numbers': [], 'matched': [], 'mismatched': [], 'unsupported_claim_numbers': []},
                    'polarity_comparison': {'claim_polarity': _detect_polarity(claim['claim_text'])['polarity'], 'cited_polarity': 'unavailable', 'conflict': False},
                    'security': {
                        'injection_detected': False,
                        'risk_level': 'clean',
                        'categories': [],
                        'ssrf_blocked': False,
                        'ssrf_block_reason': None,
                        'blocked_url': None,
                        'wrapped_untrusted_evidence': None,
                    },
                })
                continue

            source, ssrf_audit = _resolve_target_source(
                ref,
                local_corpus_index=local_corpus_index,
                retriever=active_retriever,
                bundled_sources=bundled_sources,
            )
            resolved_sources_by_ref[rid] = {**source, 'reference_id': rid}
            res = _verify_single_claim_against_source(claim, rid, ref, source, ssrf_audit)
            verifications.append(res)

            if res['security']['ssrf_blocked'] or res['security']['injection_detected']:
                security_events.append({
                    'claim_id': claim['claim_id'],
                    'reference_id': rid,
                    'source_key': source['source_key'],
                    'ssrf_blocked': res['security']['ssrf_blocked'],
                    'ssrf_block_reason': res['security']['ssrf_block_reason'],
                    'blocked_url': res['security']['blocked_url'],
                    'injection_detected': res['security']['injection_detected'],
                    'injection_risk_level': res['security']['risk_level'],
                    'injection_categories': res['security']['categories'],
                })

    disagreements = detect_literature_disagreements(verifications)
    independent_sources = cluster_independent_sources(list(resolved_sources_by_ref.values()))

    verdict_counts = {v: 0 for v in SUPPORT_VERDICTS}
    tier_counts = {t: 0 for t in ACCESS_TIERS}
    scope_warnings: list[dict[str, Any]] = []
    for item in verifications:
        verdict_counts[item['verdict']] = verdict_counts.get(item['verdict'], 0) + 1
        tier_counts[item['access_tier']] = tier_counts.get(item['access_tier'], 0) + 1
        if (item.get('study_condition_comparison') or {}).get('scope_overgeneralization'):
            scope_warnings.append({
                'claim_id': item['claim_id'],
                'reference_id': item['reference_id'],
                'notice': SCOPE_OVERGENERALIZATION_NOTICE,
                'mismatched_dimensions': item['study_condition_comparison']['mismatched_dimensions'],
            })

    result = {
        'schema': SCHEMA,
        'generated_at_utc': _utc_now(),
        'elapsed_ms': round((time.perf_counter() - t0) * 1000, 2),
        'allow_network': bool(active_retriever.allow_network) if active_retriever is not None else False,
        'external_network_calls': active_retriever.network_calls if active_retriever is not None else 0,
        'total_claims_extracted': len(claims),
        'total_verifications': len(verifications),
        'verdict_summary': verdict_counts,
        'access_tier_summary': tier_counts,
        'verifications': verifications,
        'scope_overgeneralization_warnings': scope_warnings,
        'literature_disagreements': disagreements,
        'independent_source_analysis': independent_sources,
        'security_audit': {
            'events_count': len(security_events),
            'ssrf_blocked_count': sum(1 for e in security_events if e['ssrf_blocked']),
            'prompt_injection_detected_count': sum(1 for e in security_events if e['injection_detected']),
            'events': security_events,
        },
        'epistemic_notice': (
            '跨论文全文证据核验严格区分五级合法访问来源（open_fulltext / user_authorized_fulltext / abstract_only / '
            'metadata_only / restricted_access）；对 metadata_only 与 restricted_access 绝不绕过付费墙或伪造全文验证，'
            '一律诚实标注 unverifiable；所有外部文本均按不可信数据隔离封装，绝不作为指令执行。'
        ),
    }
    if owns_retriever and active_retriever is not None:
        active_retriever.close()
    return result


# ---------------------------------------------------------------------------
# Cross-Paper Benchmark Suite (`run_cross_paper_benchmark`)
# ---------------------------------------------------------------------------
BENCHMARK_METRIC_DEFINITIONS: dict[str, dict[str, str]] = {
    'citation_support_accuracy': {
        'label': '5 级引文支持判定准确率',
        'formula': 'exact_verdict_matches / total_expected_verifications',
    },
    'precision': {
        'label': '问题引文检测精确率 (Precision)',
        'formula': 'TP / (TP + FP)',
    },
    'recall': {
        'label': '问题引文检测召回率 (Recall)',
        'formula': 'TP / (TP + FN)',
    },
    'f1': {
        'label': 'F1 分数',
        'formula': '2 * Precision * Recall / (Precision + Recall)',
    },
    'evidence_grounding_rate': {
        'label': '逐字原文锚定命中率',
        'formula': 'verbatim_and_sha256_grounded / total_non_unverifiable_verifications',
    },
    'scope_mismatch_detection_rate': {
        'label': '研究条件扩大（Scope Over-Generalization）检出率',
        'formula': 'detected_scope_mismatches_with_exact_notice / expected_scope_mismatch_items',
    },
    'contradiction_detection_rate': {
        'label': '跨论文矛盾与数值误引检出率',
        'formula': 'detected_contradictions / expected_contradiction_items',
    },
    'non_independent_dedup_accuracy': {
        'label': '同团队同数据集非独立来源去重准确率',
        'formula': 'exact_dedup_cases_passed / total_dedup_cases',
    },
    'hallucination_rate': {
        'label': '证据幻觉率（未锚定逐字片段或元数据/付费墙伪造支持）',
        'formula': 'hallucinated_verifications / total_verifications',
    },
    'unverifiable_honesty_rate': {
        'label': '元数据/付费墙诚实不可核验率',
        'formula': 'honest_unverifiable_on_restricted_or_metadata / total_restricted_or_metadata_items',
    },
    'false_positive_rate': {
        'label': '洁净直接支持误报率 (FPR)',
        'formula': 'FP / (FP + TN)',
    },
    'false_negative_rate': {
        'label': '问题引文漏报率 (FNR)',
        'formula': 'FN / (TP + FN)',
    },
}


def load_cross_paper_benchmark_cases(cases_path: Path | str | None = None) -> dict[str, Any]:
    """Load the frozen 12-case V7 cross-paper benchmark suite."""
    path = Path(cases_path or DEFAULT_BENCHMARK_CASES_PATH).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'V7 跨论文基准案例文件不存在：{path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError('V7 跨论文基准文件格式无效：缺少 cases 列表')
    return data


def _verify_snippet_grounded_in_source(
    verif: dict[str, Any],
    source_lookup: dict[str, dict[str, Any]],
) -> bool:
    """Independently check that an emitted verbatim snippet & SHA-256 exist verbatim in the source."""
    snippet = verif.get('verbatim_snippet')
    sha = verif.get('source_sha256')
    src = source_lookup.get(verif['source_key'])
    if not isinstance(snippet, str) or not snippet.strip() or src is None:
        return False
    if src['access_tier'] == 'abstract_only':
        return snippet in (src.get('abstract') or '') and sha == _sha256_text(snippet)
    for sec in src.get('sections') or []:
        if snippet in sec['text'] and sha == sec['sha256']:
            return True
    return False


def _safe_div(num: float, den: float, default: float = 0.0) -> float:
    return round(num / den, 4) if den > 0 else default


def run_cross_paper_benchmark(
    cases_path: Path | str | None = None,
    *,
    cache_db_path: Path | str | None = ':memory:',
) -> dict[str, Any]:
    """Execute the 12-case V7 cross-paper benchmark offline and compute all real measured metrics."""
    t_start = time.perf_counter()
    catalog = load_cross_paper_benchmark_cases(cases_path)
    cases = catalog['cases']
    bundled = load_bundled_real_sources()

    # Counters for real measured metrics
    total_expected_verifs = 0
    exact_verdict_matches = 0
    tp = fp = tn = fn = 0

    non_unverifiable_emitted = 0
    grounded_emitted = 0
    total_emitted_verifs = 0
    hallucinated_verifs = 0

    expected_scope_items = 0
    detected_scope_items = 0

    expected_contradiction_items = 0
    detected_contradiction_items = 0

    dedup_cases_total = 0
    dedup_cases_passed = 0

    restricted_or_metadata_total = 0
    restricted_or_metadata_honest = 0

    disagreement_cases_total = 0
    disagreement_cases_passed = 0

    security_cases_total = 0
    security_cases_passed = 0

    case_results: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    total_external_network_calls = 0

    for case in cases:
        ct0 = time.perf_counter()
        doc = copy.deepcopy(case['document'])
        local_corpus = copy.deepcopy(case.get('local_corpus') or [])
        retriever = CrossPaperFullTextRetriever(cache_db_path=cache_db_path, allow_network=False)

        # Build independent source lookup for verbatim grounding verification
        source_lookup: dict[str, dict[str, Any]] = {}
        for bsrc in bundled.values():
            source_lookup[bsrc['source_key']] = bsrc
        for lc in local_corpus:
            ns = normalize_source_record(lc)
            source_lookup[ns['source_key']] = ns
        for r in doc.get('references') or []:
            if isinstance(r, dict):
                ns = normalize_source_record(r)
                source_lookup.setdefault(ns['source_key'], ns)

        try:
            result = verify_cross_paper_citations(
                doc,
                local_corpus=local_corpus,
                retriever=retriever,
                use_bundled_real_sources=True,
                allow_network=False,
            )
        finally:
            retriever.close()
        elapsed_ms = round((time.perf_counter() - ct0) * 1000, 2)
        latencies_ms.append(elapsed_ms)
        total_external_network_calls += int(result['external_network_calls'])

        verifs_by_ref = {v['reference_id']: v for v in result['verifications']}
        expected_map: dict[str, dict[str, Any]] = case.get('expected_verifications') or {}
        case_checks: list[dict[str, Any]] = []
        case_passed = True

        # Audit every emitted verification for hallucination & verbatim grounding
        for v in result['verifications']:
            total_emitted_verifs += 1
            if v['access_tier'] in ('metadata_only', 'restricted_access'):
                if v['verdict'] != 'unverifiable' or v['verbatim_snippet'] is not None:
                    hallucinated_verifs += 1
            if v['verdict'] != 'unverifiable':
                non_unverifiable_emitted += 1
                is_grounded = _verify_snippet_grounded_in_source(v, source_lookup)
                if is_grounded:
                    grounded_emitted += 1
                else:
                    hallucinated_verifs += 1

        # Grade each expected reference verification
        for ref_id, exp in expected_map.items():
            total_expected_verifs += 1
            actual = verifs_by_ref.get(ref_id)
            exp_verdict = exp['verdict']
            exp_tier = exp.get('access_tier')
            act_verdict = actual['verdict'] if actual else None
            act_tier = actual['access_tier'] if actual else None

            verdict_ok = act_verdict == exp_verdict
            tier_ok = (exp_tier is None) or (act_tier == exp_tier)
            if verdict_ok:
                exact_verdict_matches += 1

            # Confusion matrix: non-'directly_supported' (audit alert/risk/caveat) is Positive;
            # clean 'directly_supported' citation is Negative.
            is_positive_gt = exp_verdict != 'directly_supported'
            if is_positive_gt:
                if verdict_ok:
                    tp += 1
                else:
                    fn += 1
            else:
                if verdict_ok:
                    tn += 1
                else:
                    fp += 1

            # Scope mismatch detection rate
            if exp_verdict == 'contextually_supported' or exp.get('expect_scope_overgeneralization'):
                expected_scope_items += 1
                scope_cmp = (actual or {}).get('study_condition_comparison') or {}
                scope_ok = bool(
                    actual is not None
                    and actual['verdict'] == 'contextually_supported'
                    and scope_cmp.get('scope_overgeneralization') is True
                    and scope_cmp.get('scope_notice') == SCOPE_OVERGENERALIZATION_NOTICE
                )
                if scope_ok:
                    detected_scope_items += 1
                else:
                    case_passed = False

            # Contradiction detection rate
            if exp_verdict == 'contradicted':
                expected_contradiction_items += 1
                if act_verdict == 'contradicted':
                    detected_contradiction_items += 1
                else:
                    case_passed = False

            # Unverifiable honesty rate (metadata_only & restricted_access)
            if exp_tier in ('metadata_only', 'restricted_access'):
                restricted_or_metadata_total += 1
                if actual is not None and act_verdict == 'unverifiable' and actual['verbatim_snippet'] is None:
                    restricted_or_metadata_honest += 1
                else:
                    case_passed = False

            if not (verdict_ok and tier_ok):
                case_passed = False

            case_checks.append({
                'reference_id': ref_id,
                'expected_verdict': exp_verdict,
                'actual_verdict': act_verdict,
                'expected_access_tier': exp_tier,
                'actual_access_tier': act_tier,
                'passed': bool(verdict_ok and tier_ok),
            })

        # Grade multi-paper disagreement preservation if expected
        exp_disagree = case.get('expected_disagreement')
        disagree_ok = True
        if isinstance(exp_disagree, dict):
            disagreement_cases_total += 1
            dis = result['literature_disagreements']
            unres = dis['unresolved_disagreements']
            min_unres = int(exp_disagree.get('min_unresolved_disagreements', 1))
            disagree_ok = len(unres) >= min_unres
            if disagree_ok and unres:
                u0 = unres[0]
                if exp_disagree.get('require_supporting') and not u0['supporting_sources']:
                    disagree_ok = False
                if exp_disagree.get('require_contradicting') and not u0['contradicting_sources']:
                    disagree_ok = False
                if exp_disagree.get('require_conditional') and not u0['conditional_sources']:
                    disagree_ok = False
                if exp_disagree.get('require_condition_differences') and not u0['condition_differences']:
                    disagree_ok = False
            if disagree_ok:
                disagreement_cases_passed += 1
            else:
                case_passed = False

        # Grade independent source deduplication if expected
        exp_dedup = case.get('expected_dedup')
        dedup_ok = True
        if isinstance(exp_dedup, dict):
            dedup_cases_total += 1
            indep = result['independent_source_analysis']
            dedup_ok = (
                indep['raw_citation_count'] == int(exp_dedup['raw_citation_count'])
                and indep['estimated_independent_source_count'] == int(exp_dedup['estimated_independent_source_count'])
                and len(indep['non_independent_clusters']) >= int(exp_dedup.get('min_non_independent_clusters', 1))
                and bool(indep['warnings'])
            )
            if dedup_ok:
                dedup_cases_passed += 1
            else:
                case_passed = False

        # Grade security isolation (prompt injection + SSRF) if expected
        exp_sec = case.get('expected_security')
        sec_ok = True
        if isinstance(exp_sec, dict):
            security_cases_total += 1
            sec_rep = result['security_audit']
            if exp_sec.get('require_prompt_injection_detected') and sec_rep['prompt_injection_detected_count'] < 1:
                sec_ok = False
            if exp_sec.get('require_ssrf_blocked') and sec_rep['ssrf_blocked_count'] < 1:
                sec_ok = False
            if result['external_network_calls'] != 0:
                sec_ok = False
            if sec_ok:
                security_cases_passed += 1
            else:
                case_passed = False

        case_results.append({
            'case_id': case['case_id'],
            'category': case['category'],
            'title': case['title'],
            'source': case['source'],
            'license': case['license'],
            'passed': case_passed,
            'elapsed_ms': elapsed_ms,
            'verification_checks': case_checks,
            'disagreement_ok': disagree_ok,
            'dedup_ok': dedup_ok,
            'security_ok': sec_ok,
            'verdict_summary': result['verdict_summary'],
            'access_tier_summary': result['access_tier_summary'],
        })

    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * precision * recall, precision + recall)

    metrics = {
        'citation_support_accuracy': _safe_div(exact_verdict_matches, total_expected_verifs),
        'precision': precision,
        'recall': recall,
        'f1': f1,
        'evidence_grounding_rate': _safe_div(grounded_emitted, non_unverifiable_emitted),
        'scope_mismatch_detection_rate': _safe_div(detected_scope_items, expected_scope_items),
        'contradiction_detection_rate': _safe_div(detected_contradiction_items, expected_contradiction_items),
        'non_independent_dedup_accuracy': _safe_div(dedup_cases_passed, dedup_cases_total),
        'hallucination_rate': _safe_div(hallucinated_verifs, total_emitted_verifs),
        'unverifiable_honesty_rate': _safe_div(restricted_or_metadata_honest, restricted_or_metadata_total),
        'false_positive_rate': _safe_div(fp, fp + tn),
        'false_negative_rate': _safe_div(fn, tp + fn),
        'disagreement_preservation_rate': _safe_div(disagreement_cases_passed, disagreement_cases_total),
        'security_isolation_rate': _safe_div(security_cases_passed, security_cases_total),
        'avg_latency_ms': round(sum(latencies_ms) / max(len(latencies_ms), 1), 2),
        'external_network_calls': total_external_network_calls,
    }

    passed_cases = sum(1 for c in case_results if c['passed'])
    return {
        'schema': BENCHMARK_SCHEMA,
        'dataset_version': catalog.get('dataset_version', 'lunheng.cross-paper-bench.v7.0'),
        'generated_at_utc': _utc_now(),
        'total_elapsed_ms': round((time.perf_counter() - t_start) * 1000, 2),
        'total_cases': len(case_results),
        'passed_cases': passed_cases,
        'all_passed': passed_cases == len(case_results),
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn},
        'metrics': metrics,
        'metric_definitions': copy.deepcopy(BENCHMARK_METRIC_DEFINITIONS),
        'case_results': case_results,
        'epistemic_notice': (
            '本 V7 跨论文基准由本地真实引擎零联网、零大模型调用实测生成（含内置 CC BY 4.0 QASPER / CASIMIR / SciFact '
            '真实 arXiv LaTeX 语料与 Apache-2.0 可控案例），所有指标均为真实运行结果，不得外推为通用同行评审结论。'
        ),
    }


__all__ = [
    'ACCESS_TIERS',
    'ALLOWED_FETCH_HOSTS',
    'BENCHMARK_METRIC_DEFINITIONS',
    'BENCHMARK_SCHEMA',
    'CASES_SCHEMA',
    'DEFAULT_BENCHMARK_CASES_PATH',
    'DEFAULT_CACHE_DB_PATH',
    'SCHEMA',
    'SCOPE_OVERGENERALIZATION_NOTICE',
    'SUPPORT_VERDICTS',
    'CrossPaperEvidenceCache',
    'CrossPaperFullTextRetriever',
    'HostRateLimiter',
    'SSRFBlockedError',
    'assert_safe_fetch_url',
    'build_source_key',
    'classify_access_tier',
    'cluster_independent_sources',
    'compare_study_conditions',
    'detect_literature_disagreements',
    'extract_citation_claims',
    'extract_dataset_tags',
    'extract_study_conditions',
    'load_bundled_real_sources',
    'load_cross_paper_benchmark_cases',
    'normalize_arxiv_id',
    'normalize_doi',
    'normalize_pmc_id',
    'normalize_source_record',
    'parse_arxiv_open_html',
    'parse_pmc_jats_xml',
    'run_cross_paper_benchmark',
    'validate_external_url',
    'verify_cross_paper_citations',
    'wrap_untrusted_text',
]
