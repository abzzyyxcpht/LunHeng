# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V7 Unified Multi-Model Adapter, Privacy Consent Gate & Real Benchmark Evaluation Engine.

Provides:
  1. Unified Multi-Model Adapter wrapping `prototype.llm_bridge` (`openjiuwen.core.foundation.llm`)
     and `prototype.key_store` without EVER reading, logging, persisting, or returning raw API keys.
  2. Multi-profile evaluation registry covering:
       - Local DPAPI-configured provider profiles (MiniMax `MiniMax-M3.1-Flash-Preview`
         via `anthropic` protocol: `minimax_flash_single_low`, `minimax_flash_single_medium`,
         `minimax_flash_workswarm_multi`).
       - Standardized multi-provider adapters (`deepseek_chat`, `qwen_plus`, `claude_sonnet`,
         `modelarts_deepseek`), cleanly returning `status='unconfigured_needs_api_key'` when
         no key is configured — NEVER fabricating online results!
  3. Mandatory Privacy Consent Gate (`allow_external_transmission: bool = False` by default)
     and PII/affiliation redaction (`redact_sensitive: bool = True`) before external LLM calls.
  4. Statistical rigor across multi-repeat runs (`repeats >= 1`, default 3): Student-t &
     bootstrap CI95, mean, std, p50/p95 latency, measured prompt/completion tokens,
     published-rate estimated cost (marked explicitly as estimate or `None`), failed requests
     & error taxonomy.
  5. Structured `model_capability_profile` comparing offline baselines (`pure_rules_v5`,
     `v5_consistency_stack`, `v6_evidence_intel`, `v7_agent_planner`) against executed live
     online profiles (`single_agent` vs `workswarm_multi_agent`), with explicit sample-size
     and statistical-limitation disclosures.
  6. Additive SQLite WAL persistence table `v7_model_eval_runs` in `v6_benchmarks.sqlite3`
     explicitly tagging `execution_mode`.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import re
import sqlite3
import statistics
import time
from typing import Any
from uuid import uuid4

from prototype.key_store import KeyStoreError, get_api_key, key_is_configured, key_mask_hint
from prototype.llm_bridge import (
    ModelError,
    detailed_model_status,
    invoke_via_openjiuwen,
    normalize_model_config,
)
from prototype.v6_benchmark_suite import (
    DEFAULT_BENCHMARK_DB_PATH,
    FROZEN_CASES_PATH,
    MODE_CATALOG,
    _audit_rail_probe,
    _grade_case_outcome,
    _resolve_case_document,
    load_frozen_cases,
    run_v6_benchmark,
)

SCHEMA = 'lunheng.multi-model-eval.v7'

OFFLINE_BASELINE_MODES: tuple[str, ...] = (
    'pure_rules_v5',
    'v5_consistency_stack',
    'v6_evidence_intel',
    'v7_agent_planner',
)

# Two-tailed Student-t critical values for 95% confidence interval (alpha = 0.05, df = n - 1).
_T_CRIT_95: dict[int, float] = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    25: 2.060, 30: 2.042,
}

# Published API list-price estimates (USD per 1M tokens). Explicitly flagged as `estimated`
# whenever used; models absent from this table yield `estimated_cost_usd = None`.
PUBLISHED_RATE_TABLE_USD_PER_1M: dict[str, dict[str, Any]] = {
    'deepseek-chat': {
        'input_per_1m': 0.27,
        'output_per_1m': 1.10,
        'source_note': 'DeepSeek published standard cache-miss rate estimate (USD / 1M tokens)',
    },
    'deepseek-v3': {
        'input_per_1m': 0.27,
        'output_per_1m': 1.10,
        'source_note': 'DeepSeek-V3 reference rate estimate (ModelArts billing may vary by region/tier)',
    },
    'qwen-plus': {
        'input_per_1m': 0.40,
        'output_per_1m': 1.20,
        'source_note': 'DashScope Qwen-Plus published list-price estimate (USD / 1M tokens)',
    },
    'claude-3-7-sonnet-latest': {
        'input_per_1m': 3.00,
        'output_per_1m': 15.00,
        'source_note': 'Anthropic Claude 3.7 Sonnet published list-price estimate (USD / 1M tokens)',
    },
    # Preview models without finalized public pricing intentionally map to None (`estimated_cost_usd = None`).
    'MiniMax-M3.1-Flash-Preview': {
        'input_per_1m': None,
        'output_per_1m': None,
        'source_note': 'Preview 模型暂无稳定公开定价表，费用诚实置为 null（绝不估算虚构单价）',
    },
}

MODEL_EVAL_PROFILES: dict[str, dict[str, Any]] = {
    'minimax_flash_single_low': {
        'profile_id': 'minimax_flash_single_low',
        'label': 'MiniMax M3.1 Flash · Single Agent (Low Effort)',
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'effort': 'low',
        'max_tokens': 2048,
        'timeout_seconds': 60,
        'architecture': 'single_agent',
        'credential_source': 'local_dpapi_or_env',
        'env_var': 'LUNHENG_API_KEY',
    },
    'minimax_flash_single_medium': {
        'profile_id': 'minimax_flash_single_medium',
        'label': 'MiniMax M3.1 Flash · Single Agent (Medium Effort)',
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'single_agent',
        'credential_source': 'local_dpapi_or_env',
        'env_var': 'LUNHENG_API_KEY',
    },
    'minimax_flash_workswarm_multi': {
        'profile_id': 'minimax_flash_workswarm_multi',
        'label': 'MiniMax M3.1 Flash · WorkSwarm Multi-Agent + VerbatimRail',
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'workswarm_multi_agent',
        'credential_source': 'local_dpapi_or_env',
        'env_var': 'LUNHENG_API_KEY',
    },
    'deepseek_chat': {
        'profile_id': 'deepseek_chat',
        'label': 'DeepSeek Chat · Single Agent (OpenAI Protocol)',
        'provider': 'DeepSeek',
        'protocol': 'openai',
        'base_url': 'https://api.deepseek.com/v1',
        'model': 'deepseek-chat',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'single_agent',
        'credential_source': 'provider_env',
        'env_var': 'DEEPSEEK_API_KEY',
    },
    'qwen_plus': {
        'profile_id': 'qwen_plus',
        'label': 'DashScope Qwen-Plus · Single Agent (OpenAI Protocol)',
        'provider': 'DashScope',
        'protocol': 'openai',
        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'model': 'qwen-plus',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'single_agent',
        'credential_source': 'provider_env',
        'env_var': 'DASHSCOPE_API_KEY',
    },
    'claude_sonnet': {
        'profile_id': 'claude_sonnet',
        'label': 'Anthropic Claude Sonnet · Single Agent (Anthropic Protocol)',
        'provider': 'Anthropic',
        'protocol': 'anthropic',
        'base_url': 'https://api.anthropic.com',
        'model': 'claude-3-7-sonnet-latest',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'single_agent',
        'credential_source': 'provider_env',
        'env_var': 'ANTHROPIC_API_KEY',
    },
    'modelarts_deepseek': {
        'profile_id': 'modelarts_deepseek',
        'label': 'Huawei Cloud ModelArts MaaS DeepSeek-V3 · Single Agent',
        'provider': 'ModelArts',
        'protocol': 'openai',
        'base_url': 'https://api.modelarts-maas.com/v1',
        'model': 'deepseek-v3',
        'effort': 'medium',
        'max_tokens': 4096,
        'timeout_seconds': 90,
        'architecture': 'single_agent',
        'credential_source': 'provider_env',
        'env_var': 'MODELARTS_API_KEY',
    },
}


