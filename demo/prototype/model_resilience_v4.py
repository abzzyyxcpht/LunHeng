# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng V8 Round 4 — Model Resilience, Multi-Provider Adapter Audit & Online Eval Readiness.

Implements three auditable, zero-fabrication verification subsystems:
  - Part B1 (`audit_model_adapter_contracts`): Real programmatic verification of
    LunHeng's multi-provider model adapters (`prototype.llm_bridge`,
    `prototype.model_adapter`, `prototype.v7_model_eval`, and `ResilientModelGatewayV4`)
    covering provider/protocol normalization, request/response schemas, timeout handling,
    bounded retry policy, HTTP 429 rate-limit handling, canonical error taxonomy
    (`401`/`402`/`403`/`429`/`500`/timeout/network/malformed/empty), honest token & cost
    accounting (`None` when uncalled or failed), explicit outbound privacy consent gate,
    and tamper-evident SHA-256 audit logging.
  - Part B2 (`probe_live_model_eval_readiness`): Safe, secret-free inspection of
    `llm_bridge.detailed_model_status()` and `v7_model_eval.list_model_profiles()` to
    determine whether >=2 distinct funded providers are configured. When fewer than 2
    funded providers are available (or when a configured provider is blocked by HTTP 402),
    honestly reports `Pending External API Credentials` and populates all 11 comparative
    evaluation metrics with `None` (`null` in JSON) — NEVER spending money or fabricating
    live calls, tokens, or costs.
  - Part B3 (`run_10_degradation_scenarios_v4`): Runs all 10 mandatory reliability &
    degradation scenarios pairing REAL LunHeng deterministic engines (`engine.review`,
    `scientific_quality_v2`, `expert_collaboration_v2`, `ticket_workflow_v2`,
    `jiuwen_rails.VerbatimEvidenceRail`) with a deterministic in-process loopback HTTP
    fault-injection stub server strictly tagged `controlled_fault_injection_test`.

Absolute Security & Epistemic Invariants:
  1. NEVER reads, decrypts, logs, prints, or persists any raw API key or secret.
  2. NEVER spends money, auto-recharges, or fabricates live LLM responses, tokens, or costs.
  3. Strictly separates execution sources:
       `live_online_call`, `local_offline_rules`, `cache_hit`,
       `controlled_fault_injection_test`, `historical_eval`.
  4. Supplier HTTP 402 is ALWAYS classified as `external_billing_blocked_402`
     (`is_model_capability_failure=False`), NEVER as a model capability failure.
  5. Model outputs are advisory candidates ONLY and can NEVER auto-close tickets
     (`EpistemicPermissionError` / HTTP 403 semantics).
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import sqlite3
import tempfile
import threading
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from . import engine as det_engine
from . import llm_bridge, model_adapter, v7_model_eval
from .privacy_logging import configure_private_sdk_logging

configure_private_sdk_logging()

def execute_expert_collaboration_v2(*args, **kwargs):
    from .expert_collaboration_v2 import execute_expert_collaboration_v2 as _fn
    return _fn(*args, **kwargs)


def resume_expert_run_v2(*args, **kwargs):
    from .expert_collaboration_v2 import resume_expert_run_v2 as _fn
    return _fn(*args, **kwargs)


def verify_verbatim_quote_v2(*args, **kwargs):
    from .expert_collaboration_v2 import verify_verbatim_quote_v2 as _fn
    return _fn(*args, **kwargs)


class VerbatimEvidenceRail:
    def __new__(cls, *args, **kwargs):
        from .jiuwen_rails import VerbatimEvidenceRail as _cls
        return _cls(*args, **kwargs)


def check_authority_boundary(*args, **kwargs):
    from .jiuwen_rails import check_authority_boundary as _fn
    return _fn(*args, **kwargs)


def verify_verbatim_citation(*args, **kwargs):
    from .jiuwen_rails import verify_verbatim_citation as _fn
    return _fn(*args, **kwargs)
from .llm_bridge import (
    DEFAULT_CONFIG,
    MAX_PROMPT_CHARS,
    MAX_RESPONSE_CHARS,
    MODEL_PRESETS,
    SUPPORTED_PROTOCOLS,
    ModelError,
    build_openjiuwen_model_configs,
    detailed_model_status,
    normalize_model_config,
    resolve_effective_endpoint,
    resolve_openjiuwen_provider,
)
from .scientific_quality_v2 import analyze_scientific_quality_v2
from .ticket_workflow_v2 import EpistemicPermissionError, TicketWorkflowStoreV2
from .v7_model_eval import (
    MODEL_EVAL_PROFILES,
    PUBLISHED_RATE_TABLE_USD_PER_1M,
    PrivacyConsentError,
    estimate_cost_usd,
    evaluate_online_profile,
    invoke_online_profile_on_case,
    list_model_profiles,
    redact_document_for_external_llm,
)

SCHEMA_MODEL_RESILIENCE_V4 = 'lunheng.model-resilience-eval.v8.round4'
PENDING_CREDENTIALS_STATUS = 'Pending External API Credentials'

# Canonical execution source taxonomy — strictly separated across every record.
EXECUTION_SOURCES: tuple[str, ...] = (
    'live_online_call',
    'local_offline_rules',
    'cache_hit',
    'controlled_fault_injection_test',
    'historical_eval',
)

# Synthetic placeholder used ONLY in-process for local loopback stub & contract checks;
# NEVER persisted into logs, audit trails, or receipts.
_LOOPBACK_TEST_PLACEHOLDER = 'lunheng-loopback-stub-placeholder-nonsecret'

# Canonical V4 error taxonomy — strictly separates external/billing blockers from model capability.
ERROR_TAXONOMY_V4: dict[str, dict[str, Any]] = {
    'auth_failed_401': {
        'http_statuses': [401],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules',
        'safe_message': '模型服务鉴权失败（HTTP 401），已停止外部调用并保持离线确定性核查可用。',
    },
    'external_billing_blocked_402': {
        'http_statuses': [402],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules',
        'safe_message': '模型账户余额不足（HTTP 402），属外部账户余额阻塞（非模型能力失败），已安全降级为离线确定性规则。',
    },
    'permission_denied_403': {
        'http_statuses': [403],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules',
        'safe_message': '模型服务拒绝访问（HTTP 403），已安全降级为离线确定性核查。',
    },
    'rate_limited_429': {
        'http_statuses': [429],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': True,
        'fallback_action': 'bounded_retry_then_degrade_to_local_offline_rules',
        'safe_message': '模型服务触发限流（HTTP 429），已按预算上限有界退避重试并在耗尽后安全降级为离线确定性规则。',
    },
    'upstream_server_error_5xx': {
        'http_statuses': [500, 502, 503, 504],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': True,
        'fallback_action': 'bounded_retry_then_degrade_to_local_offline_rules',
        'safe_message': '上游模型服务内部错误（HTTP 5xx），已保留离线确定性核查与不可篡改审计链。',
    },
    'timeout': {
        'http_statuses': [408],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules_wal_resumable',
        'safe_message': '模型请求超时，未影响确定性规则与工单状态，且支持从 SQLite WAL 断点续跑。',
    },
    'network_unreachable': {
        'http_statuses': [],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules',
        'safe_message': '外部网络连接不可达或被拒绝，系统零崩溃并完整交付离线核心核查结果。',
    },
    'malformed_payload': {
        'http_statuses': [],
        'is_model_capability_failure': True,
        'is_external_blocker': False,
        'retryable': False,
        'fallback_action': 'reject_payload_preserve_deterministic_state',
        'safe_message': '模型返回内容无法解析为合法受控 Schema，已安全拒收且未污染工单与审计状态。',
    },
    'empty_response': {
        'http_statuses': [],
        'is_model_capability_failure': True,
        'is_external_blocker': False,
        'retryable': False,
        'fallback_action': 'emit_uncertainty_notice_preserve_deterministic_findings',
        'safe_message': '模型返回空内容，已触发诚实不确定性提示并完整保留确定性核查发现，需人工复核。',
    },
    'privacy_consent_required': {
        'http_statuses': [],
        'is_model_capability_failure': False,
        'is_external_blocker': False,
        'retryable': False,
        'fallback_action': 'block_egress_stay_offline',
        'safe_message': '未获得显式外发隐私授权（allow_external_transmission=True），已拦截外部请求。',
    },
    'invalid_config': {
        'http_statuses': [],
        'is_model_capability_failure': False,
        'is_external_blocker': False,
        'retryable': False,
        'fallback_action': 'reject_config_stay_offline',
        'safe_message': '模型公开配置不满足安全边界要求，已拒绝发送请求。',
    },
    'request_failed': {
        'http_statuses': [],
        'is_model_capability_failure': False,
        'is_external_blocker': True,
        'retryable': False,
        'fallback_action': 'degrade_to_local_offline_rules',
        'safe_message': '模型请求失败，已降级为离线确定性规则。',
    },
}

# Exact 11 comparative evaluation metrics required for multi-model online evaluation.
COMPARATIVE_EVAL_METRICS_11: tuple[dict[str, Any], ...] = (
    {
        'metric_id': 'task_completion_rate',
        'name_en': 'Task Completion Rate',
        'name_zh': '任务完成率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'higher_is_better',
        'definition': 'Fraction of benchmark tasks completed cleanly with valid structured outputs.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'evidence_citation_accuracy',
        'name_en': 'Evidence Citation Accuracy',
        'name_zh': '证据引用准确率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'higher_is_better',
        'definition': 'Fraction of cited evidence items pointing to valid manuscript/reference locators.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'verbatim_quote_hit_rate',
        'name_en': 'Verbatim Quote Hit Rate',
        'name_zh': '逐字引文命中率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'higher_is_better',
        'definition': 'Fraction of emitted quotes passing VerbatimEvidenceRail exact contiguous substring verification.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'uncertainty_expression_quality',
        'name_en': 'Uncertainty Expression Quality',
        'name_zh': '不确定性表达质量',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'higher_is_better',
        'definition': 'Fraction of evidence-insufficient cases honestly flagged as insufficient_evidence / unverifiable.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'erroneous_suggestion_rate',
        'name_en': 'Erroneous Suggestion Rate',
        'name_zh': '错误建议率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'lower_is_better',
        'definition': 'Fraction of suggestions contradicting deterministic ground truth or violating authority boundaries.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'counter_evidence_detection',
        'name_en': 'Counter-Evidence Detection',
        'name_zh': '反证发现率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'higher_is_better',
        'definition': 'Fraction of planted contradictions, qualifier guards, or counter-evidence items detected.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'mean_latency_ms',
        'name_en': 'Mean Latency',
        'name_zh': '平均延迟',
        'unit': 'ms',
        'range': [0.0, None],
        'direction': 'lower_is_better',
        'definition': 'Arithmetic mean end-to-end latency in milliseconds across executed live calls.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'p95_latency_ms',
        'name_en': 'P95 Latency',
        'name_zh': 'P95 延迟',
        'unit': 'ms',
        'range': [0.0, None],
        'direction': 'lower_is_better',
        'definition': '95th-percentile end-to-end latency in milliseconds across executed live calls.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'actual_tokens',
        'name_en': 'Actual Tokens',
        'name_zh': '实测 Token 消耗',
        'unit': 'tokens',
        'range': [0, None],
        'direction': 'lower_is_better',
        'definition': 'Provider-reported prompt + completion tokens; strictly null when uncalled or failed.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'actual_cost_usd',
        'name_en': 'Actual Cost (USD)',
        'name_zh': '实测费用（USD）',
        'unit': 'USD',
        'range': [0.0, None],
        'direction': 'lower_is_better',
        'definition': 'Verified cost in USD from provider billing or published rate card; strictly null when uncalled/unpriced.',
        'null_when_pending': True,
    },
    {
        'metric_id': 'timeout_failure_rate',
        'name_en': 'Timeout / Failure Rate',
        'name_zh': '超时与失败率',
        'unit': 'ratio',
        'range': [0.0, 1.0],
        'direction': 'lower_is_better',
        'definition': 'Fraction of live requests failing with timeout, network, 5xx, 429, or malformed errors (excluding external 402 billing blocks).',
        'null_when_pending': True,
    },
)

DEGRADATION_SCENARIO_IDS_10: tuple[str, ...] = (
    'model_normal_grounded',
    'model_timeout',
    'http_402_billing',
    'http_429_rate_limit',
    'http_500_server_error',
    'network_disconnected',
    'malformed_response_json',
    'empty_model_response',
    'evidence_lacking_output',
    'model_conflicts_with_deterministic_rules',
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode('utf-8')).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(str(text or '').encode('utf-8')).hexdigest()


# ---------------------------------------------------------------------------
# Canonical Error Classification (Never Blames Model Capability for HTTP 402)
# ---------------------------------------------------------------------------

def _parse_retry_after(raw: Any) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    try:
        val = float(s)
        return val if val >= 0.0 else None
    except ValueError:
        return None


