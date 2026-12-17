# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Pluggable Open-Research Retrieval Adapter, Rate Limiter, WAL Cache & Immutable Audit Log.

Implements offline-first, security-hardened, legally bounded academic data retrieval
for LunHeng (论衡) V8.0:

- Pluggable `BaseOpenResearchAdapter` interface with 5 real adapters:
  1. `CrossrefAdapter` (`https://api.crossref.org/works/{doi}`)
  2. `ArXivAdapter` (`https://export.arxiv.org/api/query?id_list={arxiv_id}`)
  3. `PmcOpenAccessAdapter` (`esummary` + `efetch` XML from `eutils.ncbi.nlm.nih.gov`,
     strictly inspecting JATS XML `<license>` and publisher restriction notices to
     separate `open_fulltext` from `abstract_only` / `unavailable_restricted`)
  4. `OpenAlexAdapter` (`https://api.openalex.org/works/...`, gracefully surfacing
     TLS/network timeouts as `fetch_status='network_timeout'`)
  5. `UserAuthorizedLocalAdapter` (reads user-authorized local JSON/text or bundled
     CC BY 4.0 / CC BY-SA 4.0 real paper archives with real SHA-256 verification)
- Polite per-host `TokenBucketRateLimiter`, bounded retry with exponential backoff,
  and redirect-disabled HTTPS transport (`NoRedirectHandler`) guarded by
  `validate_open_research_url`.
- Dedicated SQLite WAL cache + batch checkpoint/resume + append-only immutable
  `open_research_audit_log` (`demo/.local/open_research_cache.sqlite3`, isolated
  from all V7 SQLite databases).
- `OpenResearchRouter` defaulting strictly to `allow_network=False`.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path, PurePosixPath
import re
import socket
import sqlite3
import ssl
import threading
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from .open_research_provenance import (
    ACCESS_LEVELS,
    ALLOWED_OPEN_RESEARCH_HOSTS,
    PROVENANCE_SCHEMA,
    SecurityPolicyError,
    build_provenance_record,
    classify_license,
    guard_paywall_and_login,
    normalize_arxiv_id,
    normalize_doi,
    normalize_openalex_id,
    normalize_pmcid,
    parse_arxiv_id,
    parse_doi,
    parse_open_research_identifier,
    parse_openalex_id,
    parse_pmcid,
    sha256_bytes,
    sha256_canonical_json,
    sha256_text,
    utc_now_iso,
    validate_open_research_url,
)

ADAPTER_SCHEMA = 'lunheng.open-research-adapter.v8'

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_CACHE_DB_PATH = DEMO_ROOT / '.local' / 'open_research_cache.sqlite3'
DEFAULT_SNAPSHOT_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_open_research_corpus.json'
REAL_SOURCES_DIR = PROTOTYPE_DIR / 'data' / 'real_sources'

MAX_RESPONSE_BYTES = 4 * 1024 * 1024  # 4 MB cap
MAX_LOCAL_FILE_BYTES = 16 * 1024 * 1024  # 16 MB cap
DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_BASE_S = 0.5
DEFAULT_CACHE_TTL_HOURS = 168  # 7 days

USER_AGENT = 'LunHeng-V8-OpenResearch/8.0 (open-science verification; https://github.com/lunheng-open-research)'

RETRYABLE_HTTP_STATUSES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class RedirectBlockedError(SecurityPolicyError):
    """Raised when an upstream host attempts an HTTP 3xx redirect."""


class NetworkTimeoutError(TimeoutError):
    """Raised when a live HTTPS request times out (socket or TLS handshake)."""