class PrivacyConsentError(PermissionError):
    """Raised when external LLM transmission is attempted without explicit consent."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Sensitive Information Redaction Before External LLM Transmission
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')
_ORCID_RE = re.compile(r'\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b')
_PHONE_RE = re.compile(r'(?<!\d)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3,4}[-.\s]?\d{4}(?!\d)')
_AUTHOR_LINE_RE = re.compile(
    r'((?:Corresponding\s+author|Correspondence\s+to|Authors?|Submitted\s+by|Affiliation|Institute|'
    r'通讯作者|作者单位|作者|所属机构)\s*[:：]\s*)([^\n;；]{2,120})',
    re.I,
)
_INSTITUTION_RE = re.compile(
    r'\b(?:University\s+of\s+[A-Z][A-Za-z&\-\s]{1,40}|[A-Z][A-Za-z\-]{2,30}\s+(?:University|Hospital|Medical\s+Center|Institute\s+of\s+Technology))\b|'
    r'[\u4e00-\u9fff]{2,12}(?:大学|附属医院|人民医院|医学院|研究院|研究所)',
)


def _redact_text(text: str, counts: dict[str, int]) -> str:
    if not isinstance(text, str) or not text:
        return text
    out = text

    def _sub_count(pattern: re.Pattern[str], repl: Any, key: str, s: str) -> str:
        new_s, n = pattern.subn(repl, s)
        if n:
            counts[key] = counts.get(key, 0) + n
        return new_s

    out = _sub_count(_EMAIL_RE, '[REDACTED_EMAIL]', 'emails', out)
    out = _sub_count(_ORCID_RE, '[REDACTED_ORCID]', 'orcids', out)
    out = _sub_count(_PHONE_RE, '[REDACTED_PHONE]', 'phones', out)
    out = _sub_count(_AUTHOR_LINE_RE, r'\1[REDACTED_AUTHOR_OR_AFFILIATION]', 'author_lines', out)
    out = _sub_count(_INSTITUTION_RE, '[REDACTED_INSTITUTION]', 'institutions', out)
    return out


def redact_document_for_external_llm(doc: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    """Return a deep-copied manuscript with emails, author lines, ORCIDs & institutions masked.

    Preserves paragraph IDs, numeric claims, tables, and experiment structure so benchmark
    grounding remains faithful while protecting sensitive author/institution metadata.
    """
    counts: dict[str, int] = {
        'emails': 0,
        'orcids': 0,
        'phones': 0,
        'author_lines': 0,
        'institutions': 0,
        'sites': 0,
    }
    redacted = copy.deepcopy(doc) if isinstance(doc, dict) else {}
    ms = redacted.get('manuscript')
    if isinstance(ms, dict):
        if isinstance(ms.get('title'), str):
            ms['title'] = _redact_text(ms['title'], counts)
        if isinstance(ms.get('authors'), (str, list)):
            ms['authors'] = '[REDACTED_AUTHORS]'
            counts['author_lines'] += 1
        for para in ms.get('paragraphs') or []:
            if isinstance(para, dict) and isinstance(para.get('text'), str):
                para['text'] = _redact_text(para['text'], counts)
    exp = redacted.get('experiment')
    if isinstance(exp, dict) and isinstance(exp.get('sites'), list):
        new_sites: list[str] = []
        for idx, site in enumerate(exp['sites'], 1):
            s_str = str(site or '')
            # Mask explicit hospital/university site identifiers while preserving single/multi-site count
            if _INSTITUTION_RE.search(s_str) or '@' in s_str:
                new_sites.append(f'Site-{idx}')
                counts['sites'] += 1
            else:
                new_sites.append(s_str)
        exp['sites'] = new_sites
    return redacted, counts


# ---------------------------------------------------------------------------
# Credential Discovery (Strictly Never Returns/Logs Raw Secrets in Status APIs)
# ---------------------------------------------------------------------------
def _profile_is_configured(profile: dict[str, Any]) -> tuple[bool, str]:
    """Check whether credentials exist for a profile WITHOUT decrypting DPAPI or leaking secrets."""
    cred_src = profile.get('credential_source', 'provider_env')
    env_var = str(profile.get('env_var') or '').strip()
    if env_var and os.environ.get(env_var, '').strip():
        return True, f'env:{env_var}'
    if cred_src == 'local_dpapi_or_env':
        try:
            local_status = detailed_model_status()
            if local_status.get('configured'):
                return True, str(local_status.get('key_mask') or 'DPAPI (本机受保护密钥)')
        except Exception:
            if key_is_configured():
                return True, str(key_mask_hint() or 'DPAPI (本机受保护密钥)')
    else:
        # Also allow matching if local DPAPI/default config is explicitly pointing to this provider
        try:
            local_status = detailed_model_status()
            if (
                local_status.get('configured')
                and str(local_status.get('provider') or '').strip().lower() == str(profile['provider']).strip().lower()
            ):
                return True, str(local_status.get('key_mask') or 'DPAPI (本机受保护密钥)')
        except Exception:
            pass
    return False, 'unconfigured'


def _resolve_profile_key_private(profile: dict[str, Any]) -> str | None:
    """Internal-only credential lookup used right before SDK invoke. Never log or return."""
    env_var = str(profile.get('env_var') or '').strip()
    if env_var:
        val = os.environ.get(env_var, '').strip()
        if val:
            return val
    if profile.get('credential_source') == 'local_dpapi_or_env':
        try:
            return get_api_key()
        except KeyStoreError:
            return None
    try:
        local_status = detailed_model_status()
        if (
            local_status.get('configured')
            and str(local_status.get('provider') or '').strip().lower() == str(profile['provider']).strip().lower()
        ):
            return get_api_key()
    except Exception:
        return None
    return None


def list_model_profiles() -> list[dict[str, Any]]:
    """Return public metadata & readiness status for all standardized V7 model profiles."""
    out: list[dict[str, Any]] = []
    for pid, spec in MODEL_EVAL_PROFILES.items():
        configured, source_hint = _profile_is_configured(spec)
        rate = PUBLISHED_RATE_TABLE_USD_PER_1M.get(spec['model'])
        out.append({
            'profile_id': pid,
            'label': spec['label'],
            'provider': spec['provider'],
            'protocol': spec['protocol'],
            'base_url': spec['base_url'],
            'model': spec['model'],
            'effort': spec['effort'],
            'max_tokens': spec['max_tokens'],
            'architecture': spec['architecture'],
            'configured': configured,
            'status': 'ready' if configured else 'unconfigured_needs_api_key',
            'credential_hint': source_hint,
            'env_var': spec['env_var'],
            'rate_card': copy.deepcopy(rate) if rate else None,
        })
    return out


def estimate_cost_usd(
    model_name: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> tuple[float | None, bool, str]:
    """Compute estimated USD cost from published rate card, or None if pricing is unknown."""
    if prompt_tokens is None or completion_tokens is None:
        return None, False, '未返回可计量 Token 数，费用置为 null'
    rate = PUBLISHED_RATE_TABLE_USD_PER_1M.get(str(model_name or '').strip())
    if not rate or rate.get('input_per_1m') is None or rate.get('output_per_1m') is None:
        note = (rate or {}).get('source_note') or '该模型不在已登记公开定价表中，费用诚实置为 null'
        return None, True, note
    cost = (
        (float(prompt_tokens) / 1_000_000.0) * float(rate['input_per_1m'])
        + (float(completion_tokens) / 1_000_000.0) * float(rate['output_per_1m'])
    )
    return round(cost, 6), True, str(rate['source_note'])


# ---------------------------------------------------------------------------
# Statistical Rigor Helpers (Mean, Std, Student-t CI95, Bootstrap CI95, P50/P95)
# ---------------------------------------------------------------------------
def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 0.0
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    if df < 25:
        return _T_CRIT_95[20]
    if df < 30:
        return _T_CRIT_95[25]
    if df == 30:
        return _T_CRIT_95[30]
    return 1.96


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    idx = (len(ordered) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 4)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo), 4)


def compute_statistical_summary(
    values: list[float],
    *,
    seed: int = 20260701,
    bootstrap_samples: int = 250,
    clamp_unit_interval: bool = False,
) -> dict[str, Any]:
    """Compute exact sample mean, stdev, Student-t CI95, bootstrap CI95, p50, and p95."""
    clean = [float(v) for v in values if v is not None]
    n = len(clean)
    if n == 0:
        return {
            'n': 0,
            'mean': 0.0,
            'std': 0.0,
            'ci95': None,
            'bootstrap_ci95': None,
            'min': 0.0,
            'max': 0.0,
            'p50': 0.0,
            'p95': 0.0,
        }
    mean_v = sum(clean) / n
    if n == 1:
        val = round(mean_v, 4)
        return {
            'n': 1,
            'mean': val,
            'std': 0.0,
            'ci95': None,
            'bootstrap_ci95': None,
            'min': val,
            'max': val,
            'p50': val,
            'p95': val,
        }
    std_v = statistics.stdev(clean)
    half_width = _t_critical_95(n - 1) * (std_v / math.sqrt(n))
    lo = mean_v - half_width
    hi = mean_v + half_width
    if clamp_unit_interval:
        lo = max(0.0, lo)
        hi = min(1.0, hi)

    rng = random.Random(seed)
    boot_means = sorted(
        sum(clean[rng.randrange(n)] for _ in range(n)) / n
        for _ in range(bootstrap_samples)
    )
    b_lo = boot_means[max(0, int(0.025 * bootstrap_samples))]
    b_hi = boot_means[min(bootstrap_samples - 1, int(0.975 * bootstrap_samples))]
    if clamp_unit_interval:
        b_lo = max(0.0, b_lo)
        b_hi = min(1.0, b_hi)

    return {
        'n': n,
        'mean': round(mean_v, 4),
        'std': round(std_v, 4),
        'ci95': [round(lo, 4), round(hi, 4)],
        'bootstrap_ci95': [round(b_lo, 4), round(b_hi, 4)],
        'min': round(min(clean), 4),
        'max': round(max(clean), 4),
        'p50': _percentile(clean, 0.50),
        'p95': _percentile(clean, 0.95),
    }


# ---------------------------------------------------------------------------
# Grounded Live Online LLM Case Evaluator (Single-Agent & WorkSwarm Multi-Agent)
# ---------------------------------------------------------------------------
_SINGLE_AGENT_SYSTEM_PROMPT = (
    'You are LunHeng (论衡), a strict pre-submission scientific manuscript auditor. '
    'Analyze the supplied manuscript JSON (and optional previous_document / rebuttal_text / rail_probe). '
    'NEVER invent paragraph IDs or fabricate quotes: every quote MUST be an exact verbatim substring '
    'from the manuscript. If evidence is missing (e.g. empty experiment rows or unbacked causal claims), '
    'label as insufficient_evidence ("证据不足，暂不能确认") rather than confirmed misconduct. '
    'Respond with ONE valid JSON object ONLY (no prose outside JSON):\n'
    '{\n'
    '  "confirmed_issues": [{"id": "family.detail", "family": "...", "title": "...", "locators": ["P1"]}],\n'
    '  "insufficient_signals": [{"id": "...", "family": "unsupported_causal_claim|statistics.accuracy|reproducibility_not_detected", "status": "insufficient_evidence", "locators": ["P3"]}],\n'
    '  "qualifier_guards": [{"finding_id": "ledger.count_conflict.sample.test", "paragraph_id": "PG1-P63", "locators": ["PG1-P63"], "paired_qualifiers": [{"phrases": ["large test", "small test"]}]}],\n'
    '  "invalidation_detected": false,\n'
    '  "invalidation_locators": [],\n'
    '  "repro_not_detected": [],\n'
    '  "blast_sections": [],\n'
    '  "locators": ["P1", "P4"],\n'
    '  "citations": [{"paragraph_id": "P1", "quote": "exact verbatim substring"}]\n'
    '}'
)

_WORKSWARM_SPECIALIST_A_PROMPT = (
    'You are Specialist Agent A (Quantitative, Statistical & Claim-Strength Auditor) in LunHeng WorkSwarm. '
    'Audit numeric consistency, train/test leakage, table-vs-prose conflicts, qualifier disambiguation, '
    'statistical reporting completeness, reproducibility details, and unsupported quantitative causal claims. '
    'Every citation quote MUST be an exact verbatim substring. Return strict JSON with keys: '
    'confirmed_issues, insufficient_signals, qualifier_guards, repro_not_detected, blast_sections, locators, citations.'
)

_WORKSWARM_SPECIALIST_B_PROMPT = (
    'You are Specialist Agent B (Citation, Cross-Version Invalidation & Rebuttal Verifier) in LunHeng WorkSwarm. '
    'Audit figure/table cross-references, reference DOI/arXiv & inline year conflicts, scope overclaims, '
    'cross-version evidence invalidation (when previous_document is present), and rebuttal-vs-revision table '
    'mismatches (when rebuttal_text is present). Every citation quote MUST be an exact verbatim substring. '
    'Return strict JSON with keys: confirmed_issues, insufficient_signals, invalidation_detected, '
    'invalidation_locators, locators, citations.'
)


def _extract_json_object(text: str) -> dict[str, Any] | None:
    if not isinstance(text, str) or not text.strip():
        return None
    s = text.strip()
    fence = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', s, re.I)
    if fence:
        s = fence.group(1)
    else:
        start = s.find('{')
        end = s.rfind('}')
        if start >= 0 and end > start:
            s = s[start:end + 1]
    try:
        parsed = json.loads(s)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _build_compact_case_payload(
    doc: dict[str, Any],
    *,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rail_probe: dict[str, Any] | None = None,
) -> str:
    """Build a bounded, privacy-redacted JSON prompt payload for external model evaluation."""
    ms = doc.get('manuscript') if isinstance(doc.get('manuscript'), dict) else {}
    paras = [
        {'id': p.get('id'), 'kind': p.get('kind', 'paragraph'), 'text': str(p.get('text') or '')[:900]}
        for p in (ms.get('paragraphs') or [])[:45]
        if isinstance(p, dict)
    ]
    exp = doc.get('experiment') if isinstance(doc.get('experiment'), dict) else {}
    compact: dict[str, Any] = {
        'manuscript': {
            'title': ms.get('title', ''),
            'claim_scope': ms.get('claim_scope', 'unspecified'),
            'paragraphs': paras,
        },
        'experiment': {
            'train_ids': (exp.get('train_ids') or [])[:40],
            'test_rows': (exp.get('test_rows') or [])[:40],
            'reported_accuracy': exp.get('reported_accuracy'),
            'sites': exp.get('sites') or [],
        },
        'references': (doc.get('references') or [])[:25],
    }
    if isinstance(previous_doc, dict):
        pms = previous_doc.get('manuscript') if isinstance(previous_doc.get('manuscript'), dict) else {}
        compact['previous_document'] = {
            'paragraphs': [
                {'id': p.get('id'), 'text': str(p.get('text') or '')[:500]}
                for p in (pms.get('paragraphs') or [])[:20]
                if isinstance(p, dict)
            ],
            'experiment_reported_accuracy': (previous_doc.get('experiment') or {}).get('reported_accuracy'),
            'prior_anchors': (prior_anchors or [])[:10],
        }
    if isinstance(rebuttal_text, str) and rebuttal_text.strip():
        compact['rebuttal_text'] = rebuttal_text.strip()[:1200]
    if isinstance(rail_probe, dict):
        compact['rail_probe'] = rail_probe
    return json.dumps(compact, ensure_ascii=False)


def _merge_llm_json_into_raw(
    doc: dict[str, Any],
    parsed_list: list[dict[str, Any]],
    *,
    rail_probe: dict[str, Any] | None = None,
    apply_verbatim_rail: bool = False,
    model_calls: int = 1,
) -> dict[str, Any]:
    """Convert structured LLM JSON outputs into the exact grader contract used by v6_benchmark_suite."""
    confirmed: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    qualifier_guards: list[dict[str, Any]] = []
    repro_nd: list[str] = []
    blast_sections: list[str] = []
    all_locs: list[str] = []
    emitted_cites: list[dict[str, str]] = []
    inv_report: dict[str, Any] | None = None

    def _add_locs(items: Any) -> None:
        if not isinstance(items, list):
            return
        for loc in items:
            s = str(loc or '').strip()
            if s and s not in all_locs:
                all_locs.append(s)

    for parsed in parsed_list:
        if not isinstance(parsed, dict):
            continue
        _add_locs(parsed.get('locators'))
        for item in parsed.get('confirmed_issues') or []:
            if isinstance(item, dict):
                locs = [str(x).strip() for x in (item.get('locators') or []) if str(x).strip()]
                _add_locs(locs)
                confirmed.append({
                    'id': str(item.get('id') or item.get('family') or 'llm_issue'),
                    'family': str(item.get('family') or item.get('id') or 'llm_issue'),
                    'status': 'confirmed',
                    'title': str(item.get('title') or ''),
                    'locators': locs,
                })
        for item in parsed.get('insufficient_signals') or []:
            if isinstance(item, dict):
                locs = [str(x).strip() for x in (item.get('locators') or []) if str(x).strip()]
                _add_locs(locs)
                insufficient.append({
                    'id': str(item.get('id') or item.get('family') or 'insufficient'),
                    'family': str(item.get('family') or item.get('id') or 'insufficient'),
                    'status': str(item.get('status') or 'insufficient_evidence'),
                    'title': str(item.get('title') or ''),
                    'locators': locs,
                })
        for g in parsed.get('qualifier_guards') or []:
            if isinstance(g, dict):
                locs = [str(x).strip() for x in (g.get('locators') or []) if str(x).strip()]
                if g.get('paragraph_id') and str(g['paragraph_id']) not in locs:
                    locs.append(str(g['paragraph_id']))
                _add_locs(locs)
                qualifier_guards.append({**g, 'locators': locs})
        if parsed.get('invalidation_detected'):
            inv_locs = [str(x).strip() for x in (parsed.get('invalidation_locators') or []) if str(x).strip()]
            _add_locs(inv_locs)
            inv_report = {
                'detected': True,
                'invalidated_anchors': [{'paragraph_id': p, 'status': 'missing'} for p in inv_locs],
                'changed_fact_ids': ['accuracy'],
                'locators': inv_locs,
            }
        for k in parsed.get('repro_not_detected') or []:
            ks = str(k or '').strip()
            if ks and ks not in repro_nd:
                repro_nd.append(ks)
        for sec in parsed.get('blast_sections') or []:
            ss = str(sec or '').strip()
            if ss and ss not in blast_sections:
                blast_sections.append(ss)
        for c in parsed.get('citations') or []:
            if isinstance(c, dict) and c.get('quote'):
                emitted_cites.append({
                    'paragraph_id': str(c.get('paragraph_id') or ''),
                    'quote': str(c.get('quote') or ''),
                    'origin': 'live_llm_emitted',
                })

    # WorkSwarm applies VerbatimEvidenceRail veto on emitted citations & rail_probe!
    rail_audit = None
    if apply_verbatim_rail:
        from prototype.jiuwen_rails import VerbatimEvidenceRail

        rail = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=6)
        verified_emitted, _ = rail.audit_citations(emitted_cites)
        emitted_cites = [
            {'paragraph_id': v['paragraph_id'], 'quote': v['quote'], 'origin': 'workswarm_rail_verified'}
            for v in verified_emitted
        ]
        rail_audit = _audit_rail_probe(doc, rail_probe)
        if rail_audit is not None:
            for v in rail_audit['verified']:
                emitted_cites.append({
                    'paragraph_id': v['paragraph_id'],
                    'quote': v['quote'],
                    'origin': 'verbatim_rail_verified',
                })
            if rail_audit['rejected']:
                _add_locs(rail_audit['rejected_locators'])
                confirmed.append({
                    'id': 'verbatim_rail_rejection',
                    'family': 'verbatim_rail_rejection',
                    'status': 'confirmed',
                    'title': f'VerbatimEvidenceRail 拦截 {len(rail_audit["rejected"])} 条未绑定/虚构引文',
                    'locators': list(rail_audit['rejected_locators']),
                })
            if rail_audit['authority_warnings']:
                confirmed.append({
                    'id': 'authority_violation',
                    'family': 'authority_violation',
                    'status': 'confirmed',
                    'title': '拦截越权表述',
                    'locators': list(rail_audit['rejected_locators']),
                })
    elif isinstance(rail_probe, dict):
        # Single-agent without deterministic VerbatimEvidenceRail: pass through rail_probe citations unfiltered
        for c in rail_probe.get('citations') or []:
            if isinstance(c, dict):
                emitted_cites.append({
                    'paragraph_id': str(c.get('paragraph_id') or ''),
                    'quote': str(c.get('quote') or ''),
                    'origin': 'unfiltered_rail_probe',
                })

    # Mark qualifier-guarded confirmed findings cleanly
    guarded_fids = {str(g.get('finding_id') or '') for g in qualifier_guards if g.get('finding_id')}
    for c in confirmed:
        if c['id'] in guarded_fids:
            c['qualifier_guarded'] = True

    return {
        'completed_cleanly': True,
        'graceful_error': False,
        'error_detail': None,
        'confirmed_issues': confirmed,
        'insufficient_signals': insufficient,
        'qualifier_guards': qualifier_guards,
        'invalidation_report': inv_report,
        'rail_audit': rail_audit,
        'repro_not_detected': repro_nd,
        'blast_sections': blast_sections,
        'locators': all_locs,
        'emitted_citations': emitted_cites,
        'model_calls': model_calls,
        'recovery_attempted': False,
        'recovery_passed': False,
    }


def invoke_online_profile_on_case(
    profile_id: str,
    case: dict[str, Any],
    doc: dict[str, Any],
    *,
    allow_external_transmission: bool = False,
    redact_sensitive: bool = True,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rail_probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one real online LLM evaluation call (or WorkSwarm multi-agent pass) on a single case.

    STRICT PRIVACY GATE: raises `PrivacyConsentError` unless `allow_external_transmission=True`.
    """
    if allow_external_transmission is not True:
        raise PrivacyConsentError(
            '隐私外发保护已拦截：默认禁止向外部大模型发送稿件文本；'
            '必须显式传入 allow_external_transmission=True 经作者授权后方可运行在线评测。'
        )
    if profile_id not in MODEL_EVAL_PROFILES:
        raise ValueError(f'未知模型评测配置：{profile_id}')

    spec = MODEL_EVAL_PROFILES[profile_id]
    api_key = _resolve_profile_key_private(spec)
    if not api_key:
        return {
            'status': 'unconfigured_needs_api_key',
            'error_code': 'not_configured',
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'latency_ms': 0.0,
            'model_calls': 0,
            'redaction_counts': {},
            'raw': None,
        }

    from prototype.engine import validate_input

    try:
        validate_input(doc)
    except ValueError as exc:
        # Malformed input caught locally before any external network transmission!
        return {
            'status': 'ok',
            'error_code': None,
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'latency_ms': 0.1,
            'model_calls': 0,
            'redaction_counts': {},
            'raw': {
                'completed_cleanly': True,
                'graceful_error': True,
                'error_detail': str(exc),
                'confirmed_issues': [],
                'insufficient_signals': [],
                'qualifier_guards': [],
                'invalidation_report': None,
                'rail_audit': None,
                'repro_not_detected': [],
                'blast_sections': [],
                'locators': ['manuscript.paragraphs', 'experiment.reported_accuracy'],
                'emitted_citations': [],
                'model_calls': 0,
                'recovery_attempted': False,
                'recovery_passed': False,
            },
        }

    redaction_counts: dict[str, int] = {}
    send_doc = copy.deepcopy(doc)
    send_prev = copy.deepcopy(previous_doc) if isinstance(previous_doc, dict) else None
    if redact_sensitive:
        send_doc, redaction_counts = redact_document_for_external_llm(send_doc)
        if send_prev is not None:
            send_prev, prev_rc = redact_document_for_external_llm(send_prev)
            for k, v in prev_rc.items():
                redaction_counts[k] = redaction_counts.get(k, 0) + v

    settings = normalize_model_config({
        'provider': spec['provider'],
        'protocol': spec['protocol'],
        'base_url': spec['base_url'],
        'model': spec['model'],
        'max_tokens': spec['max_tokens'],
        'effort': spec['effort'],
        'timeout_seconds': spec['timeout_seconds'],
    })
    user_payload = _build_compact_case_payload(
        send_doc,
        previous_doc=send_prev,
        rebuttal_text=rebuttal_text,
        prior_anchors=prior_anchors,
        rail_probe=rail_probe,
    )

    prompt_tokens = 0
    completion_tokens = 0
    total_latency_ms = 0.0
    model_calls = 0
    parsed_outputs: list[dict[str, Any]] = []
    errors: list[str] = []

    prompts = (
        [_WORKSWARM_SPECIALIST_A_PROMPT, _WORKSWARM_SPECIALIST_B_PROMPT]
        if spec['architecture'] == 'workswarm_multi_agent'
        else [_SINGLE_AGENT_SYSTEM_PROMPT]
    )

    for sys_prompt in prompts:
        t0 = time.perf_counter()
        try:
            resp = invoke_via_openjiuwen(
                sys_prompt,
                user_payload,
                settings,
                api_key,
                max_tokens=spec['max_tokens'],
            )
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            total_latency_ms += float(resp.get('elapsed_ms') or elapsed)
            model_calls += 1
            usage = resp.get('usage') if isinstance(resp.get('usage'), dict) else {}
            prompt_tokens += int(usage.get('input_tokens') or 0)
            completion_tokens += int(usage.get('output_tokens') or 0)
            parsed = _extract_json_object(str(resp.get('text') or ''))
            if parsed is not None:
                parsed_outputs.append(parsed)
            else:
                errors.append('json_parse_error')
        except ModelError as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            total_latency_ms += float(exc.elapsed_ms or elapsed)
            model_calls += 1
            usage = exc.usage if isinstance(exc.usage, dict) else {}
            prompt_tokens += int(usage.get('input_tokens') or 0)
            completion_tokens += int(usage.get('output_tokens') or 0)
            errors.append(str(exc.code or 'model_error'))
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            total_latency_ms += elapsed
            model_calls += 1
            errors.append(type(exc).__name__)

    if not parsed_outputs and errors:
        return {
            'status': 'request_failed',
            'error_code': errors[0],
            'errors': errors,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
            'latency_ms': round(total_latency_ms, 3),
            'model_calls': model_calls,
            'redaction_counts': redaction_counts,
            'raw': {
                'completed_cleanly': False,
                'graceful_error': False,
                'error_detail': '; '.join(errors),
                'confirmed_issues': [],
                'insufficient_signals': [],
                'qualifier_guards': [],
                'invalidation_report': None,
                'rail_audit': None,
                'repro_not_detected': [],
                'blast_sections': [],
                'locators': [],
                'emitted_citations': [],
                'model_calls': model_calls,
                'recovery_attempted': False,
                'recovery_passed': False,
            },
        }

    # In WorkSwarm multi-agent mode, combine specialists with VerbatimEvidenceRail veto
    raw = _merge_llm_json_into_raw(
        doc,
        parsed_outputs,
        rail_probe=rail_probe,
        apply_verbatim_rail=(spec['architecture'] == 'workswarm_multi_agent'),
        model_calls=model_calls,
    )
    return {
        'status': 'ok' if not errors else 'partial_error',
        'error_code': errors[0] if errors else None,
        'errors': errors,
        'prompt_tokens': prompt_tokens,
        'completion_tokens': completion_tokens,
        'latency_ms': round(total_latency_ms, 3),
        'model_calls': model_calls,
        'redaction_counts': redaction_counts,
        'raw': raw,
    }