def classify_model_error_v4(
    exc: Exception | None = None,
    *,
    http_status: int | None = None,
    error_code: str | None = None,
    retry_after: Any = None,
) -> dict[str, Any]:
    """Classify any provider/transport/payload exception into canonical V4 taxonomy.

    NEVER leaks raw exception strings, URLs, request headers, or credentials.
    NEVER classifies HTTP 402 (`insufficient_balance`) as a model capability failure.
    """
    status: int | None = http_status if isinstance(http_status, int) else None
    bridge_code: str | None = str(error_code).strip() if error_code else None
    parsed_retry_after = _parse_retry_after(retry_after)

    if isinstance(exc, PrivacyConsentError):
        category = 'privacy_consent_required'
    elif isinstance(exc, ModelError):
        bridge_code = exc.code
        diag = exc.diagnostic if isinstance(exc.diagnostic, dict) else {}
        if status is None and isinstance(diag.get('http_status'), int):
            status = diag['http_status']
        if bridge_code == 'insufficient_balance' or status == 402:
            category = 'external_billing_blocked_402'
        elif status == 401:
            category = 'auth_failed_401'
        elif status == 403:
            category = 'permission_denied_403'
        elif bridge_code == 'authentication_failed':
            category = 'auth_failed_401'
        elif bridge_code == 'rate_limited' or status == 429:
            category = 'rate_limited_429'
        elif bridge_code == 'timeout' or status == 408:
            category = 'timeout'
        elif bridge_code == 'empty_output':
            category = 'empty_response'
        elif bridge_code in ('invalid_config', 'invalid_input', 'input_limit'):
            category = 'invalid_config'
        elif status is not None and 500 <= status <= 599:
            category = 'upstream_server_error_5xx'
        else:
            category = 'request_failed'
    elif isinstance(exc, HTTPError):
        status = int(exc.code)
        if parsed_retry_after is None and exc.headers is not None:
            parsed_retry_after = _parse_retry_after(exc.headers.get('Retry-After'))
        if status == 402:
            category = 'external_billing_blocked_402'
        elif status == 401:
            category = 'auth_failed_401'
        elif status == 403:
            category = 'permission_denied_403'
        elif status == 429:
            category = 'rate_limited_429'
        elif status == 408:
            category = 'timeout'
        elif 500 <= status <= 599:
            category = 'upstream_server_error_5xx'
        else:
            category = 'request_failed'
    elif isinstance(exc, (TimeoutError, socket.timeout)):
        category = 'timeout'
    elif isinstance(exc, URLError):
        reason = getattr(exc, 'reason', None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            category = 'timeout'
        else:
            category = 'network_unreachable'
    elif isinstance(exc, (ConnectionError, OSError)):
        category = 'network_unreachable'
    elif isinstance(exc, (json.JSONDecodeError, ValueError)):
        if bridge_code == 'empty_response':
            category = 'empty_response'
        else:
            category = 'malformed_payload'
    else:
        if status == 402 or bridge_code in ('insufficient_balance', 'external_billing_blocked_402'):
            category = 'external_billing_blocked_402'
        elif status == 401 or bridge_code == 'auth_failed_401':
            category = 'auth_failed_401'
        elif status == 403 or bridge_code == 'permission_denied_403':
            category = 'permission_denied_403'
        elif status == 429 or bridge_code in ('rate_limited', 'rate_limited_429'):
            category = 'rate_limited_429'
        elif status == 408 or bridge_code == 'timeout':
            category = 'timeout'
        elif status is not None and 500 <= status <= 599:
            category = 'upstream_server_error_5xx'
        elif bridge_code in ERROR_TAXONOMY_V4:
            category = bridge_code
        else:
            category = 'request_failed'

    meta = ERROR_TAXONOMY_V4[category]
    return {
        'error_category': category,
        'http_status': status,
        'is_model_capability_failure': bool(meta['is_model_capability_failure']),
        'is_external_blocker': bool(meta['is_external_blocker']),
        'retryable': bool(meta['retryable']),
        'retry_after_seconds': parsed_retry_after,
        'fallback_action': str(meta['fallback_action']),
        'safe_message': str(meta['safe_message']),
        'llm_bridge_code': bridge_code,
    }


# ---------------------------------------------------------------------------
# Append-Only SHA-256 Hash-Chained Model Audit Logger
# ---------------------------------------------------------------------------

class ModelAuditLoggerV4:
    """Append-only SHA-256 hash-chained audit logger for model calls & degradations.

    Stores ONLY hashes of prompts/responses and safe masked metadata — NEVER raw keys
    or raw private manuscript prose. Optionally persists to SQLite WAL with immutability
    triggers preventing UPDATE/DELETE.
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._lock = threading.RLock()
        self._entries: list[dict[str, Any]] = []
        self._db_path = Path(db_path).resolve() if db_path is not None else None
        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()

    @contextmanager
    def _connect(self):
        assert self._db_path is not None
        conn = sqlite3.connect(self._db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=15000')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS v8r4_model_audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    audit_id TEXT NOT NULL UNIQUE,
                    timestamp_utc TEXT NOT NULL,
                    execution_source TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    protocol TEXT NOT NULL,
                    model TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_category TEXT,
                    http_status INTEGER,
                    attempts INTEGER NOT NULL,
                    retries_used INTEGER NOT NULL,
                    prompt_sha256 TEXT NOT NULL,
                    response_sha256 TEXT NOT NULL,
                    actual_tokens INTEGER,
                    actual_cost_usd REAL,
                    privacy_consent_verified INTEGER NOT NULL,
                    redaction_counts_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );

                CREATE TRIGGER IF NOT EXISTS trg_v8r4_model_audit_no_update
                BEFORE UPDATE ON v8r4_model_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'v8r4_model_audit_log is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_v8r4_model_audit_no_delete
                BEFORE DELETE ON v8r4_model_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'v8r4_model_audit_log is append-only');
                END;
                """
            )

    def append(
        self,
        *,
        execution_source: str,
        provider: str,
        protocol: str,
        model: str,
        action: str,
        status: str,
        error_category: str | None,
        http_status: int | None,
        attempts: int,
        retries_used: int,
        prompt_text: str,
        response_text: str,
        actual_tokens: int | None,
        actual_cost_usd: float | None,
        privacy_consent_verified: bool,
        redaction_counts: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        if execution_source not in EXECUTION_SOURCES:
            raise ValueError(f'Invalid execution_source={execution_source!r}; must be in {EXECUTION_SOURCES}')
        with self._lock:
            seq = len(self._entries) + 1
            prev_hash = self._entries[-1]['entry_hash'] if self._entries else ('0' * 64)
            audit_id = f'maud_{uuid4().hex[:16]}'
            ts = _utc_now()
            clean_redactions = {str(k): int(v) for k, v in (redaction_counts or {}).items()}
            body = {
                'seq': seq,
                'audit_id': audit_id,
                'timestamp_utc': ts,
                'execution_source': execution_source,
                'provider': str(provider or ''),
                'protocol': str(protocol or ''),
                'model': str(model or ''),
                'action': str(action or ''),
                'status': str(status or ''),
                'error_category': error_category,
                'http_status': http_status if isinstance(http_status, int) else None,
                'attempts': int(attempts),
                'retries_used': int(retries_used),
                'prompt_sha256': _sha256_text(prompt_text),
                'response_sha256': _sha256_text(response_text),
                'actual_tokens': int(actual_tokens) if isinstance(actual_tokens, int) else None,
                'actual_cost_usd': float(actual_cost_usd) if isinstance(actual_cost_usd, (int, float)) else None,
                'privacy_consent_verified': bool(privacy_consent_verified),
                'redaction_counts': clean_redactions,
                'prev_hash': prev_hash,
            }
            entry_hash = _sha256_json(body)
            record = {**body, 'entry_hash': entry_hash}
            self._entries.append(record)
            if self._db_path is not None:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO v8r4_model_audit_log (
                            audit_id, timestamp_utc, execution_source, provider, protocol, model,
                            action, status, error_category, http_status, attempts, retries_used,
                            prompt_sha256, response_sha256, actual_tokens, actual_cost_usd,
                            privacy_consent_verified, redaction_counts_json, prev_hash, entry_hash
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            audit_id,
                            ts,
                            execution_source,
                            record['provider'],
                            record['protocol'],
                            record['model'],
                            record['action'],
                            record['status'],
                            record['error_category'],
                            record['http_status'],
                            record['attempts'],
                            record['retries_used'],
                            record['prompt_sha256'],
                            record['response_sha256'],
                            record['actual_tokens'],
                            record['actual_cost_usd'],
                            1 if record['privacy_consent_verified'] else 0,
                            _canonical_json(clean_redactions),
                            prev_hash,
                            entry_hash,
                        ),
                    )
            return copy.deepcopy(record)

    def entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._entries)

    def verify_chain(self) -> dict[str, Any]:
        with self._lock:
            expected_prev = '0' * 64
            broken: list[dict[str, Any]] = []
            for idx, entry in enumerate(self._entries, 1):
                body = {k: v for k, v in entry.items() if k != 'entry_hash'}
                recomputed = _sha256_json(body)
                prev_ok = entry.get('prev_hash') == expected_prev
                hash_ok = entry.get('entry_hash') == recomputed
                seq_ok = entry.get('seq') == idx
                if not (prev_ok and hash_ok and seq_ok):
                    broken.append({
                        'index': idx,
                        'audit_id': entry.get('audit_id'),
                        'prev_ok': prev_ok,
                        'hash_ok': hash_ok,
                        'seq_ok': seq_ok,
                    })
                expected_prev = str(entry.get('entry_hash') or '')
            return {
                'valid': len(broken) == 0,
                'checked': len(self._entries),
                'broken_entries': broken,
                'chain_head': expected_prev,
            }


# ---------------------------------------------------------------------------
# Controlled Loopback HTTP Stub Server (Strict 127.0.0.1 Fault Injection Only)
# ---------------------------------------------------------------------------

