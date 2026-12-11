"""Crossref DOI metadata checks, not full-text or scientific-support validation.

Source contract: https://www.crossref.org/documentation/retrieve-metadata/rest-api/
Only a normalized DOI leaves the process. The endpoint is fixed, redirects are
disabled, response size and request count are bounded. Injectable transports use
transport(url, timeout_seconds) -> {'status': int, 'body': dict|str|bytes}.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE_URL = 'https://api.crossref.org/works/'
MAX_UNIQUE_DOIS = 20
REQUEST_TIMEOUT = 4.0
TOTAL_TIMEOUT = 30.0
MAX_ATTEMPTS = 2
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
STATUSES = ('metadata_match', 'metadata_mismatch', 'not_found', 'unavailable', 'invalid')


def normalize_doi(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError('DOI 为空或长度不合法')
    value = value.strip()
    if value.lower().startswith(('https://', 'http://')):
        parsed = urlsplit(value)
        if parsed.netloc.lower() not in ('doi.org', 'dx.doi.org') or parsed.query or parsed.fragment:
            raise ValueError('DOI URL 仅接受 doi.org 或 dx.doi.org，且不得包含查询参数')
        value = unquote(parsed.path.lstrip('/'))
    value = re.sub(r'^doi\s*:\s*', '', value, flags=re.I).strip()
    value = value.rstrip('.,;，。；')
    for left, right in (('(', ')'), ('[', ']')):
        while value.endswith(right) and value.count(right) > value.count(left):
            value = value[:-1]
    if (not re.fullmatch(r'10\.\d{4,9}/[^\s<>"{}|\\^`?#\x00-\x1f]+', value, flags=re.I)
            or any(ord(c) == 127 for c in value)):
        raise ValueError('DOI 格式不合法；不得包含任意 URL、空白或控制字符')
    return value.lower()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _transport(url, timeout):
    request = Request(url, headers={'Accept': 'application/json',
                                   'User-Agent': 'LunHeng-V2/0.2 (DOI metadata verifier)'})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
            content = response.read(MAX_RESPONSE_BYTES + 1)
            if len(content) > MAX_RESPONSE_BYTES:
                raise ValueError('Crossref 响应超过大小限制')
            return {'status': response.status, 'body': content}
    except HTTPError as exc:
        return {'status': exc.code, 'body': {}}


def _text(value):
    value = re.sub(r'<[^>]+>', '', value if isinstance(value, str) else '')
    return ' '.join(value.split())


def _compare(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', _text(value)).casefold() if c.isalnum())


def _metadata(body):
    if isinstance(body, (str, bytes)):
        body = json.loads(body)
    if not isinstance(body, dict) or not isinstance(body.get('message'), dict):
        raise ValueError('Crossref 响应不含有效元数据')
    raw = body['message']
    doi = normalize_doi(raw.get('DOI'))
    titles = raw.get('title', [])
    title = _text(titles[0]) if isinstance(titles, list) and titles else ''
    authors = []
    for author in raw.get('author', []) if isinstance(raw.get('author', []), list) else []:
        if isinstance(author, dict):
            name = _text(author.get('name') or ' '.join(str(author.get(k, '')) for k in ('given', 'family')))
            if name:
                authors.append(name)
    year = None
    for key in ('published', 'published-print', 'published-online', 'issued'):
        date = raw.get(key, {})
        parts = date.get('date-parts', []) if isinstance(date, dict) else []
        if parts and isinstance(parts[0], list) and parts[0] and type(parts[0][0]) is int:
            year = parts[0][0]
            break
    container = raw.get('container-title', [])
    return {'doi': doi, 'title': title, 'authors': authors, 'year': year,
            'container_title': _text(container[0]) if isinstance(container, list) and container else '',
            'publisher': _text(raw.get('publisher', '')), 'type': _text(raw.get('type', ''))}


def _fetch(doi, transport, deadline):
    source_url = BASE_URL + quote(doi, safe='')
    result = {'source_url': source_url, 'checked_at': datetime.now(timezone.utc).isoformat(),
              'metadata': None, 'metadata_hash': None, 'attempts': 0}
    for attempt in range(MAX_ATTEMPTS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        result['attempts'] += 1
        try:
            response = transport(source_url, min(REQUEST_TIMEOUT, remaining))
            status = response['status']
            result['http_status'] = status
            if status == 200:
                metadata = _metadata(response.get('body'))
                result.update(status='metadata_match', metadata=metadata,
                              metadata_hash=hashlib.sha256(json.dumps(metadata, ensure_ascii=False,
                                  sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest())
                return result
            if status == 404:
                return dict(result, status='not_found', message='Crossref 未命中此 DOI；未命中不等于伪造，可能属于其他注册机构或尚未收录。')
            if status != 429 and status not in (500, 502, 503, 504):
                break
        except (TimeoutError, OSError, URLError):
            result['error_code'] = 'network_or_timeout'
        except (ValueError, TypeError, KeyError):
            result['error_code'] = 'invalid_provider_response'
            break
        if attempt + 1 < MAX_ATTEMPTS and deadline - time.monotonic() > 0.15:
            time.sleep(0.15)
    return dict(result, status='unavailable', message='Crossref 暂不可用、响应异常或超过查询时限；本次未完成元数据核验。')


def check_references(doc: dict, transport=None) -> dict:
    """Check at most 20 unique DOIs. Each citation retains its own title comparison."""
    if not isinstance(doc, dict) or not isinstance(doc.get('references', []), list):
        raise ValueError('输入必须含 references 数组')
    if len(doc.get('references', [])) > 10000:
        raise ValueError('references 不能超过 10000 条')
    transport = transport or _transport
    checked_at = datetime.now(timezone.utc).isoformat()
    deadline, cache, checks, warnings = time.monotonic() + TOTAL_TIMEOUT, {}, [], []
    for index, reference in enumerate(doc.get('references', []), 1):
        if not isinstance(reference, dict):
            raise ValueError('references 每条必须为对象')
        check = {'reference_id': reference.get('id', f'R{index}'), 'id': reference.get('id', f'R{index}'),
                 'paragraph_id': reference.get('paragraph_id'), 'supplied_doi': reference.get('doi', ''),
                 'support_status': 'unverified', 'full_text_status': 'unverified',
                 'support_message': '仅核对登记元数据；未读取全文，不能据此判断支持或反驳稿件主张。',
                 'checked_at': checked_at, 'source_url': None, 'metadata': None, 'metadata_hash': None,
                 'compared_fields': [], 'mismatched_fields': []}
        try:
            doi = normalize_doi(reference.get('doi', ''))
        except ValueError:
            checks.append(dict(check, status='invalid', message='作者提供的 DOI 格式无效，未发起网络请求。'))
            continue
        check['doi'] = doi
        if doi not in cache:
            if len(cache) >= MAX_UNIQUE_DOIS:
                checks.append(dict(check, status='unavailable', message='超过每次 20 个不同 DOI 的查询上限，本条未查询。'))
                if not warnings:
                    warnings.append('每次最多查询 20 个不同 DOI，其余明确标记为未完成。')
                continue
            cache[doi] = _fetch(doi, transport, deadline)
        check.update(cache[doi])
        if check['status'] == 'metadata_match':
            metadata = check['metadata']
            pairs = [('doi', doi, metadata['doi'])]
            if reference.get('title'):
                pairs.append(('title', reference['title'], metadata['title']))
            if reference.get('year') is not None:
                pairs.append(('year', str(reference['year']), str(metadata['year'])))
            if reference.get('authors'):
                supplied = reference['authors']
                pairs.append(('authors', ' '.join(str(v) for v in supplied) if isinstance(supplied, list) else supplied,
                              ' '.join(metadata['authors'])))
            check['compared_fields'] = [field for field, _, _ in pairs]
            check['mismatched_fields'] = [field for field, supplied, actual in pairs if _compare(supplied) != _compare(actual)]
            if check['mismatched_fields']:
                check.update(status='metadata_mismatch', message='提供的元数据与 Crossref 登记字段不一致，需人工核对；不代表科学主张错误。')
            else:
                check['message'] = '所比较的字段与 Crossref 登记元数据一致；没有核验全文或科学支持关系。'
            check['metadata_hash_scope'] = 'normalized returned bibliographic metadata only'
        checks.append(check)
    return {'checks': checks, 'summary': {s: sum(c['status'] == s for c in checks) for s in STATUSES},
            'checked_at': checked_at, 'unique_dois_requested': sum(v['attempts'] > 0 for v in cache.values()),
            'request_attempts': sum(v['attempts'] for v in cache.values()), 'warnings': warnings,
            'provider': 'Crossref', 'support_status': 'unverified',
            'privacy': 'Only DOI identifiers are sent to api.crossref.org; manuscript text is not sent.',
            'source_documentation': 'https://www.crossref.org/documentation/retrieve-metadata/rest-api/'}