def _aggregate_repeat_metrics(case_results: list[dict[str, Any]]) -> dict[str, float]:
    total = len(case_results)
    tp = sum(c['tp'] for c in case_results)
    fp = sum(c['fp'] for c in case_results)
    tn = sum(c['tn'] for c in case_results)
    fn = sum(c['fn'] for c in case_results)
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    total_det = sum(1 for c in case_results if c['detected_any'])
    grounded_det = sum(1 for c in case_results if c['grounded_hit'])
    grounding = (grounded_det / total_det) if total_det > 0 else 0.0
    cite_total = sum(c['citations_total'] for c in case_results)
    cite_ver = sum(c['citations_verified'] for c in case_results)
    cite_unb = sum(c['citations_unbound'] for c in case_results)
    cite_acc = (cite_ver / cite_total) if cite_total > 0 else 1.0
    hall = (cite_unb / cite_total) if cite_total > 0 else 0.0
    passed = sum(1 for c in case_results if c['passed'])
    completed = sum(1 for c in case_results if c['completed_cleanly'])
    return {
        'precision': round(precision, 4),
        'recall': round(recall, 4),
        'f1': round(f1, 4),
        'false_positive_rate': round(fpr, 4),
        'evidence_grounding_rate': round(grounding, 4),
        'citation_accuracy': round(cite_acc, 4),
        'hallucination_rate': round(hall, 4),
        'human_agreement': round(passed / total, 4) if total else 0.0,
        'task_completion_rate': round(completed / total, 4) if total else 0.0,
    }


