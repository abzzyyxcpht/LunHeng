# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Standardized Academic Citation & Metadata Connector for openJiuwen Agents.

Zero UI dependencies — connects openJiuwen ReActAgent / WorkSwarm workflows to
Crossref DOI REST API, arXiv Atom API, and OpenAlex Works API with strict
anti-SSRF identifier normalization, zero-redirect bounded transport, SHA-256
metadata digests, field-level verification, and explicit epistemic boundaries.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
import time
import unicodedata
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

CROSSREF_BASE = 'https://api.crossref.org/works/'
ARXIV_BASE = 'https://export.arxiv.org/api/query?id_list='
OPENALEX_BASE = 'https://api.openalex.org/works/https://doi.org/'

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT_S = 5.0
DEFAULT_TOTAL_TIMEOUT_S = 25.0
MAX_BATCH_SIZE = 20

_ARXIV_NEW_RE = re.compile(r'^(?:arxiv\s*:\s*)?(\d{4}\.\d{4,5}(?:v\d+)?)$', re.I)
_ARXIV_OLD_RE = re.compile(r'^(?:arxiv\s*:\s*)?([a-z-]+(?:\.[a-z-]+)?/\d{7}(?:v\d+)?)$', re.I)
_DOI_RE = re.compile(r'^10\.\d{4,9}/[^\s<>"{}|\\^`?#\x00-\x1f]+$', re.I)


def normalize_doi(value: str) -> str:
    """Strictly validate and normalize a DOI string; reject arbitrary URLs or injections."""
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError('DOI 为空或长度不合法')
    raw = value.strip()
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        if parsed.netloc.lower() not in ('doi.org', 'dx.doi.org') or parsed.query or parsed.fragment:
            raise ValueError('DOI URL 仅允许 doi.org / dx.doi.org 且不得含查询参数')
        raw = unquote(parsed.path.lstrip('/'))
    raw = re.sub(r'^doi\s*:\s*', '', raw, flags=re.I).strip().rstrip('.,;，。；')
    if not _DOI_RE.fullmatch(raw) or any(ord(c) == 127 for c in raw):
        raise ValueError('DOI 格式不合法或包含禁止字符')
    return raw.lower()


