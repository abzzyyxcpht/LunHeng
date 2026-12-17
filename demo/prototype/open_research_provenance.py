# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Open Research Provenance, Identifier, License, and Anti-SSRF Security Guard.

Provides strict provenance tracking and legal/security boundaries for open-science
literature retrieval in LunHeng (论衡) V8.0:

1. Five explicit access levels (`ACCESS_LEVELS`):
   - `metadata_only`
   - `abstract_only`
   - `open_fulltext`
   - `user_authorized_fulltext`
   - `unavailable_restricted`

2. Strict Anti-SSRF & URL Security Guard (`validate_open_research_url`, `SecurityPolicyError`):
   - Enforces `https://` only on port 443.
   - Exact hostname allowlist: `api.openalex.org`, `api.crossref.org`, `export.arxiv.org`,
     `eutils.ncbi.nlm.nih.gov`, `www.ncbi.nlm.nih.gov`, `api.semanticscholar.org`.
   - Rejects loopback, RFC1918 private, link-local/cloud metadata (`169.254.169.254`),
     IPv6 loopback (`::1`), `localhost`, `file://`, userinfo (`@`), arbitrary domains,
     and known paywall-bypass / shadow-mirror domains.

3. Canonical Identifier Parsers:
   - DOI (`10.xxxx/...`), arXiv ID (preserving explicit version like `2105.03011v1`),
     PMCID (`PMC...`), and OpenAlex Work ID (`W...`).

4. License Classification & Paywall Non-Bypass Guard:
   - Classifies licenses into canonical categories (`CC BY 4.0`, `CC0`, `CC BY-SA`,
     `arXiv-non-exclusive`, `restricted`, `unknown`, plus versioned CC BY variants).
   - Never bypasses paywalls, institutional logins, or cookies.

5. Honest `OpenResearchProvenanceRecord`:
   - Enforces `can_verify_fulltext == False` for `metadata_only`, `abstract_only`,
     and `unavailable_restricted` as an unbreakable invariant.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import unquote, urlsplit

PROVENANCE_SCHEMA = 'lunheng.open-research-provenance.v8'

ACCESS_LEVELS: tuple[str, ...] = (
    'metadata_only',
    'abstract_only',
    'open_fulltext',
    'user_authorized_fulltext',
    'unavailable_restricted',
)

NON_FULLTEXT_ACCESS_LEVELS: frozenset[str] = frozenset({
    'metadata_only',
    'abstract_only',
    'unavailable_restricted',
})

FULLTEXT_ACCESS_LEVELS: frozenset[str] = frozenset({
    'open_fulltext',
    'user_authorized_fulltext',
})

TRUST_TIER_BY_ACCESS_LEVEL: dict[str, str] = {
    'open_fulltext': 'tier1_open_fulltext',
    'user_authorized_fulltext': 'tier2_user_authorized_fulltext',
    'abstract_only': 'tier3_abstract_only',
    'metadata_only': 'tier4_metadata_only',
    'unavailable_restricted': 'tier5_unavailable_restricted',
}

ALLOWED_OPEN_RESEARCH_HOSTS: frozenset[str] = frozenset({
    'api.openalex.org',
    'api.crossref.org',
    'export.arxiv.org',
    'eutils.ncbi.nlm.nih.gov',
    'www.ncbi.nlm.nih.gov',
    'api.semanticscholar.org',
})

PAYWALL_BYPASS_HOST_MARKERS: tuple[str, ...] = (
    'sci-hub',
    'scihub',
    'libgen',
    'z-lib',
    'zlib',
    'annas-archive',
    '12ft.io',
    'archive.is',
    'archive.ph',
    'removepaywall',
)

PMC_RESTRICTED_XML_MARKERS: tuple[str, ...] = (
    'does not allow downloading of the full text in xml form',
    'publisher does not allow downloading',
    'full text is not available in xml',
    'this article is not open access',
)

CANONICAL_LICENSE_CLASSES: tuple[str, ...] = (
    'CC BY 4.0',
    'CC0',
    'CC BY-SA',
    'arXiv-non-exclusive',
    'restricted',
    'unknown',
)

OPEN_FULLTEXT_LICENSES: frozenset[str] = frozenset({
    'CC BY 4.0',
    'CC BY 3.0',
    'CC BY 2.0',
    'CC BY',
    'CC0',
    'CC BY-SA',
})