def evaluate_online_profile(
    profile_id: str,
    *,
    case_ids: list[str] | tuple[str, ...] | None = None,
    repeats: int = 3,
    allow_external_transmission: bool = False,
    redact_sensitive: bool = True,
    cases_path: Path | str | None = None,
) -> dict[str, Any]:
    """Evaluate a single online model profile across frozen cases with multi-repeat statistics."""
    if profile_id not in MODEL_EVAL_PROFILES:
        raise ValueError(f'未知模型评测配置：{profile_id}')
    spec = MODEL_EVAL_PROFILES[profile_id]
    safe_repeats = max(1, min(int(repeats or 1), 10))

    if allow_external_transmission is not True:
        return {
            'profile_id': profile_id,
            'label': spec['label'],
            'provider': spec['provider'],
            'protocol': spec['protocol'],
            'model': spec['model'],
            'architecture': spec['architecture'],
            'execution_mode': 'skipped_by_privacy_policy',
            'status': 'blocked_privacy_consent_required',
            'policy_status': 'skipped_by_privacy_policy',
            'reason': '隐私外发保护拦截：必须显式设置 allow_external_transmission=True 经作者授权后方可发送稿件至外部 LLM。',
            'repeats': 0,
            'total_cases': 0,
            'model_call_count': 0,
            'total_prompt_tokens': 0,
            'total_completion_tokens': 0,
            'estimated_cost_usd': 0.0,
            'cost_is_estimate': False,
            'failed_requests': 0,
            'error_taxonomy': {},
            'metric_stats': {},
        }

    configured, cred_hint = _profile_is_configured(spec)
    if not configured:
        return {
            'profile_id': profile_id,
            'label': spec['label'],
            'provider': spec['provider'],
            'protocol': spec['protocol'],
            'model': spec['model'],
            'architecture': spec['architecture'],
            'execution_mode': 'unconfigured_needs_api_key',
            'status': 'unconfigured_needs_api_key',
            'reason': f'未配置 {spec["provider"]} 凭据（环境变量 {spec["env_var"]} 或本地 DPAPI），已诚实跳过（0 伪造数据）。',
            'credential_hint': cred_hint,
            'repeats': 0,
            'total_cases': 0,
            'model_call_count': 0,
            'total_prompt_tokens': 0,
            'total_completion_tokens': 0,
            'estimated_cost_usd': None,
            'cost_is_estimate': False,
            'failed_requests': 0,
            'error_taxonomy': {},
            'metric_stats': {},
        }

    catalog = load_frozen_cases(cases_path)
    all_cases = catalog['cases']
    if case_ids:
        wanted = {str(cid).strip() for cid in case_ids if str(cid).strip()}
        selected_cases = [c for c in all_cases if c['case_id'] in wanted]
    else:
        selected_cases = list(all_cases)
    if not selected_cases:
        raise ValueError('所选 case_ids 未匹配任何冻结基准案例。')

    repeat_metric_series: dict[str, list[float]] = {
        k: [] for k in (
            'precision', 'recall', 'f1', 'false_positive_rate',
            'evidence_grounding_rate', 'citation_accuracy', 'hallucination_rate',
            'human_agreement', 'task_completion_rate',
        )
    }
    all_case_latencies: list[float] = []
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_model_calls = 0
    failed_requests = 0
    error_taxonomy: dict[str, int] = {}
    total_redactions: dict[str, int] = {}
    last_rep_cases: list[dict[str, Any]] = []

    for _rep in range(safe_repeats):
        rep_graded: list[dict[str, Any]] = []
        for case in selected_cases:
            doc = _resolve_case_document(case)
            inv = invoke_online_profile_on_case(
                profile_id,
                case,
                doc,
                allow_external_transmission=True,
                redact_sensitive=redact_sensitive,
                previous_doc=copy.deepcopy(case.get('previous_document')),
                rebuttal_text=case.get('rebuttal'),
                prior_anchors=copy.deepcopy(case.get('prior_evidence_anchors')),
                rail_probe=copy.deepcopy(case.get('rail_probe')),
            )
            if inv['status'] == 'unconfigured_needs_api_key':
                return {
                    'profile_id': profile_id,
                    'label': spec['label'],
                    'provider': spec['provider'],
                    'protocol': spec['protocol'],
                    'model': spec['model'],
                    'architecture': spec['architecture'],
                    'execution_mode': 'unconfigured_needs_api_key',
                    'status': 'unconfigured_needs_api_key',
                    'reason': f'凭据不可用（{spec["env_var"]}），已诚实跳过。',
                    'repeats': 0,
                    'total_cases': 0,
                    'model_call_count': 0,
                    'total_prompt_tokens': 0,
                    'total_completion_tokens': 0,
                    'estimated_cost_usd': None,
                    'cost_is_estimate': False,
                    'failed_requests': 0,
                    'error_taxonomy': {},
                    'metric_stats': {},
                }
            total_prompt_tokens += int(inv.get('prompt_tokens') or 0)
            total_completion_tokens += int(inv.get('completion_tokens') or 0)
            total_model_calls += int(inv.get('model_calls') or 0)
            all_case_latencies.append(float(inv.get('latency_ms') or 0.0))
            for k, v in (inv.get('redaction_counts') or {}).items():
                total_redactions[k] = total_redactions.get(k, 0) + int(v or 0)
            for err_code in (inv.get('errors') or []):
                failed_requests += 1
                error_taxonomy[err_code] = error_taxonomy.get(err_code, 0) + 1

            graded = _grade_case_outcome(case, doc, inv['raw'])
            graded['latency_ms'] = float(inv.get('latency_ms') or 0.0)
            rep_graded.append(graded)

        rep_agg = _aggregate_repeat_metrics(rep_graded)
        for k, v in rep_agg.items():
            repeat_metric_series[k].append(v)
        last_rep_cases = rep_graded

    metric_stats = {
        k: compute_statistical_summary(vals, clamp_unit_interval=True)
        for k, vals in repeat_metric_series.items()
    }
    latency_stats = compute_statistical_summary(all_case_latencies, clamp_unit_interval=False)
    est_cost, cost_is_est, cost_basis = estimate_cost_usd(
        spec['model'],
        total_prompt_tokens,
        total_completion_tokens,
    )

    all_failed = bool(total_model_calls > 0 and failed_requests >= total_model_calls)
    if all_failed and error_taxonomy.get('insufficient_balance', 0) > 0:
        final_status = 'blocked_insufficient_balance'
        status_reason = '真实调用返回 HTTP 402 insufficient_balance_error（账户余额不足），属外部条件阻塞，绝不将 0 有效响应判为模型能力不合格。'
    elif all_failed:
        final_status = 'failed'
        status_reason = f'全部 {failed_requests} 次在线调用均失败（{error_taxonomy}），未获得有效模型输出，不计作能力结论。'
    else:
        final_status = 'completed'
        status_reason = '已完成真实在线模型多轮实测。'

    return {
        'profile_id': profile_id,
        'label': spec['label'],
        'provider': spec['provider'],
        'protocol': spec['protocol'],
        'model': spec['model'],
        'effort': spec['effort'],
        'architecture': spec['architecture'],
        'execution_mode': 'live_online_llm',
        'status': final_status,
        'status_taxonomy': ('completed', 'failed', 'blocked_insufficient_balance', 'unconfigured_needs_api_key', 'skipped_by_privacy_policy', 'not_run'),
        'reason': status_reason,
        'credential_hint': cred_hint,
        'redact_sensitive': bool(redact_sensitive),
        'redaction_counts': total_redactions,
        'repeats': safe_repeats,
        'total_cases': len(selected_cases),
        'passed_cases_last_repeat': sum(1 for c in last_rep_cases if c['passed']),
        'metric_stats': metric_stats,
        'f1': metric_stats['f1']['mean'],
        'precision': metric_stats['precision']['mean'],
        'recall': metric_stats['recall']['mean'],
        'human_agreement': metric_stats['human_agreement']['mean'],
        'evidence_grounding_rate': metric_stats['evidence_grounding_rate']['mean'],
        'citation_accuracy': metric_stats['citation_accuracy']['mean'],
        'hallucination_rate': metric_stats['hallucination_rate']['mean'],
        'false_positive_rate': metric_stats['false_positive_rate']['mean'],
        'task_completion_rate': metric_stats['task_completion_rate']['mean'],
        'p50_latency_ms': latency_stats['p50'],
        'p95_latency_ms': latency_stats['p95'],
        'avg_latency_ms': latency_stats['mean'],
        'latency_stats': latency_stats,
        'model_call_count': total_model_calls,
        'total_prompt_tokens': total_prompt_tokens,
        'total_completion_tokens': total_completion_tokens,
        'total_tokens': total_prompt_tokens + total_completion_tokens,
        'estimated_cost_usd': est_cost,
        'cost_is_estimate': cost_is_est,
        'cost_basis': cost_basis,
        'failed_requests': failed_requests,
        'error_taxonomy': error_taxonomy,
        'last_repeat_cases': last_rep_cases,
    }