class NoRedirectHandler(HTTPRedirectHandler):
    """Strict urllib redirect handler that refuses all HTTP 3xx redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RedirectBlockedError(
            f'禁止跟随 HTTP {code} 重定向（目标：{str(newurl or "")[:120]}），防止 SSRF 跳转或登录重定向。',
            code=f'redirect_blocked_{code}',
            url=str(newurl or '')[:200],
        )


def _strip_tags(text: str) -> str:
    cleaned = re.sub(r'<[^>]+>', ' ', str(text or ''))
    return ' '.join(cleaned.split())


def _normalize_whitespace(text: str) -> str:
    return ' '.join(str(text or '').split())


def _local_tag(tag: str) -> str:
    if '}' in tag:
        return tag.rsplit('}', 1)[-1]
    return tag


def _element_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ''
    return _normalize_whitespace(''.join(elem.itertext()))


def _is_timeout_exception(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout, NetworkTimeoutError)):
        return True
    if isinstance(exc, URLError):
        reason = getattr(exc, 'reason', None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return True
        text = f'{exc} {reason}'.lower()
        return any(tok in text for tok in ('timed out', 'timeout', 'handshake operation timed out'))
    if isinstance(exc, ssl.SSLError):
        return 'timed out' in str(exc).lower() or 'timeout' in str(exc).lower()
    return 'timed out' in str(exc).lower()


# ---------------------------------------------------------------------------
# Polite Token-Bucket Rate Limiter
# ---------------------------------------------------------------------------

class TokenBucketRateLimiter:
    """Thread-safe per-host polite token-bucket rate limiter."""

    def __init__(
        self,
        *,
        default_rate_per_sec: float = 2.0,
        default_burst: float = 2.0,
        per_host_rates: dict[str, tuple[float, float]] | None = None,
        clock: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self._default_rate = max(0.05, float(default_rate_per_sec))
        self._default_burst = max(1.0, float(default_burst))
        self._per_host_rates = dict(per_host_rates or {
            'api.crossref.org': (2.0, 2.0),
            'export.arxiv.org': (0.34, 1.0),  # arXiv polite: <= 1 req / 3s burst
            'eutils.ncbi.nlm.nih.gov': (2.5, 2.0),  # NCBI polite: <= 3 req/s without key
            'api.openalex.org': (2.0, 2.0),
            'api.semanticscholar.org': (1.0, 1.0),
        })
        self._clock = clock or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}
        self.wait_events: list[dict[str, Any]] = []

    def acquire(self, host: str, tokens: float = 1.0) -> float:
        """Consume `tokens` for `host`, sleeping politely when bucket is depleted.

        Returns the number of seconds slept.
        """
        key = str(host or 'default').lower()
        rate, burst = self._per_host_rates.get(key, (self._default_rate, self._default_burst))
        slept = 0.0
        with self._lock:
            now = self._clock()
            avail, last = self._buckets.get(key, (burst, now))
            elapsed = max(0.0, now - last)
            avail = min(burst, avail + elapsed * rate)
            if avail < tokens:
                needed = tokens - avail
                wait_s = needed / rate
                self._sleep(wait_s)
                slept = wait_s
                now = self._clock()
                avail = 0.0
                self.wait_events.append({'host': key, 'wait_s': round(wait_s, 4)})
            else:
                avail -= tokens
            self._buckets[key] = (avail, now)
        return slept


# ---------------------------------------------------------------------------
# Secure Redirect-Disabled HTTPS Transport
# ---------------------------------------------------------------------------

def default_https_transport(
    url: str,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    headers: dict[str, str] | None = None,
    resolve_dns: bool = False,
) -> dict[str, Any]:
    """Perform a single SSRF-guarded, redirect-disabled, size-bounded HTTPS GET."""
    validate_open_research_url(url, resolve_dns=resolve_dns)
    req_headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'application/json, application/xml, text/xml;q=0.9, */*;q=0.1',
    }
    if headers:
        req_headers.update(headers)
    req = Request(url, headers=req_headers, method='GET')
    opener = build_opener(NoRedirectHandler())
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            status = int(getattr(resp, 'status', 200))
            if 300 <= status < 400:
                loc = resp.headers.get('Location', '') if resp.headers else ''
                raise RedirectBlockedError(
                    f'禁止跟随 HTTP {status} 重定向。',
                    code=f'redirect_blocked_{status}',
                    url=str(loc)[:200],
                )
            body = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError(f'上游响应体积超过 {MAX_RESPONSE_BYTES} 字节安全上限。')
            resp_headers = {k.lower(): v for k, v in resp.headers.items()} if resp.headers else {}
            return {'status': status, 'body': body, 'headers': resp_headers}
    except RedirectBlockedError:
        raise
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            loc = exc.headers.get('Location', '') if exc.headers else ''
            raise RedirectBlockedError(
                f'禁止跟随 HTTP {exc.code} 重定向。',
                code=f'redirect_blocked_{exc.code}',
                url=str(loc)[:200],
            ) from exc
        err_body = b''
        try:
            err_body = exc.read(65536)
        except Exception:
            pass
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return {'status': int(exc.code), 'body': err_body, 'headers': resp_headers}
    except Exception as exc:
        if _is_timeout_exception(exc):
            raise NetworkTimeoutError(f'HTTPS 请求超时（{timeout_s:.1f}s）：{exc}') from exc
        raise


def _execute_http_with_retry(
    url: str,
    *,
    transport: Callable[..., dict[str, Any]],
    rate_limiter: TokenBucketRateLimiter,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    headers: dict[str, str] | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
    sleep_fn: Callable[[float], None] | None = None,
    resolve_dns: bool = False,
) -> dict[str, Any]:
    """Validate URL, apply polite rate limiting, and retry transient failures with backoff."""
    validated = validate_open_research_url(url, resolve_dns=resolve_dns)
    host = validated['host']
    sleeper = sleep_fn or time.sleep

    attempts = 0
    last_status: int | None = None
    last_error = ''
    retry_delays: list[float] = []

    for attempt in range(max_retries + 1):
        attempts += 1
        rate_limiter.acquire(host)
        try:
            try:
                resp = transport(url, timeout_s=timeout_s, headers=headers)
            except TypeError:
                resp = transport(url, timeout_s)
            status = int(resp.get('status', 0))
            last_status = status
            resp_headers = {
                str(k).lower(): str(v)
                for k, v in (resp.get('headers') or {}).items()
            }
            if 300 <= status < 400:
                raise RedirectBlockedError(
                    f'响应尝试 HTTP {status} 重定向，已按安全策略阻断。',
                    code=f'redirect_blocked_{status}',
                    url=str(resp_headers.get('location', ''))[:200],
                )
            if status in RETRYABLE_HTTP_STATUSES and attempt < max_retries:
                retry_after = resp_headers.get('retry-after', '').strip()
                if retry_after.isdigit():
                    delay = min(5.0, float(int(retry_after)))
                else:
                    delay = backoff_base_s * (2 ** attempt)
                retry_delays.append(round(delay, 4))
                sleeper(delay)
                continue
            body = resp.get('body', b'')
            if isinstance(body, str):
                body = body.encode('utf-8')
            elif isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=False).encode('utf-8')
            return {
                'ok': status == 200,
                'status': status,
                'body': bytes(body),
                'headers': resp_headers,
                'attempts': attempts,
                'retry_delays': retry_delays,
                'error_code': None if status == 200 else f'http_{status}',
                'error_detail': '' if status == 200 else f'HTTP {status}',
            }
        except (SecurityPolicyError, RedirectBlockedError):
            raise
        except Exception as exc:
            is_to = _is_timeout_exception(exc)
            last_error = f'{type(exc).__name__}: {exc}'
            if attempt < max_retries and (is_to or isinstance(exc, (URLError, OSError))):
                delay = backoff_base_s * (2 ** attempt)
                retry_delays.append(round(delay, 4))
                sleeper(delay)
                continue
            return {
                'ok': False,
                'status': last_status,
                'body': b'',
                'headers': {},
                'attempts': attempts,
                'retry_delays': retry_delays,
                'error_code': 'network_timeout' if is_to else 'network_error',
                'error_detail': last_error,
            }

    return {
        'ok': False,
        'status': last_status,
        'body': b'',
        'headers': {},
        'attempts': attempts,
        'retry_delays': retry_delays,
        'error_code': 'max_retries_exhausted',
        'error_detail': last_error or f'HTTP {last_status}',
    }


# ---------------------------------------------------------------------------
# SQLite WAL Cache + Checkpoint/Resume + Immutable Audit Log
# ---------------------------------------------------------------------------

class OpenResearchCacheStore:
    """Dedicated SQLite WAL store for V8 open-research caching, checkpoints, and immutable audit logs."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_CACHE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL;')
        conn.execute('PRAGMA synchronous=NORMAL;')
        conn.execute('PRAGMA foreign_keys=ON;')
        conn.execute('PRAGMA busy_timeout=5000;')
        return conn

    @contextmanager
    def _session(self):
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS open_research_cache (
                    cache_key TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    canonical_id TEXT NOT NULL,
                    version TEXT,
                    access_level TEXT NOT NULL,
                    fetch_status TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    fetched_at_utc TEXT NOT NULL,
                    expires_at_utc TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_or_cache_id
                    ON open_research_cache(canonical_id, provider);

                CREATE TABLE IF NOT EXISTS open_research_checkpoints (
                    job_id TEXT NOT NULL,
                    item_key TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    identifier TEXT NOT NULL,
                    canonical_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fetch_status TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    PRIMARY KEY (job_id, item_key)
                );

                CREATE TABLE IF NOT EXISTS open_research_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recorded_at_utc TEXT NOT NULL,
                    action TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    identifier TEXT NOT NULL,
                    request_url TEXT NOT NULL,
                    allow_network INTEGER NOT NULL,
                    cache_hit INTEGER NOT NULL,
                    http_status INTEGER,
                    fetch_status TEXT NOT NULL,
                    access_level TEXT NOT NULL,
                    license TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    error_detail TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );

                CREATE TRIGGER IF NOT EXISTS trg_or_audit_no_update
                BEFORE UPDATE ON open_research_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'open_research_audit_log is append-only and immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_or_audit_no_delete
                BEFORE DELETE ON open_research_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'open_research_audit_log is append-only and immutable');
                END;
                """
            )

    @staticmethod
    def make_cache_key(provider: str, canonical_id: str) -> str:
        return f'{provider.strip().lower()}::{canonical_id.strip()}'

    def get_cached(self, provider: str, canonical_id: str, *, allow_expired: bool = False) -> dict[str, Any] | None:
        key = self.make_cache_key(provider, canonical_id)
        with self._lock, self._session() as conn:
            row = conn.execute(
                'SELECT record_json, expires_at_utc FROM open_research_cache WHERE cache_key = ?',
                (key,),
            ).fetchone()
        if row is None:
            return None
        if not allow_expired:
            now_iso = utc_now_iso()
            if str(row['expires_at_utc']) < now_iso:
                return None
        try:
            data = json.loads(row['record_json'])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    def find_cached_any_provider(self, canonical_id: str, *, allow_expired: bool = False) -> dict[str, Any] | None:
        with self._lock, self._session() as conn:
            rows = conn.execute(
                'SELECT record_json, expires_at_utc, access_level FROM open_research_cache '
                'WHERE canonical_id = ? ORDER BY fetched_at_utc DESC',
                (canonical_id.strip(),),
            ).fetchall()
        now_iso = utc_now_iso()
        # Prefer higher-trust access levels when multiple cached entries exist
        rank = {
            'open_fulltext': 0,
            'user_authorized_fulltext': 1,
            'abstract_only': 2,
            'metadata_only': 3,
            'unavailable_restricted': 4,
        }
        candidates: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            if not allow_expired and str(row['expires_at_utc']) < now_iso:
                continue
            try:
                rec = json.loads(row['record_json'])
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                candidates.append((rank.get(str(row['access_level']), 9), rec))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    def put_cached(
        self,
        record: dict[str, Any],
        *,
        ttl_hours: int = DEFAULT_CACHE_TTL_HOURS,
    ) -> None:
        prov = record.get('provenance') or {}
        provider = str(record.get('provider') or prov.get('source_provider') or 'unknown')
        canonical_id = str(record.get('canonical_id') or prov.get('canonical_id') or '')
        if not canonical_id:
            return
        fetched_at = str(prov.get('fetched_at_utc') or utc_now_iso())
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()
        key = self.make_cache_key(provider, canonical_id)
        serialized = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with self._lock, self._session() as conn:
            conn.execute(
                """
                INSERT INTO open_research_cache (
                    cache_key, provider, canonical_id, version, access_level,
                    fetch_status, content_sha256, record_json, fetched_at_utc, expires_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    version = excluded.version,
                    access_level = excluded.access_level,
                    fetch_status = excluded.fetch_status,
                    content_sha256 = excluded.content_sha256,
                    record_json = excluded.record_json,
                    fetched_at_utc = excluded.fetched_at_utc,
                    expires_at_utc = excluded.expires_at_utc
                """,
                (
                    key,
                    provider,
                    canonical_id,
                    prov.get('version'),
                    str(prov.get('access_level') or 'unavailable_restricted'),
                    str(record.get('fetch_status') or prov.get('fetch_status') or 'ok'),
                    str(prov.get('content_sha256') or sha256_text(serialized)),
                    serialized,
                    fetched_at,
                    expires_at,
                ),
            )

    def mark_checkpoint(
        self,
        job_id: str,
        item_key: str,
        *,
        provider: str,
        identifier: str,
        canonical_id: str,
        status: str,
        fetch_status: str,
    ) -> None:
        with self._lock, self._session() as conn:
            conn.execute(
                """
                INSERT INTO open_research_checkpoints (
                    job_id, item_key, provider, identifier, canonical_id, status, fetch_status, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, item_key) DO UPDATE SET
                    provider = excluded.provider,
                    canonical_id = excluded.canonical_id,
                    status = excluded.status,
                    fetch_status = excluded.fetch_status,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (
                    str(job_id),
                    str(item_key),
                    str(provider),
                    str(identifier),
                    str(canonical_id),
                    str(status),
                    str(fetch_status),
                    utc_now_iso(),
                ),
            )

    def get_checkpoints(self, job_id: str) -> dict[str, dict[str, Any]]:
        with self._lock, self._session() as conn:
            rows = conn.execute(
                'SELECT * FROM open_research_checkpoints WHERE job_id = ?',
                (str(job_id),),
            ).fetchall()
        return {str(row['item_key']): dict(row) for row in rows}

    def append_audit_log(
        self,
        *,
        action: str,
        provider: str,
        identifier: str,
        request_url: str,
        allow_network: bool,
        cache_hit: bool,
        http_status: int | None,
        fetch_status: str,
        access_level: str,
        license_name: str,
        content_sha256: str,
        error_detail: str = '',
    ) -> dict[str, Any]:
        recorded_at = utc_now_iso()
        with self._lock, self._session() as conn:
            prev_row = conn.execute(
                'SELECT entry_hash FROM open_research_audit_log ORDER BY id DESC LIMIT 1'
            ).fetchone()
            prev_hash = str(prev_row['entry_hash']) if prev_row else ('0' * 64)
            payload = {
                'recorded_at_utc': recorded_at,
                'action': str(action),
                'provider': str(provider),
                'identifier': str(identifier),
                'request_url': str(request_url),
                'allow_network': bool(allow_network),
                'cache_hit': bool(cache_hit),
                'http_status': http_status,
                'fetch_status': str(fetch_status),
                'access_level': str(access_level),
                'license': str(license_name),
                'content_sha256': str(content_sha256),
                'error_detail': str(error_detail),
                'prev_hash': prev_hash,
            }
            entry_hash = sha256_canonical_json(payload)
            cur = conn.execute(
                """
                INSERT INTO open_research_audit_log (
                    recorded_at_utc, action, provider, identifier, request_url,
                    allow_network, cache_hit, http_status, fetch_status,
                    access_level, license, content_sha256, error_detail,
                    prev_hash, entry_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    recorded_at,
                    payload['action'],
                    payload['provider'],
                    payload['identifier'],
                    payload['request_url'],
                    1 if allow_network else 0,
                    1 if cache_hit else 0,
                    http_status,
                    payload['fetch_status'],
                    payload['access_level'],
                    payload['license'],
                    payload['content_sha256'],
                    payload['error_detail'],
                    prev_hash,
                    entry_hash,
                ),
            )
            payload['id'] = int(cur.lastrowid)
            payload['entry_hash'] = entry_hash
            return payload

    def list_audit_log(self, *, limit: int = 100, provider: str | None = None) -> list[dict[str, Any]]:
        lim = max(1, min(1000, int(limit)))
        with self._lock, self._session() as conn:
            if provider:
                rows = conn.execute(
                    'SELECT * FROM open_research_audit_log WHERE provider = ? ORDER BY id ASC LIMIT ?',
                    (str(provider), lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM open_research_audit_log ORDER BY id ASC LIMIT ?',
                    (lim,),
                ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item['allow_network'] = bool(item['allow_network'])
            item['cache_hit'] = bool(item['cache_hit'])
            results.append(item)
        return results

    def verify_audit_chain(self) -> dict[str, Any]:
        """Verify tamper-evident SHA-256 hash chain across all audit log entries."""
        entries = self.list_audit_log(limit=1000)
        prev = '0' * 64
        for idx, entry in enumerate(entries):
            if entry['prev_hash'] != prev:
                return {'valid': False, 'checked': idx, 'broken_id': entry['id'], 'reason': 'prev_hash_mismatch'}
            payload = {
                'recorded_at_utc': entry['recorded_at_utc'],
                'action': entry['action'],
                'provider': entry['provider'],
                'identifier': entry['identifier'],
                'request_url': entry['request_url'],
                'allow_network': bool(entry['allow_network']),
                'cache_hit': bool(entry['cache_hit']),
                'http_status': entry['http_status'],
                'fetch_status': entry['fetch_status'],
                'access_level': entry['access_level'],
                'license': entry['license'],
                'content_sha256': entry['content_sha256'],
                'error_detail': entry['error_detail'],
                'prev_hash': entry['prev_hash'],
            }
            expected = sha256_canonical_json(payload)
            if entry['entry_hash'] != expected:
                return {'valid': False, 'checked': idx, 'broken_id': entry['id'], 'reason': 'entry_hash_mismatch'}
            prev = entry['entry_hash']
        return {'valid': True, 'checked': len(entries), 'head_hash': prev}


# ---------------------------------------------------------------------------
# Base Adapter Interface & Shared Record Builder
# ---------------------------------------------------------------------------

def _make_record(
    *,
    provider: str,
    identifier_type: str,
    canonical_id: str,
    source_url: str,
    access_level: str,
    fetch_status: str,
    http_status: int | None = None,
    version: str | None = None,
    title: str = '',
    authors: list[str] | None = None,
    year: int | None = None,
    venue: str = '',
    publisher: str = '',
    doi: str | None = None,
    arxiv_id: str | None = None,
    pmcid: str | None = None,
    openalex_id: str | None = None,
    abstract: str = '',
    fulltext_sections: list[dict[str, Any]] | None = None,
    fulltext_excerpt: str = '',
    figures: list[dict[str, Any]] | None = None,
    tables: list[dict[str, Any]] | None = None,
    references: list[dict[str, Any]] | None = None,
    license_text: str | None = None,
    license_url: str | None = None,
    raw_payload_bytes: bytes | str | dict[str, Any] = '',
    content_sha256: str | None = None,
    fetched_at_utc: str | None = None,
    allow_user_redistribution: bool = False,
    error_detail: str = '',
    extra: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    sections = list(fulltext_sections or [])
    has_fulltext = bool(fulltext_excerpt.strip() or any(str(s.get('text') or '').strip() for s in sections))

    prov = build_provenance_record(
        source_provider=provider,
        source_url=source_url,
        identifier_type=identifier_type,
        canonical_id=canonical_id,
        access_level=access_level,
        license_text=license_text,
        license_url=license_url,
        content_payload=raw_payload_bytes,
        content_sha256=content_sha256,
        version=version,
        fetched_at_utc=fetched_at_utc,
        fetch_status=fetch_status,
        http_status=http_status,
        has_fulltext=has_fulltext,
        allow_user_redistribution=allow_user_redistribution,
        notes=notes,
    )

    # Double-enforce: never leak fulltext fields if provenance forbids fulltext verification
    if not prov.can_verify_fulltext:
        sections = []
        fulltext_excerpt = ''

    return {
        'schema': ADAPTER_SCHEMA,
        'provider': provider,
        'identifier_type': identifier_type,
        'canonical_id': canonical_id,
        'version': version,
        'fetch_status': fetch_status,
        'http_status': http_status,
        'error_detail': error_detail,
        'access_level': prov.access_level,
        'can_verify_fulltext': prov.can_verify_fulltext,
        'title': title,
        'authors': list(authors or []),
        'year': year,
        'venue': venue,
        'publisher': publisher,
        'identifiers': {
            'doi': doi,
            'arxiv_id': arxiv_id,
            'pmcid': pmcid,
            'openalex_id': openalex_id,
        },
        'abstract': abstract,
        'fulltext_sections': sections,
        'fulltext_excerpt': fulltext_excerpt,
        'figures': list(figures or []),
        'tables': list(tables or []),
        'references': list(references or []),
        'extra': dict(extra or {}),
        'provenance': prov.to_dict(),
    }


class BaseOpenResearchAdapter(ABC):
    """Pluggable interface for all V8 open-research data providers."""

    provider_name: str = ''
    host: str = ''
    supported_id_types: tuple[str, ...] = ()

    def supports_identifier(self, parsed_id: dict[str, Any]) -> bool:
        return parsed_id.get('id_type') in self.supported_id_types

    @abstractmethod
    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        """Return a strictly allowlisted HTTPS request URL for `parsed_id`."""

    @abstractmethod
    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute retrieval and return a normalized V8 record with provenance."""


# ---------------------------------------------------------------------------
# 1. Crossref Adapter (https://api.crossref.org/works/{doi})
# ---------------------------------------------------------------------------

class CrossrefAdapter(BaseOpenResearchAdapter):
    provider_name = 'crossref'
    host = 'api.crossref.org'
    supported_id_types = ('doi',)

    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        doi = normalize_doi(parsed_id['canonical_id'])
        url = f'https://api.crossref.org/works/{quote(doi, safe="")}'
        validate_open_research_url(url)
        return url

    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        doi = normalize_doi(parsed_id['canonical_id'])
        url = self.build_request_url({'canonical_id': doi})
        fetched_at = utc_now_iso()
        resp = _execute_http_with_retry(
            url,
            transport=transport,
            rate_limiter=rate_limiter,
            timeout_s=timeout_s,
            headers={'Accept': 'application/json'},
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            sleep_fn=sleep_fn,
            resolve_dns=resolve_dns,
        )
        if not resp['ok']:
            status = resp['status']
            fstatus = (
                'not_found' if status == 404
                else ('network_timeout' if resp['error_code'] == 'network_timeout'
                      else ('restricted' if status in (401, 402, 403) else (resp['error_code'] or 'http_error')))
            )
            return _make_record(
                provider=self.provider_name,
                identifier_type='doi',
                canonical_id=doi,
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status=fstatus,
                http_status=status,
                doi=doi,
                raw_payload_bytes=resp['body'] or fstatus,
                fetched_at_utc=fetched_at,
                error_detail=resp['error_detail'],
                extra={'attempts': resp['attempts'], 'retry_delays': resp['retry_delays']},
            )

        body_bytes = resp['body']
        try:
            payload = json.loads(body_bytes.decode('utf-8'))
            msg = payload['message'] if isinstance(payload, dict) else None
            if not isinstance(msg, dict):
                raise ValueError('Crossref JSON missing message object')
        except Exception as exc:
            return _make_record(
                provider=self.provider_name,
                identifier_type='doi',
                canonical_id=doi,
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status='parse_error',
                http_status=resp['status'],
                doi=doi,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail=f'Crossref JSON 解析失败：{exc}',
            )

        titles = msg.get('title') or []
        title = _strip_tags(titles[0]) if isinstance(titles, list) and titles else ''
        authors: list[str] = []
        for author in msg.get('author') or []:
            if isinstance(author, dict):
                name = _normalize_whitespace(
                    author.get('name') or f"{author.get('given', '')} {author.get('family', '')}"
                )
                if name:
                    authors.append(name)

        year: int | None = None
        for key in ('published', 'published-print', 'published-online', 'issued', 'created'):
            date_obj = msg.get(key)
            parts = date_obj.get('date-parts') if isinstance(date_obj, dict) else None
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                if isinstance(parts[0][0], int):
                    year = parts[0][0]
                    break

        containers = msg.get('container-title') or []
        venue = _strip_tags(containers[0]) if isinstance(containers, list) and containers else ''
        publisher = _normalize_whitespace(msg.get('publisher') or '')
        abstract = _strip_tags(msg.get('abstract') or '')

        # Extract license entries honestly (prefer open CC license if explicitly declared for VOR)
        raw_licenses = msg.get('license') if isinstance(msg.get('license'), list) else []
        best_lic_url = ''
        best_lic_text = ''
        for lic in raw_licenses:
            if not isinstance(lic, dict):
                continue
            cand_url = str(lic.get('URL') or '').strip()
            if not cand_url:
                continue
            c = classify_license(license_url=cand_url)
            if c['is_open_license']:
                best_lic_url = cand_url
                best_lic_text = c['license']
                break
            if not best_lic_url:
                best_lic_url = cand_url
                best_lic_text = cand_url

        access_level = 'abstract_only' if abstract else 'metadata_only'
        notes = [
            'Crossref REST API 仅返回书目元数据与可选摘要，不含开放全文；can_verify_fulltext 严格为 False。'
        ]

        return _make_record(
            provider=self.provider_name,
            identifier_type='doi',
            canonical_id=normalize_doi(msg.get('DOI') or doi),
            source_url=url,
            access_level=access_level,
            fetch_status='ok',
            http_status=200,
            title=title,
            authors=authors,
            year=year,
            venue=venue,
            publisher=publisher,
            doi=normalize_doi(msg.get('DOI') or doi),
            abstract=abstract,
            license_text=best_lic_text,
            license_url=best_lic_url,
            raw_payload_bytes=body_bytes,
            fetched_at_utc=fetched_at,
            extra={
                'work_type': str(msg.get('type') or ''),
                'is_referenced_by_count': msg.get('is-referenced-by-count'),
                'reference_count': msg.get('reference-count'),
                'crossref_url': str(msg.get('URL') or ''),
                'attempts': resp['attempts'],
                'retry_delays': resp['retry_delays'],
            },
            notes=notes,
        )


# ---------------------------------------------------------------------------
# 2. arXiv Adapter (https://export.arxiv.org/api/query?id_list={arxiv_id})
# ---------------------------------------------------------------------------

class ArXivAdapter(BaseOpenResearchAdapter):
    provider_name = 'arxiv'
    host = 'export.arxiv.org'
    supported_id_types = ('arxiv',)

    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        arxiv_id = normalize_arxiv_id(parsed_id['canonical_id'])
        url = f'https://export.arxiv.org/api/query?id_list={quote(arxiv_id, safe="")}'
        validate_open_research_url(url)
        return url

    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        info = parse_arxiv_id(parsed_id['canonical_id'])
        arxiv_id = info['canonical_id']
        url = self.build_request_url(info)
        fetched_at = utc_now_iso()
        resp = _execute_http_with_retry(
            url,
            transport=transport,
            rate_limiter=rate_limiter,
            timeout_s=timeout_s,
            headers={'Accept': 'application/atom+xml, application/xml'},
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            sleep_fn=sleep_fn,
            resolve_dns=resolve_dns,
        )
        if not resp['ok']:
            status = resp['status']
            fstatus = 'network_timeout' if resp['error_code'] == 'network_timeout' else (resp['error_code'] or 'http_error')
            return _make_record(
                provider=self.provider_name,
                identifier_type='arxiv',
                canonical_id=arxiv_id,
                version=info['version'],
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status=fstatus,
                http_status=status,
                arxiv_id=arxiv_id,
                raw_payload_bytes=resp['body'] or fstatus,
                fetched_at_utc=fetched_at,
                error_detail=resp['error_detail'],
                extra={'attempts': resp['attempts'], 'retry_delays': resp['retry_delays']},
            )

        body_bytes = resp['body']
        try:
            root = ET.fromstring(body_bytes)
        except ET.ParseError as exc:
            return _make_record(
                provider=self.provider_name,
                identifier_type='arxiv',
                canonical_id=arxiv_id,
                version=info['version'],
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status='parse_error',
                http_status=200,
                arxiv_id=arxiv_id,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail=f'arXiv Atom XML 解析失败：{exc}',
            )

        entries = [el for el in root if _local_tag(el.tag) == 'entry']
        if not entries:
            return _make_record(
                provider=self.provider_name,
                identifier_type='arxiv',
                canonical_id=arxiv_id,
                version=info['version'],
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status='not_found',
                http_status=200,
                arxiv_id=arxiv_id,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail='arXiv Atom feed 未返回匹配条目。',
            )

        entry = entries[0]
        entry_id_text = ''
        title = ''
        summary = ''
        published = ''
        updated = ''
        authors: list[str] = []
        arxiv_doi: str | None = None
        comment = ''
        journal_ref = ''
        primary_category = ''
        rights = ''

        for child in entry:
            tag = _local_tag(child.tag)
            if tag == 'id':
                entry_id_text = _element_text(child)
            elif tag == 'title':
                title = _element_text(child)
            elif tag == 'summary':
                summary = _element_text(child)
            elif tag == 'published':
                published = _element_text(child)
            elif tag == 'updated':
                updated = _element_text(child)
            elif tag == 'author':
                for sub in child:
                    if _local_tag(sub.tag) == 'name':
                        name = _element_text(sub)
                        if name:
                            authors.append(name)
            elif tag == 'doi':
                raw_doi = _element_text(child)
                try:
                    arxiv_doi = normalize_doi(raw_doi)
                except ValueError:
                    arxiv_doi = None
            elif tag == 'comment':
                comment = _element_text(child)
            elif tag == 'journal_ref':
                journal_ref = _element_text(child)
            elif tag == 'primary_category':
                primary_category = str(child.attrib.get('term') or '').strip()
            elif tag == 'rights':
                rights = _element_text(child)

        # Distinguish arXiv API error pseudo-entries (title == "Error")
        if title.lower() == 'error' and 'not found' in summary.lower():
            return _make_record(
                provider=self.provider_name,
                identifier_type='arxiv',
                canonical_id=arxiv_id,
                version=info['version'],
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status='not_found',
                http_status=200,
                arxiv_id=arxiv_id,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail=summary,
            )

        resolved_id = arxiv_id
        resolved_version = info['version']
        if entry_id_text:
            try:
                parsed_entry = parse_arxiv_id(entry_id_text)
                resolved_id = parsed_entry['canonical_id']
                resolved_version = parsed_entry['version']
            except (ValueError, SecurityPolicyError):
                pass

        year: int | None = None
        m_yr = re.match(r'^(\d{4})-', published)
        if m_yr:
            year = int(m_yr.group(1))

        access_level = 'abstract_only' if summary else 'metadata_only'
        notes = [
            'arXiv Atom API 仅返回元数据与摘要（不含完整正文）；can_verify_fulltext 严格为 False。'
        ]
        return _make_record(
            provider=self.provider_name,
            identifier_type='arxiv',
            canonical_id=resolved_id,
            version=resolved_version,
            source_url=url,
            access_level=access_level,
            fetch_status='ok',
            http_status=200,
            title=title,
            authors=authors,
            year=year,
            venue=journal_ref or f'arXiv:{primary_category}' if primary_category else 'arXiv',
            publisher='arXiv',
            doi=arxiv_doi,
            arxiv_id=resolved_id,
            abstract=summary,
            license_text=rights or 'unknown',
            raw_payload_bytes=body_bytes,
            fetched_at_utc=fetched_at,
            extra={
                'entry_id_url': entry_id_text,
                'published': published,
                'updated': updated,
                'comment': comment,
                'journal_ref': journal_ref,
                'primary_category': primary_category,
                'base_arxiv_id': info['base_id'],
                'attempts': resp['attempts'],
                'retry_delays': resp['retry_delays'],
            },
            notes=notes,
        )


# ---------------------------------------------------------------------------
# 3. PMC Open Access Adapter (esummary + efetch XML on eutils.ncbi.nlm.nih.gov)
# ---------------------------------------------------------------------------

class PmcOpenAccessAdapter(BaseOpenResearchAdapter):
    provider_name = 'pmc_oa'
    host = 'eutils.ncbi.nlm.nih.gov'
    supported_id_types = ('pmcid',)

    def build_esummary_url(self, parsed_id: dict[str, Any]) -> str:
        info = parse_pmcid(parsed_id['canonical_id'])
        url = (
            'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi'
            f'?db=pmc&id={info["numeric_id"]}&retmode=json'
        )
        validate_open_research_url(url)
        return url

    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        info = parse_pmcid(parsed_id['canonical_id'])
        url = (
            'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'
            f'?db=pmc&id={info["numeric_id"]}&retmode=xml'
        )
        validate_open_research_url(url)
        return url

    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        info = parse_pmcid(parsed_id['canonical_id'])
        pmcid = info['canonical_id']
        numeric_id = info['numeric_id']
        esummary_url = self.build_esummary_url(info)
        efetch_url = self.build_request_url(info)
        fetched_at = utc_now_iso()

        # Step 1: esummary metadata probe (optional enhancement, failure does not block efetch)
        esummary_meta: dict[str, Any] = {}
        esummary_resp = _execute_http_with_retry(
            esummary_url,
            transport=transport,
            rate_limiter=rate_limiter,
            timeout_s=timeout_s,
            headers={'Accept': 'application/json'},
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            sleep_fn=sleep_fn,
            resolve_dns=resolve_dns,
        )
        if esummary_resp['ok']:
            try:
                es_json = json.loads(esummary_resp['body'].decode('utf-8'))
                result_map = es_json.get('result') if isinstance(es_json, dict) else {}
                if isinstance(result_map, dict):
                    esummary_meta = result_map.get(numeric_id) or result_map.get(pmcid) or {}
            except Exception:
                esummary_meta = {}

        # Step 2: efetch JATS XML retrieval
        efetch_resp = _execute_http_with_retry(
            efetch_url,
            transport=transport,
            rate_limiter=rate_limiter,
            timeout_s=timeout_s,
            headers={'Accept': 'application/xml, text/xml'},
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            sleep_fn=sleep_fn,
            resolve_dns=resolve_dns,
        )
        if not efetch_resp['ok']:
            status = efetch_resp['status']
            fstatus = 'network_timeout' if efetch_resp['error_code'] == 'network_timeout' else (efetch_resp['error_code'] or 'http_error')
            return _make_record(
                provider=self.provider_name,
                identifier_type='pmcid',
                canonical_id=pmcid,
                source_url=efetch_url,
                access_level='unavailable_restricted',
                fetch_status=fstatus,
                http_status=status,
                pmcid=pmcid,
                title=str(esummary_meta.get('title') or ''),
                raw_payload_bytes=efetch_resp['body'] or fstatus,
                fetched_at_utc=fetched_at,
                error_detail=efetch_resp['error_detail'],
                extra={'esummary_url': esummary_url, 'attempts': efetch_resp['attempts']},
            )

        body_bytes = efetch_resp['body']
        raw_xml_text = body_bytes.decode('utf-8', errors='replace')

        # Check publisher restriction comments BEFORE parsing (ElementTree drops XML comments!)
        paywall_check = guard_paywall_and_login(
            source_url=efetch_url,
            http_status=efetch_resp['status'],
            raw_text_hint=raw_xml_text,
        )

        try:
            root = ET.fromstring(body_bytes)
        except ET.ParseError as exc:
            return _make_record(
                provider=self.provider_name,
                identifier_type='pmcid',
                canonical_id=pmcid,
                source_url=efetch_url,
                access_level='unavailable_restricted',
                fetch_status='parse_error',
                http_status=200,
                pmcid=pmcid,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail=f'PMC JATS XML 解析失败：{exc}',
            )

        article = None
        for elem in root.iter():
            if _local_tag(elem.tag) == 'article':
                article = elem
                break
        if article is None:
            return _make_record(
                provider=self.provider_name,
                identifier_type='pmcid',
                canonical_id=pmcid,
                source_url=efetch_url,
                access_level='unavailable_restricted',
                fetch_status='not_found',
                http_status=200,
                pmcid=pmcid,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail='PMC efetch XML 未包含 <article> 元素。',
            )

        # Front matter extraction
        title = ''
        journal = ''
        publisher = ''
        doi: str | None = None
        pmid: str | None = None
        year: int | None = None
        authors: list[str] = []
        abstract_parts: list[str] = []

        # Strict <license> and <permissions> extraction
        license_texts: list[str] = []
        license_urls: list[str] = []
        copyright_statements: list[str] = []

        for elem in article.iter():
            tag = _local_tag(elem.tag)
            if tag == 'article-title' and not title:
                title = _element_text(elem)
            elif tag == 'journal-title' and not journal:
                journal = _element_text(elem)
            elif tag == 'publisher-name' and not publisher:
                publisher = _element_text(elem)
            elif tag == 'article-id':
                id_kind = str(elem.attrib.get('pub-id-type') or '').lower()
                val = _element_text(elem)
                if id_kind == 'doi' and not doi:
                    try:
                        doi = normalize_doi(val)
                    except ValueError:
                        pass
                elif id_kind == 'pmid' and not pmid:
                    pmid = val
            elif tag == 'pub-date' and year is None:
                for sub in elem:
                    if _local_tag(sub.tag) == 'year':
                        yr_txt = _element_text(sub)
                        if yr_txt.isdigit():
                            year = int(yr_txt)
                            break
            elif tag == 'contrib' and str(elem.attrib.get('contrib-type') or '').lower() == 'author':
                given = ''
                surname = ''
                collab = ''
                for sub in elem.iter():
                    st = _local_tag(sub.tag)
                    if st == 'given-names' and not given:
                        given = _element_text(sub)
                    elif st == 'surname' and not surname:
                        surname = _element_text(sub)
                    elif st == 'collab' and not collab:
                        collab = _element_text(sub)
                full_name = _normalize_whitespace(f'{given} {surname}') or collab
                if full_name:
                    authors.append(full_name)
            elif tag == 'abstract':
                abs_txt = _element_text(elem)
                if abs_txt:
                    abstract_parts.append(abs_txt)
            elif tag == 'copyright-statement':
                cs = _element_text(elem)
                if cs:
                    copyright_statements.append(cs)
            elif tag == 'license':
                lic_type = str(elem.attrib.get('license-type') or '').strip()
                if lic_type:
                    license_texts.append(lic_type)
                for attr_k, attr_v in elem.attrib.items():
                    if attr_k.endswith('href') and attr_v:
                        license_urls.append(str(attr_v).strip())
                lic_body = _element_text(elem)
                if lic_body:
                    license_texts.append(lic_body)
                for sub in elem.iter():
                    for attr_k, attr_v in sub.attrib.items():
                        if attr_k.endswith('href') and attr_v:
                            license_urls.append(str(attr_v).strip())

        if not title and esummary_meta.get('title'):
            title = _strip_tags(str(esummary_meta['title']))
        if not journal and esummary_meta.get('fulljournalname'):
            journal = _normalize_whitespace(str(esummary_meta['fulljournalname']))

        abstract = '\n'.join(abstract_parts).strip()

        # Classify license strictly from XML <license> (NOT assumed OA!)
        combined_lic_text = ' | '.join(license_texts)
        chosen_lic_url = ''
        chosen_lic_info = classify_license(combined_lic_text)
        for cand_url in license_urls:
            cand_info = classify_license(combined_lic_text, license_url=cand_url)
            if cand_info['is_open_license']:
                chosen_lic_url = cand_url
                chosen_lic_info = cand_info
                break
            if not chosen_lic_url:
                chosen_lic_url = cand_url
                chosen_lic_info = cand_info

        # If no <license> element was found, check copyright statement for explicit restrictions
        if not license_texts and not license_urls:
            if copyright_statements:
                chosen_lic_info = classify_license(' | '.join(copyright_statements))
            else:
                chosen_lic_info = classify_license('')

        # Inspect <body> fulltext sections, figures, tables, references
        body_elem = None
        for child in article:
            if _local_tag(child.tag) == 'body':
                body_elem = child
                break

        sections: list[dict[str, Any]] = []
        figures: list[dict[str, Any]] = []
        tables: list[dict[str, Any]] = []
        references: list[dict[str, Any]] = []

        if body_elem is not None:
            for sec in body_elem:
                if _local_tag(sec.tag) == 'sec':
                    sec_title = ''
                    sec_paras: list[str] = []
                    for sub in sec:
                        st = _local_tag(sub.tag)
                        if st == 'title' and not sec_title:
                            sec_title = _element_text(sub)
                        elif st in ('p', 'sec'):
                            txt = _element_text(sub)
                            if txt:
                                sec_paras.append(txt)
                    sec_text = ' '.join(sec_paras).strip()
                    if sec_text:
                        sections.append({
                            'sec_id': str(sec.attrib.get('id') or f'sec_{len(sections) + 1}'),
                            'sec_type': str(sec.attrib.get('sec-type') or ''),
                            'title': sec_title or f'Section {len(sections) + 1}',
                            'text': sec_text[:4000],
                        })
            if not sections:
                body_plain = _element_text(body_elem)
                if body_plain:
                    sections.append({
                        'sec_id': 'body',
                        'sec_type': 'body',
                        'title': 'Body',
                        'text': body_plain[:6000],
                    })

        for elem in article.iter():
            tag = _local_tag(elem.tag)
            if tag == 'fig':
                label = ''
                caption = ''
                for sub in elem:
                    st = _local_tag(sub.tag)
                    if st == 'label' and not label:
                        label = _element_text(sub)
                    elif st == 'caption' and not caption:
                        caption = _element_text(sub)
                if label or caption:
                    figures.append({
                        'id': str(elem.attrib.get('id') or f'fig_{len(figures) + 1}'),
                        'label': label,
                        'caption': caption[:1000],
                    })
            elif tag == 'table-wrap':
                label = ''
                caption = ''
                for sub in elem:
                    st = _local_tag(sub.tag)
                    if st == 'label' and not label:
                        label = _element_text(sub)
                    elif st == 'caption' and not caption:
                        caption = _element_text(sub)
                if label or caption:
                    tables.append({
                        'id': str(elem.attrib.get('id') or f'table_{len(tables) + 1}'),
                        'label': label,
                        'caption': caption[:1000],
                    })
            elif tag == 'ref' and len(references) < 50:
                ref_id = str(elem.attrib.get('id') or f'ref_{len(references) + 1}')
                ref_title = ''
                ref_year = None
                ref_doi = None
                for sub in elem.iter():
                    st = _local_tag(sub.tag)
                    if st == 'article-title' and not ref_title:
                        ref_title = _element_text(sub)
                    elif st == 'year' and ref_year is None:
                        yt = _element_text(sub)
                        if yt.isdigit():
                            ref_year = int(yt)
                    elif st == 'pub-id' and str(sub.attrib.get('pub-id-type') or '').lower() == 'doi' and not ref_doi:
                        try:
                            ref_doi = normalize_doi(_element_text(sub))
                        except ValueError:
                            pass
                references.append({
                    'id': ref_id,
                    'title': ref_title or _element_text(elem)[:240],
                    'year': ref_year,
                    'doi': ref_doi,
                })

        has_body_text = sum(len(s['text']) for s in sections) >= 120
        notes: list[str] = []

        # STRICT OA LICENSE GATE: NEVER treat non-OA XML as open_fulltext!
        if paywall_check['blocked']:
            access_level = 'abstract_only' if abstract else 'unavailable_restricted'
            sections = []
            fulltext_excerpt = ''
            notes.append(paywall_check['reason'])
            notes.append('非开放获取 PMC XML 严禁提升为 open_fulltext；can_verify_fulltext=False。')
        elif chosen_lic_info['is_open_license'] and has_body_text:
            access_level = 'open_fulltext'
            fulltext_excerpt = '\n\n'.join(
                f"[{s['title']}] {s['text'][:1200]}" for s in sections[:6]
            )[:6000]
            notes.append(
                f'PMC JATS XML 经 <license> 严格核验为开放许可（{chosen_lic_info["license"]}）且包含完整 <body> 正文，授权 open_fulltext 核验。'
            )
        else:
            # Missing open license or missing body -> strictly disallow open_fulltext!
            sections = []
            fulltext_excerpt = ''
            if abstract:
                access_level = 'abstract_only'
                notes.append(
                    f'PMC XML 未检测到开放再分发许可（分类：{chosen_lic_info["license"]}）或缺少 <body> 正文；降级为 abstract_only，禁止全文核验。'
                )
            else:
                access_level = 'unavailable_restricted'
                notes.append(
                    f'PMC XML 无开放许可（分类：{chosen_lic_info["license"]}）且无可用摘要/正文；标记为 unavailable_restricted。'
                )

        return _make_record(
            provider=self.provider_name,
            identifier_type='pmcid',
            canonical_id=pmcid,
            source_url=efetch_url,
            access_level=access_level,
            fetch_status='ok',
            http_status=200,
            title=title,
            authors=authors,
            year=year,
            venue=journal,
            publisher=publisher,
            doi=doi,
            pmcid=pmcid,
            abstract=abstract,
            fulltext_sections=sections,
            fulltext_excerpt=fulltext_excerpt,
            figures=figures if access_level == 'open_fulltext' else [],
            tables=tables if access_level == 'open_fulltext' else [],
            references=references,
            license_text=combined_lic_text if combined_lic_text else chosen_lic_info['license'],
            license_url=chosen_lic_url,
            raw_payload_bytes=body_bytes,
            fetched_at_utc=fetched_at,
            extra={
                'esummary_url': esummary_url,
                'esummary_ok': esummary_resp['ok'],
                'pmid': pmid,
                'section_count': len(sections),
                'figure_count': len(figures) if access_level == 'open_fulltext' else 0,
                'table_count': len(tables) if access_level == 'open_fulltext' else 0,
                'reference_count': len(references),
                'xml_had_body_element': body_elem is not None,
                'xml_license_raw': combined_lic_text[:400],
                'publisher_xml_restricted_notice': paywall_check['blocked'],
                'attempts': efetch_resp['attempts'],
            },
            notes=notes,
        )


# ---------------------------------------------------------------------------
# 4. OpenAlex Adapter (https://api.openalex.org/works/...)
# ---------------------------------------------------------------------------

def _reconstruct_openalex_abstract(inverted_index: Any) -> str:
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ''
    positions: dict[int, str] = {}
    for word, idx_list in inverted_index.items():
        if not isinstance(word, str) or not isinstance(idx_list, list):
            continue
        for pos in idx_list:
            if isinstance(pos, int) and pos >= 0:
                positions[pos] = word
    if not positions:
        return ''
    return ' '.join(positions[i] for i in sorted(positions.keys()))


class OpenAlexAdapter(BaseOpenResearchAdapter):
    provider_name = 'openalex'
    host = 'api.openalex.org'
    supported_id_types = ('openalex', 'doi')

    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        id_type = parsed_id['id_type']
        if id_type == 'openalex':
            wid = normalize_openalex_id(parsed_id['canonical_id'])
            url = f'https://api.openalex.org/works/{wid}'
        elif id_type == 'doi':
            doi = normalize_doi(parsed_id['canonical_id'])
            url = f'https://api.openalex.org/works/https://doi.org/{quote(doi, safe="/:")}'
        else:
            raise ValueError(f'OpenAlexAdapter 不支持标识符类型：{id_type}')
        validate_open_research_url(url)
        return url

    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        id_type = parsed_id['id_type']
        canonical_id = parsed_id['canonical_id']
        url = self.build_request_url(parsed_id)
        fetched_at = utc_now_iso()
        resp = _execute_http_with_retry(
            url,
            transport=transport,
            rate_limiter=rate_limiter,
            timeout_s=timeout_s,
            headers={'Accept': 'application/json'},
            max_retries=max_retries,
            backoff_base_s=backoff_base_s,
            sleep_fn=sleep_fn,
            resolve_dns=resolve_dns,
        )
        if not resp['ok']:
            status = resp['status']
            fstatus = (
                'network_timeout' if resp['error_code'] == 'network_timeout'
                else ('not_found' if status == 404
                      else ('restricted' if status in (401, 402, 403) else (resp['error_code'] or 'http_error')))
            )
            return _make_record(
                provider=self.provider_name,
                identifier_type=id_type,
                canonical_id=canonical_id,
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status=fstatus,
                http_status=status,
                doi=canonical_id if id_type == 'doi' else None,
                openalex_id=canonical_id if id_type == 'openalex' else None,
                raw_payload_bytes=resp['body'] or f'{fstatus}:{resp["error_detail"]}',
                fetched_at_utc=fetched_at,
                error_detail=resp['error_detail'],
                extra={'attempts': resp['attempts'], 'retry_delays': resp['retry_delays']},
                notes=[
                    f'OpenAlex 实时探测返回 {fstatus}（{resp["error_detail"] or f"HTTP {status}"}）；系统诚实记录原始网络状态，绝不伪造响应。'
                ],
            )

        body_bytes = resp['body']
        try:
            data = json.loads(body_bytes.decode('utf-8'))
            if not isinstance(data, dict):
                raise ValueError('OpenAlex JSON root is not object')
        except Exception as exc:
            return _make_record(
                provider=self.provider_name,
                identifier_type=id_type,
                canonical_id=canonical_id,
                source_url=url,
                access_level='unavailable_restricted',
                fetch_status='parse_error',
                http_status=200,
                raw_payload_bytes=body_bytes,
                fetched_at_utc=fetched_at,
                error_detail=f'OpenAlex JSON 解析失败：{exc}',
            )

        oa_id: str | None = None
        raw_oa_id = str(data.get('id') or '')
        if raw_oa_id:
            try:
                oa_id = normalize_openalex_id(raw_oa_id)
            except (ValueError, SecurityPolicyError):
                oa_id = None

        rec_doi: str | None = None
        raw_doi = str(data.get('doi') or '')
        if raw_doi:
            try:
                rec_doi = normalize_doi(raw_doi)
            except (ValueError, SecurityPolicyError):
                rec_doi = None

        title = _normalize_whitespace(data.get('title') or data.get('display_name') or '')
        year = data.get('publication_year') if isinstance(data.get('publication_year'), int) else None
        authors: list[str] = []
        for authorship in data.get('authorships') or []:
            if isinstance(authorship, dict):
                author_obj = authorship.get('author') or {}
                name = _normalize_whitespace(author_obj.get('display_name') or '')
                if name:
                    authors.append(name)

        primary_loc = data.get('primary_location') if isinstance(data.get('primary_location'), dict) else {}
        source_obj = primary_loc.get('source') if isinstance(primary_loc.get('source'), dict) else {}
        venue = _normalize_whitespace(source_obj.get('display_name') or '')
        publisher = _normalize_whitespace(source_obj.get('host_organization_name') or '')
        lic_str = str(primary_loc.get('license') or '')
        abstract = _reconstruct_openalex_abstract(data.get('abstract_inverted_index'))
        access_level = 'abstract_only' if abstract else 'metadata_only'

        return _make_record(
            provider=self.provider_name,
            identifier_type=id_type,
            canonical_id=oa_id or canonical_id,
            source_url=url,
            access_level=access_level,
            fetch_status='ok',
            http_status=200,
            title=title,
            authors=authors,
            year=year,
            venue=venue,
            publisher=publisher,
            doi=rec_doi or (canonical_id if id_type == 'doi' else None),
            openalex_id=oa_id,
            abstract=abstract,
            license_text=lic_str,
            raw_payload_bytes=body_bytes,
            fetched_at_utc=fetched_at,
            extra={
                'open_access': data.get('open_access') or {},
                'cited_by_count': data.get('cited_by_count'),
                'attempts': resp['attempts'],
                'retry_delays': resp['retry_delays'],
            },
            notes=['OpenAlex Works API 返回元数据与可选倒排摘要，不含完整正文；can_verify_fulltext 严格为 False。'],
        )


# ---------------------------------------------------------------------------
# 5. User-Authorized Local & Bundled Open-License Paper Adapter
# ---------------------------------------------------------------------------

def _safe_extract_tex_from_zip(zip_path: Path) -> tuple[str, list[dict[str, Any]], str]:
    """Safely read LaTeX text from a bundled CC BY 4.0 paper archive with Zip-Slip & size guards."""
    raw_bytes = zip_path.read_bytes()
    file_sha = sha256_bytes(raw_bytes)
    sections: list[dict[str, Any]] = []
    chunks: list[str] = []
    total_read = 0
    with ZipFile(zip_path, 'r') as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            norm = info.filename.replace('\\', '/')
            parts = PurePosixPath(norm).parts
            if not norm or norm.startswith('/') or '..' in parts:
                raise SecurityPolicyError(f'归档包含非法路径：{info.filename!r}', code='zip_slip_blocked')
            if not norm.lower().endswith(('.tex', '.txt', '.md')):
                continue
            data = zf.read(info.filename)
            total_read += len(data)
            if total_read > MAX_LOCAL_FILE_BYTES:
                break
            text = data.decode('utf-8', errors='replace')
            # Strip comments for clean evidence reading while preserving numeric facts
            lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith('%')]
            cleaned = '\n'.join(lines).strip()
            if cleaned:
                sections.append({
                    'sec_id': norm,
                    'sec_type': 'latex_source',
                    'title': norm,
                    'text': cleaned[:4000],
                })
                chunks.append(cleaned[:3000])
    excerpt = '\n\n'.join(chunks)[:6000]
    return excerpt, sections, file_sha