_DOI_RE = re.compile(r'^10\.\d{4,9}/[^\s<>"{}|\\^`?#\x00-\x1f]+$', re.I)
_ARXIV_NEW_RE = re.compile(r'^(\d{4}\.\d{4,5})(v\d+)?$', re.I)
_ARXIV_OLD_RE = re.compile(r'^([a-z-]+(?:\.[a-z-]+)?/\d{7})(v\d+)?$', re.I)
_PMCID_RE = re.compile(r'^(?:pmc\s*[:/]?\s*)?(?:pmc)?(\d{4,12})$', re.I)
_OPENALEX_RE = re.compile(r'^(?:openalex\s*:\s*)?(W\d{4,16})$', re.I)
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


class SecurityPolicyError(ValueError):
    """Raised when a URL, identifier, or request violates V8 open-research security policy."""

    def __init__(self, message: str, *, code: str = 'security_policy_violation', url: str = '') -> None:
        super().__init__(message)
        self.code = code
        self.url = url


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def sha256_canonical_json(obj: Any) -> str:
    """Compute deterministic SHA-256 hex digest of a JSON-serializable object."""
    serialized = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(serialized.encode('utf-8')).hexdigest()


# ---------------------------------------------------------------------------
# 1. Anti-SSRF & URL Security Guard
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


def validate_open_research_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] = ALLOWED_OPEN_RESEARCH_HOSTS,
    resolve_dns: bool = False,
) -> dict[str, Any]:
    """Strictly validate an outbound open-research URL against V8 anti-SSRF rules.

    Raises `SecurityPolicyError` on any violation.
    Returns a normalized dict `{'allowed': True, 'url': ..., 'scheme': 'https', 'host': ...}`.
    """
    if not isinstance(url, str) or not url.strip():
        raise SecurityPolicyError('URL 不能为空。', code='empty_url', url='')
    raw = url.strip()
    if len(raw) > 2048:
        raise SecurityPolicyError('URL 长度超过 2048 字符上限。', code='oversized_url', url=raw[:200])
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw) or '\\' in raw:
        raise SecurityPolicyError(
            'URL 包含非法空白、控制字符或反斜杠。',
            code='control_or_backslash_characters',
            url=raw[:200],
        )

    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise SecurityPolicyError(f'URL 语法非法：{raw[:120]}', code='malformed_url', url=raw[:200]) from exc

    scheme = (parsed.scheme or '').lower()
    host = (parsed.hostname or '').lower().rstrip('.')

    if parsed.username is not None or parsed.password is not None or '@' in parsed.netloc:
        raise SecurityPolicyError(
            '禁止在 URL 中嵌入认证信息（userinfo/@ 注入防护）。',
            code='userinfo_injection_blocked',
            url=raw[:200],
        )

    if scheme != 'https':
        raise SecurityPolicyError(
            f'仅允许 https:// 协议，已拒绝协议 {scheme or "none"}。',
            code=f'disallowed_scheme:{scheme or "none"}',
            url=raw[:200],
        )

    if port is not None and port != 443:
        raise SecurityPolicyError(
            f'仅允许标准 HTTPS 端口 443，已拒绝端口 {port}。',
            code=f'disallowed_port:{port}',
            url=raw[:200],
        )

    if not host:
        raise SecurityPolicyError('URL 缺少主机名。', code='missing_host', url=raw[:200])

    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal', '.home.arpa')):
        raise SecurityPolicyError(
            f'禁止访问本地或内网保留主机名：{host}',
            code='loopback_or_internal_hostname',
            url=raw[:200],
        )

    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip_obj):
            raise SecurityPolicyError(
                f'禁止访问环回、私有、链路本地或云元数据 IP 地址：{host}',
                code='private_or_metadata_ip_blocked',
                url=raw[:200],
            )
        raise SecurityPolicyError(
            f'禁止直接访问原始 IP 地址：{host}',
            code='raw_ip_not_allowlisted',
            url=raw[:200],
        )
    except ValueError as exc:
        if isinstance(exc, SecurityPolicyError):
            raise

    if any(marker in host for marker in PAYWALL_BYPASS_HOST_MARKERS):
        raise SecurityPolicyError(
            f'严禁访问付费墙绕过或影子镜像站点：{host}',
            code='paywall_bypass_host_blocked',
            url=raw[:200],
        )

    if host not in allowed_hosts:
        raise SecurityPolicyError(
            f'主机 {host} 不在 V8 开放研究白名单中，已阻断任意 URL 访问。',
            code='host_not_in_allowlist',
            url=raw[:200],
        )

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise SecurityPolicyError(
                f'主机 {host} DNS 解析失败：{exc}',
                code='dns_resolution_failed',
                url=raw[:200],
            ) from exc
        for info in infos:
            addr = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if _is_disallowed_ip(resolved_ip):
                raise SecurityPolicyError(
                    f'主机 {host} 解析到受禁内网/环回/元数据 IP（{addr}），已阻断 DNS 重绑定风险。',
                    code='dns_rebinding_private_ip_blocked',
                    url=raw[:200],
                )

    return {
        'allowed': True,
        'url': raw,
        'scheme': scheme,
        'host': host,
        'port': 443,
        'path': parsed.path,
        'query': parsed.query,
    }