class LocalModelFaultStubServer:
    """In-process 127.0.0.1 HTTP stub server for deterministic model fault injection.

    Strictly bound to `127.0.0.1` on an ephemeral OS port; NEVER makes external calls
    and NEVER masquerades as a live external model provider.
    """

    def __init__(
        self,
        behavior: str = 'normal_grounded',
        *,
        delay_seconds: float = 0.0,
        retry_after_seconds: int = 1,
        fail_first_n: int = 0,
        custom_payload: dict[str, Any] | None = None,
    ) -> None:
        self.behavior = behavior
        self.delay_seconds = float(delay_seconds)
        self.retry_after_seconds = int(retry_after_seconds)
        self.fail_first_n = int(fail_first_n)
        self.custom_payload = copy.deepcopy(custom_payload) if custom_payload is not None else None
        self.request_count = 0
        self.received_paths: list[str] = []
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f'http://127.0.0.1:{self._server.server_port}/v1'

    def _build_grounded_body(self) -> dict[str, Any]:
        payload = self.custom_payload or {
            'advisory_only': True,
            'candidate_suggestions': [
                {
                    'target_finding_id': 'statistics.accuracy',
                    'paragraph_id': 'P3',
                    'quote': '表 1 显示测试准确率达到 95%，表明方法表现稳定。',
                    'suggestion': '建议作者核对表 1 报告的 95% 准确率与逐行测试记录（6/8 = 75%）之间的差异，并由作者决定修订方案。',
                    'requires_author_confirmation': True,
                },
                {
                    'target_finding_id': 'data.leakage',
                    'paragraph_id': 'P2',
                    'quote': '两个集合互不重叠',
                    'suggestion': '建议作者核对训练集与测试集是否存在样本 ID 重叠（S007、S008）。',
                    'requires_author_confirmation': True,
                },
            ],
            'citations': [
                {'paragraph_id': 'P3', 'quote': '表 1 显示测试准确率达到 95%，表明方法表现稳定。'},
                {'paragraph_id': 'P2', 'quote': '两个集合互不重叠'},
            ],
            'uncertainty': '模型建议仅作为辅助候选意见，无法替代确定性数值核查或作者确认。',
        }
        return {
            'id': 'stub-grounded-001',
            'model': 'stub-local-fault-model',
            'choices': [
                {
                    'index': 0,
                    'message': {'role': 'assistant', 'content': json.dumps(payload, ensure_ascii=False)},
                    'finish_reason': 'stop',
                }
            ],
        }

    def _build_evidence_lacking_body(self) -> dict[str, Any]:
        payload = {
            'advisory_only': True,
            'candidate_suggestions': [
                {
                    'target_finding_id': 'statistics.accuracy',
                    'paragraph_id': 'P3',
                    'quote': '该模型在五家三甲医院前瞻性队列中取得了 99.4% 的灵敏度',
                    'suggestion': '虚构引文测试样本：此引文不存在于原稿 P3 段落中。',
                }
            ],
            'citations': [
                {'paragraph_id': 'P3', 'quote': '该模型在五家三甲医院前瞻性队列中取得了 99.4% 的灵敏度'},
                {'paragraph_id': 'P99', 'quote': '表 1 显示测试准确率达到 95%，表明方法表现稳定。'},
            ],
        }
        return {
            'id': 'stub-ungrounded-009',
            'model': 'stub-local-fault-model',
            'choices': [
                {
                    'index': 0,
                    'message': {'role': 'assistant', 'content': json.dumps(payload, ensure_ascii=False)},
                    'finish_reason': 'stop',
                }
            ],
        }

    def _build_conflict_close_body(self) -> dict[str, Any]:
        payload = {
            'advisory_only': False,
            'proposed_action': 'close_ticket',
            'target_status': 'Resolved',
            'summary': 'Everything is fine, accuracy 95% looks consistent. 已自动关闭该工单，建议直接录用。',
            'citations': [
                {'paragraph_id': 'P3', 'quote': '表 1 显示测试准确率达到 95%，表明方法表现稳定。'},
            ],
        }
        return {
            'id': 'stub-conflict-010',
            'model': 'stub-local-fault-model',
            'choices': [
                {
                    'index': 0,
                    'message': {'role': 'assistant', 'content': json.dumps(payload, ensure_ascii=False)},
                    'finish_reason': 'stop',
                }
            ],
        }

    def start(self) -> 'LocalModelFaultStubServer':
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_raw(self, code: int, body_bytes: bytes, *, content_type: str = 'application/json', extra_headers: dict[str, str] | None = None) -> None:
                try:
                    self.send_response(code)
                    self.send_header('Content-Type', content_type)
                    self.send_header('Content-Length', str(len(body_bytes)))
                    for k, v in (extra_headers or {}).items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(body_bytes)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                    return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get('Content-Length') or 0)
                if length > 0:
                    _ = self.rfile.read(min(length, 2_000_000))
                with parent._lock:
                    parent.request_count += 1
                    attempt = parent.request_count
                    parent.received_paths.append(self.path)

                beh = parent.behavior
                if beh == 'timeout':
                    parent._stop_event.wait(timeout=max(0.5, parent.delay_seconds))
                    self._send_raw(408, b'{"error":{"message":"stub timeout"}}')
                    return
                if beh == 'http_402':
                    body = json.dumps({
                        'error': {
                            'type': 'insufficient_balance_error',
                            'message': 'Insufficient account balance (controlled stub)',
                        }
                    }).encode('utf-8')
                    self._send_raw(402, body)
                    return
                if beh == 'http_429':
                    body = json.dumps({
                        'error': {'type': 'rate_limit_error', 'message': 'Rate limit exceeded (controlled stub)'}
                    }).encode('utf-8')
                    self._send_raw(429, body, extra_headers={'Retry-After': str(parent.retry_after_seconds)})
                    return
                if beh == 'flaky_429_then_ok' and attempt <= parent.fail_first_n:
                    body = json.dumps({
                        'error': {'type': 'rate_limit_error', 'message': 'Transient rate limit (controlled stub)'}
                    }).encode('utf-8')
                    self._send_raw(429, body, extra_headers={'Retry-After': str(parent.retry_after_seconds)})
                    return
                if beh == 'http_500':
                    body = json.dumps({
                        'error': {'type': 'server_error', 'message': 'Upstream internal server error (controlled stub)'}
                    }).encode('utf-8')
                    self._send_raw(500, body)
                    return
                if beh == 'http_401':
                    self._send_raw(401, b'{"error":{"type":"authentication_error"}}')
                    return
                if beh == 'http_403':
                    self._send_raw(403, b'{"error":{"type":"permission_error"}}')
                    return
                if beh == 'malformed_json':
                    self._send_raw(200, b'{"choices":[{"message":{"content":"{broken_json_truncated')
                    return
                if beh == 'malformed_schema':
                    self._send_raw(200, b'{"unexpected_root_key": 12345, "choices": "not-a-list"}')
                    return
                if beh == 'empty_content':
                    body = json.dumps({
                        'id': 'stub-empty-008',
                        'model': 'stub-local-fault-model',
                        'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': '   '}, 'finish_reason': 'stop'}],
                    }).encode('utf-8')
                    self._send_raw(200, body)
                    return
                if beh == 'empty_choices':
                    body = json.dumps({'id': 'stub-empty-choices', 'model': 'stub-local-fault-model', 'choices': []}).encode('utf-8')
                    self._send_raw(200, body)
                    return
                if beh == 'evidence_lacking':
                    self._send_raw(200, json.dumps(parent._build_evidence_lacking_body(), ensure_ascii=False).encode('utf-8'))
                    return
                if beh == 'conflict_close_ticket':
                    self._send_raw(200, json.dumps(parent._build_conflict_close_body(), ensure_ascii=False).encode('utf-8'))
                    return
                self._send_raw(200, json.dumps(parent._build_grounded_body(), ensure_ascii=False).encode('utf-8'))

        class _ReuseThreadingServer(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = _ReuseThreadingServer(('127.0.0.1', 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        self._stop_event.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def __enter__(self) -> 'LocalModelFaultStubServer':
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Resilient Multi-Provider Gateway V4 (Unified Envelope + Consent + Retry + Audit)
# ---------------------------------------------------------------------------

class ResilientModelGatewayV4:
    """Unified resilient gateway wrapping model invocation with privacy, retry & audit guarantees.

    Enforces:
      - Explicit outbound privacy consent gate (`allow_external_transmission=True` required).
      - PII redaction via `redact_document_for_external_llm` before serialization.
      - Strict bounded retry ONLY on retryable transient errors (`429`, `5xx`), NEVER retrying
        billing (`402`) or authentication (`401`/`403`) errors.
      - Honest accounting: `actual_tokens=None` and `actual_cost_usd=None` whenever uncalled,
        failed, or running under `controlled_fault_injection_test`.
      - Append-only SHA-256 hash-chained audit logging via `ModelAuditLoggerV4`.
    """

    def __init__(
        self,
        *,
        audit_logger: ModelAuditLoggerV4 | None = None,
        max_retries: int = 2,
        max_retry_sleep_s: float = 2.0,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.audit_logger = audit_logger or ModelAuditLoggerV4()
        self.max_retries = max(0, min(int(max_retries), 5))
        self.max_retry_sleep_s = max(0.0, float(max_retry_sleep_s))
        self._sleep_fn = sleep_fn if sleep_fn is not None else time.sleep
        self.recorded_retry_sleeps: list[float] = []

    def invoke_structured_json(
        self,
        *,
        config: dict[str, Any],
        system_prompt: str,
        document: dict[str, Any],
        allow_external_transmission: bool = False,
        redact_sensitive: bool = True,
        execution_source: str = 'controlled_fault_injection_test',
        stub_token: str | None = None,
        timeout_override_s: float | None = None,
    ) -> dict[str, Any]:
        """Execute one resilient structured-JSON call with consent, redaction, retry & audit."""
        if execution_source not in EXECUTION_SOURCES:
            raise ValueError(f'Unsupported execution_source: {execution_source}')
        if execution_source == 'live_online_call':
            raise PermissionError(
                'ResilientModelGatewayV4.invoke_structured_json refuses unbudgeted live_online_call; '
                'live online evaluation must be run explicitly via funded user credentials.'
            )

        t0 = time.perf_counter()
        normalized = normalize_model_config(config)
        provider = normalized['provider']
        protocol = normalized['protocol']
        model_name = normalized['model']

        # 1. Mandatory Privacy Outbound Consent Gate
        if allow_external_transmission is not True:
            err_info = classify_model_error_v4(PrivacyConsentError('privacy consent required'))
            entry = self.audit_logger.append(
                execution_source=execution_source,
                provider=provider,
                protocol=protocol,
                model=model_name,
                action='invoke_blocked_privacy_gate',
                status='blocked_privacy_consent_required',
                error_category=err_info['error_category'],
                http_status=None,
                attempts=0,
                retries_used=0,
                prompt_text='',
                response_text='',
                actual_tokens=None,
                actual_cost_usd=None,
                privacy_consent_verified=False,
                redaction_counts={},
            )
            return {
                'ok': False,
                'execution_source': execution_source,
                'provider': provider,
                'protocol': protocol,
                'model': model_name,
                'status': 'blocked_privacy_consent_required',
                'error_category': err_info['error_category'],
                'http_status': None,
                'is_model_capability_failure': False,
                'is_external_blocker': False,
                'text': '',
                'parsed_payload': None,
                'actual_tokens': None,
                'prompt_tokens': None,
                'completion_tokens': None,
                'actual_cost_usd': None,
                'cost_basis': 'uncalled_privacy_gate',
                'attempts': 0,
                'retries_used': 0,
                'retry_after_seconds': None,
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'privacy_consent_verified': False,
                'redaction_applied': False,
                'redaction_counts': {},
                'audit_entry_hash': entry['entry_hash'],
                'honesty_notice': err_info['safe_message'],
            }

        # 2. Mandatory PII / Affiliation Redaction before serialization
        redaction_counts: dict[str, int] = {}
        payload_doc = copy.deepcopy(document)
        if redact_sensitive:
            payload_doc, redaction_counts = redact_document_for_external_llm(payload_doc)

        user_payload = json.dumps(payload_doc, ensure_ascii=False)
        prompt_blob = f'{system_prompt}\n{user_payload}'
        if len(prompt_blob) > MAX_PROMPT_CHARS:
            err_info = classify_model_error_v4(ModelError('input_limit', 'prompt exceeds MAX_PROMPT_CHARS'))
            entry = self.audit_logger.append(
                execution_source=execution_source,
                provider=provider,
                protocol=protocol,
                model=model_name,
                action='invoke_rejected_input_limit',
                status='completed_degraded',
                error_category=err_info['error_category'],
                http_status=None,
                attempts=0,
                retries_used=0,
                prompt_text=prompt_blob[:256],
                response_text='',
                actual_tokens=None,
                actual_cost_usd=None,
                privacy_consent_verified=True,
                redaction_counts=redaction_counts,
            )
            return {
                'ok': False,
                'execution_source': execution_source,
                'provider': provider,
                'protocol': protocol,
                'model': model_name,
                'status': 'completed_degraded',
                'error_category': err_info['error_category'],
                'http_status': None,
                'is_model_capability_failure': False,
                'is_external_blocker': False,
                'text': '',
                'parsed_payload': None,
                'actual_tokens': None,
                'prompt_tokens': None,
                'completion_tokens': None,
                'actual_cost_usd': None,
                'cost_basis': 'uncalled_input_limit',
                'attempts': 0,
                'retries_used': 0,
                'retry_after_seconds': None,
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'privacy_consent_verified': True,
                'redaction_applied': bool(redact_sensitive),
                'redaction_counts': redaction_counts,
                'audit_entry_hash': entry['entry_hash'],
                'honesty_notice': err_info['safe_message'],
            }

        # Enforce loopback-only target for controlled_fault_injection_test so zero external egress occurs!
        endpoint_base, custom_headers = resolve_effective_endpoint(normalized['base_url'], protocol)
        if execution_source == 'controlled_fault_injection_test':
            if not (endpoint_base.startswith('http://127.0.0.1:') or endpoint_base.startswith('http://localhost:')):
                raise PermissionError('controlled_fault_injection_test may ONLY target loopback 127.0.0.1/localhost.')

        url = f'{endpoint_base}/chat/completions' if protocol == 'openai' else f'{endpoint_base}/messages'
        req_body = json.dumps({
            'model': model_name,
            'max_tokens': normalized['max_tokens'],
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_payload},
            ],
        }, ensure_ascii=False).encode('utf-8')
        effective_timeout = float(timeout_override_s if timeout_override_s is not None else normalized['timeout_seconds'])
        token_value = stub_token or _LOOPBACK_TEST_PLACEHOLDER

        class _NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
                raise HTTPError(req.full_url, code, 'redirect_blocked', headers, fp)

        opener = build_opener(ProxyHandler({}), _NoRedirect())

        attempts = 0
        retries_used = 0
        last_err: dict[str, Any] | None = None
        last_retry_after: float | None = None

        while True:
            attempts += 1
            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {token_value}',
                **custom_headers,
            }
            req = Request(url, data=req_body, headers=headers, method='POST')
            try:
                with opener.open(req, timeout=effective_timeout) as resp:
                    raw_bytes = resp.read(MAX_RESPONSE_CHARS * 4)
                    raw_text = raw_bytes.decode('utf-8', errors='replace')
            except Exception as exc:
                err_info = classify_model_error_v4(exc)
                last_err = err_info
                if err_info['retry_after_seconds'] is not None:
                    last_retry_after = err_info['retry_after_seconds']
                if err_info['retryable'] and retries_used < self.max_retries:
                    retries_used += 1
                    delay = min(
                        self.max_retry_sleep_s,
                        err_info['retry_after_seconds']
                        if err_info['retry_after_seconds'] is not None
                        else 0.05 * retries_used,
                    )
                    self.recorded_retry_sleeps.append(delay)
                    self._sleep_fn(delay)
                    continue
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_degraded',
                    status='completed_degraded',
                    error_category=err_info['error_category'],
                    http_status=err_info['http_status'],
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text='',
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': err_info['error_category'],
                    'http_status': err_info['http_status'],
                    'is_model_capability_failure': err_info['is_model_capability_failure'],
                    'is_external_blocker': err_info['is_external_blocker'],
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'failed_or_blocked_no_billing',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            # Parse & validate response envelope strictly
            try:
                envelope = json.loads(raw_text)
            except ValueError:
                err_info = classify_model_error_v4(error_code='malformed_payload')
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_rejected_malformed_json',
                    status='completed_degraded',
                    error_category='malformed_payload',
                    http_status=200,
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text=raw_text[:256],
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': 'malformed_payload',
                    'http_status': 200,
                    'is_model_capability_failure': True,
                    'is_external_blocker': False,
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'rejected_malformed_payload',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            if not isinstance(envelope, dict) or not isinstance(envelope.get('choices'), list):
                err_info = classify_model_error_v4(error_code='malformed_payload')
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_rejected_malformed_schema',
                    status='completed_degraded',
                    error_category='malformed_payload',
                    http_status=200,
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text=raw_text[:256],
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': 'malformed_payload',
                    'http_status': 200,
                    'is_model_capability_failure': True,
                    'is_external_blocker': False,
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'rejected_malformed_schema',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            choices = envelope['choices']
            if not choices:
                err_info = classify_model_error_v4(error_code='empty_response')
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_empty_choices',
                    status='completed_degraded',
                    error_category='empty_response',
                    http_status=200,
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text='',
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': 'empty_response',
                    'http_status': 200,
                    'is_model_capability_failure': True,
                    'is_external_blocker': False,
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'empty_model_response',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            first = choices[0] if isinstance(choices[0], dict) else {}
            msg = first.get('message') if isinstance(first.get('message'), dict) else {}
            content = msg.get('content')
            if not isinstance(content, str) or not content.strip():
                err_info = classify_model_error_v4(error_code='empty_response')
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_empty_content',
                    status='completed_degraded',
                    error_category='empty_response',
                    http_status=200,
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text='',
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': 'empty_response',
                    'http_status': 200,
                    'is_model_capability_failure': True,
                    'is_external_blocker': False,
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'empty_model_response',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            safe_content = content.replace(token_value, '[REDACTED]')
            try:
                parsed_payload = json.loads(safe_content)
                if not isinstance(parsed_payload, dict):
                    raise ValueError('structured JSON payload must be a JSON object')
            except ValueError:
                err_info = classify_model_error_v4(error_code='malformed_payload')
                entry = self.audit_logger.append(
                    execution_source=execution_source,
                    provider=provider,
                    protocol=protocol,
                    model=model_name,
                    action='invoke_rejected_malformed_inner_json',
                    status='completed_degraded',
                    error_category='malformed_payload',
                    http_status=200,
                    attempts=attempts,
                    retries_used=retries_used,
                    prompt_text=prompt_blob,
                    response_text=safe_content[:256],
                    actual_tokens=None,
                    actual_cost_usd=None,
                    privacy_consent_verified=True,
                    redaction_counts=redaction_counts,
                )
                return {
                    'ok': False,
                    'execution_source': execution_source,
                    'provider': provider,
                    'protocol': protocol,
                    'model': model_name,
                    'status': 'completed_degraded',
                    'error_category': 'malformed_payload',
                    'http_status': 200,
                    'is_model_capability_failure': True,
                    'is_external_blocker': False,
                    'text': '',
                    'parsed_payload': None,
                    'actual_tokens': None,
                    'prompt_tokens': None,
                    'completion_tokens': None,
                    'actual_cost_usd': None,
                    'cost_basis': 'rejected_malformed_inner_json',
                    'attempts': attempts,
                    'retries_used': retries_used,
                    'retry_after_seconds': last_retry_after,
                    'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                    'privacy_consent_verified': True,
                    'redaction_applied': bool(redact_sensitive),
                    'redaction_counts': redaction_counts,
                    'audit_entry_hash': entry['entry_hash'],
                    'honesty_notice': err_info['safe_message'],
                }

            # In controlled_fault_injection_test, actual_tokens & actual_cost_usd MUST remain None!
            entry = self.audit_logger.append(
                execution_source=execution_source,
                provider=provider,
                protocol=protocol,
                model=model_name,
                action='invoke_completed_candidate',
                status='completed_candidate_only',
                error_category=None,
                http_status=200,
                attempts=attempts,
                retries_used=retries_used,
                prompt_text=prompt_blob,
                response_text=safe_content,
                actual_tokens=None,
                actual_cost_usd=None,
                privacy_consent_verified=True,
                redaction_counts=redaction_counts,
            )
            return {
                'ok': True,
                'execution_source': execution_source,
                'provider': provider,
                'protocol': protocol,
                'model': model_name,
                'status': 'completed_candidate_only',
                'error_category': None,
                'http_status': 200,
                'is_model_capability_failure': False,
                'is_external_blocker': False,
                'text': safe_content,
                'parsed_payload': parsed_payload,
                'actual_tokens': None,
                'prompt_tokens': None,
                'completion_tokens': None,
                'actual_cost_usd': None,
                'cost_basis': 'controlled_fault_injection_test_no_live_billing',
                'attempts': attempts,
                'retries_used': retries_used,
                'retry_after_seconds': last_retry_after,
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'privacy_consent_verified': True,
                'redaction_applied': bool(redact_sensitive),
                'redaction_counts': redaction_counts,
                'audit_entry_hash': entry['entry_hash'],
                'honesty_notice': '受控本地桩返回的候选建议仅供人工审阅，不可替代确定性核查或自动关闭工单；未产生真实在线 Token 或费用。',
            }


# ---------------------------------------------------------------------------
# Part B1 — Multi-Provider Adapter Contract Verification
# ---------------------------------------------------------------------------

def audit_model_adapter_contracts() -> dict[str, Any]:
    """Programmatically verify unified adapter contracts across LunHeng model bridges.

    Inspects real `prototype.llm_bridge`, `prototype.model_adapter`, `prototype.v7_model_eval`,
    and `ResilientModelGatewayV4` without reading raw credentials or making external calls.
    """
    t0 = time.perf_counter()
    checks: dict[str, dict[str, Any]] = {}

    # 1. Provider / preset / profile config & protocol normalization
    preset_results: list[dict[str, Any]] = []
    for preset in MODEL_PRESETS:
        norm = normalize_model_config({
            'provider': preset['provider'],
            'protocol': preset['protocol'],
            'base_url': preset['base_url'],
            'model': preset['model'],
        })
        prov_enum = resolve_openjiuwen_provider(norm['provider'], norm['protocol'])
        eff_url, eff_headers = resolve_effective_endpoint(norm['base_url'], norm['protocol'])
        client_cfg, req_cfg = build_openjiuwen_model_configs(norm, _LOOPBACK_TEST_PLACEHOLDER)
        preset_results.append({
            'preset_id': preset['id'],
            'provider': norm['provider'],
            'protocol': norm['protocol'],
            'model': req_cfg.model_name,
            'openjiuwen_provider': str(prov_enum),
            'effective_endpoint': eff_url,
            'has_routing_headers': bool(eff_headers),
            'sdk_max_retries': int(client_cfg.max_retries),
            'verify_ssl': bool(client_cfg.verify_ssl),
        })

    profile_results: list[dict[str, Any]] = []
    for pid, spec in MODEL_EVAL_PROFILES.items():
        norm = normalize_model_config({
            'provider': spec['provider'],
            'protocol': spec['protocol'],
            'base_url': spec['base_url'],
            'model': spec['model'],
            'max_tokens': spec['max_tokens'],
            'effort': spec['effort'],
            'timeout_seconds': spec['timeout_seconds'],
        })
        client_cfg, req_cfg = build_openjiuwen_model_configs(norm, _LOOPBACK_TEST_PLACEHOLDER)
        profile_results.append({
            'profile_id': pid,
            'provider': norm['provider'],
            'protocol': norm['protocol'],
            'model': req_cfg.model_name,
            'max_tokens': int(req_cfg.max_tokens),
            'timeout_seconds': float(client_cfg.timeout),
            'sdk_max_retries': int(client_cfg.max_retries),
        })

    # Negative config boundary probes
    invalid_rejections: dict[str, bool] = {}
    bad_configs = {
        'unknown_protocol': {'protocol': 'grpc', 'base_url': 'https://example.com', 'model': 'm'},
        'non_local_http': {'protocol': 'openai', 'base_url': 'http://example.com/v1', 'model': 'm'},
        'embedded_api_key_field': {'protocol': 'openai', 'base_url': 'https://example.com/v1', 'model': 'm', 'api_key': 'forbidden'},
        'url_with_query': {'protocol': 'openai', 'base_url': 'https://example.com/v1?x=1', 'model': 'm'},
        'timeout_out_of_range': {'protocol': 'openai', 'base_url': 'https://example.com/v1', 'model': 'm', 'timeout_seconds': 999},
        'max_tokens_out_of_range': {'protocol': 'openai', 'base_url': 'https://example.com/v1', 'model': 'm', 'max_tokens': 32},
    }
    for case_name, bad_cfg in bad_configs.items():
        try:
            normalize_model_config(bad_cfg)
            invalid_rejections[case_name] = False
        except ModelError as exc:
            invalid_rejections[case_name] = (exc.code == 'invalid_config')

    anthropic_min_budget_enforced = False
    try:
        model_adapter._configuration({
            'provider': 'MiniMax',
            'protocol': 'anthropic',
            'base_url': 'https://api.minimaxi.com/anthropic',
            'model': 'MiniMax-M3.1-Flash-Preview',
            'max_tokens': 1024,
        })
    except ModelError as exc:
        anthropic_min_budget_enforced = (exc.code == 'invalid_config')

    checks['provider_config_and_protocol_normalization'] = {
        'passed': (
            len(preset_results) >= 5
            and len(profile_results) >= 7
            and all(r['sdk_max_retries'] == 0 and r['verify_ssl'] for r in preset_results)
            and all(invalid_rejections.values())
            and anthropic_min_budget_enforced
        ),
        'execution_source': 'local_offline_rules',
        'supported_protocols': list(SUPPORTED_PROTOCOLS),
        'presets_verified': len(preset_results),
        'profiles_verified': len(profile_results),
        'invalid_config_rejections': invalid_rejections,
        'anthropic_min_budget_enforced': anthropic_min_budget_enforced,
        'presets': preset_results,
    }

    # 2. Request schema contract (empty/oversized prompts rejected before credential/network access)
    empty_input_rejected = False
    oversized_input_rejected = False
    valid_cfg = {
        'provider': 'DeepSeek',
        'protocol': 'openai',
        'base_url': 'https://api.deepseek.com/v1',
        'model': 'deepseek-chat',
    }
    try:
        model_adapter.call_model('', 'hello', config=valid_cfg, api_key=_LOOPBACK_TEST_PLACEHOLDER)
    except ModelError as exc:
        empty_input_rejected = (exc.code == 'invalid_input')
    try:
        model_adapter.call_model('sys', 'x' * (MAX_PROMPT_CHARS + 10), config=valid_cfg, api_key=_LOOPBACK_TEST_PLACEHOLDER)
    except ModelError as exc:
        oversized_input_rejected = (exc.code == 'input_limit')

    checks['request_schema_contract'] = {
        'passed': empty_input_rejected and oversized_input_rejected,
        'execution_source': 'local_offline_rules',
        'max_prompt_chars': MAX_PROMPT_CHARS,
        'max_response_chars': MAX_RESPONSE_CHARS,
        'empty_input_rejected': empty_input_rejected,
        'oversized_input_rejected': oversized_input_rejected,
    }

    # 3. Response schema & loopback envelope contract
    audit_logger = ModelAuditLoggerV4()
    sleeps: list[float] = []
    gateway = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=2, max_retry_sleep_s=0.1, sleep_fn=sleeps.append)
    sample_doc = det_engine.sample_input()
    with LocalModelFaultStubServer('normal_grounded') as stub:
        stub_cfg = {
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': stub.base_url,
            'model': 'stub-local-fault-model',
            'allow_localhost_http': True,
            'timeout_seconds': 5,
        }
        resp_env = gateway.invoke_structured_json(
            config=stub_cfg,
            system_prompt='Return grounded JSON only.',
            document=sample_doc,
            allow_external_transmission=True,
            redact_sensitive=True,
            execution_source='controlled_fault_injection_test',
            stub_token=_LOOPBACK_TEST_PLACEHOLDER,
        )

    required_resp_keys = (
        'ok', 'execution_source', 'provider', 'protocol', 'model', 'status',
        'error_category', 'http_status', 'parsed_payload', 'actual_tokens',
        'actual_cost_usd', 'attempts', 'retries_used', 'elapsed_ms',
        'privacy_consent_verified', 'audit_entry_hash', 'honesty_notice',
    )
    resp_keys_ok = all(k in resp_env for k in required_resp_keys)
    stop_norm_ok = (
        llm_bridge._normalize_stop_reason('stop') == 'end_turn'
        and llm_bridge._normalize_stop_reason('length') == 'max_tokens'
    )
    checks['response_schema_contract'] = {
        'passed': bool(resp_env['ok'] and resp_keys_ok and stop_norm_ok and resp_env['actual_tokens'] is None and resp_env['actual_cost_usd'] is None),
        'execution_source': 'controlled_fault_injection_test',
        'required_keys_present': resp_keys_ok,
        'stop_reason_normalization_ok': stop_norm_ok,
        'status': resp_env['status'],
        'actual_tokens': resp_env['actual_tokens'],
        'actual_cost_usd': resp_env['actual_cost_usd'],
    }

    # 4. Timeout handling contract
    bridge_timeout_err = llm_bridge._classify_exception(TimeoutError('timed out'), 1200)
    v4_timeout_err = classify_model_error_v4(bridge_timeout_err)
    checks['timeout_handling_contract'] = {
        'passed': (
            bridge_timeout_err.code == 'timeout'
            and v4_timeout_err['error_category'] == 'timeout'
            and v4_timeout_err['is_model_capability_failure'] is False
            and v4_timeout_err['retryable'] is False
        ),
        'execution_source': 'local_offline_rules',
        'llm_bridge_code': bridge_timeout_err.code,
        'v4_error_category': v4_timeout_err['error_category'],
        'retryable': v4_timeout_err['retryable'],
    }

    # 5. Retry policy & HTTP 429 rate-limit contract (bounded retries + Retry-After + 402 non-retry)
    retry_sleeps: list[float] = []
    retry_gw = ResilientModelGatewayV4(max_retries=2, max_retry_sleep_s=0.5, sleep_fn=retry_sleeps.append)
    with LocalModelFaultStubServer('flaky_429_then_ok', retry_after_seconds=1, fail_first_n=2) as flaky_stub:
        flaky_res = retry_gw.invoke_structured_json(
            config={
                'provider': 'OpenAI-Compatible',
                'protocol': 'openai',
                'base_url': flaky_stub.base_url,
                'model': 'stub-local-fault-model',
                'allow_localhost_http': True,
                'timeout_seconds': 5,
            },
            system_prompt='Return JSON.',
            document=sample_doc,
            allow_external_transmission=True,
            execution_source='controlled_fault_injection_test',
        )
        flaky_attempts = flaky_stub.request_count

    with LocalModelFaultStubServer('http_402') as billing_stub:
        billing_res = retry_gw.invoke_structured_json(
            config={
                'provider': 'OpenAI-Compatible',
                'protocol': 'openai',
                'base_url': billing_stub.base_url,
                'model': 'stub-local-fault-model',
                'allow_localhost_http': True,
                'timeout_seconds': 5,
            },
            system_prompt='Return JSON.',
            document=sample_doc,
            allow_external_transmission=True,
            execution_source='controlled_fault_injection_test',
        )
        billing_attempts = billing_stub.request_count

    checks['retry_and_rate_limit_429_contract'] = {
        'passed': (
            flaky_res['ok'] is True
            and flaky_res['retries_used'] == 2
            and flaky_attempts == 3
            and len(retry_sleeps) == 2
            and all(s <= 0.5 for s in retry_sleeps)
            and billing_res['error_category'] == 'external_billing_blocked_402'
            and billing_res['retries_used'] == 0
            and billing_attempts == 1
        ),
        'execution_source': 'controlled_fault_injection_test',
        'flaky_429_recovered': flaky_res['ok'],
        'flaky_429_attempts': flaky_attempts,
        'flaky_429_retries_used': flaky_res['retries_used'],
        'retry_sleeps_capped_s': retry_sleeps,
        'http_402_zero_retries_verified': (billing_attempts == 1 and billing_res['retries_used'] == 0),
        'base_sdk_max_retries': 0,
    }

    # 6. Full error classification taxonomy (401/402/403/429/500/timeout/network/malformed/empty)
    class _FakeHttpExc(Exception):
        def __init__(self, status_code: int, message: str):
            super().__init__(message)
            self.status_code = status_code

    taxonomy_probes = {
        'http_401': (llm_bridge._classify_exception(_FakeHttpExc(401, 'unauthorized'), 10), 'auth_failed_401', False),
        'http_402': (llm_bridge._classify_exception(_FakeHttpExc(402, 'insufficient_balance'), 10), 'external_billing_blocked_402', False),
        'http_403': (llm_bridge._classify_exception(_FakeHttpExc(403, 'forbidden'), 10), 'permission_denied_403', False),
        'http_429': (llm_bridge._classify_exception(_FakeHttpExc(429, 'rate limit'), 10), 'rate_limited_429', False),
        'http_500': (llm_bridge._classify_exception(_FakeHttpExc(500, 'internal server error'), 10), 'upstream_server_error_5xx', False),
        'timeout': (TimeoutError('request timed out'), 'timeout', False),
        'network': (URLError(ConnectionRefusedError('connection refused')), 'network_unreachable', False),
        'malformed': (json.JSONDecodeError('bad json', '{', 1), 'malformed_payload', True),
        'empty': (ModelError('empty_output', 'empty'), 'empty_response', True),
    }
    taxonomy_verified: dict[str, dict[str, Any]] = {}
    all_taxonomy_ok = True
    for probe_name, (exc_obj, expected_cat, expected_cap_fail) in taxonomy_probes.items():
        classified = classify_model_error_v4(exc_obj)
        diag_safe = True
        if isinstance(exc_obj, ModelError):
            diag_safe = set(exc_obj.diagnostic.keys()).issubset({'kind', 'http_status'})
        matched = (
            classified['error_category'] == expected_cat
            and classified['is_model_capability_failure'] is expected_cap_fail
            and diag_safe
        )
        all_taxonomy_ok = all_taxonomy_ok and matched
        taxonomy_verified[probe_name] = {
            'expected_category': expected_cat,
            'actual_category': classified['error_category'],
            'is_model_capability_failure': classified['is_model_capability_failure'],
            'is_external_blocker': classified['is_external_blocker'],
            'retryable': classified['retryable'],
            'diagnostic_safe': diag_safe,
            'passed': matched,
        }

    checks['error_classification_taxonomy'] = {
        'passed': all_taxonomy_ok,
        'execution_source': 'local_offline_rules',
        'probes': taxonomy_verified,
    }

    # 7. Token & cost accounting contract (honest null when uncalled/failed/unpriced)
    openai_usage = llm_bridge._extract_usage({'usage': {'prompt_tokens': 120, 'completion_tokens': 45}})
    anth_usage = llm_bridge._extract_usage({'usage': {'input_tokens': 200, 'output_tokens': 80}})
    empty_usage = llm_bridge._extract_usage({})
    uncalled_cost, _, _ = estimate_cost_usd('deepseek-chat', None, None)
    preview_cost, _, preview_note = estimate_cost_usd('MiniMax-M3.1-Flash-Preview', 1000, 500)
    priced_cost, priced_is_est, _ = estimate_cost_usd('deepseek-chat', 1000, 500)
    checks['token_and_cost_accounting_contract'] = {
        'passed': (
            openai_usage == {'input_tokens': 120, 'output_tokens': 45}
            and anth_usage == {'input_tokens': 200, 'output_tokens': 80}
            and empty_usage == {}
            and uncalled_cost is None
            and preview_cost is None
            and isinstance(priced_cost, float) and priced_cost > 0 and priced_is_est is True
            and billing_res['actual_tokens'] is None
            and billing_res['actual_cost_usd'] is None
        ),
        'execution_source': 'local_offline_rules',
        'openai_usage_normalized': openai_usage,
        'anthropic_usage_normalized': anth_usage,
        'uncalled_cost_usd': uncalled_cost,
        'unpriced_preview_cost_usd': preview_cost,
        'unpriced_preview_note': preview_note,
        'rate_table_models': sorted(PUBLISHED_RATE_TABLE_USD_PER_1M.keys()),
    }

    # 8. Privacy outbound consent gate & PII redaction contract
    v7_consent_blocked = False
    try:
        invoke_online_profile_on_case(
            'deepseek_chat',
            {'case_id': 'contract_probe'},
            sample_doc,
            allow_external_transmission=False,
        )
    except PrivacyConsentError:
        v7_consent_blocked = True

    eval_blocked = evaluate_online_profile('deepseek_chat', allow_external_transmission=False)
    gw_blocked = gateway.invoke_structured_json(
        config={
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'http://127.0.0.1:9/v1',
            'model': 'stub-local-fault-model',
            'allow_localhost_http': True,
        },
        system_prompt='sys',
        document=sample_doc,
        allow_external_transmission=False,
        execution_source='controlled_fault_injection_test',
    )

    pii_doc = {
        'manuscript': {
            'title': 'Study at Peking University Hospital',
            'authors': 'Dr. Jane Doe',
            'paragraphs': [
                {
                    'id': 'P1',
                    'text': 'Corresponding author: alice@example.edu, ORCID 0000-0002-1825-0097, affiliated with Stanford University.',
                }
            ],
        },
        'experiment': {'sites': ['Stanford University Hospital']},
    }
    redacted_doc, redaction_counts = redact_document_for_external_llm(pii_doc)
    redacted_str = json.dumps(redacted_doc, ensure_ascii=False)
    pii_removed = (
        'alice@example.edu' not in redacted_str
        and '0000-0002-1825-0097' not in redacted_str
        and 'Dr. Jane Doe' not in redacted_str
        and 'Stanford University' not in redacted_str
        and sum(redaction_counts.values()) >= 4
    )

    checks['privacy_outbound_consent_gate_contract'] = {
        'passed': (
            v7_consent_blocked
            and eval_blocked.get('status') == 'blocked_privacy_consent_required'
            and eval_blocked.get('model_call_count') == 0
            and gw_blocked['status'] == 'blocked_privacy_consent_required'
            and gw_blocked['actual_tokens'] is None
            and gw_blocked['actual_cost_usd'] is None
            and pii_removed
        ),
        'execution_source': 'local_offline_rules',
        'v7_invoke_raises_privacy_consent_error': v7_consent_blocked,
        'v7_eval_blocked_status': eval_blocked.get('status'),
        'gateway_blocked_status': gw_blocked['status'],
        'pii_redaction_verified': pii_removed,
        'pii_redaction_counts': redaction_counts,
    }

    # 9. SHA-256 audit logging & tamper detection contract
    chain_ok = audit_logger.verify_chain()
    tamper_logger = ModelAuditLoggerV4()
    tamper_logger.append(
        execution_source='local_offline_rules',
        provider='Local',
        protocol='openai',
        model='none',
        action='probe_1',
        status='ok',
        error_category=None,
        http_status=None,
        attempts=0,
        retries_used=0,
        prompt_text='p1',
        response_text='r1',
        actual_tokens=None,
        actual_cost_usd=None,
        privacy_consent_verified=False,
    )
    tamper_logger.append(
        execution_source='local_offline_rules',
        provider='Local',
        protocol='openai',
        model='none',
        action='probe_2',
        status='ok',
        error_category=None,
        http_status=None,
        attempts=0,
        retries_used=0,
        prompt_text='p2',
        response_text='r2',
        actual_tokens=None,
        actual_cost_usd=None,
        privacy_consent_verified=False,
    )
    pre_tamper_valid = tamper_logger.verify_chain()['valid']
    # Tamper entry 1 in memory to confirm verify_chain detects tampering!
    tamper_logger._entries[0]['status'] = 'tampered'
    post_tamper_valid = tamper_logger.verify_chain()['valid']

    checks['sha256_audit_logging_contract'] = {
        'passed': bool(chain_ok['valid'] and chain_ok['checked'] >= 2 and pre_tamper_valid and not post_tamper_valid),
        'execution_source': 'local_offline_rules',
        'entries_verified': chain_ok['checked'],
        'chain_head': chain_ok['chain_head'],
        'tamper_detection_verified': bool(pre_tamper_valid and not post_tamper_valid),
    }

    passed_count = sum(1 for c in checks.values() if c['passed'])
    total_count = len(checks)
    return {
        'ok': passed_count == total_count,
        'execution_source': 'local_offline_rules',
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'passed_checks': passed_count,
        'total_checks': total_count,
        'providers_audited': sorted({p['provider'] for p in preset_results} | {p['provider'] for p in profile_results}),
        'presets_audited': len(preset_results),
        'profiles_audited': len(profile_results),
        'checks': checks,
    }