class UserAuthorizedLocalAdapter(BaseOpenResearchAdapter):
    """Reads user-authorized local JSON/text files or bundled CC BY 4.0 real paper archives."""

    provider_name = 'local_authorized'
    host = 'local'
    supported_id_types = ('arxiv', 'doi', 'pmcid', 'openalex', 'local')

    def __init__(self, *, real_sources_dir: Path | None = None) -> None:
        self.real_sources_dir = Path(real_sources_dir) if real_sources_dir else REAL_SOURCES_DIR

    def build_request_url(self, parsed_id: dict[str, Any]) -> str:
        return f'local://authorized/{parsed_id["canonical_id"]}'

    def _load_bundled_manifest(self) -> list[dict[str, Any]]:
        manifest_path = self.real_sources_dir / 'manifest.json'
        if not manifest_path.is_file():
            return []
        try:
            data = json.loads(manifest_path.read_text(encoding='utf-8'))
            return list(data.get('papers') or [])
        except Exception:
            return []

    def list_bundled_papers(self) -> list[dict[str, Any]]:
        """List all bundled open-license real papers from `real_sources/manifest.json`."""
        return self._load_bundled_manifest()

    def fetch(
        self,
        parsed_id: dict[str, Any],
        *,
        transport: Callable[..., dict[str, Any]],
        rate_limiter: TokenBucketRateLimiter,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fetched_at = utc_now_iso()
        canonical_id = str(parsed_id.get('canonical_id') or '')
        id_type = str(parsed_id.get('id_type') or 'local')

        # Mode A: Explicit caller-supplied local JSON/text file with user authorization
        if isinstance(user_authorized_context, dict) and user_authorized_context.get('file_path'):
            if not user_authorized_context.get('user_authorized', False):
                return _make_record(
                    provider=self.provider_name,
                    identifier_type=id_type,
                    canonical_id=canonical_id,
                    source_url=self.build_request_url(parsed_id),
                    access_level='unavailable_restricted',
                    fetch_status='unauthorized_local_file',
                    raw_payload_bytes='unauthorized',
                    fetched_at_utc=fetched_at,
                    error_detail='本地全文导入必须由用户显式声明 user_authorized=True。',
                )
            fpath = Path(str(user_authorized_context['file_path'])).resolve()
            if not fpath.is_file():
                return _make_record(
                    provider=self.provider_name,
                    identifier_type=id_type,
                    canonical_id=canonical_id,
                    source_url=f'local://file/{fpath.name}',
                    access_level='unavailable_restricted',
                    fetch_status='not_found',
                    raw_payload_bytes='not_found',
                    fetched_at_utc=fetched_at,
                    error_detail=f'本地文件不存在：{fpath.name}',
                )
            raw_bytes = fpath.read_bytes()
            if len(raw_bytes) > MAX_LOCAL_FILE_BYTES:
                raise ValueError(f'本地文件超过 {MAX_LOCAL_FILE_BYTES} 字节安全上限。')
            file_sha = sha256_bytes(raw_bytes)
            lic_text = str(user_authorized_context.get('license') or 'unknown')
            lic_url = str(user_authorized_context.get('license_url') or '')
            title = str(user_authorized_context.get('title') or fpath.stem)
            authors = list(user_authorized_context.get('authors') or [])
            year = user_authorized_context.get('year')
            abstract = ''
            sections: list[dict[str, Any]] = []
            excerpt = ''

            if fpath.suffix.lower() == '.json':
                doc = json.loads(raw_bytes.decode('utf-8'))
                title = str(doc.get('title') or title)
                authors = list(doc.get('authors') or authors)
                year = doc.get('year', year)
                abstract = str(doc.get('abstract') or '')
                lic_text = str(doc.get('license') or lic_text)
                lic_url = str(doc.get('license_url') or lic_url)
                raw_secs = doc.get('sections') or doc.get('paragraphs') or []
                if isinstance(raw_secs, list) and raw_secs:
                    for idx, sec in enumerate(raw_secs):
                        if isinstance(sec, dict):
                            txt = str(sec.get('text') or '').strip()
                            if txt:
                                sections.append({
                                    'sec_id': str(sec.get('id') or f'p{idx + 1}'),
                                    'sec_type': str(sec.get('kind') or 'paragraph'),
                                    'title': str(sec.get('title') or sec.get('id') or f'Paragraph {idx + 1}'),
                                    'text': txt,
                                })
                full_str = str(doc.get('full_text') or doc.get('text') or '').strip()
                if full_str and not sections:
                    sections.append({'sec_id': 'full_text', 'sec_type': 'body', 'title': 'Full Text', 'text': full_str})
                excerpt = full_str[:6000] if full_str else '\n\n'.join(s['text'] for s in sections)[:6000]
            else:
                text = raw_bytes.decode('utf-8', errors='replace').strip()
                sections.append({'sec_id': fpath.name, 'sec_type': 'text', 'title': fpath.name, 'text': text[:12000]})
                excerpt = text[:6000]

            return _make_record(
                provider=self.provider_name,
                identifier_type=id_type,
                canonical_id=canonical_id or fpath.stem,
                source_url=f'local://user_authorized/{fpath.name}',
                access_level='user_authorized_fulltext',
                fetch_status='local_loaded',
                title=title,
                authors=authors,
                year=year if isinstance(year, int) else None,
                abstract=abstract,
                fulltext_sections=sections,
                fulltext_excerpt=excerpt,
                license_text=lic_text,
                license_url=lic_url,
                content_sha256=file_sha,
                fetched_at_utc=fetched_at,
                allow_user_redistribution=bool(user_authorized_context.get('allow_redistribution', False)),
                extra={'filename': fpath.name, 'size_bytes': len(raw_bytes)},
                notes=['用户显式授权的本地全文材料，仅限当前工作区核验，默认不随对外发布包再分发。'],
            )

        # Mode B: Bundled open-license real arXiv LaTeX corpus (`demo/prototype/data/real_sources/`)
        papers = self._load_bundled_manifest()
        norm_base = re.sub(r'v\d+$', '', canonical_id.lower())
        matched = None
        for paper in papers:
            p_arxiv = str(paper.get('arxiv') or '').lower()
            p_base = re.sub(r'v\d+$', '', p_arxiv)
            p_id = str(paper.get('id') or '').lower()
            if canonical_id.lower() in (p_arxiv, p_id) or norm_base == p_base:
                matched = paper
                break

        if matched is None:
            return _make_record(
                provider=self.provider_name,
                identifier_type=id_type,
                canonical_id=canonical_id,
                source_url=self.build_request_url(parsed_id),
                access_level='unavailable_restricted',
                fetch_status='not_found',
                raw_payload_bytes='local_not_found',
                fetched_at_utc=fetched_at,
                error_detail=f'本地授权语料与内置开源论文库中未找到：{canonical_id}',
            )

        variant = str((user_authorized_context or {}).get('variant') or 'original')
        if variant not in ('original', 'mutated', 'repaired'):
            variant = 'original'
        rel_zip = str(matched.get(variant) or matched.get('original') or '')
        zip_path = (self.real_sources_dir / rel_zip).resolve()
        if not str(zip_path).startswith(str(self.real_sources_dir.resolve())) or not zip_path.is_file():
            raise SecurityPolicyError(f'内置语料路径越界或不存在：{rel_zip}', code='local_path_escape')

        excerpt, sections, file_sha = _safe_extract_tex_from_zip(zip_path)
        expected_sha = str((matched.get('sha256') or {}).get(variant) or '')
        sha_verified = bool(expected_sha and expected_sha == file_sha)
        arxiv_full = str(matched.get('arxiv') or canonical_id)
        parsed_a = parse_arxiv_id(arxiv_full)
        lic_text = str(matched.get('license') or 'unknown')
        lic_url = str(matched.get('license_url') or '')
        lic_info = classify_license(lic_text, license_url=lic_url)

        access_level = 'open_fulltext' if lic_info['is_open_license'] else 'user_authorized_fulltext'
        return _make_record(
            provider=self.provider_name,
            identifier_type='arxiv',
            canonical_id=parsed_a['canonical_id'],
            version=parsed_a['version'],
            source_url=str(matched.get('publication_url') or f'local://real_sources/{rel_zip}'),
            access_level=access_level,
            fetch_status='local_loaded',
            title=str(matched.get('title') or ''),
            authors=list(matched.get('authors') or []),
            year=int('20' + parsed_a['base_id'][:2]) if parsed_a['base_id'][:2].isdigit() else None,
            venue='arXiv Open Source Archive (Bundled)',
            publisher='arXiv',
            arxiv_id=parsed_a['canonical_id'],
            fulltext_sections=sections,
            fulltext_excerpt=excerpt,
            license_text=lic_text,
            license_url=lic_url,
            content_sha256=file_sha,
            fetched_at_utc=fetched_at,
            allow_user_redistribution=lic_info['allows_redistribution'],
            extra={
                'bundle_id': matched.get('id'),
                'cohort': matched.get('cohort'),
                'variant': variant,
                'relative_path': rel_zip,
                'manifest_sha256_verified': sha_verified,
                'section_count': len(sections),
            },
            notes=[
                f'已从内置开放许可真实 arXiv LaTeX 归档（{lic_text}）加载全文并校验 SHA-256（匹配={sha_verified}）。'
            ],
        )


# ---------------------------------------------------------------------------
# OpenResearchRouter: Unified Offline-First Multi-Adapter Orchestrator
# ---------------------------------------------------------------------------

DEFAULT_FALLBACK_ORDER: dict[str, tuple[str, ...]] = {
    'doi': ('crossref', 'openalex'),
    'arxiv': ('arxiv', 'local_authorized'),
    'pmcid': ('pmc_oa',),
    'openalex': ('openalex',),
    'local': ('local_authorized',),
}


class OpenResearchRouter:
    """Unified V8 open-research router with offline-first cache, snapshot fallback & audit logging."""

    def __init__(
        self,
        *,
        cache_db_path: str | Path | None = None,
        snapshot_path: str | Path | None = None,
        transport: Callable[..., dict[str, Any]] | None = None,
        rate_limiter: TokenBucketRateLimiter | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep_fn: Callable[[float], None] | None = None,
        resolve_dns: bool = False,
        real_sources_dir: Path | None = None,
    ) -> None:
        self.store = OpenResearchCacheStore(cache_db_path)
        self.transport = transport or default_https_transport
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter(sleep_fn=sleep_fn)
        self.timeout_s = float(timeout_s)
        self.max_retries = int(max_retries)
        self.backoff_base_s = float(backoff_base_s)
        self.sleep_fn = sleep_fn
        # Only resolve live DNS when using the default live HTTPS transport
        self.resolve_dns = bool(resolve_dns and transport is None)

        self.adapters: dict[str, BaseOpenResearchAdapter] = {
            'crossref': CrossrefAdapter(),
            'arxiv': ArXivAdapter(),
            'pmc_oa': PmcOpenAccessAdapter(),
            'openalex': OpenAlexAdapter(),
            'local_authorized': UserAuthorizedLocalAdapter(real_sources_dir=real_sources_dir),
        }

        self.snapshot_records: dict[tuple[str, str], dict[str, Any]] = {}
        self.snapshot_by_id: dict[str, list[dict[str, Any]]] = {}
        if snapshot_path is not None:
            self.load_snapshot(snapshot_path)

    def register_adapter(self, adapter: BaseOpenResearchAdapter) -> None:
        """Register or replace a pluggable open-research adapter."""
        if not adapter.provider_name:
            raise ValueError('Adapter 必须定义非空 provider_name。')
        self.adapters[adapter.provider_name] = adapter

    def load_snapshot(self, snapshot_path: str | Path) -> int:
        """Load a pre-harvested open-research corpus snapshot for offline lookup."""
        path = Path(snapshot_path)
        if not path.is_file():
            return 0
        data = json.loads(path.read_text(encoding='utf-8'))
        records = data.get('records') if isinstance(data, dict) else []
        count = 0
        for rec in records:
            if not isinstance(rec, dict):
                continue
            prov = str(rec.get('provider') or '')
            cid = str(rec.get('canonical_id') or '')
            if not prov or not cid:
                continue
            self.snapshot_records[(prov.lower(), cid.lower())] = rec
            self.snapshot_by_id.setdefault(cid.lower(), []).append(rec)
            # Also index by base arXiv ID if versioned
            if rec.get('identifier_type') == 'arxiv':
                base = re.sub(r'v\d+$', '', cid.lower())
                if base != cid.lower():
                    self.snapshot_records.setdefault((prov.lower(), base), rec)
                    self.snapshot_by_id.setdefault(base, []).append(rec)
            count += 1
        return count

    def _lookup_snapshot(self, provider: str | None, canonical_id: str) -> dict[str, Any] | None:
        cid_low = canonical_id.lower()
        if provider:
            rec = self.snapshot_records.get((provider.lower(), cid_low))
            if rec is not None:
                return rec
        cands = self.snapshot_by_id.get(cid_low) or []
        if cands:
            return cands[0]
        return None

    def _parse_for_provider(self, identifier: str, provider: str | None) -> dict[str, Any]:
        if provider == 'local_authorized':
            try:
                return parse_open_research_identifier(identifier)
            except ValueError:
                return {
                    'id_type': 'local',
                    'canonical_id': str(identifier).strip(),
                    'base_id': str(identifier).strip(),
                    'version': None,
                    'raw': identifier,
                }
        return parse_open_research_identifier(identifier)

    def fetch_record(
        self,
        identifier: str,
        *,
        provider: str | None = None,
        allow_network: bool = False,
        fallback_order: list[str] | tuple[str, ...] | None = None,
        bypass_cache: bool = False,
        user_authorized_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fetch an open-research record with offline-first cache & immutable audit logging.

        Default `allow_network=False` guarantees ZERO outbound network traffic.
        """
        # Guard against paywall-bypass flags passed in context
        if isinstance(user_authorized_context, dict):
            pw = guard_paywall_and_login(
                source_url=str(identifier),
                bypass_paywall=bool(user_authorized_context.get('bypass_paywall', False)),
                use_login_cookie=bool(user_authorized_context.get('use_login_cookie', False)),
                institutional_proxy=bool(user_authorized_context.get('institutional_proxy', False)),
            )
            if pw['blocked']:
                rec = _make_record(
                    provider=provider or 'policy_guard',
                    identifier_type='restricted',
                    canonical_id=str(identifier)[:120],
                    source_url=str(identifier)[:200],
                    access_level='unavailable_restricted',
                    fetch_status='security_blocked',
                    raw_payload_bytes=pw['reason_code'],
                    error_detail=pw['reason'],
                    notes=[pw['reason']],
                )
                self.store.append_audit_log(
                    action='fetch_blocked',
                    provider=rec['provider'],
                    identifier=str(identifier)[:120],
                    request_url='',
                    allow_network=allow_network,
                    cache_hit=False,
                    http_status=None,
                    fetch_status='security_blocked',
                    access_level=rec['access_level'],
                    license_name=rec['provenance']['license'],
                    content_sha256=rec['provenance']['content_sha256'],
                    error_detail=pw['reason'],
                )
                return rec

        parsed = self._parse_for_provider(identifier, provider)
        canonical_id = parsed['canonical_id']
        id_type = parsed['id_type']

        if provider is not None:
            if provider not in self.adapters:
                raise ValueError(f'未知的开放研究适配器：{provider!r}')
            providers_to_try = [provider]
        elif fallback_order is not None:
            providers_to_try = [p for p in fallback_order if p in self.adapters]
        else:
            providers_to_try = list(DEFAULT_FALLBACK_ORDER.get(id_type, ('local_authorized',)))

        # 1. Check SQLite cache first (unless bypass_cache)
        if not bypass_cache:
            for prov_name in providers_to_try:
                cached = self.store.get_cached(prov_name, canonical_id)
                if cached is not None:
                    cached_copy = json.loads(json.dumps(cached, ensure_ascii=False))
                    cached_copy['cache_hit'] = True
                    p = cached_copy.get('provenance') or {}
                    self.store.append_audit_log(
                        action='cache_read',
                        provider=prov_name,
                        identifier=canonical_id,
                        request_url=str(p.get('source_url') or ''),
                        allow_network=allow_network,
                        cache_hit=True,
                        http_status=cached_copy.get('http_status'),
                        fetch_status='cached',
                        access_level=str(p.get('access_level') or 'unavailable_restricted'),
                        license_name=str(p.get('license') or 'unknown'),
                        content_sha256=str(p.get('content_sha256') or ('0' * 64)),
                    )
                    return cached_copy

        # 2. Check pre-harvested offline snapshot (when offline or before live call if not bypassing)
        if not bypass_cache:
            for prov_name in providers_to_try:
                snap = self._lookup_snapshot(prov_name, canonical_id)
                if snap is not None:
                    snap_copy = json.loads(json.dumps(snap, ensure_ascii=False))
                    snap_copy['cache_hit'] = True
                    snap_copy['served_from_snapshot'] = True
                    p = snap_copy.get('provenance') or {}
                    self.store.append_audit_log(
                        action='snapshot_read',
                        provider=str(snap_copy.get('provider') or prov_name),
                        identifier=canonical_id,
                        request_url=str(p.get('source_url') or ''),
                        allow_network=allow_network,
                        cache_hit=True,
                        http_status=snap_copy.get('http_status'),
                        fetch_status=str(snap_copy.get('fetch_status') or 'ok'),
                        access_level=str(p.get('access_level') or 'unavailable_restricted'),
                        license_name=str(p.get('license') or 'unknown'),
                        content_sha256=str(p.get('content_sha256') or ('0' * 64)),
                    )
                    return snap_copy

        # 3. Check local_authorized adapter (always safe offline!)
        if 'local_authorized' in providers_to_try:
            local_rec = self.adapters['local_authorized'].fetch(
                parsed,
                transport=self.transport,
                rate_limiter=self.rate_limiter,
                user_authorized_context=user_authorized_context,
            )
            if local_rec['fetch_status'] == 'local_loaded' or providers_to_try == ['local_authorized']:
                self.store.put_cached(local_rec)
                p = local_rec['provenance']
                self.store.append_audit_log(
                    action='local_fetch',
                    provider='local_authorized',
                    identifier=canonical_id,
                    request_url=p['source_url'],
                    allow_network=allow_network,
                    cache_hit=False,
                    http_status=None,
                    fetch_status=local_rec['fetch_status'],
                    access_level=p['access_level'],
                    license_name=p['license'],
                    content_sha256=p['content_sha256'],
                    error_detail=local_rec.get('error_detail') or '',
                )
                local_rec['cache_hit'] = False
                return local_rec

        # 4. Strict offline boundary when allow_network=False
        if not allow_network:
            primary_prov = providers_to_try[0] if providers_to_try else 'offline'
            miss = _make_record(
                provider=primary_prov,
                identifier_type=id_type,
                canonical_id=canonical_id,
                version=parsed.get('version'),
                source_url='',
                access_level='unavailable_restricted',
                fetch_status='offline_cache_miss',
                raw_payload_bytes=f'offline_cache_miss:{primary_prov}:{canonical_id}',
                error_detail='当前处于离线优先模式（allow_network=False），本地缓存与快照均未命中该文献，未发起任何外网请求。',
                notes=['默认离线模式严禁外网出站请求；如需在线抓取请显式设置 allow_network=True。'],
            )
            p = miss['provenance']
            self.store.append_audit_log(
                action='offline_miss',
                provider=primary_prov,
                identifier=canonical_id,
                request_url='',
                allow_network=False,
                cache_hit=False,
                http_status=None,
                fetch_status='offline_cache_miss',
                access_level=p['access_level'],
                license_name=p['license'],
                content_sha256=p['content_sha256'],
                error_detail=miss['error_detail'],
            )
            miss['cache_hit'] = False
            return miss

        # 5. Live allowlisted HTTPS retrieval with fallback order
        last_record: dict[str, Any] | None = None
        for prov_name in providers_to_try:
            if prov_name == 'local_authorized':
                continue
            adapter = self.adapters[prov_name]
            if not adapter.supports_identifier(parsed):
                continue
            rec = adapter.fetch(
                parsed,
                transport=self.transport,
                rate_limiter=self.rate_limiter,
                timeout_s=self.timeout_s,
                max_retries=self.max_retries,
                backoff_base_s=self.backoff_base_s,
                sleep_fn=self.sleep_fn,
                resolve_dns=self.resolve_dns,
                user_authorized_context=user_authorized_context,
            )
            rec['cache_hit'] = False
            p = rec['provenance']
            # Cache successful records (and also store honest status for non-transient not_found)
            if rec['fetch_status'] in ('ok', 'local_loaded', 'not_found'):
                self.store.put_cached(rec)
            self.store.append_audit_log(
                action='live_fetch',
                provider=prov_name,
                identifier=canonical_id,
                request_url=p['source_url'],
                allow_network=True,
                cache_hit=False,
                http_status=rec.get('http_status'),
                fetch_status=rec['fetch_status'],
                access_level=p['access_level'],
                license_name=p['license'],
                content_sha256=p['content_sha256'],
                error_detail=rec.get('error_detail') or '',
            )
            last_record = rec
            if rec['fetch_status'] == 'ok':
                return rec

        if last_record is not None:
            return last_record

        raise ValueError(f'没有适配器支持标识符 {identifier!r}（候选提供方：{providers_to_try}）。')

    def harvest_batch(
        self,
        items: list[dict[str, Any]],
        *,
        job_id: str,
        allow_network: bool = False,
        resume: bool = True,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Batch harvest items with SQLite WAL checkpoint/resume support."""
        existing = self.store.get_checkpoints(job_id) if resume else {}
        records: list[dict[str, Any]] = []
        resumed_count = 0
        fetched_count = 0

        for idx, item in enumerate(items):
            identifier = str(item['identifier'])
            provider = item.get('provider')
            item_key = str(item.get('item_key') or f'{provider or "auto"}::{identifier}')
            ctx = item.get('user_authorized_context')
            bypass = bool(force_refresh or item.get('bypass_cache', False))

            cp = existing.get(item_key)
            if resume and cp and cp.get('status') == 'completed':
                cached = self.store.get_cached(cp['provider'], cp['canonical_id'], allow_expired=True)
                if cached is not None:
                    cached['resumed_from_checkpoint'] = True
                    records.append(cached)
                    resumed_count += 1
                    continue

            rec = self.fetch_record(
                identifier,
                provider=provider,
                allow_network=allow_network,
                bypass_cache=bypass,
                user_authorized_context=ctx,
            )
            rec['resumed_from_checkpoint'] = False
            rec['harvest_item_key'] = item_key
            if item.get('label'):
                rec['harvest_label'] = str(item['label'])
            status_val = 'completed' if rec['fetch_status'] in ('ok', 'cached', 'local_loaded') else 'recorded'
            self.store.mark_checkpoint(
                job_id,
                item_key,
                provider=rec['provider'],
                identifier=identifier,
                canonical_id=rec['canonical_id'],
                status=status_val,
                fetch_status=rec['fetch_status'],
            )
            records.append(rec)
            fetched_count += 1

        return {
            'schema': ADAPTER_SCHEMA,
            'job_id': job_id,
            'total_items': len(items),
            'resumed_from_checkpoint_count': resumed_count,
            'executed_count': fetched_count,
            'records': records,
        }

    def list_audit_log(self, *, limit: int = 100, provider: str | None = None) -> list[dict[str, Any]]:
        return self.store.list_audit_log(limit=limit, provider=provider)


__all__ = [
    'ADAPTER_SCHEMA',
    'DEFAULT_CACHE_DB_PATH',
    'DEFAULT_FALLBACK_ORDER',
    'DEFAULT_SNAPSHOT_PATH',
    'MAX_RESPONSE_BYTES',
    'ArXivAdapter',
    'BaseOpenResearchAdapter',
    'CrossrefAdapter',
    'NetworkTimeoutError',
    'NoRedirectHandler',
    'OpenAlexAdapter',
    'OpenResearchCacheStore',
    'OpenResearchRouter',
    'PmcOpenAccessAdapter',
    'RedirectBlockedError',
    'TokenBucketRateLimiter',
    'UserAuthorizedLocalAdapter',
    'default_https_transport',
]