def check_open_research_url(
    url: str,
    *,
    allowed_hosts: frozenset[str] = ALLOWED_OPEN_RESEARCH_HOSTS,
    resolve_dns: bool = False,
) -> dict[str, Any]:
    """Non-throwing wrapper around `validate_open_research_url`."""
    try:
        return validate_open_research_url(url, allowed_hosts=allowed_hosts, resolve_dns=resolve_dns)
    except SecurityPolicyError as exc:
        return {
            'allowed': False,
            'blocked_reason': exc.code,
            'message': str(exc),
            'url': exc.url,
            'host': '',
        }


# ---------------------------------------------------------------------------
# 2. Canonical Identifier Parsers (DOI, arXiv with version, PMCID, OpenAlex)
# ---------------------------------------------------------------------------

def _reject_control_chars(value: str, label: str) -> None:
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f'{label} 包含非法控制字符。')


def normalize_doi(value: str) -> str:
    """Parse and canonicalize a DOI string (lowercase, strips doi:/doi.org prefix)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError('DOI 为空或长度不合法。')
    raw = value.strip()
    _reject_control_chars(raw, 'DOI')
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if host not in ('doi.org', 'dx.doi.org') or parsed.query or parsed.fragment or '@' in parsed.netloc:
            raise SecurityPolicyError(
                'DOI URL 仅接受 doi.org 或 dx.doi.org 且不得含查询参数、片段或认证信息。',
                code='invalid_doi_url',
                url=raw[:200],
            )
        raw = unquote(parsed.path.lstrip('/'))
    raw = re.sub(r'^doi\s*:\s*', '', raw, flags=re.I).strip()
    raw = raw.rstrip('.,;，。；')
    for left, right in (('(', ')'), ('[', ']')):
        while raw.endswith(right) and raw.count(right) > raw.count(left):
            raw = raw[:-1]
    if not _DOI_RE.fullmatch(raw):
        raise ValueError(f'DOI 格式不合法：{value!r}')
    return raw.lower()


def parse_doi(value: str) -> dict[str, Any]:
    """Return structured canonical DOI info."""
    canonical = normalize_doi(value)
    return {
        'id_type': 'doi',
        'canonical_id': canonical,
        'base_id': canonical,
        'version': None,
        'raw': value,
    }


def parse_arxiv_id(value: str) -> dict[str, Any]:
    """Parse and canonicalize an arXiv ID, explicitly preserving version (e.g. `2105.03011v1`)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError('arXiv ID 为空或长度不合法。')
    raw = value.strip()
    _reject_control_chars(raw, 'arXiv ID')
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if host not in ('arxiv.org', 'www.arxiv.org', 'export.arxiv.org') or parsed.query or parsed.fragment or '@' in parsed.netloc:
            raise SecurityPolicyError(
                'arXiv URL 仅接受 arxiv.org / export.arxiv.org 且不得含查询参数或片段。',
                code='invalid_arxiv_url',
                url=raw[:200],
            )
        path = unquote(parsed.path).strip('/')
        for prefix in ('abs/', 'pdf/', 'html/', 'e-print/'):
            if path.lower().startswith(prefix):
                path = path[len(prefix):]
                break
        if path.lower().endswith('.pdf'):
            path = path[:-4]
        raw = path
    raw = re.sub(r'^arxiv\s*:\s*', '', raw, flags=re.I).strip()
    raw = raw.rstrip('.,;，。；')

    m_new = _ARXIV_NEW_RE.fullmatch(raw)
    if m_new:
        base_id = m_new.group(1)
        version = m_new.group(2).lower() if m_new.group(2) else None
        canonical = f'{base_id}{version or ""}'
        return {
            'id_type': 'arxiv',
            'canonical_id': canonical,
            'base_id': base_id,
            'version': version,
            'raw': value,
        }

    m_old = _ARXIV_OLD_RE.fullmatch(raw)
    if m_old:
        base_id = m_old.group(1).lower()
        version = m_old.group(2).lower() if m_old.group(2) else None
        canonical = f'{base_id}{version or ""}'
        return {
            'id_type': 'arxiv',
            'canonical_id': canonical,
            'base_id': base_id,
            'version': version,
            'raw': value,
        }

    raise ValueError(f'arXiv ID 格式不合法：{value!r}')