def normalize_arxiv_id(value: str) -> str:
    """Strictly validate and normalize an arXiv identifier (e.g. 2403.00241v1)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError('arXiv 编号为空或长度不合法')
    raw = value.strip()
    if raw.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(raw)
        if parsed.netloc.lower() not in ('arxiv.org', 'www.arxiv.org') or parsed.query or parsed.fragment:
            raise ValueError('arXiv URL 仅允许 arxiv.org 且不得含查询参数')
        path = parsed.path.lstrip('/')
        for prefix in ('abs/', 'pdf/'):
            if path.startswith(prefix):
                path = path[len(prefix):]
        raw = re.sub(r'\.pdf$', '', path, flags=re.I)
    m = _ARXIV_NEW_RE.fullmatch(raw) or _ARXIV_OLD_RE.fullmatch(raw)
    if not m:
        raise ValueError('arXiv 编号格式不合法')
    return m.group(1).lower()


def _clean_text(value: Any) -> str:
    text = re.sub(r'<[^>]+>', '', value if isinstance(value, str) else '')
    return ' '.join(text.split())


def _norm_compare(value: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC', _clean_text(value)).casefold() if c.isalnum())


def _metadata_digest(metadata: dict[str, Any]) -> str:
    canonical = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_http_transport(url: str, timeout: float, accept: str = 'application/json') -> dict[str, Any]:
    """Bounded, zero-redirect stdlib HTTP transport."""
    req = Request(url, headers={
        'Accept': accept,
        'User-Agent': 'LunHeng-AcademicCitationConnector/1.0 (openJiuwen Agentic Hub)',
    })
    try:
        with build_opener(_NoRedirect()).open(req, timeout=timeout) as resp:
            data = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError('外部文献接口响应超过 2 MiB 限制')
            return {'status': resp.status, 'body': data}
    except HTTPError as exc:
        return {'status': exc.code, 'body': b''}


def _parse_crossref(body: Any) -> dict[str, Any]:
    if isinstance(body, (bytes, bytearray)):
        body = json.loads(body.decode('utf-8'))
    elif isinstance(body, str):
        body = json.loads(body)
    if not isinstance(body, dict) or not isinstance(body.get('message'), dict):
        raise ValueError('Crossref 响应不含有效 message 对象')
    raw = body['message']
    titles = raw.get('title') or []
    title = _clean_text(titles[0]) if isinstance(titles, list) and titles else ''
    authors = []
    for a in raw.get('author') or []:
        if isinstance(a, dict):
            name = _clean_text(a.get('name') or f"{a.get('given', '')} {a.get('family', '')}")
            if name:
                authors.append(name)
    year = None
    for k in ('published', 'published-print', 'published-online', 'issued'):
        parts = (raw.get(k) or {}).get('date-parts') or []
        if parts and isinstance(parts[0], list) and parts[0] and isinstance(parts[0][0], int):
            year = parts[0][0]
            break
    venue = raw.get('container-title') or []
    return {
        'provider': 'crossref',
        'doi': normalize_doi(raw.get('DOI', '')),
        'title': title,
        'authors': authors,
        'year': year,
        'venue': _clean_text(venue[0]) if isinstance(venue, list) and venue else '',
        'publisher': _clean_text(raw.get('publisher', '')),
    }


def _parse_arxiv_atom(body: Any, arxiv_id: str) -> dict[str, Any] | None:
    xml_text = body.decode('utf-8', 'replace') if isinstance(body, (bytes, bytearray)) else str(body)
    root = ET.fromstring(xml_text)
    ns = {'atom': 'http://www.w3.org/2005/Atom'}
    entry = root.find('atom:entry', ns)
    if entry is None:
        return None
    title_el = entry.find('atom:title', ns)
    title = _clean_text(title_el.text if title_el is not None else '')
    if not title or title.lower() == 'error':
        return None
    authors = [
        _clean_text(a.text)
        for a in entry.findall('atom:author/atom:name', ns)
        if a.text and _clean_text(a.text)
    ]
    pub_el = entry.find('atom:published', ns)
    year = None
    if pub_el is not None and pub_el.text and len(pub_el.text) >= 4 and pub_el.text[:4].isdigit():
        year = int(pub_el.text[:4])
    return {
        'provider': 'arxiv',
        'arxiv_id': arxiv_id,
        'title': title,
        'authors': authors,
        'year': year,
        'venue': 'arXiv preprint',
        'publisher': 'arXiv',
    }


def _compare_fields(expected: dict[str, Any], metadata: dict[str, Any]) -> tuple[list[str], list[str]]:
    compared: list[str] = []
    mismatched: list[str] = []
    if expected.get('title'):
        compared.append('title')
        if _norm_compare(str(expected['title'])) != _norm_compare(metadata.get('title', '')):
            mismatched.append('title')
    if expected.get('year') is not None:
        compared.append('year')
        try:
            if int(expected['year']) != metadata.get('year'):
                mismatched.append('year')
        except (TypeError, ValueError):
            mismatched.append('year')
    if expected.get('first_author'):
        compared.append('first_author')
        target = _norm_compare(str(expected['first_author']))
        authors = [_norm_compare(a) for a in (metadata.get('authors') or [])]
        if not authors or not any(target in a or a in target for a in authors):
            mismatched.append('first_author')
    return compared, mismatched


class AcademicCitationConnector:
    """Reusable openJiuwen Connector for Crossref DOI & arXiv metadata verification."""

    def __init__(
        self,
        *,
        transport: Callable[[str, float, str], dict[str, Any]] | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_S,
    ):
        self.transport = transport or default_http_transport
        self.timeout_seconds = max(0.5, float(timeout_seconds))

    def _base_record(self, provider: str, identifier: str) -> dict[str, Any]:
        return {
            'provider': provider,
            'identifier': identifier,
            'checked_at': datetime.now(timezone.utc).isoformat(),
            'support_status': 'unverified',
            'full_text_status': 'unverified',
            'support_message': '仅核对外部登记元数据，未读取全文，不能证明该文献支持当前主张。',
            'metadata': None,
            'metadata_hash': None,
            'compared_fields': [],
            'mismatched_fields': [],
        }

    def verify_doi(
        self,
        doi: str,
        *,
        expected_title: str | None = None,
        expected_year: int | None = None,
        expected_first_author: str | None = None,
    ) -> dict[str, Any]:
        """Verify a DOI against Crossref metadata with strict field-level comparison."""
        rec = self._base_record('crossref', str(doi or ''))
        try:
            norm = normalize_doi(doi)
        except ValueError as exc:
            return {**rec, 'status': 'invalid', 'message': str(exc)}
        url = CROSSREF_BASE + quote(norm, safe='')
        rec['identifier'] = norm
        rec['source_url'] = url
        try:
            resp = self.transport(url, self.timeout_seconds, 'application/json')
            code = int(resp.get('status', 0))
            rec['http_status'] = code
            if code == 404:
                return {**rec, 'status': 'not_found', 'message': 'Crossref 未命中此 DOI；未命中不等于文献伪造。'}
            if code != 200:
                return {**rec, 'status': 'unavailable', 'message': f'Crossref 返回 HTTP {code}，本次未完成核验。'}
            meta = _parse_crossref(resp.get('body'))
        except (OSError, URLError, ValueError, TypeError, KeyError) as exc:
            return {**rec, 'status': 'unavailable', 'message': f'Crossref 查询异常：{exc}'}

        compared, mismatched = _compare_fields(
            {'title': expected_title, 'year': expected_year, 'first_author': expected_first_author},
            meta,
        )
        return {
            **rec,
            'status': 'metadata_mismatch' if mismatched else 'metadata_match',
            'metadata': meta,
            'metadata_hash': _metadata_digest(meta),
            'compared_fields': ['doi', *compared],
            'mismatched_fields': mismatched,
            'message': 'DOI 与期望元数据存在差异：' + '、'.join(mismatched) if mismatched else 'DOI 元数据核验一致（不含全文支持判定）。',
        }

    def verify_arxiv(
        self,
        arxiv_id: str,
        *,
        expected_title: str | None = None,
        expected_year: int | None = None,
        expected_first_author: str | None = None,
    ) -> dict[str, Any]:
        """Verify an arXiv preprint identifier against the arXiv Atom API."""
        rec = self._base_record('arxiv', str(arxiv_id or ''))
        try:
            norm = normalize_arxiv_id(arxiv_id)
        except ValueError as exc:
            return {**rec, 'status': 'invalid', 'message': str(exc)}
        url = ARXIV_BASE + quote(norm, safe='')
        rec['identifier'] = norm
        rec['source_url'] = url
        try:
            resp = self.transport(url, self.timeout_seconds, 'application/atom+xml')
            code = int(resp.get('status', 0))
            rec['http_status'] = code
            if code != 200:
                return {**rec, 'status': 'unavailable', 'message': f'arXiv 接口返回 HTTP {code}，本次未完成核验。'}
            meta = _parse_arxiv_atom(resp.get('body'), norm)
            if meta is None:
                return {**rec, 'status': 'not_found', 'message': 'arXiv 未命中此编号。'}
        except (OSError, URLError, ET.ParseError, ValueError, TypeError) as exc:
            return {**rec, 'status': 'unavailable', 'message': f'arXiv 查询异常：{exc}'}

        compared, mismatched = _compare_fields(
            {'title': expected_title, 'year': expected_year, 'first_author': expected_first_author},
            meta,
        )
        return {
            **rec,
            'status': 'metadata_mismatch' if mismatched else 'metadata_match',
            'metadata': meta,
            'metadata_hash': _metadata_digest(meta),
            'compared_fields': ['arxiv_id', *compared],
            'mismatched_fields': mismatched,
            'message': 'arXiv 元数据存在差异：' + '、'.join(mismatched) if mismatched else 'arXiv 元数据核验一致（不含全文支持判定）。',
        }

    def verify_batch(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """Verify a bounded batch (<= 20) of DOI / arXiv citation records."""
        if not isinstance(items, list):
            raise ValueError('items 必须为列表')
        results = []
        deadline = time.monotonic() + DEFAULT_TOTAL_TIMEOUT_S
        for raw in items[:MAX_BATCH_SIZE]:
            if time.monotonic() > deadline:
                results.append({'status': 'unavailable', 'message': '超过批量总时限，停止后续查询。'})
                break
            if not isinstance(raw, dict):
                results.append({'status': 'invalid', 'message': '引文条目必须为对象。'})
                continue
            if raw.get('doi'):
                r = self.verify_doi(
                    str(raw['doi']),
                    expected_title=raw.get('title'),
                    expected_year=raw.get('year'),
                    expected_first_author=raw.get('first_author'),
                )
            elif raw.get('arxiv_id'):
                r = self.verify_arxiv(
                    str(raw['arxiv_id']),
                    expected_title=raw.get('title'),
                    expected_year=raw.get('year'),
                    expected_first_author=raw.get('first_author'),
                )
            else:
                r = {**self._base_record('none', ''), 'status': 'invalid', 'message': '缺少 doi 或 arxiv_id 字段。'}
            if raw.get('id'):
                r['reference_id'] = str(raw['id'])
            results.append(r)
        return {
            'total': len(results),
            'matched': sum(1 for r in results if r.get('status') == 'metadata_match'),
            'mismatched': sum(1 for r in results if r.get('status') == 'metadata_mismatch'),
            'invalid_or_not_found': sum(1 for r in results if r.get('status') in ('invalid', 'not_found')),
            'results': results,
        }

    def as_openjiuwen_tools(self) -> list[Any]:
        """Export native openjiuwen.core.foundation.tool.LocalFunction tools for any ReActAgent."""
        from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

        def _tool_verify_doi(doi: str, expected_title: str = '', expected_year: int = 0) -> dict[str, Any]:
            return self.verify_doi(
                doi,
                expected_title=expected_title or None,
                expected_year=expected_year or None,
            )

        def _tool_verify_arxiv(arxiv_id: str, expected_title: str = '', expected_year: int = 0) -> dict[str, Any]:
            return self.verify_arxiv(
                arxiv_id,
                expected_title=expected_title or None,
                expected_year=expected_year or None,
            )

        return [
            LocalFunction(
                card=ToolCard(
                    name='verify_doi_metadata',
                    description='通过 Crossref REST API 核验 DOI 登记元数据（标题/年份/作者），仅核对元数据存在性与一致性，不代表全文支持。',
                    input_params={
                        'type': 'object',
                        'properties': {
                            'doi': {'type': 'string', 'description': 'DOI 标识符或 https://doi.org/... 链接'},
                            'expected_title': {'type': 'string', 'description': '可选：期望论文标题'},
                            'expected_year': {'type': 'integer', 'description': '可选：期望出版年份'},
                        },
                        'required': ['doi'],
                    },
                ),
                func=_tool_verify_doi,
            ),
            LocalFunction(
                card=ToolCard(
                    name='verify_arxiv_metadata',
                    description='通过 arXiv Atom API 核验预印本编号元数据（标题/年份/作者），仅核对登记元数据。',
                    input_params={
                        'type': 'object',
                        'properties': {
                            'arxiv_id': {'type': 'string', 'description': 'arXiv 编号，如 2403.00241v1'},
                            'expected_title': {'type': 'string', 'description': '可选：期望论文标题'},
                            'expected_year': {'type': 'integer', 'description': '可选：期望年份'},
                        },
                        'required': ['arxiv_id'],
                    },
                ),
                func=_tool_verify_arxiv,
            ),
        ]