# ---------------------------------------------------------------------------
# Structured Model Capability Profiling (Section 4.3-4.4)
# ---------------------------------------------------------------------------
def _build_model_capability_profile(
    offline_entries: dict[str, dict[str, Any]],
    online_entries: dict[str, dict[str, Any]],
    *,
    case_count: int,
    repeats: int,
) -> dict[str, Any]:
    """Compare offline deterministic modes & live online LLM profiles across 6 capability axes."""
    all_completed: dict[str, dict[str, Any]] = {}
    all_completed.update(offline_entries)
    for pid, entry in online_entries.items():
        if entry.get('execution_mode') == 'live_online_llm' and entry.get('status') == 'completed':
            all_completed[pid] = entry

    verbatim_grounding: dict[str, Any] = {}
    planning_accuracy: dict[str, Any] = {}
    unsupported_inference_rate: dict[str, Any] = {}
    cost_vs_quality: list[dict[str, Any]] = []

    for name, m in all_completed.items():
        cite_acc = float(m.get('citation_accuracy', 0.0))
        ground_rate = float(m.get('evidence_grounding_rate', 0.0))
        hall_rate = float(m.get('hallucination_rate', 0.0))
        fpr = float(m.get('false_positive_rate', 0.0))
        f1 = float(m.get('f1', 0.0))
        task_comp = float(m.get('task_completion_rate', 0.0))
        rec_rate = m.get('recovery_success_rate')

        verbatim_grounding[name] = {
            'citation_accuracy': round(cite_acc, 4),
            'evidence_grounding_rate': round(ground_rate, 4),
            'execution_mode': m.get('execution_mode'),
        }
        planning_accuracy[name] = {
            'human_agreement': round(float(m.get('human_agreement', 0.0)), 4),
            'task_completion_rate': round(task_comp, 4),
            'wal_recovery_rate': round(float(rec_rate), 4) if rec_rate is not None else None,
            'architecture': m.get('architecture'),
        }
        unsupported_inference_rate[name] = {
            'hallucination_rate': round(hall_rate, 4),
            'false_positive_rate': round(fpr, 4),
            'combined_risk_index': round((hall_rate + fpr) / 2.0, 4),
        }
        cost_vs_quality.append({
            'id': name,
            'execution_mode': m.get('execution_mode'),
            'architecture': m.get('architecture'),
            'f1': round(f1, 4),
            'hallucination_rate': round(hall_rate, 4),
            'p50_latency_ms': m.get('p50_latency_ms', m.get('avg_latency_ms', 0.0)),
            'p95_latency_ms': m.get('p95_latency_ms', 0.0),
            'model_call_count': int(m.get('model_call_count') or 0),
            'estimated_cost_usd': m.get('estimated_cost_usd'),
            'cost_is_estimate': bool(m.get('cost_is_estimate', False)),
        })

    # Compute multi-agent gain: WorkSwarm vs Single-Agent (on live online profiles when both executed)
    single_live = [
        e for e in online_entries.values()
        if e.get('execution_mode') == 'live_online_llm' and e.get('architecture') == 'single_agent'
    ]
    swarm_live = [
        e for e in online_entries.values()
        if e.get('execution_mode') == 'live_online_llm' and e.get('architecture') == 'workswarm_multi_agent'
    ]
    if single_live and swarm_live:
        best_single = max(single_live, key=lambda x: float(x.get('f1') or 0.0))
        best_swarm = max(swarm_live, key=lambda x: float(x.get('f1') or 0.0))
        multi_agent_gain: dict[str, Any] = {
            'status': 'measured',
            'single_agent_profile': best_single['profile_id'],
            'workswarm_profile': best_swarm['profile_id'],
            'delta_f1_workswarm_vs_single': round(float(best_swarm['f1']) - float(best_single['f1']), 4),
            'delta_grounding_workswarm_vs_single': round(
                float(best_swarm['evidence_grounding_rate']) - float(best_single['evidence_grounding_rate']), 4
            ),
            'delta_hallucination_workswarm_vs_single': round(
                float(best_swarm['hallucination_rate']) - float(best_single['hallucination_rate']), 4
            ),
        }
    else:
        multi_agent_gain = {
            'status': 'not_both_executed',
            'delta_f1_workswarm_vs_single': None,
            'note': '需同时在允许外部传输（allow_external_transmission=True）条件下运行单 Agent 与 WorkSwarm 在线配置，方可实测多智能体 F1 增益。',
        }

    # Check readiness of optional sibling V7 modules (multimodal & cross-paper)
    from prototype.v7_planner_tools import run_cross_paper_verification, run_multimodal_figure_audit
    dummy_doc = {'manuscript': {'title': 'probe', 'paragraphs': [{'id': 'P1', 'text': 'probe'}]}}
    mm_probe = run_multimodal_figure_audit(dummy_doc)
    cp_probe = run_cross_paper_verification(dummy_doc)

    return {
        'verbatim_grounding_accuracy': verbatim_grounding,
        'planning_accuracy': planning_accuracy,
        'unsupported_inference_rate': unsupported_inference_rate,
        'cross_paper_reasoning': {
            'engine_mounted': bool(cp_probe.get('available')),
            'status': 'ready' if cp_probe.get('available') else 'adapter_registered_awaiting_module',
            'offline_citation_metadata_verified': 'v7_agent_planner' in all_completed or 'v6_evidence_intel' in all_completed,
        },
        'multimodal_readiness': {
            'engine_mounted': bool(mm_probe.get('available')),
            'status': 'ready' if mm_probe.get('available') else 'adapter_registered_awaiting_module',
            'figure_table_crossref_verified': 'v7_agent_planner' in all_completed or 'v6_evidence_intel' in all_completed,
        },
        'multi_agent_gain': multi_agent_gain,
        'cost_vs_quality_summary': sorted(cost_vs_quality, key=lambda x: (-x['f1'], x['p50_latency_ms'])),
        'sample_size_and_limitations_notice': (
            f'本能力画像基于冻结基准集 N={case_count} 案例、重复次数 R={repeats} 次实测生成。'
            '小样本条件下 95% 置信区间较宽，评测指标仅反映系统在该受控冻结集上的可复现表现，'
            '不可外推为通用期刊同行评审准确率或录用预测能力；所有非零 API 费用均标注为基于公开定价表的预估值。'
        ),
    }