def normalize_arxiv_id(value: str) -> str:
    """Return canonical arXiv ID preserving version suffix when present."""
    return parse_arxiv_id(value)['canonical_id']


def parse_pmcid(value: str) -> dict[str, Any]:
    """Parse and canonicalize a PubMed Central identifier (`PMC...`)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError('PMCID 为空或长度不合法。')
    raw = value.strip()
    _reject_control_chars(raw, 'PMCID')
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if host not in ('www.ncbi.nlm.nih.gov', 'pmc.ncbi.nlm.nih.gov') or parsed.query or parsed.fragment or '@' in parsed.netloc:
            raise SecurityPolicyError(
                'PMC URL 仅接受 www.ncbi.nlm.nih.gov 或 pmc.ncbi.nlm.nih.gov 且不得含查询参数。',
                code='invalid_pmc_url',
                url=raw[:200],
            )
        m_url = re.search(r'PMC(\d{4,12})', parsed.path, re.I)
        if not m_url:
            raise ValueError(f'PMC URL 中未找到有效 PMCID：{value!r}')
        digits = m_url.group(1)
    else:
        m = _PMCID_RE.fullmatch(raw)
        if not m:
            raise ValueError(f'PMCID 格式不合法：{value!r}')
        digits = m.group(1)
    canonical = f'PMC{digits}'
    return {
        'id_type': 'pmcid',
        'canonical_id': canonical,
        'base_id': canonical,
        'numeric_id': digits,
        'version': None,
        'raw': value,
    }


def normalize_pmcid(value: str) -> str:
    """Return canonical uppercase PMCID (e.g. `PMC7654321`)."""
    return parse_pmcid(value)['canonical_id']


def parse_openalex_id(value: str) -> dict[str, Any]:
    """Parse and canonicalize an OpenAlex Work ID (`W...`)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError('OpenAlex ID 为空或长度不合法。')
    raw = value.strip()
    _reject_control_chars(raw, 'OpenAlex ID')
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if host not in ('openalex.org', 'api.openalex.org') or parsed.query or parsed.fragment or '@' in parsed.netloc:
            raise SecurityPolicyError(
                'OpenAlex URL 仅接受 openalex.org 或 api.openalex.org 且不得含查询参数。',
                code='invalid_openalex_url',
                url=raw[:200],
            )
        path = unquote(parsed.path).strip('/')
        if path.lower().startswith('works/'):
            path = path[6:]
        raw = path
    m = _OPENALEX_RE.fullmatch(raw)
    if not m:
        raise ValueError(f'OpenAlex Work ID 格式不合法：{value!r}')
    canonical = m.group(1).upper()
    return {
        'id_type': 'openalex',
        'canonical_id': canonical,
        'base_id': canonical,
        'version': None,
        'raw': value,
    }


def normalize_openalex_id(value: str) -> str:
    """Return canonical uppercase OpenAlex Work ID (e.g. `W3159129457`)."""
    return parse_openalex_id(value)['canonical_id']