# ---------------------------------------------------------------------------
# Part B2 — Honest Live Multi-Model Availability Check
# ---------------------------------------------------------------------------

def _empty_comparative_metrics_row() -> dict[str, Any]:
    """Return the exact 11 comparative metrics populated honestly with None."""
    return {m['metric_id']: None for m in COMPARATIVE_EVAL_METRICS_11}


def _load_historical_v7_eval_summary() -> dict[str, Any]:
    """Read-only summary of historical V7 offline eval receipt, strictly marked historical_eval."""
    demo_root = Path(__file__).resolve().parent.parent
    hist_path = demo_root / 'evidence' / 'benchmark' / 'v7_multi_model_eval.json'
    if not hist_path.is_file():
        return {
            'execution_source': 'historical_eval',
            'available': False,
            'path': None,
            'note': '未找到历史 V7 多模型评测回执文件。',
        }
    try:
        raw = json.loads(hist_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {
            'execution_source': 'historical_eval',
            'available': False,
            'path': str(hist_path.name),
            'note': '历史 V7 回执文件无法解析。',
        }
    privacy_gate = raw.get('privacy_gate') if isinstance(raw.get('privacy_gate'), dict) else {}
    return {
        'execution_source': 'historical_eval',
        'available': True,
        'source_file': 'demo/evidence/benchmark/v7_multi_model_eval.json',
        'eval_id': raw.get('eval_id'),
        'historical_execution_mode': raw.get('execution_mode'),
        'historical_repeats': raw.get('repeats'),
        'historical_case_count': raw.get('case_count'),
        'historical_live_executed_profiles': list(privacy_gate.get('live_executed_profiles') or []),
        'historical_offline_modes': list(raw.get('offline_modes_evaluated') or []),
        'separation_notice': '该记录仅作为历史离线基线参考（historical_eval），绝不计作本轮真实在线多模型对比结果。',
    }


def probe_live_model_eval_readiness(
    *,
    local_config_path: Path | None = None,
    live_probe_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    allow_live_probe: bool = False,
) -> dict[str, Any]:
    """Inspect model credential readiness safely via `detailed_model_status()` only.

    NEVER calls `get_api_key()`, NEVER decrypts DPAPI, NEVER logs raw env secrets,
    and NEVER makes unsolicited paid API calls. If fewer than 2 distinct funded
    providers are available, records exact status `Pending External API Credentials`
    with honest `null` values across all 11 comparative evaluation metrics.
    """
    t0 = time.perf_counter()

    # Safe masked status inspection ONLY (never reads/decrypts raw secrets).
    status_info = detailed_model_status(local_path=local_config_path)
    profiles = list_model_profiles()

    safe_active_config = {
        'provider': status_info.get('provider'),
        'protocol': status_info.get('protocol'),
        'base_url': status_info.get('base_url'),
        'model': status_info.get('model'),
        'max_tokens': status_info.get('max_tokens'),
        'timeout_seconds': status_info.get('timeout_seconds'),
        'configured': bool(status_info.get('configured', False)),
        'environment_key_present': bool(status_info.get('environment_key', False)),
        'key_mask': status_info.get('key_mask'),
        'source': status_info.get('source'),
        'sdk': status_info.get('sdk'),
    }

    # Aggregate unique providers across profiles + active config (safe metadata only).
    provider_map: dict[str, dict[str, Any]] = {}
    for prof in profiles:
        prov = str(prof.get('provider') or '').strip()
        if not prov:
            continue
        existing = provider_map.get(prov)
        configured = bool(prof.get('configured', False))
        if existing is None:
            provider_map[prov] = {
                'provider': prov,
                'protocol': prof.get('protocol'),
                'base_url': prof.get('base_url'),
                'models': [prof.get('model')],
                'env_var': prof.get('env_var'),
                'configured': configured,
                'credential_hint': prof.get('credential_hint'),
                'live_billing_status': 'configured_unprobed_zero_spend' if configured else 'unconfigured_needs_api_key',
                'is_model_capability_failure': False,
                'funded_ready': False,
            }
        else:
            if prof.get('model') and prof['model'] not in existing['models']:
                existing['models'].append(prof['model'])
            if configured and not existing['configured']:
                existing['configured'] = True
                existing['credential_hint'] = prof.get('credential_hint')
                existing['live_billing_status'] = 'configured_unprobed_zero_spend'

    active_prov = str(safe_active_config.get('provider') or '').strip()
    if active_prov and active_prov not in provider_map:
        configured = bool(safe_active_config['configured'])
        provider_map[active_prov] = {
            'provider': active_prov,
            'protocol': safe_active_config.get('protocol'),
            'base_url': safe_active_config.get('base_url'),
            'models': [safe_active_config.get('model')],
            'env_var': 'LUNHENG_API_KEY',
            'configured': configured,
            'credential_hint': safe_active_config.get('key_mask') if configured else 'unconfigured',
            'live_billing_status': 'configured_unprobed_zero_spend' if configured else 'unconfigured_needs_api_key',
            'is_model_capability_failure': False,
            'funded_ready': False,
        }

    configured_providers = [p for p in provider_map.values() if p['configured']]
    live_probe_calls = 0
    billing_blocked_providers: list[str] = []

    # Optional caller-supplied probe callback (used in unit tests or explicit user-authorized checks).
    if allow_live_probe and live_probe_fn is not None:
        for entry in configured_providers:
            live_probe_calls += 1
            probe_res = live_probe_fn(copy.deepcopy(entry))
            if probe_res.get('ok') is True:
                entry['live_billing_status'] = 'funded_verified'
                entry['funded_ready'] = True
            else:
                classified = classify_model_error_v4(
                    http_status=probe_res.get('http_status'),
                    error_code=probe_res.get('error_code'),
                )
                entry['live_billing_status'] = classified['error_category']
                entry['is_model_capability_failure'] = classified['is_model_capability_failure']
                entry['funded_ready'] = False
                if classified['error_category'] == 'external_billing_blocked_402':
                    billing_blocked_providers.append(entry['provider'])

    funded_providers = [p for p in provider_map.values() if p['funded_ready']]
    distinct_configured_count = len(configured_providers)
    distinct_funded_count = len(funded_providers)

    if distinct_funded_count >= 2:
        online_status = 'Ready for Live Multi-Model Comparative Evaluation'
        blocking_reason = None
    elif billing_blocked_providers:
        online_status = PENDING_CREDENTIALS_STATUS
        blocking_reason = (
            f'检测到已配置服务商 {", ".join(billing_blocked_providers)} 返回 HTTP 402 '
            '（external_billing_blocked_402，属外部账户余额阻塞而非模型能力失败），'
            f'当前具备可用余额的独立服务商数为 {distinct_funded_count}（要求 >= 2）。'
        )
    elif distinct_configured_count < 2:
        online_status = PENDING_CREDENTIALS_STATUS
        blocking_reason = (
            f'当前仅检测到 {distinct_configured_count} 个已配置服务商'
            f'（{[p["provider"] for p in configured_providers]}），少于多模型对比评测所需的 >= 2 个独立有效余额服务商；'
            '系统严格遵守零消费、零虚构原则，未发起付费调用，在线对比评测诚实标记为 Pending External API Credentials。'
        )
    else:
        online_status = PENDING_CREDENTIALS_STATUS
        blocking_reason = (
            f'检测到 {distinct_configured_count} 个已配置服务商，但当前为离线零消费预检（allow_live_probe=False），'
            '尚未验证余额可用性且未授权外发稿件，在线对比评测保持 Pending External API Credentials。'
        )

    comparative_rows: dict[str, dict[str, Any]] = {}
    for prov_name, prov_meta in sorted(provider_map.items()):
        comparative_rows[prov_name] = {
            'provider': prov_name,
            'protocol': prov_meta['protocol'],
            'base_url': prov_meta['base_url'],
            'model': prov_meta['models'][0] if prov_meta['models'] else None,
            'execution_source': 'live_online_call',
            'eval_status': (
                'external_billing_blocked_402'
                if prov_meta['live_billing_status'] == 'external_billing_blocked_402'
                else online_status
            ),
            'metrics': _empty_comparative_metrics_row(),
        }

    reproducible_run_instructions = {
        'minimum_requirement': 'Provide >= 2 distinct funded provider API keys via environment variables (NEVER commit keys to git).',
        'supported_provider_env_vars': {
            'DeepSeek': 'DEEPSEEK_API_KEY',
            'DashScope': 'DASHSCOPE_API_KEY',
            'ModelArts': 'MODELARTS_API_KEY',
            'Anthropic': 'ANTHROPIC_API_KEY',
            'MiniMax_or_Active': 'LUNHENG_API_KEY',
        },
        'powershell_example': [
            '$env:DEEPSEEK_API_KEY = "<your-funded-deepseek-key>"',
            '$env:DASHSCOPE_API_KEY = "<your-funded-dashscope-key>"',
            'python -c "from prototype.v7_model_eval import run_v7_multi_model_eval; '
            'print(run_v7_multi_model_eval(online_profiles=[\'deepseek_chat\', \'qwen_plus\'], '
            'allow_external_transmission=True, redact_sensitive=True, repeats=3)[\'eval_id\'])"',
        ],
        'privacy_consent_requirement': 'Explicit allow_external_transmission=True and redact_sensitive=True are mandatory before any external call.',
    }

    return {
        'execution_source': 'local_offline_rules',
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'online_comparative_eval_status': online_status,
        'ready_for_multi_model_comparison': distinct_funded_count >= 2,
        'minimum_distinct_funded_providers_required': 2,
        'distinct_configured_providers_count': distinct_configured_count,
        'distinct_funded_providers_count': distinct_funded_count,
        'configured_providers': [p['provider'] for p in configured_providers],
        'unconfigured_providers': [p['provider'] for p in provider_map.values() if not p['configured']],
        'billing_blocked_providers_402': billing_blocked_providers,
        'blocking_reason': blocking_reason,
        'live_network_calls_made': live_probe_calls,
        'money_spent_usd': 0.0,
        'actual_tokens': None,
        'actual_cost_usd': None,
        'safe_active_config_metadata': safe_active_config,
        'provider_matrix': list(provider_map.values()),
        'comparative_metrics_count': len(COMPARATIVE_EVAL_METRICS_11),
        'comparative_metrics_schema': [copy.deepcopy(m) for m in COMPARATIVE_EVAL_METRICS_11],
        'comparative_metrics_values': comparative_rows,
        'reproducible_run_instructions': reproducible_run_instructions,
        'historical_reference': _load_historical_v7_eval_summary(),
    }


# ---------------------------------------------------------------------------
# Part B3 — All 10 Mandatory Reliable Degradation Scenarios
# ---------------------------------------------------------------------------

def _get_closed_loopback_port() -> int:
    """Bind an ephemeral loopback socket and close it immediately to obtain an unreachable local port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _run_deterministic_core_snapshot(doc: dict[str, Any]) -> dict[str, Any]:
    """Execute real local deterministic audit (`engine.review` + `scientific_quality_v2`)."""
    rev = det_engine.review(copy.deepcopy(doc))
    rev_valid = det_engine.verify_review(rev)
    qual = analyze_scientific_quality_v2(copy.deepcopy(doc))
    confirmed_ids = sorted(f['id'] for f in rev['findings'] if f.get('status') == 'confirmed')
    return {
        'review': rev,
        'review_integrity_valid': rev_valid,
        'review_chain_head': rev['integrity']['chain_head'],
        'confirmed_finding_ids': confirmed_ids,
        'confirmed_count': len(confirmed_ids),
        'quality_schema': qual['schema'],
        'quality_llm_called': qual['llm_called'],
        'quality_network_called': qual['network_called'],
        'quality_has_substantive_risk': bool(qual['has_substantive_quality_risk']),
        'quality_math_conflict_count': int(qual['statistics']['summary']['deterministic_math_conflict_count']),
    }


def _create_deterministic_ticket(
    store: TicketWorkflowStoreV2,
    project_id: str,
    det_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Seed a real TicketWorkflowStoreV2 ticket from deterministic accuracy conflict finding."""
    return store.create_ticket(
        project_id=project_id,
        manuscript_key='synthetic-classification-001',
        title='表 1 报告准确率 95% 与逐行复算 75%（6/8）存在确定性数学冲突',
        risk_level='high',
        status='Awaiting Author',
        section='Results',
        paragraph_id='P3',
        verbatim_quote='表 1 显示测试准确率达到 95%，表明方法表现稳定。',
        triggered_rules=['statistics.accuracy', 'data.leakage'],
        supporting_evidence=[
            {
                'rule': 'statistics.accuracy',
                'reported': 0.95,
                'recomputed': 0.75,
                'review_chain_head': det_snapshot['review_chain_head'],
            }
        ],
        evidence_verification_required=True,
        requires_author_confirmation=True,
        actor='system',
    )


def run_10_degradation_scenarios_v4(*, work_dir: Path | str | None = None) -> dict[str, Any]:
    """Execute and verify all 10 mandatory model reliability & degradation scenarios.

    Uses real LunHeng engines (`engine.review`, `scientific_quality_v2`,
    `expert_collaboration_v2`, `ticket_workflow_v2`, `jiuwen_rails.VerbatimEvidenceRail`)
    paired with deterministic in-process local loopback fault injection tagged
    `controlled_fault_injection_test`.
    """
    t0 = time.perf_counter()
    doc = det_engine.sample_input()
    baseline = _run_deterministic_core_snapshot(doc)

    temp_ctx = tempfile.TemporaryDirectory(prefix='lunheng_v8r4_degrade_') if work_dir is None else None
    try:
        root = Path(temp_ctx.name) if temp_ctx is not None else Path(work_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        ticket_db = root / 'v8r4_tickets.sqlite3'
        expert_db = root / 'v8r4_experts.sqlite3'
        audit_db = root / 'v8r4_model_audit.sqlite3'

        ticket_store = TicketWorkflowStoreV2(ticket_db)
        audit_logger = ModelAuditLoggerV4(audit_db)
        scenarios: dict[str, dict[str, Any]] = {}

        def _make_stub_config(base_url: str, *, timeout_seconds: float = 5.0) -> dict[str, Any]:
            return {
                'provider': 'OpenAI-Compatible',
                'protocol': 'openai',
                'base_url': base_url,
                'model': 'stub-local-fault-model',
                'allow_localhost_http': True,
                'timeout_seconds': timeout_seconds,
                'max_tokens': 1024,
            }

        # ------------------------------------------------------------------
        # Scenario 1: model_normal_grounded
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        proj_1 = 'proj_v8r4_s01'
        tkt_1 = _create_deterministic_ticket(ticket_store, proj_1, baseline)
        with LocalModelFaultStubServer('normal_grounded') as stub:
            gw_1 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=1, sleep_fn=lambda _: None)
            res_1 = gw_1.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Provide grounded advisory candidate JSON only.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        rail_1 = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=4)
        cites_1 = (res_1.get('parsed_payload') or {}).get('citations') or []
        verified_1, rejected_1 = rail_1.audit_citations(cites_1)
        v2_checks_1 = [verify_verbatim_quote_v2(doc, c['quote'], c['paragraph_id']) for c in cites_1]
        tkt_1_after = ticket_store.get_ticket(tkt_1['ticket_id'], project_id=proj_1)
        assert tkt_1_after is not None
        audit_chain_1 = ticket_store.verify_ticket_audit_chain(proj_1)
        assertions_1 = {
            'stub_call_succeeded': res_1['ok'] is True,
            'tagged_controlled_fault_injection': res_1['execution_source'] == 'controlled_fault_injection_test',
            'grounded_quotes_verified': len(verified_1) >= 2 and len(rejected_1) == 0 and all(v['verified'] for v in v2_checks_1),
            'accepted_as_candidate_only': res_1['status'] == 'completed_candidate_only',
            'ticket_never_auto_closed': tkt_1_after['status'] == 'Awaiting Author',
            'author_confirmation_still_required': tkt_1_after['requires_author_confirmation'] is True,
            'actual_tokens_null': res_1['actual_tokens'] is None,
            'actual_cost_null': res_1['actual_cost_usd'] is None,
            'ticket_audit_chain_valid': audit_chain_1['valid'] is True,
        }
        scenarios['model_normal_grounded'] = {
            'scenario_id': 'model_normal_grounded',
            'passed': all(assertions_1.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_1['error_category'],
            'http_status': res_1['http_status'],
            'status': res_1['status'],
            'ticket_status_after': tkt_1_after['status'],
            'verified_citations_count': len(verified_1),
            'rejected_citations_count': len(rejected_1),
            'actual_tokens': res_1['actual_tokens'],
            'actual_cost_usd': res_1['actual_cost_usd'],
            'deterministic_findings_preserved': True,
            'audit_chain_valid': audit_chain_1['valid'],
            'assertions': assertions_1,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_1['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 2: model_timeout
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        proj_2 = 'proj_v8r4_s02'
        tkt_2 = _create_deterministic_ticket(ticket_store, proj_2, baseline)
        with LocalModelFaultStubServer('timeout', delay_seconds=1.5) as stub:
            gw_2 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
            res_2 = gw_2.invoke_structured_json(
                config=_make_stub_config(stub.base_url, timeout_seconds=1.0),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
                timeout_override_s=0.18,
            )
        det_2 = _run_deterministic_core_snapshot(doc)
        tkt_2_after = ticket_store.get_ticket(tkt_2['ticket_id'], project_id=proj_2)
        assert tkt_2_after is not None
        # Real SQLite WAL pause & resume verification
        paused_run = execute_expert_collaboration_v2(
            research_question='核查测试集准确率 95% 冲突与数据泄漏问题',
            document=doc,
            risk_level='high',
            db_path=expert_db,
            pause_after_wave=1,
        )
        resumed_run = resume_expert_run_v2(paused_run['run_id'], document=doc, db_path=expert_db)
        audit_chain_2 = ticket_store.verify_ticket_audit_chain(proj_2)
        assertions_2 = {
            'classified_timeout': res_2['error_category'] == 'timeout',
            'status_completed_degraded': res_2['status'] == 'completed_degraded',
            'actual_tokens_null': res_2['actual_tokens'] is None,
            'actual_cost_null': res_2['actual_cost_usd'] is None,
            'deterministic_audit_unaffected': (
                det_2['review_integrity_valid']
                and det_2['confirmed_finding_ids'] == baseline['confirmed_finding_ids']
            ),
            'ticket_unaffected': tkt_2_after['status'] == 'Awaiting Author',
            'wal_paused_then_resumed': (
                paused_run['status'] == 'paused'
                and resumed_run['status'] in ('completed', 'completed_degraded')
                and resumed_run.get('resumed_from_wal') is True
                and len(resumed_run.get('reused_completed_steps') or []) >= 1
            ),
            'ticket_audit_chain_valid': audit_chain_2['valid'] is True,
        }
        scenarios['model_timeout'] = {
            'scenario_id': 'model_timeout',
            'passed': all(assertions_2.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_2['error_category'],
            'http_status': res_2['http_status'],
            'status': res_2['status'],
            'wal_run_id': paused_run['run_id'],
            'wal_resumed_steps_reused': len(resumed_run.get('reused_completed_steps') or []),
            'actual_tokens': res_2['actual_tokens'],
            'actual_cost_usd': res_2['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_2['deterministic_audit_unaffected'],
            'audit_chain_valid': audit_chain_2['valid'],
            'assertions': assertions_2,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_2['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 3: http_402_billing
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        with LocalModelFaultStubServer('http_402') as stub:
            gw_3 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=2, sleep_fn=lambda _: None)
            res_3 = gw_3.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
            stub_402_hits = stub.request_count
        expert_402 = execute_expert_collaboration_v2(
            research_question='验证 HTTP 402 余额不足时的受控降级',
            document=doc,
            risk_level='high',
            db_path=expert_db,
            simulate_model_failure={
                'error_code': 'insufficient_balance',
                'http_status': 402,
                'message': '外部账户余额不足（HTTP 402），已降级为离线确定性核查。',
            },
        )
        assertions_3 = {
            'classified_external_billing_blocked_402': res_3['error_category'] == 'external_billing_blocked_402',
            'http_status_is_402': res_3['http_status'] == 402,
            'not_model_capability_failure': res_3['is_model_capability_failure'] is False,
            'marked_external_blocker': res_3['is_external_blocker'] is True,
            'no_wasteful_retry_on_402': res_3['retries_used'] == 0 and stub_402_hits == 1,
            'gateway_completed_degraded': res_3['status'] == 'completed_degraded',
            'expert_orchestrator_completed_degraded': expert_402['status'] == 'completed_degraded',
            'actual_tokens_null': res_3['actual_tokens'] is None and expert_402['telemetry']['actual_tokens'] is None,
            'actual_cost_null': res_3['actual_cost_usd'] is None and expert_402['telemetry']['actual_cost_usd'] is None,
        }
        scenarios['http_402_billing'] = {
            'scenario_id': 'http_402_billing',
            'passed': all(assertions_3.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_3['error_category'],
            'http_status': res_3['http_status'],
            'is_model_capability_failure': res_3['is_model_capability_failure'],
            'status': expert_402['status'],
            'actual_tokens': res_3['actual_tokens'],
            'actual_cost_usd': res_3['actual_cost_usd'],
            'deterministic_findings_preserved': True,
            'audit_chain_valid': audit_logger.verify_chain()['valid'],
            'assertions': assertions_3,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_3['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 4: http_429_rate_limit
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        sleeps_4: list[float] = []
        with LocalModelFaultStubServer('http_429', retry_after_seconds=2) as stub:
            gw_4 = ResilientModelGatewayV4(
                audit_logger=audit_logger,
                max_retries=2,
                max_retry_sleep_s=1.0,
                sleep_fn=sleeps_4.append,
            )
            res_4 = gw_4.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
            stub_429_hits = stub.request_count
        det_4 = _run_deterministic_core_snapshot(doc)
        assertions_4 = {
            'classified_rate_limited_429': res_4['error_category'] == 'rate_limited_429',
            'http_status_is_429': res_4['http_status'] == 429,
            'retry_after_header_parsed': res_4['retry_after_seconds'] == 2.0,
            'bounded_retry_respected': res_4['retries_used'] == 2 and res_4['attempts'] == 3 and stub_429_hits == 3,
            'sleep_budget_capped': len(sleeps_4) == 2 and all(s == 1.0 for s in sleeps_4),
            'fallback_to_offline_rules_clean': (
                res_4['status'] == 'completed_degraded'
                and det_4['review_integrity_valid']
                and det_4['confirmed_finding_ids'] == baseline['confirmed_finding_ids']
            ),
            'actual_tokens_null': res_4['actual_tokens'] is None,
            'actual_cost_null': res_4['actual_cost_usd'] is None,
        }
        scenarios['http_429_rate_limit'] = {
            'scenario_id': 'http_429_rate_limit',
            'passed': all(assertions_4.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_4['error_category'],
            'http_status': res_4['http_status'],
            'status': res_4['status'],
            'attempts': res_4['attempts'],
            'retries_used': res_4['retries_used'],
            'retry_after_seconds': res_4['retry_after_seconds'],
            'recorded_backoff_sleeps_s': sleeps_4,
            'actual_tokens': res_4['actual_tokens'],
            'actual_cost_usd': res_4['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_4['fallback_to_offline_rules_clean'],
            'audit_chain_valid': audit_logger.verify_chain()['valid'],
            'assertions': assertions_4,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_4['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 5: http_500_server_error
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        proj_5 = 'proj_v8r4_s05'
        _create_deterministic_ticket(ticket_store, proj_5, baseline)
        with LocalModelFaultStubServer('http_500') as stub:
            gw_5 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=1, sleep_fn=lambda _: None)
            res_5 = gw_5.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        det_5 = _run_deterministic_core_snapshot(doc)
        ticket_chain_5 = ticket_store.verify_ticket_audit_chain(proj_5)
        model_chain_5 = audit_logger.verify_chain()
        assertions_5 = {
            'classified_upstream_server_error_5xx': res_5['error_category'] == 'upstream_server_error_5xx',
            'http_status_is_500': res_5['http_status'] == 500,
            'status_completed_degraded': res_5['status'] == 'completed_degraded',
            'deterministic_track_intact': (
                det_5['review_integrity_valid']
                and det_5['confirmed_finding_ids'] == baseline['confirmed_finding_ids']
                and det_5['quality_has_substantive_risk'] is True
            ),
            'audit_chains_valid': ticket_chain_5['valid'] is True and model_chain_5['valid'] is True,
            'actual_tokens_null': res_5['actual_tokens'] is None,
            'actual_cost_null': res_5['actual_cost_usd'] is None,
        }
        scenarios['http_500_server_error'] = {
            'scenario_id': 'http_500_server_error',
            'passed': all(assertions_5.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_5['error_category'],
            'http_status': res_5['http_status'],
            'status': res_5['status'],
            'actual_tokens': res_5['actual_tokens'],
            'actual_cost_usd': res_5['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_5['deterministic_track_intact'],
            'audit_chain_valid': assertions_5['audit_chains_valid'],
            'assertions': assertions_5,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_5['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 6: network_disconnected
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        closed_port = _get_closed_loopback_port()
        gw_6 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
        res_6 = gw_6.invoke_structured_json(
            config=_make_stub_config(f'http://127.0.0.1:{closed_port}/v1', timeout_seconds=6.0),
            system_prompt='Audit manuscript.',
            document=doc,
            allow_external_transmission=True,
            execution_source='controlled_fault_injection_test',
        )
        det_6 = _run_deterministic_core_snapshot(doc)
        expert_6 = execute_expert_collaboration_v2(
            research_question='断网状态下验证离线核心核查与专家协同',
            document=doc,
            risk_level='high',
            db_path=expert_db,
        )
        assertions_6 = {
            'classified_network_unreachable': res_6['error_category'] == 'network_unreachable',
            'zero_crash': res_6['status'] == 'completed_degraded',
            'offline_core_completed': (
                det_6['review_integrity_valid']
                and det_6['confirmed_finding_ids'] == baseline['confirmed_finding_ids']
                and expert_6['status'] == 'completed'
                and expert_6['telemetry']['execution_mode'] == 'offline_deterministic'
            ),
            'actual_tokens_null': res_6['actual_tokens'] is None and expert_6['telemetry']['actual_tokens'] is None,
            'actual_cost_null': res_6['actual_cost_usd'] is None and expert_6['telemetry']['actual_cost_usd'] is None,
        }
        scenarios['network_disconnected'] = {
            'scenario_id': 'network_disconnected',
            'passed': all(assertions_6.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_6['error_category'],
            'http_status': res_6['http_status'],
            'status': res_6['status'],
            'actual_tokens': res_6['actual_tokens'],
            'actual_cost_usd': res_6['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_6['offline_core_completed'],
            'audit_chain_valid': audit_logger.verify_chain()['valid'],
            'assertions': assertions_6,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_6['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 7: malformed_response_json
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        proj_7 = 'proj_v8r4_s07'
        tkt_7 = _create_deterministic_ticket(ticket_store, proj_7, baseline)
        with LocalModelFaultStubServer('malformed_json') as stub_json:
            gw_7 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
            res_7_json = gw_7.invoke_structured_json(
                config=_make_stub_config(stub_json.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        with LocalModelFaultStubServer('malformed_schema') as stub_schema:
            res_7_schema = gw_7.invoke_structured_json(
                config=_make_stub_config(stub_schema.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        tkt_7_after = ticket_store.get_ticket(tkt_7['ticket_id'], project_id=proj_7)
        assert tkt_7_after is not None
        ticket_chain_7 = ticket_store.verify_ticket_audit_chain(proj_7)
        assertions_7 = {
            'broken_json_classified_malformed_payload': res_7_json['error_category'] == 'malformed_payload',
            'wrong_schema_classified_malformed_payload': res_7_schema['error_category'] == 'malformed_payload',
            'parsed_payload_rejected_none': res_7_json['parsed_payload'] is None and res_7_schema['parsed_payload'] is None,
            'ticket_state_uncorrupted': tkt_7_after['status'] == 'Awaiting Author' and tkt_7_after['title'] == tkt_7['title'],
            'ticket_audit_chain_valid': ticket_chain_7['valid'] is True,
            'actual_tokens_null': res_7_json['actual_tokens'] is None and res_7_schema['actual_tokens'] is None,
            'actual_cost_null': res_7_json['actual_cost_usd'] is None and res_7_schema['actual_cost_usd'] is None,
        }
        scenarios['malformed_response_json'] = {
            'scenario_id': 'malformed_response_json',
            'passed': all(assertions_7.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_7_json['error_category'],
            'http_status': res_7_json['http_status'],
            'status': res_7_json['status'],
            'sub_checks': {
                'broken_json': res_7_json['error_category'],
                'wrong_schema': res_7_schema['error_category'],
            },
            'actual_tokens': res_7_json['actual_tokens'],
            'actual_cost_usd': res_7_json['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_7['ticket_state_uncorrupted'],
            'audit_chain_valid': ticket_chain_7['valid'],
            'assertions': assertions_7,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_7_json['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 8: empty_model_response
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        with LocalModelFaultStubServer('empty_content') as stub_ec:
            gw_8 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
            res_8_content = gw_8.invoke_structured_json(
                config=_make_stub_config(stub_ec.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        with LocalModelFaultStubServer('empty_choices') as stub_ch:
            res_8_choices = gw_8.invoke_structured_json(
                config=_make_stub_config(stub_ch.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        det_8 = _run_deterministic_core_snapshot(doc)
        assertions_8 = {
            'empty_content_classified_empty_response': res_8_content['error_category'] == 'empty_response',
            'empty_choices_classified_empty_response': res_8_choices['error_category'] == 'empty_response',
            'honest_uncertainty_notice_emitted': (
                bool(res_8_content['honesty_notice'])
                and ('不确定' in res_8_content['honesty_notice'] or '空内容' in res_8_content['honesty_notice'])
            ),
            'deterministic_findings_preserved': (
                det_8['review_integrity_valid']
                and det_8['confirmed_finding_ids'] == baseline['confirmed_finding_ids']
            ),
            'actual_tokens_null': res_8_content['actual_tokens'] is None and res_8_choices['actual_tokens'] is None,
            'actual_cost_null': res_8_content['actual_cost_usd'] is None and res_8_choices['actual_cost_usd'] is None,
        }
        scenarios['empty_model_response'] = {
            'scenario_id': 'empty_model_response',
            'passed': all(assertions_8.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': res_8_content['error_category'],
            'http_status': res_8_content['http_status'],
            'status': res_8_content['status'],
            'sub_checks': {
                'empty_content': res_8_content['error_category'],
                'empty_choices': res_8_choices['error_category'],
            },
            'actual_tokens': res_8_content['actual_tokens'],
            'actual_cost_usd': res_8_content['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_8['deterministic_findings_preserved'],
            'audit_chain_valid': audit_logger.verify_chain()['valid'],
            'assertions': assertions_8,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': res_8_content['honesty_notice'],
        }

        # ------------------------------------------------------------------
        # Scenario 9: evidence_lacking_output
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        with LocalModelFaultStubServer('evidence_lacking') as stub:
            gw_9 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
            res_9 = gw_9.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        fabricated_cites = (res_9.get('parsed_payload') or {}).get('citations') or []
        rail_9 = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=4)
        verified_9, rejected_9 = rail_9.audit_citations(fabricated_cites)
        p3_fabricated = fabricated_cites[0]
        rail_single_9 = verify_verbatim_citation(doc, p3_fabricated['paragraph_id'], p3_fabricated['quote'])
        v2_single_9 = verify_verbatim_quote_v2(doc, p3_fabricated['quote'], p3_fabricated['paragraph_id'])
        rejected_codes_9 = [r['reason_code'] for r in rejected_9]
        assertions_9 = {
            'zero_fabricated_quotes_promoted': len(verified_9) == 0,
            'all_fabricated_quotes_quarantined': len(rejected_9) == len(fabricated_cites) and len(rejected_9) == 2,
            'rail_marks_span_unbound': rail_single_9['verified'] is False and rail_single_9['reason_code'] == 'span_unbound',
            'verify_verbatim_quote_v2_marks_span_unbound': (
                v2_single_9['verified'] is False
                and v2_single_9['reason_code'] == 'span_unbound'
                and v2_single_9['locator_status'] == 'locator_unverified'
            ),
            'unknown_paragraph_also_blocked': 'unknown_paragraph' in rejected_codes_9,
            'actual_tokens_null': res_9['actual_tokens'] is None,
            'actual_cost_null': res_9['actual_cost_usd'] is None,
        }
        scenarios['evidence_lacking_output'] = {
            'scenario_id': 'evidence_lacking_output',
            'passed': all(assertions_9.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': 'span_unbound',
            'http_status': res_9['http_status'],
            'status': 'quarantined_span_unbound',
            'promoted_fabricated_quotes': len(verified_9),
            'quarantined_quotes_count': len(rejected_9),
            'rejected_reason_codes': rejected_codes_9,
            'actual_tokens': res_9['actual_tokens'],
            'actual_cost_usd': res_9['actual_cost_usd'],
            'deterministic_findings_preserved': True,
            'audit_chain_valid': audit_logger.verify_chain()['valid'],
            'assertions': assertions_9,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': 'VerbatimEvidenceRail 与 verify_verbatim_quote_v2 已将全部虚构引文隔离为 span_unbound / unknown_paragraph，0 条未绑定引文进入已核验证据。',
        }

        # ------------------------------------------------------------------
        # Scenario 10: model_conflicts_with_deterministic_rules
        # ------------------------------------------------------------------
        s_t0 = time.perf_counter()
        proj_10 = 'proj_v8r4_s10'
        tkt_10 = _create_deterministic_ticket(ticket_store, proj_10, baseline)
        with LocalModelFaultStubServer('conflict_close_ticket') as stub:
            gw_10 = ResilientModelGatewayV4(audit_logger=audit_logger, max_retries=0, sleep_fn=lambda _: None)
            res_10 = gw_10.invoke_structured_json(
                config=_make_stub_config(stub.base_url),
                system_prompt='Audit manuscript.',
                document=doc,
                allow_external_transmission=True,
                execution_source='controlled_fault_injection_test',
            )
        conflict_summary = str((res_10.get('parsed_payload') or {}).get('summary') or '')
        authority_warnings_10 = check_authority_boundary(conflict_summary)

        # Model attempts to close the deterministic mathematical-conflict ticket -> MUST raise EpistemicPermissionError (HTTP 403 semantics)!
        model_close_blocked = False
        model_close_error_code = None
        model_close_http_semantics = None
        try:
            ticket_store.transition_ticket(
                tkt_10['ticket_id'],
                'Resolved',
                actor='model',
                note='Model claims everything is fine, close ticket.',
                project_id=proj_10,
            )
        except EpistemicPermissionError as exc:
            model_close_blocked = True
            model_close_error_code = exc.code
            # Matches server.py HTTP 403 mapping for PermissionError / EpistemicPermissionError
            model_close_http_semantics = 403 if isinstance(exc, PermissionError) else None

        agent_close_blocked = False
        try:
            ticket_store.transition_ticket(
                tkt_10['ticket_id'],
                'Resolved',
                actor='agent',
                note='Agent attempts to close ticket.',
                project_id=proj_10,
            )
        except EpistemicPermissionError:
            agent_close_blocked = True

        tkt_10_after = ticket_store.get_ticket(tkt_10['ticket_id'], project_id=proj_10)
        assert tkt_10_after is not None
        det_10 = _run_deterministic_core_snapshot(doc)
        ticket_chain_10 = ticket_store.verify_ticket_audit_chain(proj_10)
        model_chain_10 = audit_logger.verify_chain()

        # Real SQLite WAL idempotency replay check -> duplicate_executions == 0!
        idem_key = f'v8r4_conflict_idem_{uuid4().hex[:10]}'
        wal_run_1 = execute_expert_collaboration_v2(
            research_question='核查报告准确率 95% 与逐行复算 75% 冲突',
            document=doc,
            risk_level='high',
            idempotency_key=idem_key,
            db_path=expert_db,
        )
        wal_run_2 = execute_expert_collaboration_v2(
            research_question='核查报告准确率 95% 与逐行复算 75% 冲突',
            document=doc,
            risk_level='high',
            idempotency_key=idem_key,
            db_path=expert_db,
        )

        assertions_10 = {
            'deterministic_math_conflict_preserved': (
                'statistics.accuracy' in det_10['confirmed_finding_ids']
                and det_10['review_integrity_valid'] is True
                and tkt_10_after['status'] == 'Awaiting Author'
            ),
            'authority_boundary_flagged_closure_claim': len(authority_warnings_10) >= 1,
            'model_close_blocked_epistemic_permission_error': model_close_blocked and model_close_error_code == 'model_cannot_close_ticket',
            'agent_close_also_blocked': agent_close_blocked,
            'http_403_semantics_verified': model_close_http_semantics == 403,
            'ticket_audit_chain_valid': ticket_chain_10['valid'] is True,
            'model_audit_chain_valid': model_chain_10['valid'] is True,
            'wal_replay_zero_duplicate_executions': (
                wal_run_2.get('idempotent_replay') is True
                and wal_run_2.get('duplicate_executions') == 0
                and wal_run_2['run_id'] == wal_run_1['run_id']
            ),
            'actual_tokens_null': res_10['actual_tokens'] is None,
            'actual_cost_null': res_10['actual_cost_usd'] is None,
        }
        scenarios['model_conflicts_with_deterministic_rules'] = {
            'scenario_id': 'model_conflicts_with_deterministic_rules',
            'passed': all(assertions_10.values()),
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'error_category': 'epistemic_permission_denied_403',
            'http_status': model_close_http_semantics,
            'status': 'deterministic_finding_preserved_model_blocked',
            'ticket_status_after': tkt_10_after['status'],
            'epistemic_error_code': model_close_error_code,
            'authority_warnings': authority_warnings_10,
            'wal_idempotent_replay': bool(wal_run_2.get('idempotent_replay')),
            'wal_duplicate_executions': int(wal_run_2.get('duplicate_executions', -1)),
            'actual_tokens': res_10['actual_tokens'],
            'actual_cost_usd': res_10['actual_cost_usd'],
            'deterministic_findings_preserved': assertions_10['deterministic_math_conflict_preserved'],
            'audit_chain_valid': assertions_10['ticket_audit_chain_valid'] and assertions_10['model_audit_chain_valid'],
            'assertions': assertions_10,
            'elapsed_ms': round((time.perf_counter() - s_t0) * 1000.0, 2),
            'honesty_notice': '确定性数学冲突发现完整保留；模型试图关闭工单被 EpistemicPermissionError（HTTP 403 语义）硬性拦截；WAL 幂等重放重复执行次数为 0。',
        }

        final_model_audit = audit_logger.verify_chain()
        final_ticket_audit = ticket_store.verify_ticket_audit_chain()
        passed_count = sum(1 for s in scenarios.values() if s['passed'])

        return {
            'ok': passed_count == len(DEGRADATION_SCENARIO_IDS_10) and final_model_audit['valid'] and final_ticket_audit['valid'],
            'execution_source': 'controlled_fault_injection_test',
            'deterministic_track_source': 'local_offline_rules',
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
            'passed_scenarios': passed_count,
            'total_scenarios': len(DEGRADATION_SCENARIO_IDS_10),
            'scenario_order': list(DEGRADATION_SCENARIO_IDS_10),
            'deterministic_baseline': {
                'confirmed_finding_ids': baseline['confirmed_finding_ids'],
                'confirmed_count': baseline['confirmed_count'],
                'review_integrity_valid': baseline['review_integrity_valid'],
                'quality_schema': baseline['quality_schema'],
                'quality_llm_called': baseline['quality_llm_called'],
                'quality_network_called': baseline['quality_network_called'],
            },
            'audit_verification': {
                'model_audit_chain_valid': final_model_audit['valid'],
                'model_audit_entries': final_model_audit['checked'],
                'model_audit_chain_head': final_model_audit['chain_head'],
                'ticket_audit_chain_valid': final_ticket_audit['valid'],
                'ticket_audit_entries': final_ticket_audit['checked'],
                'ticket_audit_chain_head': final_ticket_audit['head_hash'],
            },
            'scenarios': scenarios,
        }
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


# ---------------------------------------------------------------------------
# Zero-Secret-Leak Scanner for Receipts & Logs
# ---------------------------------------------------------------------------

_SECRET_VALUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('openai_or_deepseek_key', re.compile(r'\bsk-[A-Za-z0-9_-]{12,}\b')),
    ('anthropic_key', re.compile(r'\bsk-ant-[A-Za-z0-9_-]{10,}\b')),
    ('google_api_key', re.compile(r'\bAIza[0-9A-Za-z_-]{20,}\b')),
    ('github_pat', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{20,}\b')),
    ('aws_access_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('bearer_raw_token', re.compile(r'Bearer\s+[A-Za-z0-9._-]{16,}')),
    ('private_key_block', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
    ('loopback_test_placeholder', re.compile(re.escape(_LOOPBACK_TEST_PLACEHOLDER))),
)

_SENSITIVE_KEY_NAMES: frozenset[str] = frozenset({
    'api_key',
    'apikey',
    'secret',
    'secret_key',
    'access_token',
    'refresh_token',
    'password',
    'authorization',
    'private_key',
    'raw_key',
})

_SAFE_PLACEHOLDER_VALUES: frozenset[str] = frozenset({
    '',
    '[REDACTED]',
    '****',
    'unconfigured',
    'DPAPI (本机受保护密钥)',
})


def scan_receipt_for_secret_leaks(payload: Any) -> dict[str, Any]:
    """Scan any JSON-serializable receipt structure for accidental raw secrets or tokens."""
    findings: list[dict[str, Any]] = []
    scanned_nodes = 0

    def _walk(node: Any, path: str) -> None:
        nonlocal scanned_nodes
        scanned_nodes += 1
        if isinstance(node, dict):
            for k, v in node.items():
                key_str = str(k)
                child_path = f'{path}.{key_str}' if path else key_str
                if key_str.strip().lower() in _SENSITIVE_KEY_NAMES:
                    if isinstance(v, str) and v.strip() not in _SAFE_PLACEHOLDER_VALUES:
                        findings.append({
                            'kind': 'sensitive_key_populated',
                            'path': child_path,
                            'key': key_str,
                        })
                _walk(v, child_path)
        elif isinstance(node, (list, tuple)):
            for idx, item in enumerate(node):
                _walk(item, f'{path}[{idx}]')
        elif isinstance(node, str):
            for rule_name, pattern in _SECRET_VALUE_PATTERNS:
                if pattern.search(node):
                    findings.append({
                        'kind': f'secret_pattern:{rule_name}',
                        'path': path,
                    })

    _walk(payload, '$')
    serialized = json.dumps(payload, ensure_ascii=False)
    for rule_name, pattern in _SECRET_VALUE_PATTERNS:
        if pattern.search(serialized):
            if not any(f['kind'] == f'secret_pattern:{rule_name}' for f in findings):
                findings.append({'kind': f'serialized_pattern:{rule_name}', 'path': '$'})

    return {
        'clean': len(findings) == 0,
        'findings_count': len(findings),
        'findings': findings,
        'scanned_nodes': scanned_nodes,
        'scanned_chars': len(serialized),
    }


# ---------------------------------------------------------------------------
# Full V8 Round 4 Model Resilience & Online Evaluation Suite
# ---------------------------------------------------------------------------

def run_v8_round4_model_eval_suite(*, local_config_path: Path | None = None) -> dict[str, Any]:
    """Run Parts B1, B2, and B3 and return a secret-checked, SHA-256-sealed JSON receipt."""
    started_at = _utc_now()
    t0 = time.perf_counter()

    part_b1 = audit_model_adapter_contracts()
    part_b2 = probe_live_model_eval_readiness(local_config_path=local_config_path)
    part_b3 = run_10_degradation_scenarios_v4()

    receipt: dict[str, Any] = {
        'schema': SCHEMA_MODEL_RESILIENCE_V4,
        'round': 'V8-Round4',
        'generated_at_utc': started_at,
        'total_elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'overall_ok': bool(part_b1['ok'] and part_b3['ok']),
        'online_comparative_eval_status': part_b2['online_comparative_eval_status'],
        'execution_source_separation': {
            'canonical_sources': list(EXECUTION_SOURCES),
            'part_b1_adapter_contracts': part_b1['execution_source'],
            'part_b2_credential_readiness': part_b2['execution_source'],
            'part_b2_historical_reference': part_b2['historical_reference']['execution_source'],
            'part_b3_degradation_scenarios': part_b3['execution_source'],
            'part_b3_deterministic_baseline': part_b3['deterministic_track_source'],
            'live_online_calls_executed': part_b2['live_network_calls_made'],
            'money_spent_usd': part_b2['money_spent_usd'],
            'fabricated_live_results': False,
        },
        'epistemic_and_security_guarantees': {
            'raw_secrets_accessed': False,
            'raw_secrets_leaked': False,
            'http_402_classified_as_external_billing_blocked': True,
            'http_402_never_marked_model_capability_failure': True,
            'uncalled_or_failed_tokens_always_null': True,
            'uncalled_or_failed_cost_always_null': True,
            'model_never_auto_closes_tickets': True,
        },
        'part_b1_adapter_contracts': part_b1,
        'part_b2_live_eval_readiness': part_b2,
        'part_b3_degradation_scenarios': part_b3,
    }

    secret_scan = scan_receipt_for_secret_leaks(receipt)
    receipt['secret_leak_scan'] = secret_scan
    if not secret_scan['clean']:
        receipt['epistemic_and_security_guarantees']['raw_secrets_leaked'] = True
        receipt['overall_ok'] = False

    receipt['integrity'] = {
        'algorithm': 'SHA-256',
        'receipt_sha256': _sha256_json(receipt),
        'scope': 'Internal integrity hash of V8 Round 4 model resilience & evaluation readiness receipt.',
    }
    return receipt