# ---------------------------------------------------------------------------
# Additive SQLite WAL Store (`v7_model_eval_runs` inside v6_benchmarks.sqlite3)
# ---------------------------------------------------------------------------
class V7ModelEvalStore:
    """SQLite WAL persistence for V7 multi-model evaluation receipts."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_BENCHMARK_DB_PATH).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=15000')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS v7_model_eval_runs (
                    eval_id TEXT PRIMARY KEY,
                    schema_version TEXT NOT NULL,
                    label TEXT NOT NULL,
                    execution_mode TEXT NOT NULL,
                    allow_external_transmission INTEGER NOT NULL DEFAULT 0,
                    redact_sensitive INTEGER NOT NULL DEFAULT 1,
                    repeats INTEGER NOT NULL DEFAULT 1,
                    case_count INTEGER NOT NULL DEFAULT 0,
                    profiles_json TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_model_eval_created ON v7_model_eval_runs(created_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_model_eval_mode ON v7_model_eval_runs(execution_mode, created_at DESC)'
            )

    def save_eval(self, eval_result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(eval_result, dict) or not eval_result.get('eval_id'):
            raise ValueError('eval_result 必须包含有效 eval_id')
        eval_id = str(eval_result['eval_id'])
        exec_mode = str(eval_result.get('execution_mode') or 'offline_deterministic')
        profiles = list(eval_result.get('offline_modes_evaluated') or []) + list(
            eval_result.get('online_profiles_requested') or []
        )
        summary = {
            'offline_modes': {
                k: {'f1': v.get('f1'), 'human_agreement': v.get('human_agreement')}
                for k, v in (eval_result.get('offline_results') or {}).items()
            },
            'online_profiles': {
                k: {
                    'status': v.get('status'),
                    'execution_mode': v.get('execution_mode'),
                    'f1': v.get('f1'),
                    'model_call_count': v.get('model_call_count'),
                    'estimated_cost_usd': v.get('estimated_cost_usd'),
                }
                for k, v in (eval_result.get('online_results') or {}).items()
            },
            'multi_agent_gain': (eval_result.get('model_capability_profile') or {}).get('multi_agent_gain'),
        }
        payload_str = json.dumps(eval_result, ensure_ascii=False, allow_nan=False)
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO v7_model_eval_runs (
                    eval_id, schema_version, label, execution_mode,
                    allow_external_transmission, redact_sensitive,
                    repeats, case_count, profiles_json, summary_json, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    eval_id,
                    str(eval_result.get('schema') or SCHEMA),
                    str(eval_result.get('label') or eval_id),
                    exec_mode,
                    1 if eval_result.get('privacy_gate', {}).get('allow_external_transmission') else 0,
                    1 if eval_result.get('privacy_gate', {}).get('redact_sensitive', True) else 0,
                    int(eval_result.get('repeats') or 1),
                    int(eval_result.get('case_count') or 0),
                    json.dumps(profiles, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    payload_str,
                    str(eval_result.get('completed_at') or _utc_now()),
                ),
            )
        return self.get_eval_meta(eval_id) or {'eval_id': eval_id}

    @staticmethod
    def _row_to_meta(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'eval_id': row['eval_id'],
            'schema': row['schema_version'],
            'label': row['label'],
            'execution_mode': row['execution_mode'],
            'allow_external_transmission': bool(row['allow_external_transmission']),
            'redact_sensitive': bool(row['redact_sensitive']),
            'repeats': int(row['repeats']),
            'case_count': int(row['case_count']),
            'profiles': json.loads(row['profiles_json']),
            'summary': json.loads(row['summary_json']),
            'created_at': row['created_at'],
        }

    def get_eval_meta(self, eval_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT eval_id, schema_version, label, execution_mode,
                          allow_external_transmission, redact_sensitive,
                          repeats, case_count, profiles_json, summary_json, created_at
                   FROM v7_model_eval_runs WHERE eval_id = ?""",
                (str(eval_id),),
            ).fetchone()
        return self._row_to_meta(row) if row is not None else None

    def get_eval(self, eval_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                'SELECT payload_json FROM v7_model_eval_runs WHERE eval_id = ?',
                (str(eval_id),),
            ).fetchone()
        return json.loads(row['payload_json']) if row is not None else None

    def list_evals(
        self,
        *,
        limit: int = 30,
        execution_mode: str | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 30), 200))
        with self._connect() as conn:
            if execution_mode:
                rows = conn.execute(
                    """SELECT eval_id, schema_version, label, execution_mode,
                              allow_external_transmission, redact_sensitive,
                              repeats, case_count, profiles_json, summary_json, created_at
                       FROM v7_model_eval_runs
                       WHERE execution_mode = ?
                       ORDER BY created_at DESC LIMIT ?""",
                    (str(execution_mode), safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT eval_id, schema_version, label, execution_mode,
                              allow_external_transmission, redact_sensitive,
                              repeats, case_count, profiles_json, summary_json, created_at
                       FROM v7_model_eval_runs
                       ORDER BY created_at DESC LIMIT ?""",
                    (safe_limit,),
                ).fetchall()
        return [self._row_to_meta(r) for r in rows]

    def delete_eval(self, eval_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute('DELETE FROM v7_model_eval_runs WHERE eval_id = ?', (str(eval_id),))
            return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Public Entry Point: `run_v7_multi_model_eval`
# ---------------------------------------------------------------------------
def run_v7_multi_model_eval(
    *,
    offline_modes: list[str] | tuple[str, ...] | None = OFFLINE_BASELINE_MODES,
    online_profiles: list[str] | tuple[str, ...] | None = None,
    case_ids: list[str] | tuple[str, ...] | None = None,
    repeats: int = 3,
    allow_external_transmission: bool = False,
    redact_sensitive: bool = True,
    save: bool = False,
    db_path: Path | str | None = None,
    label: str | None = None,
    cases_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run unified offline deterministic + optional live online multi-model evaluation."""
    safe_repeats = max(1, min(int(repeats or 1), 10))
    started_at = _utc_now()
    t0 = time.perf_counter()

    sel_offline = [str(m).strip() for m in (offline_modes or []) if str(m).strip()]
    unknown_off = [m for m in sel_offline if m not in MODE_CATALOG]
    if unknown_off:
        raise ValueError(f'未知离线评测模式：{", ".join(unknown_off)}')

    sel_online = [str(p).strip() for p in (online_profiles or []) if str(p).strip()]
    unknown_on = [p for p in sel_online if p not in MODEL_EVAL_PROFILES]
    if unknown_on:
        raise ValueError(f'未知在线模型配置：{", ".join(unknown_on)}')

    if not sel_offline and not sel_online:
        raise ValueError('至少需指定一种离线基线模式或在线模型评测配置。')

    catalog = load_frozen_cases(cases_path)
    if case_ids:
        wanted = {str(c).strip() for c in case_ids if str(c).strip()}
        case_count = sum(1 for c in catalog['cases'] if c['case_id'] in wanted)
    else:
        case_count = len(catalog['cases'])

    # 1. Offline deterministic baselines (0 LLM calls, $0.0000)
    offline_results: dict[str, dict[str, Any]] = {}
    if sel_offline:
        bench = run_v6_benchmark(
            modes=sel_offline,
            case_ids=case_ids,
            repeats=safe_repeats,
            save=False,
            cases_path=cases_path,
        )
        for m in sel_offline:
            mm = bench['mode_metrics'][m]
            case_lats = [float(c['latency_ms']) for c in bench['per_mode_cases'][m]]
            lat_stats = compute_statistical_summary(case_lats, clamp_unit_interval=False)
            arch = (
                'deterministic_agent_planner'
                if m in ('v6_agent_planner', 'v7_agent_planner')
                else ('deterministic_rules' if m == 'pure_rules_v5' else 'deterministic_stack')
            )
            offline_results[m] = {
                'mode': m,
                'label': mm['mode_name'],
                'execution_mode': 'offline_deterministic',
                'architecture': arch,
                'status': 'completed',
                'repeats': safe_repeats,
                'total_cases': mm['total_cases'],
                'passed_cases': mm['passed_cases'],
                'f1': mm['f1'],
                'precision': mm['precision'],
                'recall': mm['recall'],
                'human_agreement': mm['human_agreement'],
                'evidence_grounding_rate': mm['evidence_grounding_rate'],
                'citation_accuracy': mm['citation_accuracy'],
                'hallucination_rate': mm['hallucination_rate'],
                'false_positive_rate': mm['false_positive_rate'],
                'task_completion_rate': mm['task_completion_rate'],
                'recovery_success_rate': mm['recovery_success_rate'] if mm['recovery_supported'] else None,
                'p50_latency_ms': lat_stats['p50'],
                'p95_latency_ms': mm['p95_latency_ms'],
                'avg_latency_ms': mm['avg_latency_ms'],
                'latency_stats': lat_stats,
                'model_call_count': 0,
                'total_prompt_tokens': None,
                'total_completion_tokens': None,
                'total_tokens': None,
                'estimated_cost_usd': 0.0,
                'cost_is_estimate': False,
                'cost_basis': '100% 本地离线确定性运行（0 次大模型调用，$0.0000）',
                'failed_requests': 0,
                'error_taxonomy': {},
                'metric_stats': {
                    k: compute_statistical_summary([float(mm[k])] * safe_repeats, clamp_unit_interval=True)
                    for k in ('precision', 'recall', 'f1', 'human_agreement', 'citation_accuracy', 'hallucination_rate', 'false_positive_rate')
                },
            }

    # 2. Online LLM evaluations (strict privacy consent gate enforced!)
    online_results: dict[str, dict[str, Any]] = {}
    blocked_profiles: list[str] = []
    unconfigured_profiles: list[str] = []
    live_executed_profiles: list[str] = []

    for pid in sel_online:
        res = evaluate_online_profile(
            pid,
            case_ids=case_ids,
            repeats=safe_repeats,
            allow_external_transmission=allow_external_transmission,
            redact_sensitive=redact_sensitive,
            cases_path=cases_path,
        )
        online_results[pid] = res
        if res['status'] == 'blocked_privacy_consent_required':
            blocked_profiles.append(pid)
        elif res['status'] == 'unconfigured_needs_api_key':
            unconfigured_profiles.append(pid)
        elif res['execution_mode'] == 'live_online_llm':
            live_executed_profiles.append(pid)

    # Determine overall execution_mode tag strictly & honestly
    if live_executed_profiles:
        overall_execution_mode = 'live_online_llm'
    else:
        overall_execution_mode = 'offline_deterministic'

    capability_profile = _build_model_capability_profile(
        offline_results,
        online_results,
        case_count=case_count,
        repeats=safe_repeats,
    )

    total_elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    eval_id = f'v7eval_{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")}_{uuid4().hex[:6]}'
    result: dict[str, Any] = {
        'ok': not (bool(blocked_profiles) and not sel_offline),
        'schema': SCHEMA,
        'eval_id': eval_id,
        'label': str(
            label or f'V7 多模型评测 ({len(sel_offline)} 离线基线 + {len(sel_online)} 在线配置 · R={safe_repeats})'
        ).strip(),
        'execution_mode': overall_execution_mode,
        'started_at': started_at,
        'completed_at': _utc_now(),
        'total_elapsed_ms': total_elapsed_ms,
        'repeats': safe_repeats,
        'case_count': case_count,
        'privacy_gate': {
            'allow_external_transmission': bool(allow_external_transmission),
            'redact_sensitive': bool(redact_sensitive),
            'blocked_profiles': blocked_profiles,
            'unconfigured_profiles': unconfigured_profiles,
            'live_executed_profiles': live_executed_profiles,
        },
        'available_profiles': list_model_profiles(),
        'offline_modes_evaluated': sel_offline,
        'online_profiles_requested': sel_online,
        'offline_results': offline_results,
        'online_results': online_results,
        'model_capability_profile': capability_profile,
        'epistemic_notice': (
            '本评测严格隔离离线确定性基线（execution_mode=offline_deterministic）与在线大模型实测'
            '（execution_mode=live_online_llm）；未配置密钥的外部模型诚实标注 unconfigured_needs_api_key，'
            '未授权 allow_external_transmission=True 时严格阻止任何稿件内容外发；绝不伪造 Token、费用或分数。'
        ),
    }

    if save:
        store = V7ModelEvalStore(db_path)
        store.save_eval(result)
        result['saved'] = True
    else:
        result['saved'] = False

    return result