def parse_open_research_identifier(value: str) -> dict[str, Any]:
    """Auto-detect and parse DOI, arXiv ID, PMCID, or OpenAlex ID."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError('文献标识符不能为空。')
    raw = value.strip()
    low = raw.lower()

    if low.startswith(('file://', 'ftp://', 'gopher://', 'dict://', 'javascript:', 'data:')):
        raise SecurityPolicyError(
            f'禁止以危险协议作为文献标识符：{raw[:120]}',
            code='disallowed_identifier_scheme',
            url=raw[:200],
        )

    if low.startswith(('http://', 'https://')):
        parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if host in ('doi.org', 'dx.doi.org'):
            return parse_doi(raw)
        if host in ('arxiv.org', 'www.arxiv.org', 'export.arxiv.org'):
            return parse_arxiv_id(raw)
        if host in ('www.ncbi.nlm.nih.gov', 'pmc.ncbi.nlm.nih.gov'):
            return parse_pmcid(raw)
        if host in ('openalex.org', 'api.openalex.org'):
            return parse_openalex_id(raw)
        raise SecurityPolicyError(
            f'不支持将任意外部 URL 作为文献标识符：{host or raw[:80]}',
            code='arbitrary_url_identifier_blocked',
            url=raw[:200],
        )

    if low.startswith('doi:') or low.startswith('10.'):
        return parse_doi(raw)
    if low.startswith('arxiv:') or _ARXIV_NEW_RE.fullmatch(raw) or _ARXIV_OLD_RE.fullmatch(raw):
        return parse_arxiv_id(raw)
    if low.startswith('pmc'):
        return parse_pmcid(raw)
    if low.startswith(('openalex:', 'w')) and _OPENALEX_RE.fullmatch(raw):
        return parse_openalex_id(raw)

    raise ValueError(f'无法识别的开放研究文献标识符（仅支持 DOI / arXiv / PMCID / OpenAlex）：{value!r}')


# ---------------------------------------------------------------------------
# 3. License Classifier & Paywall / Login Non-Bypass Guard
# ---------------------------------------------------------------------------

def classify_license(
    license_text: str | None = None,
    *,
    license_url: str | None = None,
) -> dict[str, Any]:
    """Classify a license string/URL into canonical V8 license classes.

    Canonical classes:
      - `CC BY 4.0` (and versioned `CC BY 3.0` / `CC BY 2.0` / `CC BY` when explicitly non-4.0)
      - `CC0`
      - `CC BY-SA`
      - `arXiv-non-exclusive`
      - `restricted`
      - `unknown`
    """
    combined = ' '.join(
        part.strip()
        for part in (str(license_text or ''), str(license_url or ''))
        if str(part or '').strip()
    )
    low = combined.lower()
    if not low:
        return {
            'license': 'unknown',
            'canonical_family': 'unknown',
            'is_open_license': False,
            'allows_fulltext_indexing': False,
            'allows_redistribution': False,
            'raw': combined,
        }

    # Check non-commercial / no-derivatives / explicit proprietary restrictions FIRST
    # so "CC BY-NC-ND" or publisher TDM licenses are never misclassified as open CC BY 4.0.
    # Use word boundaries for "restricted" / "closed" so "unrestricted use" in CC BY 4.0 is never misclassified!
    _restricted_substrs = (
        'by-nc',
        'by-nd',
        'noncommercial',
        'non-commercial',
        'noderivatives',
        'no-derivatives',
        'all rights reserved',
        'all-rights-reserved',
        'proprietary',
        'subscription',
        'paywall',
        'tdm-license',
        'springer.com/tdm',
        'elsevier.com/tdm',
        'springernature.com/gp/researchers/text-and-data-mining',
        'wiley.com/tdm',
        'does not allow downloading',
    )
    if (
        any(marker in low for marker in _restricted_substrs)
        or re.search(r'\brestricted\b|\bclosed\b|/tdm\b', low) is not None
    ):
        return {
            'license': 'restricted',
            'canonical_family': 'restricted',
            'is_open_license': False,
            'allows_fulltext_indexing': False,
            'allows_redistribution': False,
            'raw': combined,
        }

    # CC0 / Public Domain Dedication
    if (
        'creativecommons.org/publicdomain/zero' in low
        or 'creativecommons.org/publicdomain/mark' in low
        or re.search(r'\bcc0\b|\bcc-0\b|public\s+domain\s+dedication', low)
    ):
        return {
            'license': 'CC0',
            'canonical_family': 'cc0',
            'is_open_license': True,
            'allows_fulltext_indexing': True,
            'allows_redistribution': True,
            'raw': combined,
        }

    # CC BY-SA (must check before CC BY)
    if (
        'creativecommons.org/licenses/by-sa' in low
        or re.search(r'\bcc[\s-]*by[\s-]*sa\b', low)
        or 'attribution-sharealike' in low
    ):
        return {
            'license': 'CC BY-SA',
            'canonical_family': 'cc_by_sa',
            'is_open_license': True,
            'allows_fulltext_indexing': True,
            'allows_redistribution': True,
            'raw': combined,
        }

    # CC BY 4.0 (explicit 4.0 or Creative Commons Attribution 4.0)
    if (
        'creativecommons.org/licenses/by/4.0' in low
        or re.search(r'\bcc[\s-]*by\s*4\.0\b', low)
        or ('creative commons attribution' in low and '4.0' in low)
    ):
        return {
            'license': 'CC BY 4.0',
            'canonical_family': 'cc_by',
            'is_open_license': True,
            'allows_fulltext_indexing': True,
            'allows_redistribution': True,
            'raw': combined,
        }

    # Other CC BY versions (3.0 / 2.0 / generic CC BY without NC/ND/SA)
    if (
        'creativecommons.org/licenses/by/' in low
        or re.search(r'\bcc[\s-]*by\b', low)
        or 'creative commons attribution' in low
    ):
        m_ver = re.search(r'\b(4\.0|3\.0|2\.5|2\.0|1\.0)\b', low)
        label = 'CC BY 4.0' if (m_ver and m_ver.group(1) == '4.0') else (
            f'CC BY {m_ver.group(1)}' if m_ver else 'CC BY 4.0'
        )
        return {
            'license': label,
            'canonical_family': 'cc_by',
            'is_open_license': True,
            'allows_fulltext_indexing': True,
            'allows_redistribution': True,
            'raw': combined,
        }

    # arXiv perpetual non-exclusive license to distribute
    if (
        'arxiv.org/licenses/nonexclusive-distrib' in low
        or 'arxiv-non-exclusive' in low
        or 'nonexclusive-distrib' in low
        or 'non-exclusive license to distribute' in low
    ):
        return {
            'license': 'arXiv-non-exclusive',
            'canonical_family': 'arxiv_non_exclusive',
            'is_open_license': False,
            'allows_fulltext_indexing': False,
            'allows_redistribution': False,
            'raw': combined,
        }

    return {
        'license': 'unknown',
        'canonical_family': 'unknown',
        'is_open_license': False,
        'allows_fulltext_indexing': False,
        'allows_redistribution': False,
        'raw': combined,
    }


def guard_paywall_and_login(
    *,
    source_url: str = '',
    http_status: int | None = None,
    license_class: str = 'unknown',
    raw_text_hint: str = '',
    bypass_paywall: bool = False,
    use_login_cookie: bool = False,
    institutional_proxy: bool = False,
) -> dict[str, Any]:
    """Enforce strict non-bypass policy for paywalls, logins, cookies, and shadow mirrors.

    NEVER attempts to bypass paywalls or authentication.
    """
    low_url = str(source_url or '').strip().lower()
    low_hint = str(raw_text_hint or '').strip().lower()

    if bypass_paywall or use_login_cookie or institutional_proxy:
        return {
            'blocked': True,
            'access_level': 'unavailable_restricted',
            'can_verify_fulltext': False,
            'paywall_bypass_attempted': False,
            'paywall_bypass_blocked': True,
            'reason_code': 'bypass_or_login_forbidden',
            'reason': '严禁绕过付费墙、注入登录态 Cookie 或借用机构代理抓取付费全文；已阻断并诚实标记为 unavailable_restricted。',
        }

    if any(marker in low_url for marker in PAYWALL_BYPASS_HOST_MARKERS):
        return {
            'blocked': True,
            'access_level': 'unavailable_restricted',
            'can_verify_fulltext': False,
            'paywall_bypass_attempted': False,
            'paywall_bypass_blocked': True,
            'reason_code': 'shadow_mirror_blocked',
            'reason': '严禁访问未授权镜像或付费墙绕过域名；已阻断并标记为 unavailable_restricted。',
        }

    if http_status in (401, 402, 403):
        return {
            'blocked': True,
            'access_level': 'unavailable_restricted',
            'can_verify_fulltext': False,
            'paywall_bypass_attempted': False,
            'paywall_bypass_blocked': False,
            'reason_code': f'http_restricted_{http_status}',
            'reason': f'目标接口返回受限状态码 HTTP {http_status}；不绕过权限控制，标记为 unavailable_restricted。',
        }

    if any(marker in low_hint for marker in PMC_RESTRICTED_XML_MARKERS):
        return {
            'blocked': True,
            'access_level': 'unavailable_restricted',
            'can_verify_fulltext': False,
            'paywall_bypass_attempted': False,
            'paywall_bypass_blocked': False,
            'reason_code': 'publisher_xml_restricted',
            'reason': '出版商未开放 XML 全文下载授权；严禁将受限条目视为 open_fulltext，已降级并禁止全文核验。',
        }

    if license_class == 'restricted':
        return {
            'blocked': False,
            'access_level': 'unavailable_restricted',
            'can_verify_fulltext': False,
            'paywall_bypass_attempted': False,
            'paywall_bypass_blocked': False,
            'reason_code': 'restricted_license',
            'reason': '该文献许可为受限/非开放许可，不得自动抓取或用于全文核验。',
        }

    return {
        'blocked': False,
        'access_level': None,
        'can_verify_fulltext': None,
        'paywall_bypass_attempted': False,
        'paywall_bypass_blocked': False,
        'reason_code': 'ok',
        'reason': '未触发付费墙或登录绕过策略限制。',
    }


# ---------------------------------------------------------------------------
# 4. OpenResearchProvenanceRecord & Honest Fulltext Invariant Builder
# ---------------------------------------------------------------------------

@dataclass
class OpenResearchProvenanceRecord:
    """Immutable-style provenance record attached to every V8 open-research artifact."""

    source_provider: str
    source_url: str
    identifier_type: str
    canonical_id: str
    access_level: str
    license: str
    content_sha256: str
    trust_tier: str
    fetched_at_utc: str
    can_verify_fulltext: bool
    schema: str = PROVENANCE_SCHEMA
    version: str | None = None
    license_url: str = ''
    license_raw: str = ''
    fetch_status: str = 'ok'
    http_status: int | None = None
    redistribution_allowed: bool = False
    paywall_bypass_attempted: bool = False
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.schema != PROVENANCE_SCHEMA:
            raise ValueError(f'无效的 provenance schema：{self.schema!r}')
        if self.access_level not in ACCESS_LEVELS:
            raise ValueError(f'无效的 access_level：{self.access_level!r}，必须属于 {ACCESS_LEVELS}')
        if self.access_level in NON_FULLTEXT_ACCESS_LEVELS and self.can_verify_fulltext:
            raise ValueError(
                f'诚实边界违例：access_level={self.access_level!r} 时 can_verify_fulltext 必须严格为 False。'
            )
        if not isinstance(self.content_sha256, str) or not _SHA256_RE.fullmatch(self.content_sha256):
            raise ValueError(f'无效的 SHA-256 摘要：{self.content_sha256!r}')
        if self.paywall_bypass_attempted:
            raise SecurityPolicyError('严禁任何付费墙绕过行为（paywall_bypass_attempted 必须恒为 False）。')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'OpenResearchProvenanceRecord':
        return cls(
            schema=str(data.get('schema') or PROVENANCE_SCHEMA),
            source_provider=str(data.get('source_provider') or ''),
            source_url=str(data.get('source_url') or ''),
            identifier_type=str(data.get('identifier_type') or ''),
            canonical_id=str(data.get('canonical_id') or ''),
            version=data.get('version'),
            access_level=str(data.get('access_level') or 'unavailable_restricted'),
            license=str(data.get('license') or 'unknown'),
            license_url=str(data.get('license_url') or ''),
            license_raw=str(data.get('license_raw') or ''),
            content_sha256=str(data.get('content_sha256') or ''),
            trust_tier=str(data.get('trust_tier') or TRUST_TIER_BY_ACCESS_LEVEL['unavailable_restricted']),
            fetched_at_utc=str(data.get('fetched_at_utc') or ''),
            can_verify_fulltext=bool(data.get('can_verify_fulltext', False)),
            fetch_status=str(data.get('fetch_status') or 'ok'),
            http_status=data.get('http_status'),
            redistribution_allowed=bool(data.get('redistribution_allowed', False)),
            paywall_bypass_attempted=bool(data.get('paywall_bypass_attempted', False)),
            notes=list(data.get('notes') or []),
        )


def build_provenance_record(
    *,
    source_provider: str,
    source_url: str,
    identifier_type: str,
    canonical_id: str,
    access_level: str,
    license_text: str | None = None,
    license_url: str | None = None,
    content_payload: bytes | str | dict[str, Any] = '',
    content_sha256: str | None = None,
    version: str | None = None,
    fetched_at_utc: str | None = None,
    fetch_status: str = 'ok',
    http_status: int | None = None,
    has_fulltext: bool = False,
    allow_user_redistribution: bool = False,
    notes: list[str] | None = None,
) -> OpenResearchProvenanceRecord:
    """Build a verified `OpenResearchProvenanceRecord` enforcing all V8 epistemic invariants."""
    if access_level not in ACCESS_LEVELS:
        raise ValueError(f'无效的 access_level：{access_level!r}')

    lic_info = classify_license(license_text, license_url=license_url)
    effective_access_level = access_level
    note_list = list(notes or [])

    # Strictly forbid claiming open_fulltext without an open license AND real fulltext
    if effective_access_level == 'open_fulltext':
        if not lic_info['is_open_license']:
            effective_access_level = 'unavailable_restricted'
            note_list.append(
                f'许可分类为 {lic_info["license"]}（非开放可核验许可），已自动降级为 unavailable_restricted。'
            )
        elif not has_fulltext:
            effective_access_level = 'metadata_only'
            note_list.append('未检测到正文内容，已自动降级为 metadata_only。')

    if effective_access_level == 'user_authorized_fulltext' and not has_fulltext:
        effective_access_level = 'metadata_only'
        note_list.append('用户授权来源缺少正文文本，已降级为 metadata_only。')

    # Honest can_verify_fulltext boolean: STRICTLY False for metadata_only / abstract_only / unavailable_restricted
    can_verify_fulltext = bool(
        effective_access_level in FULLTEXT_ACCESS_LEVELS
        and has_fulltext
        and fetch_status in ('ok', 'cached', 'local_loaded')
    )

    if effective_access_level == 'open_fulltext':
        redistribution_allowed = bool(lic_info['allows_redistribution'])
    elif effective_access_level == 'user_authorized_fulltext':
        redistribution_allowed = bool(allow_user_redistribution and lic_info['allows_redistribution'])
    elif effective_access_level in ('metadata_only', 'abstract_only'):
        # Factual bibliographic metadata may be recorded in receipts; fulltext is absent
        redistribution_allowed = False
    else:
        redistribution_allowed = False

    if content_sha256 is not None:
        digest = content_sha256.lower().strip()
    elif isinstance(content_payload, (bytes, bytearray)):
        digest = sha256_bytes(bytes(content_payload))
    elif isinstance(content_payload, str):
        digest = sha256_text(content_payload)
    else:
        digest = sha256_canonical_json(content_payload)

    return OpenResearchProvenanceRecord(
        schema=PROVENANCE_SCHEMA,
        source_provider=str(source_provider),
        source_url=str(source_url),
        identifier_type=str(identifier_type),
        canonical_id=str(canonical_id),
        version=version,
        access_level=effective_access_level,
        license=lic_info['license'],
        license_url=str(license_url or ''),
        license_raw=lic_info['raw'],
        content_sha256=digest,
        trust_tier=TRUST_TIER_BY_ACCESS_LEVEL[effective_access_level],
        fetched_at_utc=fetched_at_utc or utc_now_iso(),
        can_verify_fulltext=can_verify_fulltext,
        fetch_status=str(fetch_status),
        http_status=http_status,
        redistribution_allowed=redistribution_allowed,
        paywall_bypass_attempted=False,
        notes=note_list,
    )


def verify_provenance_integrity(record: dict[str, Any] | OpenResearchProvenanceRecord) -> dict[str, Any]:
    """Validate a serialized or dataclass provenance record against V8 integrity invariants."""
    data = record.to_dict() if isinstance(record, OpenResearchProvenanceRecord) else record
    issues: list[str] = []
    if not isinstance(data, dict):
        return {'valid': False, 'issues': ['provenance 必须为 dict 或 OpenResearchProvenanceRecord']}
    if data.get('schema') != PROVENANCE_SCHEMA:
        issues.append(f'schema 不匹配：{data.get("schema")!r}')
    level = data.get('access_level')
    if level not in ACCESS_LEVELS:
        issues.append(f'access_level 非法：{level!r}')
    if level in NON_FULLTEXT_ACCESS_LEVELS and data.get('can_verify_fulltext') is not False:
        issues.append(f'诚实边界违例：access_level={level!r} 时 can_verify_fulltext 必须为 False')
    if not isinstance(data.get('content_sha256'), str) or not _SHA256_RE.fullmatch(data['content_sha256']):
        issues.append('content_sha256 不是有效的 64 位小写十六进制哈希')
    if not isinstance(data.get('fetched_at_utc'), str) or not data['fetched_at_utc'].strip():
        issues.append('缺少 fetched_at_utc 时间戳')
    if data.get('paywall_bypass_attempted') is True:
        issues.append('检测到禁止的 paywall_bypass_attempted=True')
    return {
        'valid': len(issues) == 0,
        'issues': issues,
        'access_level': level,
        'can_verify_fulltext': bool(data.get('can_verify_fulltext', False)),
    }


__all__ = [
    'ACCESS_LEVELS',
    'ALLOWED_OPEN_RESEARCH_HOSTS',
    'CANONICAL_LICENSE_CLASSES',
    'FULLTEXT_ACCESS_LEVELS',
    'NON_FULLTEXT_ACCESS_LEVELS',
    'OPEN_FULLTEXT_LICENSES',
    'PAYWALL_BYPASS_HOST_MARKERS',
    'PMC_RESTRICTED_XML_MARKERS',
    'PROVENANCE_SCHEMA',
    'TRUST_TIER_BY_ACCESS_LEVEL',
    'OpenResearchProvenanceRecord',
    'SecurityPolicyError',
    'build_provenance_record',
    'check_open_research_url',
    'classify_license',
    'guard_paywall_and_login',
    'normalize_arxiv_id',
    'normalize_doi',
    'normalize_openalex_id',
    'normalize_pmcid',
    'parse_arxiv_id',
    'parse_doi',
    'parse_open_research_identifier',
    'parse_openalex_id',
    'parse_pmcid',
    'sha256_bytes',
    'sha256_canonical_json',
    'sha256_text',
    'utc_now_iso',
    'validate_open_research_url',
    'verify_provenance_integrity',
]
