# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng Flagship V8 — Cross-Paper Scientific Evidence Network V2.

Additive V8 engine built cleanly alongside V7 (`cross_paper_evidence.py`) without
mutating any V7 module or contract. 100% deterministic, offline (0 external
network calls, 0 LLM calls), and grounded in strict scientific epistemology:

1. **8-Layer Typed Scientific Entity Network (`ENTITY_TYPES_V8`)**:
   `Paper`, `Claim`, `Method`, `Dataset`, `Result`, `Figure`, `Citation`, `Evidence`.
   Every study/node carries structured research context attributes:
   `research_subject`, `sample_population`, `experimental_condition`,
   `study_design`, `statistical_method`, `limitations`, `applicability_scope`,
   `version_tag`, `access_level`, `license_spdx`.
   15 typed directed edges (`EDGE_TYPES_V8`) capture provenance, support,
   non-naïve divergence attribution, cross-version lineage, meta-analysis
   containment, and evidence-source sharing.

2. **6-Class Non-Naïve Conflict Attribution (`classify_cross_paper_conflict`)**:
   Enforces "Different results != Research error":
   - `true_evidence_conflict`
   - `condition_difference`
   - `population_difference`
   - `method_difference`
   - `statistical_definition_difference`
   - `indeterminate` (explicitly advises human review when context is missing)
   Plus structural detectors for:
   - `same_study_version_shift` (e.g. `arXiv:v1` -> `ACL:published` numeric/claim shift)
   - `meta_analysis_primary_overlap` (prevents double-counting a meta-analysis
     and its included primary study as separate independent sources)

3. **Multi-Signal Evidence Independence Analyzer (`analyze_evidence_independence`)**:
   Evaluates all 7 explicit signals (`dataset`, `sample_source`, `cohort`,
   `timeframe`, `method`, `authors_affiliations`, `explicit_reuse_disclosure`).
   CRITICAL ANTI-FALSE-POSITIVE RULE:
   - NEVER declares two papers `non_independent` SOLELY because author names or
     affiliations match!
   - When dataset/cohort/sample_source are undisclosed, MUST output
     `independence_unconfirmed` ("独立性未确认") with an honest `[min, max]`
     range for `effective_independent_sources`.
   - When authors match but datasets/cohorts/samples are explicitly distinct,
     outputs `independent` with an explicit anti-false-positive note.

4. **Interactive Progressive Graph Query Engine (`build_evidence_network_v2`,
   `query_evidence_network_v2`)**:
   Supports node/edge type filtering, `conflict_only` slicing, progressive
   pagination (`offset`, `limit`, `total_nodes`, `returned_nodes`, `has_more`),
   1-hop node neighborhood expansion (`expand_node_id`), BFS shortest evidence
   path tracing (`path_from`, `path_to`), jump coordinates (`paper_id`,
   `paragraph_id`, `ticket_hint`), and cross-version comparison summaries.

5. **Stratified Cross-Paper Network Benchmark V2 (`run_cross_paper_network_benchmark_v2`)**:
   Runs the 14-case independent V8 benchmark offline with zero case-ID hardcoding
   and reports per-task stratified metrics.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any

from .cross_paper_evidence import (
    ACCESS_TIERS,
    build_source_key,
    classify_access_tier,
    extract_citation_claims,
    extract_dataset_tags,
    extract_study_conditions,
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmc_id,
    normalize_source_record,
    wrap_untrusted_text,
)
from .security_audit import scan_prompt_injection

# ---------------------------------------------------------------------------
# V8 Canonical Schemas & Constants
# ---------------------------------------------------------------------------
SCHEMA_NETWORK_V2 = 'lunheng.cross-paper-network.v8'
BENCHMARK_NETWORK_V2_SCHEMA = 'lunheng.cross-paper-network-benchmark.v8'
CASES_NETWORK_V2_SCHEMA = 'lunheng.cross-paper-network-cases.v8'

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_NETWORK_V2_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_cross_paper_v2_cases.json'
DEFAULT_NETWORK_V2_RECEIPT_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_cross_paper_v2_receipt.json'

ENTITY_TYPES_V8: tuple[str, ...] = (
    'Paper',
    'Claim',
    'Method',
    'Dataset',
    'Result',
    'Figure',
    'Citation',
    'Evidence',
)
_ENTITY_TYPE_CANONICAL: dict[str, str] = {et.lower(): et for et in ENTITY_TYPES_V8}

EDGE_TYPES_V8: tuple[str, ...] = (
    'makes_claim',
    'uses_method',
    'evaluated_on_dataset',
    'reports_result',
    'visualized_in_figure',
    'cites',
    'supported_by',
    'contradicted_by',
    'differs_by_condition',
    'differs_by_population',
    'differs_by_method',
    'differs_by_metric',
    'version_of',
    'meta_analysis_includes',
    'shares_evidence_source',
)

CONFLICT_EDGE_TYPES_V8: frozenset[str] = frozenset({
    'contradicted_by',
    'differs_by_condition',
    'differs_by_population',
    'differs_by_method',
    'differs_by_metric',
})

CONFLICT_CLASSES_V8: tuple[str, ...] = (
    'true_evidence_conflict',
    'condition_difference',
    'population_difference',
    'method_difference',
    'statistical_definition_difference',
    'indeterminate',
)

CONFLICT_CLASS_TO_EDGE: dict[str, str | None] = {
    'true_evidence_conflict': 'contradicted_by',
    'condition_difference': 'differs_by_condition',
    'population_difference': 'differs_by_population',
    'method_difference': 'differs_by_method',
    'statistical_definition_difference': 'differs_by_metric',
    'indeterminate': None,
}

CONFLICT_CLASS_LABELS_ZH: dict[str, str] = {
    'true_evidence_conflict': '真实证据冲突（同语境方向或统计值不兼容）',
    'condition_difference': '实验条件差异（剂量/温度/超参/时间窗口等不同，非必然研究错误）',
    'population_difference': '样本人群与分布差异（年龄/临床队列/语种/领域不同，非必然研究错误）',
    'method_difference': '研究方法与设计差异（研究设计/测量工具/基线架构不同，非必然研究错误）',
    'statistical_definition_difference': '统计口径与指标定义差异（如 Macro-F1 vs Micro-F1、OR vs HR 等）',
    'indeterminate': '语境信息不足，待人工复核（无法确认系真实冲突或语境差异）',
    'aligned_no_conflict': '结论方向与数值兼容（未见分歧）',
}

INDEPENDENCE_SIGNALS_V8: tuple[str, ...] = (
    'dataset',
    'sample_source',
    'cohort',
    'timeframe',
    'method',
    'authors_affiliations',
    'explicit_reuse_disclosure',
)

INDEPENDENCE_VERDICTS_V8: tuple[str, ...] = (
    'independent',
    'partially_dependent',
    'non_independent',
    'independence_unconfirmed',
)

INDEPENDENCE_UNCONFIRMED_LABEL = '独立性未确认'

INDEPENDENCE_VERDICT_LABELS_ZH: dict[str, str] = {
    'independent': '独立证据来源',
    'partially_dependent': '部分依赖证据来源（如共享数据集但时间窗/划分不同或部分重叠）',
    'non_independent': '非独立证据来源（存在明确复用披露、同数据集同队列或荟萃纳入重叠）',
    'independence_unconfirmed': INDEPENDENCE_UNCONFIRMED_LABEL,
}

RESEARCH_CONTEXT_FIELDS: tuple[str, ...] = (
    'research_subject',
    'sample_population',
    'experimental_condition',
    'study_design',
    'statistical_method',
    'limitations',
    'applicability_scope',
    'version_tag',
    'access_level',
    'license_spdx',
)

DIFFERENT_RESULTS_NOTICE = (
    '科学诚信原则：不同结果不等于研究错误（Different results != Research error）。'
    '系统优先归因实验条件、样本人群、研究方法与统计定义差异；在语境信息不足时诚实输出 indeterminate 并建议人工复核。'
)

INDEPENDENCE_HONESTY_NOTICE = (
    '多信号独立性原则：严禁仅凭作者姓名或所属机构重合而判定两篇论文非独立。'
    '当数据集、样本来源与研究队列等关键溯源信号未披露或证据不足时，必须诚实标注为「独立性未确认」（independence_unconfirmed）。'
)


# ---------------------------------------------------------------------------
# Generic Utility Helpers
# ---------------------------------------------------------------------------
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _safe_div(num: float, den: float, default: float = 0.0) -> float:
    return round(num / den, 4) if den > 0 else default


def _norm_ws(value: Any) -> str:
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def _slug(value: str, max_len: int = 48) -> str:
    cleaned = re.sub(r'[^a-zA-Z0-9\u4e00-\u9fff._-]+', '-', value.strip().lower()).strip('-')
    if not cleaned:
        return 'unknown'
    if len(cleaned) <= max_len:
        return cleaned
    return f'{cleaned[:max_len - 9]}-{_sha256_text(cleaned)[:8]}'


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    return []


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        parts = [p.strip() for p in re.split(r'[;；,，\n]+', value) if p.strip()]
        return parts
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for item in value:
            s = _norm_ws(item)
            if s:
                out.append(s)
        return out
    return []


def _safe_doi(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return normalize_doi(value.strip())
    except ValueError:
        return None


def _safe_arxiv(value: Any) -> str | None:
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


def _safe_pmc(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return normalize_pmc_id(value.strip())
    except ValueError:
        return None


_STOPWORDS = frozenset({
    'the', 'and', 'for', 'with', 'from', 'that', 'this', 'were', 'was', 'are', 'is',
    'been', 'have', 'has', 'had', 'not', 'but', 'into', 'over', 'under', 'than',
    'among', 'between', 'across', 'study', 'studies', 'paper', 'papers', 'using',
    'used', 'based', 'results', 'result', 'show', 'showed', 'shows', 'report',
    'reported', 'reports', 'find', 'found', 'analysis', 'data', 'compared', 'versus',
    'vs', 'our', 'their', 'all', 'also', 'more', 'most', 'less', 'can', 'may',
})


def _content_tokens(text: str) -> set[str]:
    tokens = set(re.findall(r'[a-z0-9][a-z0-9_-]{1,}|[\u4e00-\u9fff]{2,}', str(text or '').lower()))
    return {t for t in tokens if t not in _STOPWORDS and not t.isdigit()}


def _jaccard_tokens(a: str, b: str) -> float:
    ta, tb = _content_tokens(a), _content_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _author_surname(name: str) -> str:
    cleaned = _norm_ws(name)
    if not cleaned:
        return ''
    if re.search(r'[\u4e00-\u9fff]', cleaned):
        return cleaned.lower()
    if ',' in cleaned:
        return cleaned.split(',', 1)[0].strip().lower()
    parts = [p for p in re.split(r'\s+', cleaned) if p]
    return re.sub(r'[^a-z0-9-]', '', parts[-1].lower()) if parts else ''


def _normalize_affiliation(aff: str) -> str:
    cleaned = _norm_ws(aff).lower()
    cleaned = re.sub(r'[^\w\u4e00-\u9fff\s]', ' ', cleaned)
    cleaned = re.sub(r'\b(department|dept|school|faculty|college|center|centre|institute|laboratory|lab|of|the|at|and)\b', ' ', cleaned)
    return re.sub(r'\s+', ' ', cleaned).strip()


def normalize_license_spdx(raw_license: Any, access_level: str = 'user_authorized_fulltext') -> str:
    """Normalize license labels to SPDX identifiers where determinable."""
    raw = _norm_ws(raw_license)
    low = raw.lower()
    if not raw:
        if access_level == 'restricted_access':
            return 'LicenseRef-Restricted-Paywalled'
        return 'NOASSERTION'
    if 'cc-by-sa-4.0' in low or 'cc by-sa 4.0' in low:
        return 'CC-BY-SA-4.0'
    if 'cc-by-nc-4.0' in low or 'cc by-nc 4.0' in low:
        return 'CC-BY-NC-4.0'
    if 'cc-by-4.0' in low or 'cc by 4.0' in low or 'creative commons attribution 4.0' in low:
        return 'CC-BY-4.0'
    if 'cc-by-3.0' in low or 'cc by 3.0' in low:
        return 'CC-BY-3.0'
    if 'cc0' in low:
        return 'CC0-1.0'
    if 'apache-2.0' in low or 'apache 2.0' in low:
        return 'Apache-2.0'
    if low == 'mit' or 'mit license' in low:
        return 'MIT'
    if 'bsd-3' in low:
        return 'BSD-3-Clause'
    if 'paywall' in low or 'subscription' in low or 'proprietary' in low or 'restricted' in low:
        return 'LicenseRef-Restricted-Paywalled'
    if 'arxiv' in low:
        return 'LicenseRef-arXiv-NonExclusive'
    if re.fullmatch(r'[A-Za-z0-9.+-]+', raw):
        return raw
    return 'NOASSERTION'


def _normalize_access_level(record: dict[str, Any]) -> str:
    explicit = _norm_ws(record.get('access_level') or record.get('access_tier')).lower()
    if explicit in ACCESS_TIERS:
        return explicit
    return classify_access_tier(record)['access_tier']


def _record_full_blob(record: dict[str, Any]) -> str:
    parts: list[str] = []
    for k in (
        'title', 'claim_text', 'result_text', 'finding', 'text', 'abstract',
        'research_subject', 'sample_population', 'experimental_condition',
        'study_design', 'statistical_method', 'limitations', 'applicability_scope',
        'reuse_disclosure', 'notes',
    ):
        val = record.get(k)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    ctx = record.get('research_context') or record.get('context')
    if isinstance(ctx, dict):
        for v in ctx.values():
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
    for sec in _as_list(record.get('sections')):
        if isinstance(sec, dict) and sec.get('text'):
            parts.append(str(sec['text']))
        elif isinstance(sec, str) and sec.strip():
            parts.append(sec.strip())
    return '\n'.join(parts)


# ---------------------------------------------------------------------------
# Research Context Normalization (10 Structured Fields)
# ---------------------------------------------------------------------------
_UNSPECIFIED_TOKENS = frozenset({
    '', 'unknown', 'unspecified', 'not_reported', 'not reported', 'n/a', 'na',
    'none', 'missing', 'undisclosed', '未报告', '未知', '未披露', '不详',
})


def _clean_ctx_str(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        joined = '; '.join(_norm_ws(v) for v in value if _norm_ws(v))
        value = joined
    s = _norm_ws(value)
    return '' if s.lower() in _UNSPECIFIED_TOKENS else s


def extract_research_context(
    record: dict[str, Any],
    *,
    parent_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build normalized 10-field structured research context for any V8 node/study."""
    rec = record if isinstance(record, dict) else {}
    nested = rec.get('research_context') or rec.get('context') or {}
    if not isinstance(nested, dict):
        nested = {}
    parent = parent_context if isinstance(parent_context, dict) else {}

    def _pick(*keys: str) -> str:
        for k in keys:
            val = _clean_ctx_str(rec.get(k))
            if val:
                return val
            val_n = _clean_ctx_str(nested.get(k))
            if val_n:
                return val_n
        for k in keys:
            val_p = _clean_ctx_str(parent.get(k))
            if val_p:
                return val_p
        return ''

    access_level = _normalize_access_level({
        **parent,
        **nested,
        **rec,
    })
    raw_license = (
        rec.get('license_spdx')
        or nested.get('license_spdx')
        or rec.get('license')
        or nested.get('license')
        or parent.get('license_spdx')
        or parent.get('license')
    )
    license_spdx = normalize_license_spdx(raw_license, access_level)

    version_tag = _pick('version_tag', 'version_id', 'version') or 'v1'

    research_subject = _pick('research_subject', 'subject', 'topic', 'topic_hint')
    sample_population = _pick('sample_population', 'population', 'study_population', 'cohort_description')
    experimental_condition = _pick('experimental_condition', 'condition', 'conditions', 'dosage', 'time_horizon')
    study_design = _pick('study_design', 'methodology', 'method', 'measurement_instrument', 'baseline_architecture')
    statistical_method = _pick('statistical_method', 'statistical_definition', 'metric_name', 'statistical_metric', 'endpoint')
    limitations = _pick('limitations', 'limitation', 'caveats')
    applicability_scope = _pick('applicability_scope', 'scope', 'scope_boundary')

    # Conservative text fallback via V7 extract_study_conditions ONLY when fields are absent
    text_blob = '\n'.join(
        str(rec.get(k) or '')
        for k in ('claim_text', 'result_text', 'finding', 'text', 'abstract')
        if rec.get(k)
    )
    if text_blob:
        v7_cond = extract_study_conditions(text_blob)
        if not sample_population and v7_cond['study_population']:
            sample_population = ', '.join(v7_cond['study_population'])
        if not experimental_condition:
            cond_bits = list(v7_cond['experimental_condition']) + list(v7_cond['time_range'])
            if cond_bits:
                experimental_condition = ', '.join(cond_bits)
        if not study_design and v7_cond['methodology']:
            study_design = ', '.join(v7_cond['methodology'])
        if not applicability_scope and v7_cond['scope_boundary']:
            applicability_scope = '; '.join(v7_cond['scope_boundary'][:2])

    return {
        'research_subject': research_subject,
        'sample_population': sample_population,
        'experimental_condition': experimental_condition,
        'study_design': study_design,
        'statistical_method': statistical_method,
        'limitations': limitations,
        'applicability_scope': applicability_scope,
        'version_tag': version_tag,
        'access_level': access_level,
        'license_spdx': license_spdx,
    }


# ---------------------------------------------------------------------------
# Quantitative, CI, P-Value, and Polarity Extraction
# ---------------------------------------------------------------------------
_RATIO_CI_RE = re.compile(
    r'\b(?P<measure>a?(?:HR|OR|RR)|SMD|MD|(?i:mean\s+difference))\s*[:=]\s*(?P<val>-?\d+(?:\.\d+)?)'
    r'(?:\s*,?\s*\(?\s*(?P<ci_pct>\d{2})%\s*(?i:CI)\s*[:=]?\s*(?P<lo>-?\d+(?:\.\d+)?)\s*(?:[-–—~]|(?i:to)|,)\s*(?P<hi>-?\d+(?:\.\d+)?)\s*\)?)?'
)
_STANDALONE_CI_RE = re.compile(
    r'(?P<ci_pct>\d{2})%\s*CI\s*[:=]?\s*[\[(]?\s*(?P<lo>-?\d+(?:\.\d+)?)\s*(?:[-–—~]|to|,)\s*(?P<hi>-?\d+(?:\.\d+)?)\s*[\])]?',
    re.I,
)
_P_VAL_RE = re.compile(r'\bp\s*(?P<op>[<≤>=≥])\s*(?P<val>0?\.\d+(?:e-?\d+)?)', re.I)
_ALPHA_RE = re.compile(
    r'(?:alpha|α|p[- ]?threshold|significance\s+(?:level|threshold))\s*[:=<≤]\s*(?P<val>0?\.\d+)',
    re.I,
)
_SIGNED_METRIC_RE = re.compile(
    r'(?P<val>[+-]?\d+(?:\.\d+)?)\s*(?P<unit>%|％|mmHg|points?|pts?|F1|AUC|ms|sec(?:onds?)?|kg|mg/dL)\b|'
    r'(?P<val_pct>[+-]?\d+(?:\.\d+)?)\s*(?P<unit_pct>%|％)',
    re.I,
)

_NULL_DIRECTION_RE = re.compile(
    r'\b(?:no\s+(?:statistically\s+)?significant(?:\s+(?:reduction|decrease|improvement|benefit|difference|effect|gain|causal\s+effect|increase))?|'
    r'not\s+statistically\s+significant|non[\s-]?significant|null\s+(?:effect|result|finding)|'
    r'no\s+(?:meaningful\s+)?(?:benefit|effect|difference|reduction|improvement|gain|causal\s+effect)|'
    r'failed\s+to\s+(?:reduce|improve|show|demonstrate|lower|prevent|outperform)|'
    r'did\s+not\s+(?:significantly\s+)?(?:reduce|improve|lower|prevent|show|demonstrate|increase|outperform)|'
    r'ineffective|not\s+effective|no\s+evidence\s+of\s+(?:benefit|effect|efficacy))\b|'
    r'无显著(?:差异|降低|改善|效果|收益|提升|因果效应)|未(?:显著)?(?:降低|减少|改善|提升|优于)|无效|无统计学差异',
    re.I,
)

_NEGATIVE_DIRECTION_RE = re.compile(
    r'\b(?:significantly\s+(?:increased?|worsened?|degraded?|higher)\s+(?:mortality|adverse\s+events?|risk|readmission|error|latency)|'
    r'worse\s+than|inferior\s+to|underperforms?|lags?\s+behind|weak\s+performance|poor\s+performance|'
    r'degrades?\s+(?:performance|accuracy|f1)|harmful\s+effect|negative\s+effect)\b|'
    r'显著增加(?:死亡|风险|不良事件)|性能下降|表现较差|劣于|落后于|有害效应',
    re.I,
)

_POSITIVE_DIRECTION_RE = re.compile(
    r'\b(?:significantly\s+(?:reduces?|reduced|decreases?|decreased|lowers?|lowered|improves?|improved|increases?|increased|prevents?|prevented|outperforms?)|'
    r'significant\s+(?:reduction|decrease|improvement|benefit|gain|efficacy|protective\s+association)|'
    r'protective\s+association|strong\s+(?:overall\s+)?performance|outperforms?|superior\s+to|'
    r'effectively\s+(?:reduces?|improves?|prevents?)|substantially\s+improves?|improves?\s+[a-z\s]{1,24}\s+by)\b|'
    r'显著(?:降低|减少|提升|改善|提高|优于|保护)|有效(?:降低|改善|提升)|表现优异|优于',
    re.I,
)


def _extract_effect_profile(study: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized effect direction, quantitative values, CI, and p-value."""
    text = '\n'.join(
        str(study.get(k) or '')
        for k in ('claim_text', 'result_text', 'finding', 'text', 'abstract')
        if study.get(k)
    )
    explicit_dir = _norm_ws(study.get('effect_direction') or study.get('direction')).lower()
    dir_map = {
        'positive': 'positive',
        'beneficial': 'positive',
        'protective': 'positive',
        'increase_benefit': 'positive',
        'decrease_risk': 'positive',
        'effective': 'positive',
        'support': 'positive',
        'negative': 'negative',
        'harmful': 'negative',
        'degrade': 'negative',
        'worse': 'negative',
        'null': 'null',
        'no_effect': 'null',
        'non_significant': 'null',
        'nonsignificant': 'null',
        'neutral': 'null',
    }

    p_values: list[dict[str, Any]] = []
    if isinstance(study.get('p_value'), (int, float)):
        p_values.append({'op': '=', 'value': float(study['p_value'])})
    for m in _P_VAL_RE.finditer(text):
        try:
            p_values.append({'op': m.group('op'), 'value': float(m.group('val'))})
        except ValueError:
            pass

    p_nonsig = any(
        (pv['op'] in ('=', '>', '≥') and pv['value'] > 0.05) or (pv['op'] in ('>', '≥') and pv['value'] >= 0.05)
        for pv in p_values
    )
    p_sig = any(pv['op'] in ('<', '≤', '=') and pv['value'] <= 0.05 for pv in p_values)

    direction = dir_map.get(explicit_dir, 'unknown')
    if direction == 'unknown':
        if _NULL_DIRECTION_RE.search(text) or p_nonsig:
            direction = 'null'
        elif _NEGATIVE_DIRECTION_RE.search(text):
            direction = 'negative'
        elif _POSITIVE_DIRECTION_RE.search(text) or p_sig:
            direction = 'positive'

    # Ratio / CI extraction
    ratio_val: float | None = None
    ratio_measure: str | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    ci_level: int | None = None

    if isinstance(study.get('ci_low'), (int, float)) and isinstance(study.get('ci_high'), (int, float)):
        ci_low = float(study['ci_low'])
        ci_high = float(study['ci_high'])
    if isinstance(study.get('ci_level'), (int, float)):
        ci_level = int(study['ci_level'])

    m_ratio = _RATIO_CI_RE.search(text)
    if m_ratio:
        raw_meas = re.sub(r'\s+', ' ', m_ratio.group('measure')).strip().upper()
        ratio_measure = 'MD' if raw_meas == 'MEAN DIFFERENCE' else raw_meas.lstrip('A')
        ratio_val = float(m_ratio.group('val'))
        if m_ratio.group('lo') and m_ratio.group('hi'):
            ci_low = ci_low if ci_low is not None else float(m_ratio.group('lo'))
            ci_high = ci_high if ci_high is not None else float(m_ratio.group('hi'))
        if m_ratio.group('ci_pct'):
            ci_level = ci_level if ci_level is not None else int(m_ratio.group('ci_pct'))
    else:
        m_ci = _STANDALONE_CI_RE.search(text)
        if m_ci:
            ci_level = ci_level if ci_level is not None else int(m_ci.group('ci_pct'))
            ci_low = ci_low if ci_low is not None else float(m_ci.group('lo'))
            ci_high = ci_high if ci_high is not None else float(m_ci.group('hi'))

    # Primary scalar metric
    metric_value: float | None = None
    metric_unit: str = _norm_ws(study.get('metric_unit') or study.get('unit')).lower()
    if isinstance(study.get('metric_value'), (int, float)):
        metric_value = float(study['metric_value'])
    elif isinstance(study.get('numeric_value'), (int, float)):
        metric_value = float(study['numeric_value'])
    elif ratio_val is not None:
        metric_value = ratio_val
        metric_unit = metric_unit or (ratio_measure or 'ratio').lower()

    extracted_numbers: list[dict[str, Any]] = []
    for m in _SIGNED_METRIC_RE.finditer(text):
        raw_val = m.group('val') if m.group('val') is not None else m.group('val_pct')
        raw_unit = m.group('unit') if m.group('unit') is not None else m.group('unit_pct')
        unit_low = (raw_unit or '').lower().replace('％', '%')
        val = float(raw_val)
        # Avoid capturing "95%" from "95% CI"
        right_ctx = text[m.end():m.end() + 8]
        if unit_low == '%' and re.match(r'\s*CI\b', right_ctx, re.I):
            continue
        extracted_numbers.append({'value': val, 'unit': unit_low, 'raw': m.group(0).strip()})
    if metric_value is None and extracted_numbers:
        metric_value = extracted_numbers[0]['value']
        metric_unit = metric_unit or extracted_numbers[0]['unit']

    return {
        'direction': direction,
        'p_values': p_values,
        'p_sig': p_sig,
        'p_nonsig': p_nonsig,
        'ratio_measure': ratio_measure,
        'ratio_value': ratio_val,
        'ci_low': ci_low,
        'ci_high': ci_high,
        'ci_level': ci_level,
        'metric_value': metric_value,
        'metric_unit': metric_unit,
        'extracted_numbers': extracted_numbers,
    }


def _evaluate_divergence(eff_a: dict[str, Any], eff_b: dict[str, Any]) -> dict[str, Any]:
    """Determine whether two studies exhibit opposing directions or incompatible numerical results."""
    dir_a, dir_b = eff_a['direction'], eff_b['direction']
    polarity_opposed = (
        dir_a != 'unknown'
        and dir_b != 'unknown'
        and dir_a != dir_b
    )

    disjoint_ci = False
    if (
        eff_a['ci_low'] is not None and eff_a['ci_high'] is not None
        and eff_b['ci_low'] is not None and eff_b['ci_high'] is not None
    ):
        disjoint_ci = (eff_a['ci_high'] < eff_b['ci_low']) or (eff_b['ci_high'] < eff_a['ci_low'])

    numeric_divergence = False
    numeric_delta: dict[str, Any] | None = None
    va, vb = eff_a['metric_value'], eff_b['metric_value']
    ua, ub = eff_a['metric_unit'], eff_b['metric_unit']
    if va is not None and vb is not None:
        # Check same or compatible unit (or both unitless)
        unit_compat = (not ua or not ub or ua == ub or ({ua, ub} <= {'%', 'f1', 'points', 'pts', 'point'}))
        if unit_compat:
            abs_diff = abs(va - vb)
            denom = max(abs(va), abs(vb), 1e-9)
            rel_diff = abs_diff / denom
            if ua in ('%', 'f1', 'points', 'pts', 'point') or ub in ('%', 'f1', 'points', 'pts', 'point'):
                # Normalize 0-1 vs 0-100 if needed
                na = va * 100.0 if (0.0 < abs(va) <= 1.0 and abs(vb) > 1.0) else va
                nb = vb * 100.0 if (0.0 < abs(vb) <= 1.0 and abs(va) > 1.0) else vb
                abs_diff = abs(na - nb)
                if abs_diff >= 5.0:
                    numeric_divergence = True
                    numeric_delta = {'value_a': va, 'value_b': vb, 'abs_diff': round(abs_diff, 4), 'unit': ua or ub}
            elif (va * vb < 0) or (rel_diff >= 0.15 and abs_diff >= 0.15):
                numeric_divergence = True
                numeric_delta = {'value_a': va, 'value_b': vb, 'abs_diff': round(abs_diff, 4), 'rel_diff': round(rel_diff, 4), 'unit': ua or ub}

    has_divergence = bool(polarity_opposed or disjoint_ci or numeric_divergence)
    return {
        'has_divergence': has_divergence,
        'polarity_opposed': polarity_opposed,
        'direction_a': dir_a,
        'direction_b': dir_b,
        'disjoint_ci': disjoint_ci,
        'numeric_divergence': numeric_divergence,
        'numeric_delta': numeric_delta,
    }


# ---------------------------------------------------------------------------
# 4 Structured Context Dimension Comparators (Non-Naïve Attribution)
# ---------------------------------------------------------------------------
_STAT_METRIC_GROUPS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    'classification_agg': (
        ('macro_f1', re.compile(r'\bmacro[\s-]?f1\b|宏平均\s*F1', re.I)),
        ('micro_f1', re.compile(r'\bmicro[\s-]?f1\b|微平均\s*F1', re.I)),
        ('weighted_f1', re.compile(r'\bweighted[\s-]?f1\b|加权\s*F1', re.I)),
        ('exact_match', re.compile(r'(?i:\bexact[\s-]?match\b)|\bEM\b')),
        ('balanced_accuracy', re.compile(r'\bbalanced\s+accuracy\b', re.I)),
        ('top5_accuracy', re.compile(r'\btop[\s-]?5\s+acc', re.I)),
        ('top1_accuracy', re.compile(r'\btop[\s-]?1\s+acc', re.I)),
        ('auc_roc', re.compile(r'\b(?:AUC[\s-]?ROC|AUROC|ROC[\s-]?AUC)\b', re.I)),
        ('auprc', re.compile(r'\b(?:AUPRC|PR[\s-]?AUC|average\s+precision)\b', re.I)),
        ('pass_at_1', re.compile(r'\bpass@1\b', re.I)),
        ('pass_at_k', re.compile(r'\bpass@(?:5|10|20|100|k)\b', re.I)),
    ),
    'effect_measure': (
        ('hazard_ratio', re.compile(r'(?i:\bhazard\s+ratios?\b)|\ba?HR\b|风险比')),
        ('odds_ratio', re.compile(r'(?i:\bodds\s+ratios?\b)|\ba?OR\b|比值比')),
        ('risk_ratio', re.compile(r'(?i:\b(?:risk\s+ratios?|relative\s+risks?)\b)|\ba?RR\b|相对危险度')),
        ('risk_difference', re.compile(r'(?i:\b(?:risk\s+difference|absolute\s+risk\s+reduction)\b)|\b(?:ARR|ARD)\b|绝对风险差')),
        ('mean_difference', re.compile(r'\b(?:mean\s+difference|SBP\s+reduction|mmHg\s+reduction)\b|均数差', re.I)),
        ('smd', re.compile(r'(?i:\b(?:standardized\s+mean\s+difference|Cohen.?s\s*d|Hedges.?s\s*g)\b)|\bSMD\b')),
    ),
    'analysis_set': (
        ('itt', re.compile(r'(?i:\bintention[\s-]?to[\s-]?treat\b)|\bITT\b|意向性分析')),
        ('per_protocol', re.compile(r'(?i:\bper[\s-]?protocol\b)|\bPP\s+analysis\b|符合方案集')),
    ),
    'test_tail': (
        ('one_sided', re.compile(r'\bone[\s-]?(?:sided|tailed)\b|单侧检验', re.I)),
        ('two_sided', re.compile(r'\btwo[\s-]?(?:sided|tailed)\b|双侧检验', re.I)),
    ),
    'text_gen_metric': (
        ('bleu', re.compile(r'\bBLEU\b', re.I)),
        ('rouge', re.compile(r'\bROUGE(?:-[12L])?\b', re.I)),
        ('bertscore', re.compile(r'\bBERTScore\b', re.I)),
    ),
    'regression_metric': (
        ('rmse', re.compile(r'\bRMSE\b', re.I)),
        ('mae', re.compile(r'\bMAE\b', re.I)),
        ('r2', re.compile(r'\bR\^?2\b|(?i:R-squared)')),
    ),
}


def _extract_stat_signature(ctx_val: str, study: dict[str, Any], text: str) -> dict[str, Any]:
    combined = ' '.join(
        s for s in (
            ctx_val,
            _norm_ws(study.get('metric_name')),
            _norm_ws(study.get('statistical_metric')),
            _norm_ws(study.get('ci_definition')),
            text,
        ) if s
    )
    by_group: dict[str, set[str]] = {}
    for grp, pats in _STAT_METRIC_GROUPS.items():
        hits = {label for label, pat in pats if pat.search(combined)}
        if hits:
            by_group[grp] = hits
    # Generic F1 / Accuracy fallback if no specific aggregation matched
    if 'classification_agg' not in by_group:
        if re.search(r'\bF1(?:\s*score)?\b', combined, re.I):
            by_group['classification_agg'] = {'f1_generic'}
        elif re.search(r'\baccuracy\b|准确率', combined, re.I):
            by_group['classification_agg'] = {'accuracy_generic'}

    ci_levels = {int(m.group('ci_pct')) for m in _STANDALONE_CI_RE.finditer(combined)}
    for m in _RATIO_CI_RE.finditer(combined):
        if m.group('ci_pct'):
            ci_levels.add(int(m.group('ci_pct')))
    if isinstance(study.get('ci_level'), (int, float)):
        ci_levels.add(int(study['ci_level']))

    alphas: set[float] = set()
    if isinstance(study.get('p_threshold'), (int, float)):
        alphas.add(round(float(study['p_threshold']), 6))
    if isinstance(study.get('alpha'), (int, float)):
        alphas.add(round(float(study['alpha']), 6))
    for m in _ALPHA_RE.finditer(combined):
        try:
            alphas.add(round(float(m.group('val')), 6))
        except ValueError:
            pass

    reported = bool(ctx_val or by_group or ci_levels or alphas)
    return {
        'raw': ctx_val,
        'reported': reported,
        'explicit': bool(ctx_val or study.get('metric_name') or study.get('statistical_metric')),
        'by_group': by_group,
        'ci_levels': ci_levels,
        'alphas': alphas,
    }


def _compare_statistical_definitions(
    ctx_a: dict[str, Any],
    ctx_b: dict[str, Any],
    study_a: dict[str, Any],
    study_b: dict[str, Any],
    text_a: str,
    text_b: str,
) -> dict[str, Any]:
    sig_a = _extract_stat_signature(ctx_a['statistical_method'], study_a, text_a)
    sig_b = _extract_stat_signature(ctx_b['statistical_method'], study_b, text_b)

    if not sig_a['reported'] or not sig_b['reported']:
        return {'status': 'insufficient', 'explicit': False, 'reason': '一方或双方未报告统计口径或指标定义。'}

    diffs: list[str] = []
    matches: list[str] = []

    for grp in _STAT_METRIC_GROUPS:
        sa = sig_a['by_group'].get(grp, set())
        sb = sig_b['by_group'].get(grp, set())
        if sa and sb:
            if sa & sb:
                matches.append(f'{grp}:{sorted(sa & sb)[0]}')
            else:
                # Avoid calling generic f1 vs macro_f1 different unless both are explicit specific definitions
                if not ({'f1_generic', 'accuracy_generic'} & (sa | sb)):
                    diffs.append(f'{grp}: {sorted(sa)} vs {sorted(sb)}')
                elif ({'f1_generic'} == sa and 'accuracy_generic' in sb) or ({'accuracy_generic'} == sa and 'f1_generic' in sb):
                    diffs.append(f'{grp}: {sorted(sa)} vs {sorted(sb)}')

    if sig_a['ci_levels'] and sig_b['ci_levels'] and not (sig_a['ci_levels'] & sig_b['ci_levels']):
        diffs.append(f"CI level: {sorted(sig_a['ci_levels'])}% vs {sorted(sig_b['ci_levels'])}%")
    elif sig_a['ci_levels'] & sig_b['ci_levels']:
        matches.append(f"CI:{sorted(sig_a['ci_levels'] & sig_b['ci_levels'])[0]}%")

    if sig_a['alphas'] and sig_b['alphas'] and not (sig_a['alphas'] & sig_b['alphas']):
        diffs.append(f"alpha/p-threshold: {sorted(sig_a['alphas'])} vs {sorted(sig_b['alphas'])}")
    elif sig_a['alphas'] & sig_b['alphas']:
        matches.append(f"alpha:{sorted(sig_a['alphas'] & sig_b['alphas'])[0]}")

    if diffs:
        return {
            'status': 'different',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'details': diffs,
            'value_a': sig_a['raw'] or str({k: sorted(v) for k, v in sig_a['by_group'].items()}),
            'value_b': sig_b['raw'] or str({k: sorted(v) for k, v in sig_b['by_group'].items()}),
            'reason': f"统计口径或评价指标定义不一致（{'; '.join(diffs)}），数值不可直接等同为科学错误。",
        }

    if matches or (sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) >= 0.3):
        return {
            'status': 'compatible',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'matches': matches,
            'reason': '双方统计指标与显著性定义兼容。',
        }

    # Explicit non-empty statistical methods that do not overlap at all
    if sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) < 0.15:
        return {
            'status': 'different',
            'explicit': True,
            'details': [f"{sig_a['raw']} vs {sig_b['raw']}"],
            'value_a': sig_a['raw'],
            'value_b': sig_b['raw'],
            'reason': f"统计方法定义存在明显差异（{sig_a['raw']} vs {sig_b['raw']}）。",
        }

    return {'status': 'insufficient', 'explicit': False, 'reason': '统计定义信息不足以确认是否一致。'}


# --- Population Comparator ---
_AGE_RANGE_RE = re.compile(
    r'\b(?:ages?|aged)\s*(?P<lo>\d{1,2})\s*[-–—to]+\s*(?P<hi>\d{1,2})\b|'
    r'(?P<lo_zh>\d{1,2})\s*[-–—~至到]\s*(?P<hi_zh>\d{1,2})\s*岁',
    re.I,
)
_AGE_GE_RE = re.compile(
    r'\b(?:aged|ages?)\s*(?:>=?|≥)\s*(?P<lo>\d{1,2})\b|(?:>=?|≥|大于|超过)\s*(?P<lo_zh>\d{1,2})\s*岁',
    re.I,
)
_AGE_LE_RE = re.compile(
    r'\b(?:aged|ages?)\s*(?:<=?|≤|<)\s*(?P<hi>\d{1,2})\b|(?:<=?|≤|<|小于)\s*(?P<hi_zh>\d{1,2})\s*岁',
    re.I,
)

_POP_FACETS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    'age_bracket': (
        ('pediatric', re.compile(r'\b(?:pediatric|paediatric|children|child|infants?|neonatal|adolescents?)\b|儿科|儿童|青少年', re.I)),
        ('young_adult', re.compile(r'\b(?:young\s+adults?|college\s+students?)\b|青年(?:人群|成人)', re.I)),
        ('elderly', re.compile(r'\b(?:elderly|geriatric|older\s+adults?|seniors?|octogenarians?)\b|老年(?:人|患者)|高龄', re.I)),
        ('adult', re.compile(r'\b(?:adults?|adult\s+(?:patients?|populations?|cohorts?)|middle[\s-]?aged)\b|成人|成年|中年', re.I)),
    ),
    'species': (
        ('cell_line', re.compile(r'\b(?:cell\s+lines?|cultured\s+cells?|in\s+vitro\s+cells?)\b|细胞系|离体细胞', re.I)),
        ('animal_model', re.compile(r'\b(?:mice|mouse|murine|rats?|rodents?|animal\s+models?|porcine|zebrafish)\b|小鼠|大鼠|动物模型', re.I)),
        ('human', re.compile(r'\b(?:patients?|humans?|adults?|children|elderly|clinical\s+cohort|participants?|community\s+population)\b|患者|受试者|人群|临床队列', re.I)),
    ),
    'clinical_setting': (
        ('icu_critical', re.compile(r'\b(?:ICU|intensive\s+care|critically\s+ill)\b|重症监护|ICU', re.I)),
        ('high_risk_clinic', re.compile(r'\b(?:high[\s-]?risk|cardiology\s+clinic|tertiary\s+hospital|heart\s+failure|hypertensive|refractory)\b|高危|专科门诊|心衰|高血压', re.I)),
        ('community_healthy', re.compile(r'\b(?:healthy\s+(?:young\s+)?(?:adults?|volunteers?|community)|general\s+community|low[\s-]?risk\s+community)\b|健康(?:人群|社区)|低危社区', re.I)),
        ('outpatient', re.compile(r'\b(?:outpatients?|ambulatory)\b|门诊', re.I)),
        ('inpatient', re.compile(r'\b(?:inpatients?|hospitalized)\b|住院', re.I)),
    ),
    'language': (
        ('english', re.compile(r'\b(?:English[\s-]?only|English[\s-]?speaking|English\s+(?:corpus|papers?|texts?|documents?))\b|英文|英语', re.I)),
        ('chinese', re.compile(r'\b(?:Chinese[\s-]?only|Mandarin|Chinese\s+(?:corpus|papers?|texts?|clinical))\b|中文|汉语', re.I)),
        ('multilingual', re.compile(r'\b(?:multilingual|cross[\s-]?lingual|low[\s-]?resource\s+languages?)\b|多语种|多语言|低资源语言', re.I)),
    ),
    'domain': (
        ('biomedical', re.compile(r'\b(?:biomedical|clinical\s+(?:notes?|corpus|NER)|medical|PubMed|MIMIC)\b|生物医学|临床文本', re.I)),
        ('legal', re.compile(r'\b(?:legal|judicial|case\s+law|contracts?)\b|法律|司法', re.I)),
        ('finance', re.compile(r'\b(?:financial|finance|earnings\s+calls?|stock)\b|金融|财经', re.I)),
        ('news_general', re.compile(r'\b(?:Wikipedia|news\s+articles?|general[\s-]?domain|social\s+media|Twitter)\b|通用领域|新闻|百科', re.I)),
    ),
}


def _extract_age_interval(text: str) -> tuple[int, int] | None:
    m = _AGE_RANGE_RE.search(text)
    if m:
        lo_s = m.group('lo') or m.group('lo_zh')
        hi_s = m.group('hi') or m.group('hi_zh')
        lo, hi = int(lo_s), int(hi_s)
        return (min(lo, hi), max(lo, hi))
    m_ge = _AGE_GE_RE.search(text)
    if m_ge:
        lo_s = m_ge.group('lo') or m_ge.group('lo_zh')
        return (int(lo_s), 120)
    m_le = _AGE_LE_RE.search(text)
    if m_le:
        hi_s = m_le.group('hi') or m_le.group('hi_zh')
        return (0, int(hi_s))
    return None


def _extract_pop_signature(ctx_val: str, text: str) -> dict[str, Any]:
    # Prefer structured ctx_val; fall back to text if ctx_val empty
    source = ctx_val if ctx_val else text
    by_facet: dict[str, set[str]] = {}
    for facet, pats in _POP_FACETS.items():
        hits = {label for label, pat in pats if pat.search(source)}
        # If young_adult or elderly matched, strip generic 'adult' so young_adult vs elderly contrasts cleanly
        if facet == 'age_bracket' and ('young_adult' in hits or 'elderly' in hits or 'pediatric' in hits):
            if 'young_adult' in hits and 'adult' in hits:
                hits.discard('adult')
            if 'elderly' in hits and 'adult' in hits:
                hits.discard('adult')
        if hits:
            by_facet[facet] = hits

    age_interval = _extract_age_interval(source)
    if age_interval is not None and 'age_bracket' not in by_facet:
        lo, hi = age_interval
        if hi <= 17:
            by_facet['age_bracket'] = {'pediatric'}
        elif lo >= 65:
            by_facet['age_bracket'] = {'elderly'}
        elif hi <= 45 and lo >= 18:
            by_facet['age_bracket'] = {'young_adult'}
        else:
            by_facet['age_bracket'] = {'adult'}

    reported = bool(ctx_val or by_facet or age_interval is not None)
    return {
        'raw': ctx_val,
        'reported': reported,
        'explicit': bool(ctx_val),
        'by_facet': by_facet,
        'age_interval': age_interval,
    }


def _compare_populations(
    ctx_a: dict[str, Any],
    ctx_b: dict[str, Any],
    text_a: str,
    text_b: str,
) -> dict[str, Any]:
    sig_a = _extract_pop_signature(ctx_a['sample_population'], text_a)
    sig_b = _extract_pop_signature(ctx_b['sample_population'], text_b)

    if not sig_a['reported'] or not sig_b['reported']:
        return {'status': 'insufficient', 'explicit': False, 'reason': '一方或双方未报告样本人群/队列信息。'}

    diffs: list[str] = []
    matches: list[str] = []

    if sig_a['age_interval'] and sig_b['age_interval']:
        lo_a, hi_a = sig_a['age_interval']
        lo_b, hi_b = sig_b['age_interval']
        if hi_a < lo_b or hi_b < lo_a:
            diffs.append(f'age_interval: {lo_a}-{hi_a} vs {lo_b}-{hi_b}')
        else:
            matches.append(f'age_overlap:{max(lo_a, lo_b)}-{min(hi_a, hi_b)}')

    for facet in ('species', 'age_bracket', 'clinical_setting', 'language', 'domain'):
        sa = sig_a['by_facet'].get(facet, set())
        sb = sig_b['by_facet'].get(facet, set())
        if sa and sb:
            if sa & sb:
                matches.append(f'{facet}:{sorted(sa & sb)[0]}')
            else:
                diffs.append(f'{facet}: {sorted(sa)} vs {sorted(sb)}')

    if diffs:
        return {
            'status': 'different',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'details': diffs,
            'value_a': sig_a['raw'] or str({k: sorted(v) for k, v in sig_a['by_facet'].items()}),
            'value_b': sig_b['raw'] or str({k: sorted(v) for k, v in sig_b['by_facet'].items()}),
            'reason': f"研究样本人群/队列分布存在本质差异（{'; '.join(diffs)}），不同结果属人群异质性而非必然错误。",
        }

    if matches or (sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) >= 0.3):
        return {
            'status': 'compatible',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'matches': matches,
            'reason': '双方样本人群与目标队列可比。',
        }

    if sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) < 0.15:
        return {
            'status': 'different',
            'explicit': True,
            'details': [f"{sig_a['raw']} vs {sig_b['raw']}"],
            'value_a': sig_a['raw'],
            'value_b': sig_b['raw'],
            'reason': f"样本人群描述显著不同（{sig_a['raw']} vs {sig_b['raw']}）。",
        }

    return {'status': 'insufficient', 'explicit': False, 'reason': '样本人群细节不足以确认一致性。'}


# --- Experimental Condition Comparator ---
_DOSE_RE = re.compile(r'\b(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>(?i:mg|ug|μg|mcg|mL)|uM|μM|mM|g)\b')
_TEMP_RE = re.compile(r'(?P<val>-?\d+(?:\.\d+)?)\s*(?P<unit>°C|℃|°F|(?i:Kelvin)\b)|(?P<val_k>\d+(?:\.\d+)?)\s+(?P<unit_k>K)\b')
_DURATION_RE = re.compile(
    r'\b(?P<val>\d+(?:\.\d+)?)\s*[-]?\s*(?P<unit>hours?|hrs?|days?|weeks?|wks?|months?|years?|yrs?)\b|'
    r'(?P<val_zh>\d+(?:\.\d+)?)\s*(?P<unit_zh>小时|天|周|个月|年)',
    re.I,
)
_HYPERPARAM_RE = re.compile(
    r'\b(?P<key>temperature|temp|lr|learning[_\s-]?rate|batch[_\s-]?size|context[_\s-]?length|pH)\s*[:=]\s*(?P<val>\d+(?:\.\d+)?(?:e-?\d+)?[kKmM]?)',
    re.I,
)

_COND_FACETS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    'dose_level': (
        ('high_dose', re.compile(r'\bhigh[\s-]?dose\b|高剂量', re.I)),
        ('low_dose', re.compile(r'\blow[\s-]?dose\b|低剂量', re.I)),
    ),
    'environment': (
        ('in_vitro', re.compile(r'\b(?:in[\s-]?vitro|cell\s+assay|benchtop|controlled\s+lab)\b|体外|受控实验室', re.I)),
        ('clinical_real_world', re.compile(r'\b(?:real[\s-]?world|routine\s+clinical|clinical\s+practice|in[\s-]?vivo)\b|真实世界|常规临床|体内', re.I)),
    ),
    'supervision': (
        ('supervised', re.compile(r'\b(?:supervised\s+clinic|specialist[\s-]?supervised|hospital[\s-]?monitored)\b|专科监护|临床监督', re.I)),
        ('unsupervised', re.compile(r'\b(?:unsupervised|without\s+(?:clinical\s+)?supervision|home[\s-]?based\s+self)\b|无监护|居家无监督', re.I)),
    ),
    'prompt_regime': (
        ('zero_shot', re.compile(r'\bzero[\s-]?shot\b|零样本', re.I)),
        ('few_shot', re.compile(r'\bfew[\s-]?shot\b|少样本', re.I)),
        ('fine_tuned', re.compile(r'\bfine[\s-]?tun(?:ed|ing)\b|微调', re.I)),
    ),
    'retrieval_regime': (
        ('rag_open_book', re.compile(r'\b(?:RAG|retrieval[\s-]?augmented|open[\s-]?book|with\s+retrieval)\b|检索增强', re.I)),
        ('closed_book', re.compile(r'\b(?:closed[\s-]?book|without\s+retrieval|parametric[\s-]?only)\b|闭卷|无检索', re.I)),
    ),
    'horizon_level': (
        ('short_term', re.compile(r'\bshort[\s-]?term\b|短期', re.I)),
        ('long_term', re.compile(r'\blong[\s-]?term\b|长期', re.I)),
    ),
}


def _to_days(val: float, unit: str) -> float:
    u = unit.lower()
    if u.startswith(('hour', 'hr')) or u == '小时':
        return val / 24.0
    if u.startswith('day') or u == '天':
        return val
    if u.startswith(('week', 'wk')) or u == '周':
        return val * 7.0
    if u.startswith(('month', 'mo')) or u == '个月':
        return val * 30.0
    if u.startswith(('year', 'yr')) or u == '年':
        return val * 365.0
    return val


def _to_mg(val: float, unit: str) -> tuple[float, str]:
    u = unit.lower()
    if u == 'g':
        return val * 1000.0, 'mass_mg'
    if u == 'mg':
        return val, 'mass_mg'
    if u in ('ug', 'μg', 'mcg'):
        return val / 1000.0, 'mass_mg'
    if u == 'mm':
        return val * 1000.0, 'conc_um'
    if u in ('um', 'μm'):
        return val, 'conc_um'
    return val, u


def _to_celsius(val: float, unit: str) -> float:
    u = unit.upper()
    if u == 'K':
        return val - 273.15
    if 'F' in u:
        return (val - 32.0) * 5.0 / 9.0
    return val


def _parse_numeric_hp(raw: str) -> float | None:
    s = raw.strip().lower()
    mult = 1.0
    if s.endswith('k'):
        mult = 1_000.0
        s = s[:-1]
    elif s.endswith('m'):
        mult = 1_000_000.0
        s = s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def _extract_cond_signature(ctx_val: str, text: str) -> dict[str, Any]:
    source = ctx_val if ctx_val else text
    doses: dict[str, list[float]] = defaultdict(list)
    for m in _DOSE_RE.finditer(source):
        val, dim = _to_mg(float(m.group('val')), m.group('unit'))
        doses[dim].append(val)

    temps_c: list[float] = []
    for m in _TEMP_RE.finditer(source):
        if m.group('val') is not None:
            temps_c.append(_to_celsius(float(m.group('val')), m.group('unit')))
        elif m.group('val_k') is not None:
            temps_c.append(_to_celsius(float(m.group('val_k')), 'K'))

    durations_d: list[float] = []
    for m in _DURATION_RE.finditer(source):
        if m.group('val'):
            durations_d.append(_to_days(float(m.group('val')), m.group('unit')))
        elif m.group('val_zh'):
            durations_d.append(_to_days(float(m.group('val_zh')), m.group('unit_zh')))

    hyperparams: dict[str, float] = {}
    for m in _HYPERPARAM_RE.finditer(source):
        key = re.sub(r'[\s-]+', '_', m.group('key').lower())
        if key == 'temp':
            key = 'temperature'
        if key == 'learning_rate':
            key = 'lr'
        parsed = _parse_numeric_hp(m.group('val'))
        if parsed is not None:
            hyperparams[key] = parsed

    by_facet: dict[str, set[str]] = {}
    for facet, pats in _COND_FACETS.items():
        hits = {label for label, pat in pats if pat.search(source)}
        if hits:
            by_facet[facet] = hits

    reported = bool(ctx_val or doses or temps_c or durations_d or hyperparams or by_facet)
    return {
        'raw': ctx_val,
        'reported': reported,
        'explicit': bool(ctx_val),
        'doses': dict(doses),
        'temps_c': temps_c,
        'durations_d': durations_d,
        'hyperparams': hyperparams,
        'by_facet': by_facet,
    }


def _compare_experimental_conditions(
    ctx_a: dict[str, Any],
    ctx_b: dict[str, Any],
    text_a: str,
    text_b: str,
) -> dict[str, Any]:
    sig_a = _extract_cond_signature(ctx_a['experimental_condition'], text_a)
    sig_b = _extract_cond_signature(ctx_b['experimental_condition'], text_b)

    if not sig_a['reported'] or not sig_b['reported']:
        return {'status': 'insufficient', 'explicit': False, 'reason': '一方或双方未报告实验条件/剂量/时间窗口。'}

    diffs: list[str] = []
    matches: list[str] = []

    # Dosage comparison
    for dim in set(sig_a['doses']) & set(sig_b['doses']):
        da = max(sig_a['doses'][dim])
        db = max(sig_b['doses'][dim])
        ratio = max(da, db) / max(min(da, db), 1e-9)
        if ratio >= 2.0:
            diffs.append(f'dosage({dim}): {da:g} vs {db:g}')
        else:
            matches.append(f'dosage({dim}):compatible')

    # Temperature comparison
    if sig_a['temps_c'] and sig_b['temps_c']:
        ta, tb = sig_a['temps_c'][0], sig_b['temps_c'][0]
        if abs(ta - tb) >= 15.0:
            diffs.append(f'temperature: {ta:.1f}C vs {tb:.1f}C')
        else:
            matches.append('temperature:compatible')

    # Time horizon / follow-up duration comparison
    if sig_a['durations_d'] and sig_b['durations_d']:
        ha, hb = max(sig_a['durations_d']), max(sig_b['durations_d'])
        ratio = max(ha, hb) / max(min(ha, hb), 1e-9)
        if ratio >= 2.5:
            diffs.append(f'time_horizon: {ha:g}d vs {hb:g}d')
        else:
            matches.append('time_horizon:compatible')

    # Hyperparameter comparison
    for k in set(sig_a['hyperparams']) & set(sig_b['hyperparams']):
        va, vb = sig_a['hyperparams'][k], sig_b['hyperparams'][k]
        if k == 'ph':
            if abs(va - vb) >= 0.8:
                diffs.append(f'pH: {va:g} vs {vb:g}')
            else:
                matches.append('pH:compatible')
        elif k == 'temperature':
            if abs(va - vb) >= 0.3:
                diffs.append(f'temperature_param: {va:g} vs {vb:g}')
            else:
                matches.append('temperature_param:compatible')
        else:
            ratio = max(abs(va), abs(vb)) / max(min(abs(va), abs(vb)), 1e-12)
            if ratio >= 2.0:
                diffs.append(f'{k}: {va:g} vs {vb:g}')
            else:
                matches.append(f'{k}:compatible')

    # Qualitative condition facets
    for facet in _COND_FACETS:
        sa = sig_a['by_facet'].get(facet, set())
        sb = sig_b['by_facet'].get(facet, set())
        if sa and sb:
            if sa & sb:
                matches.append(f'{facet}:{sorted(sa & sb)[0]}')
            else:
                diffs.append(f'{facet}: {sorted(sa)} vs {sorted(sb)}')

    if diffs:
        return {
            'status': 'different',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'details': diffs,
            'value_a': sig_a['raw'] or '; '.join(diffs),
            'value_b': sig_b['raw'] or '; '.join(diffs),
            'reason': f"实验条件存在实质差异（{'; '.join(diffs)}），表观结果分歧不能直接归咎为研究错误。",
        }

    if matches or (sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) >= 0.3):
        return {
            'status': 'compatible',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'matches': matches,
            'reason': '双方实验条件与观察窗口可比。',
        }

    if sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) < 0.15:
        return {
            'status': 'different',
            'explicit': True,
            'details': [f"{sig_a['raw']} vs {sig_b['raw']}"],
            'value_a': sig_a['raw'],
            'value_b': sig_b['raw'],
            'reason': f"实验条件显著不同（{sig_a['raw']} vs {sig_b['raw']}）。",
        }

    return {'status': 'insufficient', 'explicit': False, 'reason': '实验条件细节不足以确认一致性。'}


# --- Method / Study Design Comparator ---
_METHOD_FACETS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    'study_design': (
        ('rct', re.compile(r'\b(?:randomized\s+(?:controlled\s+|intervention\s+)?trial|randomised\s+controlled\s+trial|RCT|double[\s-]?blind|placebo[\s-]?controlled)\b|随机对照试验|随机干预试验|双盲', re.I)),
        ('mendelian_randomization', re.compile(r'\b(?:Mendelian\s+randomization|genetic\s+instrumental\s+variable)\b|孟德尔随机化', re.I)),
        ('observational', re.compile(r'\b(?:observational|retrospective\s+cohort|prospective\s+cohort|cross[\s-]?sectional|case[\s-]?control|correlational|epidemiological\s+survey)\b|观察性研究|回顾性队列|横断面', re.I)),
        ('simulation', re.compile(r'\b(?:in[\s-]?silico|simulation|Monte\s+Carlo|synthetic\s+benchmark|DFT\s+simulation)\b|仿真|模拟实验', re.I)),
        ('meta_analysis', re.compile(r'\b(?:meta[\s-]?analysis|systematic\s+review)\b|荟萃分析|系统综述', re.I)),
        ('benchmark_eval', re.compile(r'\b(?:benchmark\s+evaluation|held[\s-]?out\s+test\s+set|supervised\s+evaluation)\b|基准评测', re.I)),
    ),
    'instrument': (
        ('self_report', re.compile(r'\b(?:self[\s-]?reported|questionnaire|food\s+frequency\s+questionnaire|survey\s+recall)\b|自报问卷|食物频率问卷', re.I)),
        ('objective_biomarker', re.compile(r'\b(?:objective\s+biomarker|serum\s+assay|blood\s+biomarker|mass\s+spectrometry|wearable\s+sensor|actigraphy|ECG\s+patch)\b|客观生物标志物|可穿戴传感器', re.I)),
        ('human_eval', re.compile(r'\b(?:human\s+expert\s+annotation|clinical\s+adjudication|human\s+evaluation)\b|人工专家评估', re.I)),
        ('llm_judge', re.compile(r'\b(?:LLM[\s-]?as[\s-]?a[\s-]?judge|automated\s+LLM\s+grading)\b|大模型自动评审', re.I)),
    ),
    'architecture': (
        ('bm25_lexical', re.compile(r'\b(?:BM25|TF[\s-]?IDF|lexical\s+retriever)\b', re.I)),
        ('dense_biencoder', re.compile(r'\b(?:bi[\s-]?encoder|dense\s+retrieval|DPR)\b', re.I)),
        ('cross_encoder', re.compile(r'\b(?:cross[\s-]?encoder|reranker)\b', re.I)),
        ('cnn_backbone', re.compile(r'\b(?:CNN|ResNet|ConvNet|U[\s-]?Net)\b', re.I)),
        ('transformer_backbone', re.compile(r'\b(?:Transformer|RoBERTa|BERT|ViT|Vision\s+Transformer|GPT|LLaMA)\b', re.I)),
        ('tree_ensemble', re.compile(r'\b(?:Random\s+Forest|XGBoost|LightGBM|gradient\s+boosted)\b', re.I)),
    ),
}


def _extract_method_signature(ctx_val: str, text: str) -> dict[str, Any]:
    source = ctx_val if ctx_val else text
    by_facet: dict[str, set[str]] = {}
    for facet, pats in _METHOD_FACETS.items():
        hits = {label for label, pat in pats if pat.search(source)}
        if hits:
            by_facet[facet] = hits
    reported = bool(ctx_val or by_facet)
    return {
        'raw': ctx_val,
        'reported': reported,
        'explicit': bool(ctx_val),
        'by_facet': by_facet,
    }


def _compare_methods(
    ctx_a: dict[str, Any],
    ctx_b: dict[str, Any],
    text_a: str,
    text_b: str,
) -> dict[str, Any]:
    sig_a = _extract_method_signature(ctx_a['study_design'], text_a)
    sig_b = _extract_method_signature(ctx_b['study_design'], text_b)

    if not sig_a['reported'] or not sig_b['reported']:
        return {'status': 'insufficient', 'explicit': False, 'reason': '一方或双方未报告研究设计/测量工具/模型架构。'}

    diffs: list[str] = []
    matches: list[str] = []

    for facet in ('study_design', 'instrument', 'architecture'):
        sa = sig_a['by_facet'].get(facet, set())
        sb = sig_b['by_facet'].get(facet, set())
        if sa and sb:
            if sa & sb:
                matches.append(f'{facet}:{sorted(sa & sb)[0]}')
            else:
                diffs.append(f'{facet}: {sorted(sa)} vs {sorted(sb)}')

    if diffs:
        return {
            'status': 'different',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'details': diffs,
            'value_a': sig_a['raw'] or str({k: sorted(v) for k, v in sig_a['by_facet'].items()}),
            'value_b': sig_b['raw'] or str({k: sorted(v) for k, v in sig_b['by_facet'].items()}),
            'reason': f"研究设计或测量方法/模型架构存在显著差异（{'; '.join(diffs)}），属方法学差异而非必然研究错误。",
        }

    if matches or (sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) >= 0.3):
        return {
            'status': 'compatible',
            'explicit': bool(sig_a['explicit'] and sig_b['explicit']),
            'matches': matches,
            'reason': '双方研究设计与方法学设置可比。',
        }

    if sig_a['raw'] and sig_b['raw'] and _jaccard_tokens(sig_a['raw'], sig_b['raw']) < 0.15:
        return {
            'status': 'different',
            'explicit': True,
            'details': [f"{sig_a['raw']} vs {sig_b['raw']}"],
            'value_a': sig_a['raw'],
            'value_b': sig_b['raw'],
            'reason': f"研究方法描述显著不同（{sig_a['raw']} vs {sig_b['raw']}）。",
        }

    return {'status': 'insufficient', 'explicit': False, 'reason': '方法学信息不足以确认是否一致。'}


# ---------------------------------------------------------------------------
# Structural Detectors: Same-Study Version Shift & Meta-Analysis Overlap
# ---------------------------------------------------------------------------
def _version_rank(version_tag: str, year: int | None = None) -> tuple[int, int, str]:
    low = _norm_ws(version_tag).lower()
    # Published / camera-ready ranks above preprint / arXiv versions
    is_published = 1 if any(k in low for k in ('published', 'journal', 'camera', 'acl', 'neurips', 'icml', 'iclr', 'nature', 'lancet', 'nejm', 'jama', 'final')) else 0
    m_v = re.search(r'v(\d+)', low)
    vnum = int(m_v.group(1)) if m_v else (99 if is_published else 1)
    yr = year if isinstance(year, int) else 0
    return (is_published, vnum, f'{yr:04d}:{low}')


def detect_same_study_version_shift(
    study_a: dict[str, Any],
    study_b: dict[str, Any],
) -> dict[str, Any]:
    """Detect whether two records represent different versions of the same canonical study
    and summarize any headline numeric or claim-direction shifts."""
    pid_a = str(study_a.get('paper_id') or study_a.get('study_id') or study_a.get('id') or 'A')
    pid_b = str(study_b.get('paper_id') or study_b.get('study_id') or study_b.get('id') or 'B')

    canon_a = _norm_ws(study_a.get('canonical_study_id')).lower()
    canon_b = _norm_ws(study_b.get('canonical_study_id')).lower()
    ax_a = _strip_arxiv_version(_safe_arxiv(study_a.get('arxiv_id') or study_a.get('arxiv')))
    ax_b = _strip_arxiv_version(_safe_arxiv(study_b.get('arxiv_id') or study_b.get('arxiv')))
    doi_a = _safe_doi(study_a.get('doi'))
    doi_b = _safe_doi(study_b.get('doi'))
    ver_a = _norm_ws(study_a.get('version_tag') or (study_a.get('research_context') or {}).get('version_tag') or study_a.get('version_id') or 'v1')
    ver_b = _norm_ws(study_b.get('version_tag') or (study_b.get('research_context') or {}).get('version_tag') or study_b.get('version_id') or 'v1')

    version_of_a = _norm_ws(study_a.get('version_of'))
    version_of_b = _norm_ws(study_b.get('version_of'))

    title_a = _norm_ws(study_a.get('title'))
    title_b = _norm_ws(study_b.get('title'))
    auth_a = {_author_surname(x) for x in _as_str_list(study_a.get('authors')) if _author_surname(x)}
    auth_b = {_author_surname(x) for x in _as_str_list(study_b.get('authors')) if _author_surname(x)}

    same_canonical = False
    canonical_id = ''
    if canon_a and canon_a == canon_b:
        same_canonical = True
        canonical_id = canon_a
    elif version_of_a and version_of_a == pid_b:
        same_canonical = True
        canonical_id = pid_b
    elif version_of_b and version_of_b == pid_a:
        same_canonical = True
        canonical_id = pid_a
    elif ax_a and ax_a == ax_b:
        same_canonical = True
        canonical_id = f'arxiv:{ax_a}'
    elif doi_a and doi_a == doi_b and ver_a.lower() != ver_b.lower():
        same_canonical = True
        canonical_id = f'doi:{doi_a}'
    elif (
        title_a and title_b
        and _jaccard_tokens(title_a, title_b) >= 0.85
        and bool(auth_a & auth_b)
        and ver_a.lower() != ver_b.lower()
    ):
        same_canonical = True
        canonical_id = f'title:{_slug(title_a, 32)}'

    if not same_canonical or ver_a.lower() == ver_b.lower():
        return {'detected': False}

    # Order from older -> newer version
    rank_a = _version_rank(ver_a, study_a.get('year'))
    rank_b = _version_rank(ver_b, study_b.get('year'))
    if version_of_a == pid_b or rank_a > rank_b:
        older, newer = study_b, study_a
        older_id, newer_id = pid_b, pid_a
        from_ver, to_ver = ver_b, ver_a
    else:
        older, newer = study_a, study_b
        older_id, newer_id = pid_a, pid_b
        from_ver, to_ver = ver_a, ver_b

    eff_old = _extract_effect_profile(older)
    eff_new = _extract_effect_profile(newer)
    div = _evaluate_divergence(eff_old, eff_new)

    numeric_changes: list[dict[str, Any]] = []
    if eff_old['metric_value'] is not None and eff_new['metric_value'] is not None:
        if abs(eff_old['metric_value'] - eff_new['metric_value']) > 1e-6:
            numeric_changes.append({
                'from_value': eff_old['metric_value'],
                'to_value': eff_new['metric_value'],
                'delta': round(eff_new['metric_value'] - eff_old['metric_value'], 4),
                'unit': eff_new['metric_unit'] or eff_old['metric_unit'],
            })

    claim_direction_changed = bool(div['polarity_opposed'])
    headline_changed = bool(numeric_changes or claim_direction_changed or div['disjoint_ci'])

    return {
        'detected': True,
        'canonical_study_id': canonical_id,
        'older_paper_id': older_id,
        'newer_paper_id': newer_id,
        'from_version': from_ver,
        'to_version': to_ver,
        'headline_changed': headline_changed,
        'numeric_changes': numeric_changes,
        'claim_direction_changed': claim_direction_changed,
        'from_direction': eff_old['direction'],
        'to_direction': eff_new['direction'],
        'summary': (
            f"同一研究 {canonical_id} 跨版本演变（{from_ver} -> {to_ver}）："
            + (
                f"核心数值变动 {numeric_changes[0]['from_value']} -> {numeric_changes[0]['to_value']}{numeric_changes[0]['unit']}；"
                if numeric_changes else ''
            )
            + (
                f"结论方向由 {eff_old['direction']} 变为 {eff_new['direction']}。"
                if claim_direction_changed else '版本内容发生更新，严禁将两版重复计为独立证据源。'
            )
        ),
    }


def _is_meta_analysis_study(study: dict[str, Any]) -> bool:
    st = _norm_ws(study.get('study_type') or study.get('study_design') or (study.get('research_context') or {}).get('study_design')).lower()
    if any(k in st for k in ('meta_analysis', 'meta-analysis', 'systematic_review', 'systematic review', '荟萃分析', '系统综述')):
        return True
    if _as_list(study.get('included_studies')) or _as_list(study.get('included_study_ids')):
        return True
    title = _norm_ws(study.get('title')).lower()
    return bool(re.search(r'\b(?:meta[\s-]?analysis|systematic\s+review)\b|荟萃分析|系统综述', title, re.I))


def _paper_match_tokens(study: dict[str, Any]) -> set[str]:
    toks: set[str] = set()
    for k in ('paper_id', 'study_id', 'id', 'reference_id', 'source_key', 'canonical_study_id', 'trial_id', 'cohort_id'):
        v = _norm_ws(study.get(k)).lower()
        if v:
            toks.add(v)
    doi = _safe_doi(study.get('doi'))
    if doi:
        toks.add(doi.lower())
        toks.add(f'doi:{doi.lower()}')
    ax = _strip_arxiv_version(_safe_arxiv(study.get('arxiv_id') or study.get('arxiv')))
    if ax:
        toks.add(ax)
        toks.add(f'arxiv:{ax}')
    pmc = _safe_pmc(study.get('pmc_id') or study.get('pmcid'))
    if pmc:
        toks.add(pmc.lower())
    title = _norm_ws(study.get('title')).lower()
    if len(title) >= 10:
        toks.add(title)
    return toks


def detect_meta_analysis_primary_overlap(
    study_a: dict[str, Any],
    study_b: dict[str, Any],
) -> dict[str, Any]:
    """Detect when one study is a meta-analysis / systematic review that includes the other primary study."""
    pid_a = str(study_a.get('paper_id') or study_a.get('study_id') or study_a.get('id') or 'A')
    pid_b = str(study_b.get('paper_id') or study_b.get('study_id') or study_b.get('id') or 'B')

    for meta_obj, meta_id, prim_obj, prim_id in (
        (study_a, pid_a, study_b, pid_b),
        (study_b, pid_b, study_a, pid_a),
    ):
        if not _is_meta_analysis_study(meta_obj):
            continue
        included_raw = (
            _as_str_list(meta_obj.get('included_studies'))
            + _as_str_list(meta_obj.get('included_study_ids'))
            + _as_str_list(meta_obj.get('primary_study_ids'))
        )
        included_norm = {x.lower() for x in included_raw}
        prim_tokens = _paper_match_tokens(prim_obj)

        matched = sorted(included_norm & prim_tokens)
        if not matched:
            # Also check textual mention of primary trial ID or first author + year inside meta-analysis inclusion text
            meta_blob = _record_full_blob(meta_obj).lower()
            if re.search(r'\b(?:includ(?:ed|ing|es)|pooled|synthesiz(?:ed|ing)|meta[\s-]?analysis\s+of)\b|纳入|汇总', meta_blob):
                prim_trial = _norm_ws(prim_obj.get('trial_id') or prim_obj.get('cohort_id')).lower()
                if prim_trial and len(prim_trial) >= 5 and prim_trial in meta_blob:
                    matched = [prim_trial]
                else:
                    # Check explicit citation + first author surname & year
                    cites_norm = {x.lower() for x in _as_str_list(meta_obj.get('cites'))}
                    if cites_norm & prim_tokens:
                        matched = sorted(cites_norm & prim_tokens)

        if matched:
            return {
                'detected': True,
                'meta_analysis_paper_id': meta_id,
                'primary_study_paper_id': prim_id,
                'matched_identifiers': matched,
                'double_count_warning': (
                    f'荟萃分析 {meta_id} 已纳入原始研究 {prim_id}（匹配标识：{", ".join(matched)}），'
                    '在计算有效独立证据源数量时严禁重复计数。'
                ),
            }

    return {'detected': False}


# ---------------------------------------------------------------------------
# 6-Class Non-Naïve Conflict Attribution (`classify_cross_paper_conflict`)
# ---------------------------------------------------------------------------
def classify_cross_paper_conflict(
    study_a: dict[str, Any],
    study_b: dict[str, Any],
) -> dict[str, Any]:
    """Classify divergence between two study claims/results into 6 epistemically sound classes.

    Enforces "Different results != Research error":
      1. `true_evidence_conflict`
      2. `condition_difference`
      3. `population_difference`
      4. `method_difference`
      5. `statistical_definition_difference`
      6. `indeterminate` (advises human review when context is insufficient)

    Also detects `same_study_version_shift` and `meta_analysis_primary_overlap`.
    """
    pid_a = str(study_a.get('paper_id') or study_a.get('study_id') or study_a.get('id') or 'study_a')
    pid_b = str(study_b.get('paper_id') or study_b.get('study_id') or study_b.get('id') or 'study_b')

    ctx_a = extract_research_context(study_a)
    ctx_b = extract_research_context(study_b)
    text_a = _record_full_blob(study_a)
    text_b = _record_full_blob(study_b)

    eff_a = _extract_effect_profile(study_a)
    eff_b = _extract_effect_profile(study_b)
    divergence = _evaluate_divergence(eff_a, eff_b)

    version_shift = detect_same_study_version_shift(study_a, study_b)
    meta_overlap = detect_meta_analysis_primary_overlap(study_a, study_b)

    stat_cmp = _compare_statistical_definitions(ctx_a, ctx_b, study_a, study_b, text_a, text_b)
    pop_cmp = _compare_populations(ctx_a, ctx_b, text_a, text_b)
    cond_cmp = _compare_experimental_conditions(ctx_a, ctx_b, text_a, text_b)
    meth_cmp = _compare_methods(ctx_a, ctx_b, text_a, text_b)

    comparisons = {
        'statistical_definition_difference': stat_cmp,
        'population_difference': pop_cmp,
        'condition_difference': cond_cmp,
        'method_difference': meth_cmp,
    }

    detected_differences: list[dict[str, Any]] = []
    compatible_dimensions: list[str] = []
    insufficient_dimensions: list[str] = []

    priority_order = (
        'statistical_definition_difference',
        'population_difference',
        'condition_difference',
        'method_difference',
    )
    for cls_name in priority_order:
        cmp_res = comparisons[cls_name]
        if cmp_res['status'] == 'different':
            detected_differences.append({
                'conflict_class': cls_name,
                'explicit': bool(cmp_res.get('explicit')),
                'details': cmp_res.get('details', []),
                'value_a': cmp_res.get('value_a', ''),
                'value_b': cmp_res.get('value_b', ''),
                'reason': cmp_res.get('reason', ''),
            })
        elif cmp_res['status'] == 'compatible':
            compatible_dimensions.append(cls_name)
        else:
            insufficient_dimensions.append(cls_name)

    jump_coordinates = {
        'study_a': {
            'paper_id': pid_a,
            'paragraph_id': str(study_a.get('paragraph_id') or study_a.get('source_page_or_para') or 'P1'),
            'node_id': str(study_a.get('node_id') or f'paper:{pid_a}'),
            'ticket_hint': str(study_a.get('ticket_hint') or f'cross-paper-review:{pid_a}'),
        },
        'study_b': {
            'paper_id': pid_b,
            'paragraph_id': str(study_b.get('paragraph_id') or study_b.get('source_page_or_para') or 'P1'),
            'node_id': str(study_b.get('node_id') or f'paper:{pid_b}'),
            'ticket_hint': str(study_b.get('ticket_hint') or f'cross-paper-review:{pid_b}'),
        },
    }

    # If no divergence at all and no headline version shift
    if not divergence['has_divergence'] and not (version_shift['detected'] and version_shift.get('headline_changed')):
        return {
            'schema': SCHEMA_NETWORK_V2,
            'study_a_id': pid_a,
            'study_b_id': pid_b,
            'conflict_class': 'aligned_no_conflict',
            'conflict_label_zh': CONFLICT_CLASS_LABELS_ZH['aligned_no_conflict'],
            'edge_type': 'supported_by',
            'is_divergent': False,
            'is_true_conflict': False,
            'is_research_error': False,
            'human_review_required': False,
            'divergence': divergence,
            'detected_differences': detected_differences,
            'compatible_dimensions': compatible_dimensions,
            'missing_context_dimensions': insufficient_dimensions,
            'same_study_version_shift': version_shift,
            'meta_analysis_primary_overlap': meta_overlap,
            'jump_coordinates': jump_coordinates,
            'paper_id': pid_a,
            'paragraph_id': jump_coordinates['study_a']['paragraph_id'],
            'ticket_hint': jump_coordinates['study_a']['ticket_hint'],
            'explanation': '两项研究的核心结论方向与数值区间兼容，未检出实质性分歧。',
            'epistemic_notice': DIFFERENT_RESULTS_NOTICE,
        }

    # Divergent results -> Non-Naïve 6-Class Attribution
    if detected_differences:
        # Prefer explicit structured field difference over text-only inferred difference, preserving priority_order
        detected_differences.sort(key=lambda d: (0 if d['explicit'] else 1, priority_order.index(d['conflict_class'])))
        primary_diff = detected_differences[0]
        conflict_class = primary_diff['conflict_class']
        edge_type = CONFLICT_CLASS_TO_EDGE[conflict_class]
        return {
            'schema': SCHEMA_NETWORK_V2,
            'study_a_id': pid_a,
            'study_b_id': pid_b,
            'conflict_class': conflict_class,
            'conflict_label_zh': CONFLICT_CLASS_LABELS_ZH[conflict_class],
            'edge_type': edge_type,
            'is_divergent': True,
            'is_true_conflict': False,
            'is_research_error': False,
            'human_review_required': False,
            'divergence': divergence,
            'detected_differences': detected_differences,
            'secondary_differences': detected_differences[1:],
            'compatible_dimensions': compatible_dimensions,
            'missing_context_dimensions': insufficient_dimensions,
            'same_study_version_shift': version_shift,
            'meta_analysis_primary_overlap': meta_overlap,
            'jump_coordinates': jump_coordinates,
            'paper_id': pid_a,
            'paragraph_id': jump_coordinates['study_a']['paragraph_id'],
            'ticket_hint': jump_coordinates['study_a']['ticket_hint'],
            'explanation': (
                f"检出表观结果分歧，归因为【{CONFLICT_CLASS_LABELS_ZH[conflict_class]}】而非必然研究错误："
                f"{primary_diff['reason']}"
            ),
            'epistemic_notice': DIFFERENT_RESULTS_NOTICE,
        }

    # Check context sufficiency BEFORE ever declaring `true_evidence_conflict`
    restricted_without_context = (
        (ctx_a['access_level'] in ('metadata_only', 'restricted_access') and len(compatible_dimensions) < 2)
        or (ctx_b['access_level'] in ('metadata_only', 'restricted_access') and len(compatible_dimensions) < 2)
    )
    # Same-study version shift inherently shares study identity, so >= 1 compatible dimension (e.g. same metric/design) suffices
    min_compat_required = 1 if (version_shift['detected'] and version_shift.get('headline_changed')) else 2
    context_insufficient = (
        restricted_without_context
        or len(compatible_dimensions) < min_compat_required
        or (eff_a['direction'] == 'unknown' and eff_b['direction'] == 'unknown' and not divergence['numeric_divergence'])
    )

    if context_insufficient:
        return {
            'schema': SCHEMA_NETWORK_V2,
            'study_a_id': pid_a,
            'study_b_id': pid_b,
            'conflict_class': 'indeterminate',
            'conflict_label_zh': CONFLICT_CLASS_LABELS_ZH['indeterminate'],
            'edge_type': None,
            'is_divergent': True,
            'is_true_conflict': False,
            'is_research_error': False,
            'human_review_required': True,
            'divergence': divergence,
            'detected_differences': [],
            'secondary_differences': [],
            'compatible_dimensions': compatible_dimensions,
            'missing_context_dimensions': insufficient_dimensions,
            'same_study_version_shift': version_shift,
            'meta_analysis_primary_overlap': meta_overlap,
            'jump_coordinates': jump_coordinates,
            'paper_id': pid_a,
            'paragraph_id': jump_coordinates['study_a']['paragraph_id'],
            'ticket_hint': jump_coordinates['study_a']['ticket_hint'],
            'explanation': (
                '两项研究报告的结果存在表观分歧，但已披露的样本人群、实验条件、研究设计或统计口径信息不足'
                f'（缺失维度：{", ".join(insufficient_dimensions)}），无法确认系真实证据冲突还是语境差异，'
                '系统诚实标注为 indeterminate 并建议人工审稿复核。'
            ),
            'review_advice': '请人工核查两篇文献的原始受试群体、实验条件、研究设计与统计口径，切勿草率判定为研究错误。',
            'epistemic_notice': DIFFERENT_RESULTS_NOTICE,
        }

    # EA-11 guard: Before declaring positive-vs-null (or negative-vs-null) a true_evidence_conflict,
    # check whether both studies report same-direction point estimates (OR/HR/RR/MD/SMD) with overlapping
    # 95% CIs (p-value dichotomania / sample-size precision difference rather than real contradiction).
    dir_pair = {eff_a['direction'], eff_b['direction']}
    if (
        dir_pair in ({'positive', 'null'}, {'negative', 'null'})
        and not divergence['disjoint_ci']
        and not divergence['numeric_divergence']
        and not (version_shift['detected'] and version_shift.get('headline_changed'))
        and eff_a['ci_low'] is not None and eff_a['ci_high'] is not None
        and eff_b['ci_low'] is not None and eff_b['ci_high'] is not None
    ):
        est_a = eff_a['ratio_value'] if eff_a['ratio_value'] is not None else eff_a['metric_value']
        est_b = eff_b['ratio_value'] if eff_b['ratio_value'] is not None else eff_b['metric_value']
        if est_a is not None and est_b is not None:
            is_ratio_m = (
                eff_a.get('ratio_measure') in ('OR', 'HR', 'RR')
                or eff_b.get('ratio_measure') in ('OR', 'HR', 'RR')
                or eff_a.get('metric_unit') in ('or', 'hr', 'rr')
                or eff_b.get('metric_unit') in ('or', 'hr', 'rr')
            )
            null_v = 1.0 if is_ratio_m else 0.0
            same_dir = (est_a - null_v) * (est_b - null_v) > 0
            cis_overlap = min(eff_a['ci_high'], eff_b['ci_high']) >= max(eff_a['ci_low'], eff_b['ci_low'])
            if same_dir and cis_overlap:
                meas_lbl = eff_a.get('ratio_measure') or eff_b.get('ratio_measure') or 'estimate'
                return {
                    'schema': SCHEMA_NETWORK_V2,
                    'study_a_id': pid_a,
                    'study_b_id': pid_b,
                    'conflict_class': 'indeterminate',
                    'conflict_label_zh': CONFLICT_CLASS_LABELS_ZH['indeterminate'],
                    'edge_type': None,
                    'is_divergent': False,
                    'is_true_conflict': False,
                    'is_research_error': False,
                    'precision_difference_detected': True,
                    'human_review_required': True,
                    'divergence': divergence,
                    'detected_differences': [],
                    'secondary_differences': [],
                    'compatible_dimensions': compatible_dimensions,
                    'missing_context_dimensions': insufficient_dimensions,
                    'same_study_version_shift': version_shift,
                    'meta_analysis_primary_overlap': meta_overlap,
                    'jump_coordinates': jump_coordinates,
                    'paper_id': pid_a,
                    'paragraph_id': jump_coordinates['study_a']['paragraph_id'],
                    'ticket_hint': jump_coordinates['study_a']['ticket_hint'],
                    'explanation': (
                        f'两项研究在点估计方向上一致（{meas_lbl}: {est_a} vs {est_b}，同侧于无效值 {null_v}），'
                        f'且 95% CI 重叠（[{eff_a["ci_low"]}, {eff_a["ci_high"]}] vs [{eff_b["ci_low"]}, {eff_b["ci_high"]}]）；'
                        '仅因显著性阈值（如 p < 0.05 vs p ≥ 0.05）二分法造成表观“显著 vs 不显著”差异，'
                        '反映样本量/统计精度差异而非真实证据冲突，归类为 indeterminate 并建议结合效应量与合并估计复核。'
                    ),
                    'review_advice': '请勿仅凭 p=0.05 阈值二分法将同方向、置信区间重叠的两项研究判为真实冲突；建议检查样本量与统计效能。',
                    'epistemic_notice': DIFFERENT_RESULTS_NOTICE,
                }

    # Genuine scientific evidence conflict: same subject, compatible context, opposing direction or incompatible numerics
    conflict_reason_bits: list[str] = []
    if divergence['polarity_opposed']:
        conflict_reason_bits.append(f"效应方向相反（{divergence['direction_a']} vs {divergence['direction_b']}）")
    if divergence['disjoint_ci']:
        conflict_reason_bits.append(
            f"置信区间完全不重叠（[{eff_a['ci_low']}, {eff_a['ci_high']}] vs [{eff_b['ci_low']}, {eff_b['ci_high']}]）"
        )
    if divergence['numeric_divergence'] and divergence['numeric_delta']:
        nd = divergence['numeric_delta']
        conflict_reason_bits.append(f"同口径核心数值显著偏离（{nd['value_a']} vs {nd['value_b']}{nd['unit']}）")
    if version_shift['detected'] and version_shift.get('headline_changed'):
        conflict_reason_bits.append(version_shift['summary'])

    return {
        'schema': SCHEMA_NETWORK_V2,
        'study_a_id': pid_a,
        'study_b_id': pid_b,
        'conflict_class': 'true_evidence_conflict',
        'conflict_label_zh': CONFLICT_CLASS_LABELS_ZH['true_evidence_conflict'],
        'edge_type': 'contradicted_by',
        'is_divergent': True,
        'is_true_conflict': True,
        'is_research_error': False,  # Even true conflict triggers replication audit, not automated fraud accusation
        'requires_replication_audit': True,
        'human_review_required': True,
        'divergence': divergence,
        'detected_differences': [],
        'secondary_differences': [],
        'compatible_dimensions': compatible_dimensions,
        'missing_context_dimensions': insufficient_dimensions,
        'same_study_version_shift': version_shift,
        'meta_analysis_primary_overlap': meta_overlap,
        'jump_coordinates': jump_coordinates,
        'paper_id': pid_a,
        'paragraph_id': jump_coordinates['study_a']['paragraph_id'],
        'ticket_hint': jump_coordinates['study_a']['ticket_hint'],
        'explanation': (
            f"在可比研究语境（兼容维度：{', '.join(compatible_dimensions)}）下检出真实证据冲突："
            + '；'.join(conflict_reason_bits)
            + '。建议触发可重复性核查与原始方案/数据审阅。'
        ),
        'epistemic_notice': DIFFERENT_RESULTS_NOTICE,
    }


# ---------------------------------------------------------------------------
# 7-Signal Evidence Independence Analyzer (`analyze_evidence_independence`)
# ---------------------------------------------------------------------------
_REUSE_TEXT_RE = re.compile(
    r'\b(?:secondary\s+(?:re-?)?analysis\s+of|re-?analy(?:zing|sis)\s+(?:of\s+)?(?:individual\s+patient\s+)?data\s+from|'
    r'reuses?\s+(?:individual\s+patient\s+)?data\s+from|derived\s+from\s+(?:the\s+same\s+)?(?:cohort|dataset|trial)|'
    r'extended\s+(?:subgroup\s+)?analysis\s+of\s+the\s+same\s+(?:cohort|dataset|trial)|'
    r'follow[\s-]?up\s+analysis\s+of\s+the\s+same\s+cohort|same\s+underlying\s+(?:cohort|dataset|patient\s+data))\b|'
    r'二次(?:再)?分析|复用.{0,12}(?:数据|队列)|基于同一(?:队列|数据集|试验)的(?:衍生|扩展|后续)分析',
    re.I,
)
_YEAR_SPAN_RE = re.compile(r'\b((?:19|20)\d{2})\s*[-–—to/]+\s*((?:19|20)\d{2})\b')
_SINGLE_YEAR_RE = re.compile(r'\b((?:19|20)\d{2})\b')


def _norm_id_set(values: list[str]) -> set[str]:
    out: set[str] = set()
    for v in values:
        cleaned = re.sub(r'\s+', ' ', v.strip().lower()).strip('.,;:()[]{}')
        if cleaned and cleaned not in _UNSPECIFIED_TOKENS and len(cleaned) >= 2:
            out.add(cleaned)
    return out


def _extract_independence_profile(paper: dict[str, Any], index: int) -> dict[str, Any]:
    pid = str(paper.get('paper_id') or paper.get('study_id') or paper.get('id') or paper.get('reference_id') or f'P{index}')
    blob = _record_full_blob(paper)

    # 1. Dataset signal
    ds_raw = (
        _as_str_list(paper.get('datasets'))
        + _as_str_list(paper.get('dataset'))
        + _as_str_list(paper.get('dataset_tags'))
    )
    # Also harvest structured datasets list if list of dicts
    if isinstance(paper.get('datasets'), list):
        for item in paper['datasets']:
            if isinstance(item, dict):
                nm = _norm_ws(item.get('name') or item.get('dataset_id') or item.get('id'))
                if nm:
                    ds_raw.append(nm)
    # Use V7 tag extractor conservatively ONLY when explicit datasets are absent (excluding trial IDs which belong to cohort)
    if not ds_raw:
        v7_tags = extract_dataset_tags(paper)
        for t in v7_tags:
            if not re.match(r'^(?:nct|isrctn|chictr|euctr|drks)', t, re.I):
                ds_raw.append(t)
    datasets = _norm_id_set(ds_raw)

    # 2. Sample source signal
    ss_raw = (
        _as_str_list(paper.get('sample_source'))
        + _as_str_list(paper.get('sample_sources'))
        + _as_str_list(paper.get('hospital'))
        + _as_str_list(paper.get('data_source'))
        + _as_str_list(paper.get('registry'))
        + _as_str_list(paper.get('biobank'))
        + _as_str_list(paper.get('repo_url'))
    )
    sample_sources = _norm_id_set(ss_raw)

    # 3. Cohort signal
    ch_raw = (
        _as_str_list(paper.get('cohort'))
        + _as_str_list(paper.get('cohorts'))
        + _as_str_list(paper.get('cohort_id'))
        + _as_str_list(paper.get('trial_id'))
        + _as_str_list(paper.get('trial_ids'))
    )
    if not ch_raw:
        for m in re.finditer(r'\b(?:NCT\d{6,10}|ISRCTN\d{6,10}|ChiCTR[A-Z0-9-]{6,20}|DRKS\d{6,10}|EUCTR[\d-]+)\b', blob, re.I):
            ch_raw.append(m.group(0))
    cohorts = _norm_id_set(ch_raw)

    # 4. Timeframe / split signal
    tf_raw = _norm_ws(
        paper.get('timeframe')
        or paper.get('collection_period')
        or paper.get('enrollment_period')
        or paper.get('time_range')
    )
    split_raw = _norm_ws(paper.get('data_split') or paper.get('split'))
    year_span: tuple[int, int] | None = None
    m_span = _YEAR_SPAN_RE.search(tf_raw)
    if m_span:
        y1, y2 = int(m_span.group(1)), int(m_span.group(2))
        year_span = (min(y1, y2), max(y1, y2))
    else:
        m_y = _SINGLE_YEAR_RE.search(tf_raw)
        if m_y:
            y = int(m_y.group(1))
            year_span = (y, y)

    # 5. Method signal
    ctx = extract_research_context(paper)
    meth_raw = _as_str_list(paper.get('methods')) + ([ctx['study_design']] if ctx['study_design'] else [])
    if isinstance(paper.get('methods'), list):
        for item in paper['methods']:
            if isinstance(item, dict):
                nm = _norm_ws(item.get('name') or item.get('method_id'))
                if nm:
                    meth_raw.append(nm)
    methods = _norm_id_set(meth_raw)

    # 6. Authors & Affiliations signal
    authors_list = _as_str_list(paper.get('authors') or paper.get('cited_authors'))
    author_surnames = {_author_surname(a) for a in authors_list if _author_surname(a)}
    affs_list = _as_str_list(paper.get('affiliations') or paper.get('institutions') or paper.get('affiliation'))
    affiliations = {_normalize_affiliation(a) for a in affs_list if _normalize_affiliation(a)}

    # 7. Explicit reuse disclosure signal
    reuse_targets = _norm_id_set(
        _as_str_list(paper.get('reuses_from'))
        + _as_str_list(paper.get('derived_from'))
        + _as_str_list(paper.get('reanalysis_of'))
        + _as_str_list(paper.get('secondary_analysis_of'))
    )
    reuse_text = _norm_ws(paper.get('explicit_reuse_disclosure') or paper.get('reuse_disclosure'))
    reuse_flag = bool(paper.get('explicit_reuse_disclosure') is True)
    text_reuse_hits = [m.group(0) for m in _REUSE_TEXT_RE.finditer(reuse_text + '\n' + blob)]

    return {
        'paper_id': pid,
        'title': _norm_ws(paper.get('title')),
        'raw_paper': paper,
        'match_tokens': _paper_match_tokens(paper),
        'datasets': datasets,
        'sample_sources': sample_sources,
        'cohorts': cohorts,
        'timeframe_raw': tf_raw,
        'split_raw': split_raw,
        'year_span': year_span,
        'methods': methods,
        'authors': authors_list,
        'author_surnames': author_surnames,
        'affiliations': affiliations,
        'reuse_targets': reuse_targets,
        'reuse_text': reuse_text,
        'reuse_flag': reuse_flag,
        'text_reuse_hits': text_reuse_hits,
    }


def _compare_id_signal(set_a: set[str], set_b: set[str]) -> dict[str, Any]:
    if not set_a or not set_b:
        return {'status': 'not_disclosed', 'overlap': [], 'values_a': sorted(set_a), 'values_b': sorted(set_b)}
    overlap = sorted(set_a & set_b)
    if overlap:
        if set_a == set_b or set_a <= set_b or set_b <= set_a:
            return {'status': 'shared', 'overlap': overlap, 'values_a': sorted(set_a), 'values_b': sorted(set_b)}
        return {'status': 'partially_overlapping', 'overlap': overlap, 'values_a': sorted(set_a), 'values_b': sorted(set_b)}
    return {'status': 'distinct', 'overlap': [], 'values_a': sorted(set_a), 'values_b': sorted(set_b)}


def _compare_timeframe_signal(pa: dict[str, Any], pb: dict[str, Any]) -> dict[str, Any]:
    ta, tb = pa['timeframe_raw'], pb['timeframe_raw']
    sa, sb = pa['split_raw'], pb['split_raw']
    ya, yb = pa['year_span'], pb['year_span']
    if not (ta or sa) or not (tb or sb):
        return {'status': 'not_disclosed', 'value_a': ta or sa, 'value_b': tb or sb}

    if ya and yb:
        if ya[1] < yb[0] or yb[1] < ya[0]:
            return {'status': 'distinct', 'value_a': f'{ya[0]}-{ya[1]}', 'value_b': f'{yb[0]}-{yb[1]}', 'reason': 'non_overlapping_years'}
        if sa and sb and sa.lower() != sb.lower():
            return {'status': 'distinct', 'value_a': f'{ta} ({sa})', 'value_b': f'{tb} ({sb})', 'reason': 'distinct_data_split'}
        return {'status': 'shared', 'value_a': f'{ya[0]}-{ya[1]}', 'value_b': f'{yb[0]}-{yb[1]}', 'reason': 'overlapping_years'}

    if sa and sb:
        if sa.lower() != sb.lower():
            return {'status': 'distinct', 'value_a': sa, 'value_b': sb, 'reason': 'distinct_data_split'}
        return {'status': 'shared', 'value_a': sa, 'value_b': sb, 'reason': 'same_data_split'}

    if ta.lower() == tb.lower():
        return {'status': 'shared', 'value_a': ta, 'value_b': tb}
    return {'status': 'distinct', 'value_a': ta, 'value_b': tb}


def _compare_reuse_disclosure(pa: dict[str, Any], pb: dict[str, Any]) -> dict[str, Any]:
    # Direct target reference from A -> B or B -> A
    a_reuses_b = bool(pa['reuse_targets'] & pb['match_tokens'])
    b_reuses_a = bool(pb['reuse_targets'] & pa['match_tokens'])
    if a_reuses_b or b_reuses_a:
        matched = sorted((pa['reuse_targets'] & pb['match_tokens']) | (pb['reuse_targets'] & pa['match_tokens']))
        return {
            'status': 'disclosed_reuse',
            'direction': f"{pa['paper_id']}->{pb['paper_id']}" if a_reuses_b else f"{pb['paper_id']}->{pa['paper_id']}",
            'evidence': matched,
        }

    # Textual reuse disclosure referencing the other paper's cohort/trial/title/id
    for src, dst in ((pa, pb), (pb, pa)):
        if src['reuse_flag'] or src['text_reuse_hits']:
            blob_low = (src['reuse_text'] + '\n' + _record_full_blob(src['raw_paper'])).lower()
            ref_hits = [
                tok for tok in dst['match_tokens']
                if len(tok) >= 4 and tok in blob_low
            ]
            # Also check shared cohort/dataset mentioned inside explicit reuse disclosure
            shared_provenance = sorted((src['datasets'] & dst['datasets']) | (src['cohorts'] & dst['cohorts']))
            if ref_hits or shared_provenance:
                return {
                    'status': 'disclosed_reuse',
                    'direction': f"{src['paper_id']}->{dst['paper_id']}",
                    'evidence': ref_hits or shared_provenance or src['text_reuse_hits'][:2],
                }

    return {'status': 'not_disclosed', 'evidence': []}


def analyze_evidence_independence(
    papers: list[dict[str, Any]],
    *,
    meta_overlaps: list[dict[str, Any]] | None = None,
    version_shifts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Multi-signal 7-dimension scientific evidence independence analyzer.

    Signals evaluated for every pair:
      `dataset`, `sample_source`, `cohort`, `timeframe`, `method`,
      `authors_affiliations`, `explicit_reuse_disclosure`.

    CRITICAL RULE:
      NEVER declares two papers `non_independent` SOLELY because author names or
      affiliations match. When dataset/cohort/sample_source are not disclosed,
      MUST output `independence_unconfirmed` ("独立性未确认") and report a
      transparent `[min, max]` range for `effective_independent_sources`.
    """
    if not papers:
        return {
            'schema': SCHEMA_NETWORK_V2,
            'signals_evaluated': list(INDEPENDENCE_SIGNALS_V8),
            'raw_paper_count': 0,
            'effective_independent_sources': {
                'min': 0,
                'max': 0,
                'point_estimate': 0.0,
                'is_exact': True,
                'display': '0',
            },
            'verdict_counts': {v: 0 for v in INDEPENDENCE_VERDICTS_V8},
            'pair_audit_trail': [],
            'non_independent_clusters': [],
            'meta_analysis_overlaps': [],
            'version_duplicates': [],
            'warnings': [],
            'epistemic_notice': INDEPENDENCE_HONESTY_NOTICE,
        }

    profiles = [_extract_independence_profile(p, idx) for idx, p in enumerate(papers, 1)]
    n = len(profiles)

    # Index precomputed or freshly detected meta-analysis overlaps & version shifts
    meta_map: dict[tuple[str, str], dict[str, Any]] = {}
    detected_meta_overlaps: list[dict[str, Any]] = []
    subsumed_meta_ids: set[str] = set()

    if meta_overlaps is not None:
        for mo in meta_overlaps:
            if mo.get('detected'):
                pair_k = tuple(sorted((mo['meta_analysis_paper_id'], mo['primary_study_paper_id'])))
                meta_map[pair_k] = mo
                detected_meta_overlaps.append(mo)
                subsumed_meta_ids.add(mo['meta_analysis_paper_id'])

    version_map: dict[tuple[str, str], dict[str, Any]] = {}
    detected_version_dups: list[dict[str, Any]] = []
    if version_shifts is not None:
        for vs in version_shifts:
            if vs.get('detected'):
                pair_k = tuple(sorted((vs['older_paper_id'], vs['newer_paper_id'])))
                version_map[pair_k] = vs
                detected_version_dups.append(vs)

    pair_audit_trail: list[dict[str, Any]] = []
    verdict_counts: dict[str, int] = {v: 0 for v in INDEPENDENCE_VERDICTS_V8}

    # Track edges among papers for component bounds
    pair_verdict_by_idx: dict[tuple[int, int], str] = {}

    for i in range(n):
        for j in range(i + 1, n):
            pa, pb = profiles[i], profiles[j]
            pair_key = tuple(sorted((pa['paper_id'], pb['paper_id'])))

            # Detect meta-analysis overlap & version shift if not supplied
            mo = meta_map.get(pair_key)
            if mo is None:
                mo = detect_meta_analysis_primary_overlap(pa['raw_paper'], pb['raw_paper'])
                if mo.get('detected'):
                    meta_map[pair_key] = mo
                    detected_meta_overlaps.append(mo)
                    subsumed_meta_ids.add(mo['meta_analysis_paper_id'])

            vs = version_map.get(pair_key)
            if vs is None:
                vs = detect_same_study_version_shift(pa['raw_paper'], pb['raw_paper'])
                if vs.get('detected'):
                    version_map[pair_key] = vs
                    detected_version_dups.append(vs)

            # Evaluate all 7 explicit signals
            sig_dataset = _compare_id_signal(pa['datasets'], pb['datasets'])
            sig_sample = _compare_id_signal(pa['sample_sources'], pb['sample_sources'])
            sig_cohort = _compare_id_signal(pa['cohorts'], pb['cohorts'])
            sig_time = _compare_timeframe_signal(pa, pb)
            sig_method = _compare_id_signal(pa['methods'], pb['methods'])

            shared_authors = sorted(pa['author_surnames'] & pb['author_surnames'])
            shared_affs = sorted(pa['affiliations'] & pb['affiliations'])
            if not (pa['author_surnames'] or pa['affiliations']) or not (pb['author_surnames'] or pb['affiliations']):
                sig_auth = {'status': 'not_disclosed', 'shared_authors': [], 'shared_affiliations': []}
            elif shared_authors or shared_affs:
                sig_auth = {'status': 'shared', 'shared_authors': shared_authors, 'shared_affiliations': shared_affs}
            else:
                sig_auth = {'status': 'distinct', 'shared_authors': [], 'shared_affiliations': []}

            sig_reuse = _compare_reuse_disclosure(pa, pb)

            signals_obj = {
                'dataset': sig_dataset,
                'sample_source': sig_sample,
                'cohort': sig_cohort,
                'timeframe': sig_time,
                'method': sig_method,
                'authors_affiliations': sig_auth,
                'explicit_reuse_disclosure': sig_reuse,
            }

            overlapping_signals = [
                name for name in INDEPENDENCE_SIGNALS_V8
                if signals_obj[name]['status'] in ('shared', 'partially_overlapping', 'disclosed_reuse')
            ]
            distinct_signals = [
                name for name in INDEPENDENCE_SIGNALS_V8
                if signals_obj[name]['status'] == 'distinct'
            ]
            undisclosed_signals = [
                name for name in INDEPENDENCE_SIGNALS_V8
                if signals_obj[name]['status'] == 'not_disclosed'
            ]

            anti_fp_guard = False

            # Decision rules (strict multi-signal scientific epistemology)
            if mo.get('detected'):
                verdict = 'non_independent'
                reason_code = 'meta_analysis_primary_overlap'
                rationale = mo['double_count_warning']
            elif vs.get('detected'):
                verdict = 'non_independent'
                reason_code = 'same_study_version_duplicate'
                rationale = f"同一研究的跨版本记录（{vs['from_version']} -> {vs['to_version']}），属于同一证据来源而非两项独立研究。"
            elif sig_reuse['status'] == 'disclosed_reuse':
                verdict = 'non_independent'
                reason_code = 'explicit_reuse_disclosure'
                rationale = (
                    f"存在显式数据/队列复用披露（{sig_reuse.get('direction', '')}，"
                    f"依据：{', '.join(sig_reuse.get('evidence') or [])}），判定为非独立证据来源。"
                )
            elif (
                (sig_dataset['status'] == 'shared' and (sig_cohort['status'] == 'shared' or sig_sample['status'] == 'shared') and sig_time['status'] != 'distinct')
                or (sig_cohort['status'] == 'shared' and sig_sample['status'] == 'shared' and sig_time['status'] != 'distinct')
            ):
                verdict = 'non_independent'
                reason_code = 'shared_dataset_and_cohort_or_sample_source'
                cited = [s for s in ('dataset', 'cohort', 'sample_source', 'timeframe') if signals_obj[s]['status'] == 'shared']
                rationale = f"多信号证实共享同一数据与队列/样本来源（重叠信号：{', '.join(cited)}），判定为非独立证据来源。"
            elif (
                sig_dataset['status'] in ('shared', 'partially_overlapping')
                or sig_cohort['status'] == 'partially_overlapping'
                or sig_sample['status'] == 'partially_overlapping'
                or (sig_dataset['status'] == 'shared' and sig_time['status'] == 'distinct')
                or (sig_cohort['status'] == 'shared' and sig_time['status'] == 'distinct')
            ):
                verdict = 'partially_dependent'
                reason_code = 'shared_dataset_different_timeframe_or_partial_overlap'
                rationale = (
                    f"两篇文献共享基础数据集或存在部分样本重叠（重叠信号：{', '.join(overlapping_signals)}），"
                    f"但时间窗/数据划分或队列不完全相同（差异信号：{', '.join(distinct_signals) or 'partial_overlap'}），判定为部分依赖。"
                )
            else:
                # No shared/partial dataset, cohort, or sample_source
                distinct_provenance = [s for s in ('dataset', 'sample_source', 'cohort') if signals_obj[s]['status'] == 'distinct']
                if distinct_provenance:
                    verdict = 'independent'
                    if sig_auth['status'] == 'shared':
                        anti_fp_guard = True
                        reason_code = 'same_authors_distinct_provenance_independent'
                        rationale = (
                            f"尽管存在相同作者或机构（{', '.join(shared_authors or shared_affs)}），"
                            f"但数据集/队列/样本来源明确独立（独立信号：{', '.join(distinct_provenance)}）；"
                            '同作者或同机构不否定独立队列/数据集的有效性，判定为独立证据来源。'
                        )
                    else:
                        reason_code = 'distinct_provenance_independent'
                        rationale = f"数据集、队列与样本来源均明确独立（独立信号：{', '.join(distinct_provenance)}）。"
                else:
                    # Provenance signals (dataset, cohort, sample_source) are NOT disclosed!
                    verdict = 'independence_unconfirmed'
                    if sig_auth['status'] == 'shared':
                        anti_fp_guard = True
                        reason_code = 'same_authors_only_provenance_undisclosed'
                        rationale = (
                            f"{INDEPENDENCE_UNCONFIRMED_LABEL}：仅检测到作者或机构重合"
                            f"（{', '.join(shared_authors or shared_affs)}），"
                            '但数据集、研究队列与样本来源均未披露；严禁仅凭作者或机构重合判定非独立。'
                        )
                    else:
                        reason_code = 'insufficient_provenance_metadata'
                        rationale = (
                            f"{INDEPENDENCE_UNCONFIRMED_LABEL}：数据集、样本来源与研究队列等关键溯源元数据不足，"
                            '无法确认两篇文献是否独立。'
                        )

            verdict_counts[verdict] += 1
            pair_verdict_by_idx[(i, j)] = verdict
            pair_audit_trail.append({
                'paper_a_id': pa['paper_id'],
                'paper_b_id': pb['paper_id'],
                'verdict': verdict,
                'verdict_zh': INDEPENDENCE_VERDICT_LABELS_ZH[verdict],
                'reason_code': reason_code,
                'signals': signals_obj,
                'overlapping_signals': overlapping_signals,
                'distinct_signals': distinct_signals,
                'undisclosed_signals': undisclosed_signals,
                'anti_false_positive_guard_triggered': anti_fp_guard,
                'rationale': rationale,
            })

    # Compute effective independent sources WITHOUT transitively collapsing independent
    # primary trials through a meta-analysis that includes them!
    primary_indices = [idx for idx in range(n) if profiles[idx]['paper_id'] not in subsumed_meta_ids]

    def _count_components(indices: list[int], merge_verdicts: set[str]) -> list[list[int]]:
        if not indices:
            return []
        parent = {idx: idx for idx in indices}

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for a_pos in range(len(indices)):
            for b_pos in range(a_pos + 1, len(indices)):
                ia, ib = indices[a_pos], indices[b_pos]
                key = (min(ia, ib), max(ia, ib))
                if pair_verdict_by_idx.get(key) in merge_verdicts:
                    union(ia, ib)

        groups: dict[int, list[int]] = defaultdict(list)
        for idx in indices:
            groups[find(idx)].append(idx)
        return list(groups.values())

    upper_comps = _count_components(primary_indices, {'non_independent'})
    partial_comps = _count_components(primary_indices, {'non_independent', 'partially_dependent'})
    lower_comps = _count_components(primary_indices, {'non_independent', 'partially_dependent', 'independence_unconfirmed'})

    upper_bound = len(upper_comps)
    lower_bound = len(lower_comps)
    partial_merges = upper_bound - len(partial_comps)

    has_unconfirmed = verdict_counts['independence_unconfirmed'] > 0
    has_partial = verdict_counts['partially_dependent'] > 0

    if not has_unconfirmed and not has_partial:
        is_exact = True
        point_estimate: float | None = float(upper_bound)
        display = str(upper_bound)
    elif not has_unconfirmed and has_partial:
        is_exact = False
        point_estimate = round(upper_bound - 0.5 * partial_merges, 2)
        display = f'{lower_bound}-{upper_bound} (约 {point_estimate:g}，含部分依赖文献对)'
    else:
        is_exact = False
        point_estimate = None
        display = (
            f'{lower_bound}-{upper_bound} (含 {verdict_counts["independence_unconfirmed"]} 对{INDEPENDENCE_UNCONFIRMED_LABEL})'
            if lower_bound != upper_bound
            else f'{upper_bound} (含 {verdict_counts["independence_unconfirmed"]} 对{INDEPENDENCE_UNCONFIRMED_LABEL})'
        )

    non_independent_clusters: list[dict[str, Any]] = []
    for c_idx, comp in enumerate(upper_comps, 1):
        if len(comp) >= 2:
            non_independent_clusters.append({
                'cluster_id': f'IND-CLUSTER-{c_idx}',
                'member_paper_ids': [profiles[i]['paper_id'] for i in comp],
                'raw_count': len(comp),
                'independent_weight': 1,
            })

    warnings: list[str] = []
    if subsumed_meta_ids:
        warnings.append(
            f'检测到 {len(subsumed_meta_ids)} 篇荟萃分析与已引用的原始研究存在纳入重叠（{", ".join(sorted(subsumed_meta_ids))}），已避免重复计为独立证据源。'
        )
    if non_independent_clusters:
        warnings.append(
            f'检测到 {len(non_independent_clusters)} 个非独立研究簇，原始文献 {n} 篇，有效独立证据源为 {display}。'
        )
    if has_unconfirmed:
        warnings.append(
            f'存在 {verdict_counts["independence_unconfirmed"]} 对文献因溯源信号未披露而标记为「{INDEPENDENCE_UNCONFIRMED_LABEL}」，'
            f'有效独立证据源以区间 [{lower_bound}, {upper_bound}] 呈现。'
        )

    return {
        'schema': SCHEMA_NETWORK_V2,
        'signals_evaluated': list(INDEPENDENCE_SIGNALS_V8),
        'raw_paper_count': n,
        'subsumed_meta_analysis_ids': sorted(subsumed_meta_ids),
        'effective_independent_sources': {
            'min': lower_bound,
            'max': upper_bound,
            'point_estimate': point_estimate,
            'is_exact': is_exact,
            'display': display,
        },
        'verdict_counts': verdict_counts,
        'pair_audit_trail': pair_audit_trail,
        'non_independent_clusters': non_independent_clusters,
        'meta_analysis_overlaps': detected_meta_overlaps,
        'version_duplicates': detected_version_dups,
        'warnings': warnings,
        'epistemic_notice': INDEPENDENCE_HONESTY_NOTICE,
    }


# ---------------------------------------------------------------------------
# 8-Layer Typed Scientific Evidence Network Builder (`build_evidence_network_v2`)
# ---------------------------------------------------------------------------
def _document_to_papers_bundle(
    document: dict[str, Any],
    local_corpus: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convert a V7 single manuscript + references document into a V8 multi-paper bundle."""
    ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    ms_id = str(ms.get('paper_id') or document.get('paper_id') or 'MANUSCRIPT')
    paragraphs = _as_list(ms.get('paragraphs') or document.get('paragraphs'))
    references = _as_list(document.get('references'))

    corpus_by_key: dict[str, dict[str, Any]] = {}
    if isinstance(local_corpus, dict):
        for k, v in local_corpus.items():
            if isinstance(v, dict):
                ns = normalize_source_record(v)
                corpus_by_key[k.lower()] = {**v, **ns}
                corpus_by_key[ns['source_key'].lower()] = {**v, **ns}
    elif isinstance(local_corpus, list):
        for v in local_corpus:
            if isinstance(v, dict):
                ns = normalize_source_record(v)
                corpus_by_key[ns['source_key'].lower()] = {**v, **ns}
                if v.get('reference_id'):
                    corpus_by_key[str(v['reference_id']).lower()] = {**v, **ns}
                if v.get('paper_id'):
                    corpus_by_key[str(v['paper_id']).lower()] = {**v, **ns}

    extracted_claims = extract_citation_claims(document)
    ms_claims: list[dict[str, Any]] = []
    for cl in extracted_claims:
        ms_claims.append({
            'claim_id': cl['claim_id'],
            'paragraph_id': cl['paragraph_id'],
            'claim_text': cl['claim_text'],
            'cites': list(cl['reference_ids']),
            'research_subject': cl.get('topic_hint') or '',
        })
    if not ms_claims:
        for idx, p in enumerate(paragraphs, 1):
            if isinstance(p, dict) and p.get('text'):
                ms_claims.append({
                    'claim_id': f'C{idx}',
                    'paragraph_id': str(p.get('id') or f'P{idx}'),
                    'claim_text': str(p['text']),
                })

    ms_paper = {
        'paper_id': ms_id,
        'title': str(ms.get('title') or document.get('title') or 'Untitled Manuscript'),
        'authors': _as_str_list(ms.get('authors') or document.get('authors')),
        'affiliations': _as_str_list(ms.get('affiliations') or document.get('affiliations')),
        'year': ms.get('year') or document.get('year'),
        'access_level': 'user_authorized_fulltext',
        'license_spdx': normalize_license_spdx(document.get('license') or 'User-Authorized', 'user_authorized_fulltext'),
        'version_tag': str(ms.get('version_tag') or 'manuscript:v1'),
        'claims': ms_claims,
        'cites': [str(r.get('id') or f'R{i}') for i, r in enumerate(references, 1) if isinstance(r, dict)],
        'sections': [
            {'section_id': str(p.get('id') or f'P{i}'), 'heading': str(p.get('section') or 'Body'), 'page_or_para': str(p.get('id') or f'P{i}'), 'text': str(p.get('text') or '')}
            for i, p in enumerate(paragraphs, 1)
            if isinstance(p, dict) and p.get('text')
        ],
    }

    papers: list[dict[str, Any]] = [ms_paper]
    for i, ref in enumerate(references, 1):
        if not isinstance(ref, dict):
            continue
        rid = str(ref.get('id') or f'R{i}')
        s_key = str(ref.get('source_key') or '').lower()
        enriched = corpus_by_key.get(rid.lower()) or corpus_by_key.get(s_key) or {}
        merged = {**ref, **enriched, 'paper_id': str(enriched.get('paper_id') or rid)}
        papers.append(merged)

    return {'papers': papers}


def _are_studies_comparable_for_pair_check(paper_a: dict[str, Any], paper_b: dict[str, Any], ctx_a: dict[str, Any], ctx_b: dict[str, Any]) -> bool:
    """Decide whether two studies in a bundle share a scientific subject worth comparing."""
    # Always compare same-study versions or meta-analysis pairs
    if detect_same_study_version_shift(paper_a, paper_b)['detected']:
        return True
    if detect_meta_analysis_primary_overlap(paper_a, paper_b)['detected']:
        return True

    subj_a = ctx_a['research_subject']
    subj_b = ctx_b['research_subject']
    if subj_a and subj_b:
        if subj_a.lower() == subj_b.lower() or _jaccard_tokens(subj_a, subj_b) >= 0.2:
            return True
        # Explicit totally disjoint subjects should not be spuriously paired
        return False

    # Fallback: check title + claim lexical overlap
    blob_a = f"{paper_a.get('title', '')} {paper_a.get('claim_text', '')} {paper_a.get('result_text', '')}"
    blob_b = f"{paper_b.get('title', '')} {paper_b.get('claim_text', '')} {paper_b.get('result_text', '')}"
    return _jaccard_tokens(blob_a, blob_b) >= 0.12


def build_evidence_network_v2(
    bundle_or_document: dict[str, Any],
    *,
    local_corpus: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the V8 8-layer typed scientific evidence network from a multi-paper bundle
    or a single manuscript + references document."""
    t0 = time.perf_counter()
    if isinstance(bundle_or_document, dict) and 'papers' in bundle_or_document:
        bundle = bundle_or_document
    elif isinstance(bundle_or_document, dict) and ('manuscript' in bundle_or_document or 'references' in bundle_or_document):
        bundle = _document_to_papers_bundle(bundle_or_document, local_corpus=local_corpus)
    else:
        bundle = {'papers': _as_list(bundle_or_document)}

    papers_input: list[dict[str, Any]] = [p for p in _as_list(bundle.get('papers')) if isinstance(p, dict)]

    nodes_by_id: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    edge_seq = 0

    def _add_node(
        node_id: str,
        entity_type: str,
        label: str,
        *,
        paper_id: str | None,
        paragraph_id: str | None,
        research_context: dict[str, Any],
        attributes: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if entity_type not in ENTITY_TYPES_V8:
            raise ValueError(f'Invalid V8 entity type: {entity_type}')
        if node_id in nodes_by_id:
            existing = nodes_by_id[node_id]
            if paper_id and paper_id not in existing['paper_ids']:
                existing['paper_ids'].append(paper_id)
            return existing
        node = {
            'node_id': node_id,
            'entity_type': entity_type,
            'label': _norm_ws(label)[:160],
            'paper_id': paper_id,
            'paper_ids': [paper_id] if paper_id else [],
            'paragraph_id': paragraph_id,
            'research_context': copy.deepcopy(research_context),
            'attributes': dict(attributes or {}),
        }
        nodes_by_id[node_id] = node
        return node

    def _add_edge(
        source: str,
        target: str,
        edge_type: str,
        *,
        attributes: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        nonlocal edge_seq
        if edge_type not in EDGE_TYPES_V8:
            raise ValueError(f'Invalid V8 edge type: {edge_type}')
        if source not in nodes_by_id or target not in nodes_by_id:
            return None
        key = (source, target, edge_type)
        if key in seen_edges:
            return None
        seen_edges.add(key)
        edge_seq += 1
        edge = {
            'edge_id': f'E{edge_seq}',
            'source': source,
            'target': target,
            'edge_type': edge_type,
            'directed': True,
            'attributes': dict(attributes or {}),
        }
        edges.append(edge)
        return edge

    # Map paper_id -> primary node IDs for cross-paper linking
    paper_contexts: dict[str, dict[str, Any]] = {}
    paper_primary_claim_node: dict[str, str] = {}
    paper_primary_result_node: dict[str, str] = {}
    paper_records_by_id: dict[str, dict[str, Any]] = {}
    paper_lookup_alias: dict[str, str] = {}

    # Pass 1: Build all 8 entity layers for each paper
    for p_idx, paper in enumerate(papers_input, 1):
        pid = str(paper.get('paper_id') or paper.get('study_id') or paper.get('id') or f'P{p_idx}')
        paper_records_by_id[pid] = paper
        paper_lookup_alias[pid.lower()] = pid
        for tok in _paper_match_tokens(paper):
            paper_lookup_alias.setdefault(tok, pid)

        ctx = extract_research_context(paper)
        paper_contexts[pid] = ctx

        paper_node_id = f'paper:{pid}'
        _add_node(
            paper_node_id,
            'Paper',
            paper.get('title') or pid,
            paper_id=pid,
            paragraph_id=str(paper.get('paragraph_id') or 'P1'),
            research_context=ctx,
            attributes={
                'paper_id': pid,
                'title': _norm_ws(paper.get('title')),
                'authors': _as_str_list(paper.get('authors')),
                'affiliations': _as_str_list(paper.get('affiliations')),
                'year': paper.get('year'),
                'doi': _safe_doi(paper.get('doi')),
                'arxiv_id': _safe_arxiv(paper.get('arxiv_id') or paper.get('arxiv')),
                'pmc_id': _safe_pmc(paper.get('pmc_id') or paper.get('pmcid')),
                'canonical_study_id': _norm_ws(paper.get('canonical_study_id')),
                'source_key': build_source_key(paper),
                'study_type': _norm_ws(paper.get('study_type') or ('meta_analysis' if _is_meta_analysis_study(paper) else 'primary')),
            },
        )

        # Layer 2: Claim nodes (`makes_claim`)
        raw_claims = _as_list(paper.get('claims'))
        if not raw_claims and (paper.get('claim_text') or paper.get('finding')):
            raw_claims = [{
                'claim_id': 'C1',
                'claim_text': str(paper.get('claim_text') or paper.get('finding')),
                'paragraph_id': str(paper.get('paragraph_id') or 'P1'),
                'ticket_hint': paper.get('ticket_hint'),
                'effect_direction': paper.get('effect_direction'),
            }]
        for c_idx, cl in enumerate(raw_claims, 1):
            if isinstance(cl, str):
                cl = {'claim_id': f'C{c_idx}', 'claim_text': cl}
            if not isinstance(cl, dict) or not _norm_ws(cl.get('claim_text') or cl.get('text')):
                continue
            cid = str(cl.get('claim_id') or cl.get('id') or f'C{c_idx}')
            c_node_id = f'claim:{pid}:{cid}'
            c_ctx = extract_research_context(cl, parent_context=ctx)
            c_text = _norm_ws(cl.get('claim_text') or cl.get('text'))
            c_para = str(cl.get('paragraph_id') or paper.get('paragraph_id') or 'P1')
            eff = _extract_effect_profile({**paper, **cl, 'claim_text': c_text})
            _add_node(
                c_node_id,
                'Claim',
                c_text[:120],
                paper_id=pid,
                paragraph_id=c_para,
                research_context=c_ctx,
                attributes={
                    'claim_id': cid,
                    'claim_text': c_text,
                    'effect_direction': eff['direction'],
                    'ticket_hint': str(cl.get('ticket_hint') or paper.get('ticket_hint') or f'review:{pid}:{c_para}'),
                },
            )
            _add_edge(paper_node_id, c_node_id, 'makes_claim')
            paper_primary_claim_node.setdefault(pid, c_node_id)

        # Layer 3: Method nodes (`uses_method`)
        raw_methods = _as_list(paper.get('methods'))
        if not raw_methods and ctx['study_design']:
            raw_methods = [{'name': ctx['study_design']}]
        method_node_ids: list[str] = []
        for m_idx, meth in enumerate(raw_methods, 1):
            if isinstance(meth, str):
                meth = {'name': meth}
            if not isinstance(meth, dict):
                continue
            m_name = _norm_ws(meth.get('name') or meth.get('method_name') or meth.get('study_design'))
            if not m_name:
                continue
            m_key = str(meth.get('method_id') or _slug(m_name))
            m_node_id = f'method:{m_key}'
            _add_node(
                m_node_id,
                'Method',
                m_name,
                paper_id=pid,
                paragraph_id=str(meth.get('paragraph_id') or paper.get('paragraph_id') or 'Methods'),
                research_context=ctx,
                attributes={'method_name': m_name, 'category': _norm_ws(meth.get('category') or 'study_method')},
            )
            _add_edge(paper_node_id, m_node_id, 'uses_method')
            if pid in paper_primary_claim_node:
                _add_edge(paper_primary_claim_node[pid], m_node_id, 'uses_method')
            method_node_ids.append(m_node_id)

        # Layer 4: Dataset nodes (`evaluated_on_dataset`)
        raw_datasets = _as_list(paper.get('datasets'))
        if not raw_datasets:
            ds_strings = _as_str_list(paper.get('dataset')) + _as_str_list(paper.get('dataset_tags'))
            raw_datasets = [{'name': s} for s in ds_strings]
        for d_idx, ds in enumerate(raw_datasets, 1):
            if isinstance(ds, str):
                ds = {'name': ds}
            if not isinstance(ds, dict):
                continue
            d_name = _norm_ws(ds.get('name') or ds.get('dataset_name') or ds.get('id'))
            if not d_name:
                continue
            d_key = str(ds.get('dataset_id') or _slug(d_name))
            d_node_id = f'dataset:{d_key}'
            _add_node(
                d_node_id,
                'Dataset',
                d_name,
                paper_id=pid,
                paragraph_id=str(ds.get('paragraph_id') or 'Data'),
                research_context=ctx,
                attributes={
                    'dataset_name': d_name,
                    'cohort': _norm_ws(ds.get('cohort') or paper.get('cohort')),
                    'sample_source': _norm_ws(ds.get('sample_source') or paper.get('sample_source')),
                    'timeframe': _norm_ws(ds.get('timeframe') or paper.get('timeframe')),
                },
            )
            _add_edge(paper_node_id, d_node_id, 'evaluated_on_dataset')
            for mn_id in method_node_ids[:1]:
                _add_edge(mn_id, d_node_id, 'evaluated_on_dataset')

        # Layer 5: Result nodes (`reports_result`)
        raw_results = _as_list(paper.get('results'))
        if not raw_results and (paper.get('result_text') or paper.get('metric_value') is not None):
            raw_results = [{
                'result_id': 'RES1',
                'result_text': str(paper.get('result_text') or f"{paper.get('metric_name', 'metric')} = {paper.get('metric_value')}"),
                'metric_name': paper.get('metric_name') or ctx['statistical_method'],
                'metric_value': paper.get('metric_value'),
                'p_value': paper.get('p_value'),
                'ci_low': paper.get('ci_low'),
                'ci_high': paper.get('ci_high'),
                'paragraph_id': str(paper.get('paragraph_id') or 'Results'),
            }]
        result_node_ids: dict[str, str] = {}
        for r_idx, res in enumerate(raw_results, 1):
            if isinstance(res, str):
                res = {'result_id': f'RES{r_idx}', 'result_text': res}
            if not isinstance(res, dict):
                continue
            rid = str(res.get('result_id') or res.get('id') or f'RES{r_idx}')
            r_text = _norm_ws(res.get('result_text') or res.get('text') or f"{res.get('metric_name', '')} {res.get('metric_value', '')}")
            if not r_text:
                continue
            r_node_id = f'result:{pid}:{rid}'
            r_ctx = extract_research_context(res, parent_context=ctx)
            r_eff = _extract_effect_profile({**paper, **res, 'result_text': r_text})
            r_para = str(res.get('paragraph_id') or paper.get('paragraph_id') or 'Results')
            _add_node(
                r_node_id,
                'Result',
                r_text[:120],
                paper_id=pid,
                paragraph_id=r_para,
                research_context=r_ctx,
                attributes={
                    'result_id': rid,
                    'result_text': r_text,
                    'metric_name': _norm_ws(res.get('metric_name') or r_ctx['statistical_method']),
                    'metric_value': r_eff['metric_value'],
                    'metric_unit': r_eff['metric_unit'],
                    'ci_low': r_eff['ci_low'],
                    'ci_high': r_eff['ci_high'],
                    'effect_direction': r_eff['direction'],
                },
            )
            _add_edge(paper_node_id, r_node_id, 'reports_result')
            if pid in paper_primary_claim_node:
                _add_edge(paper_primary_claim_node[pid], r_node_id, 'reports_result')
            result_node_ids[rid] = r_node_id
            paper_primary_result_node.setdefault(pid, r_node_id)

        # Layer 6: Figure nodes (`visualized_in_figure`)
        raw_figures = _as_list(paper.get('figures'))
        for f_idx, fig in enumerate(raw_figures, 1):
            if isinstance(fig, str):
                fig = {'figure_id': f'FIG{f_idx}', 'caption': fig}
            if not isinstance(fig, dict):
                continue
            fid = str(fig.get('figure_id') or fig.get('id') or f'FIG{f_idx}')
            f_node_id = f'figure:{pid}:{fid}'
            f_caption = _norm_ws(fig.get('caption') or fig.get('title') or fid)
            _add_node(
                f_node_id,
                'Figure',
                f_caption[:120],
                paper_id=pid,
                paragraph_id=str(fig.get('paragraph_id') or fig.get('page_or_para') or fid),
                research_context=ctx,
                attributes={
                    'figure_id': fid,
                    'caption': f_caption,
                    'figure_type': _norm_ws(fig.get('figure_type') or 'chart'),
                },
            )
            linked_res_id = str(fig.get('result_id') or '')
            if linked_res_id and linked_res_id in result_node_ids:
                _add_edge(result_node_ids[linked_res_id], f_node_id, 'visualized_in_figure')
            elif pid in paper_primary_result_node:
                _add_edge(paper_primary_result_node[pid], f_node_id, 'visualized_in_figure')
            else:
                _add_edge(paper_node_id, f_node_id, 'visualized_in_figure')

        # Layer 8: Evidence nodes (`supported_by`) — passive untrusted text wrapping!
        raw_evidences = _as_list(paper.get('evidences') or paper.get('evidence_passages'))
        if not raw_evidences:
            for s_idx, sec in enumerate(_as_list(paper.get('sections'))[:4], 1):
                if isinstance(sec, dict) and _norm_ws(sec.get('text')):
                    raw_evidences.append({
                        'evidence_id': str(sec.get('section_id') or f'EV{s_idx}'),
                        'verbatim_snippet': _norm_ws(sec['text']),
                        'source_section': _norm_ws(sec.get('heading') or 'Body'),
                        'paragraph_id': str(sec.get('page_or_para') or f'P{s_idx}'),
                    })
        for e_idx, ev in enumerate(raw_evidences, 1):
            if isinstance(ev, str):
                ev = {'evidence_id': f'EV{e_idx}', 'verbatim_snippet': ev}
            if not isinstance(ev, dict):
                continue
            snippet = _norm_ws(ev.get('verbatim_snippet') or ev.get('text') or ev.get('quote'))
            if not snippet:
                continue
            eid = str(ev.get('evidence_id') or ev.get('id') or f'EV{e_idx}')
            e_node_id = f'evidence:{pid}:{eid}'
            e_para = str(ev.get('paragraph_id') or ev.get('source_page_or_para') or f'P{e_idx}')
            inj_scan = scan_prompt_injection(snippet)
            wrapped = wrap_untrusted_text(snippet, source_id=f'{pid}:{e_para}', scan_result=inj_scan)
            _add_node(
                e_node_id,
                'Evidence',
                snippet[:120],
                paper_id=pid,
                paragraph_id=e_para,
                research_context=ctx,
                attributes={
                    'evidence_id': eid,
                    'verbatim_snippet': snippet,
                    'source_section': _norm_ws(ev.get('source_section') or 'Results'),
                    'content_sha256': _sha256_text(snippet),
                    'injection_detected': bool(inj_scan['injection_detected']),
                    'wrapped_untrusted_evidence': wrapped,
                },
            )
            if pid in paper_primary_claim_node:
                _add_edge(paper_primary_claim_node[pid], e_node_id, 'supported_by')
            if pid in paper_primary_result_node:
                _add_edge(paper_primary_result_node[pid], e_node_id, 'supported_by')
            if pid not in paper_primary_claim_node and pid not in paper_primary_result_node:
                _add_edge(paper_node_id, e_node_id, 'supported_by')

    # Pass 2: Layer 7 — Citation nodes & `cites` edges (after all Paper nodes exist)
    for p_idx, paper in enumerate(papers_input, 1):
        pid = str(paper.get('paper_id') or paper.get('study_id') or paper.get('id') or f'P{p_idx}')
        paper_node_id = f'paper:{pid}'
        ctx = paper_contexts[pid]

        raw_cites = _as_list(paper.get('citations'))
        if not raw_cites:
            for c_target in _as_str_list(paper.get('cites')):
                raw_cites.append({'target_paper_id': c_target, 'citation_marker': f'[{c_target}]'})
        # Also include claim-level citations
        for cl in _as_list(paper.get('claims')):
            if isinstance(cl, dict):
                for c_target in _as_str_list(cl.get('cites')):
                    raw_cites.append({
                        'target_paper_id': c_target,
                        'citation_marker': f'[{c_target}]',
                        'claim_id': cl.get('claim_id'),
                        'paragraph_id': cl.get('paragraph_id'),
                    })

        seen_cites_for_paper: set[str] = set()
        for ci_idx, c_item in enumerate(raw_cites, 1):
            if isinstance(c_item, str):
                c_item = {'target_paper_id': c_item, 'citation_marker': f'[{c_item}]'}
            if not isinstance(c_item, dict):
                continue
            raw_target = _norm_ws(c_item.get('target_paper_id') or c_item.get('reference_id') or c_item.get('target'))
            if not raw_target or raw_target.lower() in seen_cites_for_paper:
                continue
            seen_cites_for_paper.add(raw_target.lower())

            resolved_target_pid = paper_lookup_alias.get(raw_target.lower())
            cite_id = str(c_item.get('citation_id') or f'CIT{ci_idx}')
            cite_node_id = f'citation:{pid}:{cite_id}'
            _add_node(
                cite_node_id,
                'Citation',
                f"{pid} cites {resolved_target_pid or raw_target}",
                paper_id=pid,
                paragraph_id=str(c_item.get('paragraph_id') or paper.get('paragraph_id') or 'P1'),
                research_context=ctx,
                attributes={
                    'citation_id': cite_id,
                    'citation_marker': _norm_ws(c_item.get('citation_marker') or f'[{raw_target}]'),
                    'target_paper_id': resolved_target_pid or raw_target,
                },
            )
            _add_edge(paper_node_id, cite_node_id, 'cites')
            if c_item.get('claim_id'):
                c_nid = f"claim:{pid}:{c_item['claim_id']}"
                if c_nid in nodes_by_id:
                    _add_edge(c_nid, cite_node_id, 'cites')
            elif pid in paper_primary_claim_node:
                _add_edge(paper_primary_claim_node[pid], cite_node_id, 'cites')

            if resolved_target_pid and f'paper:{resolved_target_pid}' in nodes_by_id:
                _add_edge(cite_node_id, f'paper:{resolved_target_pid}', 'cites')

    # Pass 3: Cross-Paper Conflict Attribution, Version Shifts, Meta-Analysis Overlaps
    conflicts: list[dict[str, Any]] = []
    version_shifts: list[dict[str, Any]] = []
    meta_overlaps: list[dict[str, Any]] = []

    paper_ids = list(paper_records_by_id.keys())
    explicit_pairs = _as_list(bundle.get('comparison_pairs'))
    pairs_to_check: list[tuple[str, str]] = []
    if explicit_pairs:
        for pair in explicit_pairs:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                pa_id = paper_lookup_alias.get(str(pair[0]).lower(), str(pair[0]))
                pb_id = paper_lookup_alias.get(str(pair[1]).lower(), str(pair[1]))
                if pa_id in paper_records_by_id and pb_id in paper_records_by_id and pa_id != pb_id:
                    pairs_to_check.append((pa_id, pb_id))
            elif isinstance(pair, dict):
                pa_id = paper_lookup_alias.get(str(pair.get('study_a') or pair.get('paper_a') or '').lower(), '')
                pb_id = paper_lookup_alias.get(str(pair.get('study_b') or pair.get('paper_b') or '').lower(), '')
                if pa_id in paper_records_by_id and pb_id in paper_records_by_id and pa_id != pb_id:
                    pairs_to_check.append((pa_id, pb_id))
    else:
        for i in range(len(paper_ids)):
            for j in range(i + 1, len(paper_ids)):
                pa_id, pb_id = paper_ids[i], paper_ids[j]
                if _are_studies_comparable_for_pair_check(
                    paper_records_by_id[pa_id],
                    paper_records_by_id[pb_id],
                    paper_contexts[pa_id],
                    paper_contexts[pb_id],
                ):
                    pairs_to_check.append((pa_id, pb_id))

    seen_version_pairs: set[tuple[str, str]] = set()
    seen_meta_pairs: set[tuple[str, str]] = set()

    # Check ALL pairs for structural meta-analysis overlap & version shift even if comparison_pairs restricted conflicts
    for i in range(len(paper_ids)):
        for j in range(i + 1, len(paper_ids)):
            pa_id, pb_id = paper_ids[i], paper_ids[j]
            pa_obj, pb_obj = paper_records_by_id[pa_id], paper_records_by_id[pb_id]
            vs = detect_same_study_version_shift(pa_obj, pb_obj)
            if vs['detected']:
                vk = (vs['older_paper_id'], vs['newer_paper_id'])
                if vk not in seen_version_pairs:
                    seen_version_pairs.add(vk)
                    version_shifts.append(vs)
                    _add_edge(
                        f"paper:{vs['newer_paper_id']}",
                        f"paper:{vs['older_paper_id']}",
                        'version_of',
                        attributes={
                            'canonical_study_id': vs['canonical_study_id'],
                            'from_version': vs['from_version'],
                            'to_version': vs['to_version'],
                            'headline_changed': vs['headline_changed'],
                        },
                    )
            mo = detect_meta_analysis_primary_overlap(pa_obj, pb_obj)
            if mo['detected']:
                mk = (mo['meta_analysis_paper_id'], mo['primary_study_paper_id'])
                if mk not in seen_meta_pairs:
                    seen_meta_pairs.add(mk)
                    meta_overlaps.append(mo)
                    _add_edge(
                        f"paper:{mo['meta_analysis_paper_id']}",
                        f"paper:{mo['primary_study_paper_id']}",
                        'meta_analysis_includes',
                        attributes={
                            'matched_identifiers': mo['matched_identifiers'],
                            'double_count_warning': mo['double_count_warning'],
                        },
                    )

    # Run 6-class non-naïve conflict attribution on comparable pairs
    for pa_id, pb_id in pairs_to_check:
        pa_obj = dict(paper_records_by_id[pa_id])
        pb_obj = dict(paper_records_by_id[pb_id])
        # Attach claim/result text if only defined in sub-lists
        if not pa_obj.get('claim_text') and _as_list(pa_obj.get('claims')):
            first_c = pa_obj['claims'][0]
            if isinstance(first_c, dict):
                pa_obj['claim_text'] = first_c.get('claim_text') or first_c.get('text') or ''
                pa_obj.setdefault('paragraph_id', first_c.get('paragraph_id'))
                pa_obj.setdefault('ticket_hint', first_c.get('ticket_hint'))
        if not pb_obj.get('claim_text') and _as_list(pb_obj.get('claims')):
            first_c = pb_obj['claims'][0]
            if isinstance(first_c, dict):
                pb_obj['claim_text'] = first_c.get('claim_text') or first_c.get('text') or ''
                pb_obj.setdefault('paragraph_id', first_c.get('paragraph_id'))
                pb_obj.setdefault('ticket_hint', first_c.get('ticket_hint'))
        if not pa_obj.get('result_text') and _as_list(pa_obj.get('results')):
            first_r = pa_obj['results'][0]
            if isinstance(first_r, dict):
                pa_obj['result_text'] = first_r.get('result_text') or first_r.get('text') or ''
                for fk in ('metric_name', 'metric_value', 'metric_unit', 'p_value', 'ci_low', 'ci_high'):
                    if pa_obj.get(fk) is None and first_r.get(fk) is not None:
                        pa_obj[fk] = first_r[fk]
        if not pb_obj.get('result_text') and _as_list(pb_obj.get('results')):
            first_r = pb_obj['results'][0]
            if isinstance(first_r, dict):
                pb_obj['result_text'] = first_r.get('result_text') or first_r.get('text') or ''
                for fk in ('metric_name', 'metric_value', 'metric_unit', 'p_value', 'ci_low', 'ci_high'):
                    if pb_obj.get(fk) is None and first_r.get(fk) is not None:
                        pb_obj[fk] = first_r[fk]

        src_node = paper_primary_claim_node.get(pa_id) or paper_primary_result_node.get(pa_id) or f'paper:{pa_id}'
        tgt_node = paper_primary_claim_node.get(pb_id) or paper_primary_result_node.get(pb_id) or f'paper:{pb_id}'
        pa_obj['node_id'] = src_node
        pb_obj['node_id'] = tgt_node

        cls_res = classify_cross_paper_conflict(pa_obj, pb_obj)
        edge_t = cls_res['edge_type']
        if cls_res['is_divergent']:
            conflicts.append(cls_res)
            if edge_t is not None:
                _add_edge(
                    src_node,
                    tgt_node,
                    edge_t,
                    attributes={
                        'conflict_class': cls_res['conflict_class'],
                        'explanation': cls_res['explanation'],
                        'jump_coordinates': cls_res['jump_coordinates'],
                    },
                )
        elif edge_t == 'supported_by' and not cls_res['same_study_version_shift']['detected'] and not cls_res['meta_analysis_primary_overlap']['detected']:
            _add_edge(
                src_node,
                tgt_node,
                'supported_by',
                attributes={'relation': 'cross_paper_corroboration'},
            )

    # Pass 4: Multi-Signal Evidence Independence Analysis & `shares_evidence_source` edges
    independence = analyze_evidence_independence(
        papers_input,
        meta_overlaps=meta_overlaps,
        version_shifts=version_shifts,
    )
    for pair in independence['pair_audit_trail']:
        if pair['verdict'] in ('non_independent', 'partially_dependent'):
            _add_edge(
                f"paper:{pair['paper_a_id']}",
                f"paper:{pair['paper_b_id']}",
                'shares_evidence_source',
                attributes={
                    'independence_verdict': pair['verdict'],
                    'reason_code': pair['reason_code'],
                    'overlapping_signals': pair['overlapping_signals'],
                    'rationale': pair['rationale'],
                },
            )

    nodes_list = list(nodes_by_id.values())
    entity_counts = {et: 0 for et in ENTITY_TYPES_V8}
    for nd in nodes_list:
        entity_counts[nd['entity_type']] += 1
    edge_counts = {et: 0 for et in EDGE_TYPES_V8}
    for ed in edges:
        edge_counts[ed['edge_type']] += 1

    conflict_class_counts = {cc: 0 for cc in CONFLICT_CLASSES_V8}
    for c in conflicts:
        if c['conflict_class'] in conflict_class_counts:
            conflict_class_counts[c['conflict_class']] += 1

    return {
        'schema': SCHEMA_NETWORK_V2,
        'generated_at_utc': _utc_now(),
        'elapsed_ms': round((time.perf_counter() - t0) * 1000, 2),
        'external_network_calls': 0,
        'entity_types': list(ENTITY_TYPES_V8),
        'edge_types': list(EDGE_TYPES_V8),
        'summary': {
            'total_nodes': len(nodes_list),
            'total_edges': len(edges),
            'entity_type_counts': entity_counts,
            'edge_type_counts': edge_counts,
            'conflict_count': len(conflicts),
            'conflict_class_counts': conflict_class_counts,
            'version_shift_count': len(version_shifts),
            'meta_analysis_overlap_count': len(meta_overlaps),
            'raw_paper_count': independence['raw_paper_count'],
            'effective_independent_sources': independence['effective_independent_sources'],
        },
        'nodes': nodes_list,
        'edges': edges,
        'conflicts': conflicts,
        'version_comparisons': {
            'version_shift_count': len(version_shifts),
            'shifts': version_shifts,
        },
        'meta_analysis_overlaps': meta_overlaps,
        'independence_analysis': independence,
        'epistemic_notice': f'{DIFFERENT_RESULTS_NOTICE} {INDEPENDENCE_HONESTY_NOTICE}',
    }


# ---------------------------------------------------------------------------
# Interactive Progressive Graph Query Engine (`query_evidence_network_v2`)
# ---------------------------------------------------------------------------
def _bfs_shortest_path(
    nodes_by_id: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
    start_id: str,
    goal_id: str,
    *,
    directed: bool,
) -> tuple[list[str], list[dict[str, Any]]] | None:
    if start_id not in nodes_by_id or goal_id not in nodes_by_id:
        return None
    if start_id == goal_id:
        return [start_id], []

    adj: dict[str, list[tuple[str, dict[str, Any], str]]] = defaultdict(list)
    for ed in edges:
        src, tgt = ed['source'], ed['target']
        adj[src].append((tgt, ed, 'forward'))
        if not directed:
            adj[tgt].append((src, ed, 'reverse'))

    visited: set[str] = {start_id}
    queue: deque[tuple[str, list[str], list[dict[str, Any]]]] = deque([(start_id, [start_id], [])])
    while queue:
        curr, path_nodes, path_edges = queue.popleft()
        for nxt, ed, direction in adj.get(curr, ()):
            if nxt in visited:
                continue
            new_nodes = path_nodes + [nxt]
            new_edges = path_edges + [{**ed, 'traversal_direction': direction}]
            if nxt == goal_id:
                return new_nodes, new_edges
            visited.add(nxt)
            queue.append((nxt, new_nodes, new_edges))
    return None


def query_evidence_network_v2(
    network: dict[str, Any],
    *,
    node_types: list[str] | tuple[str, ...] | set[str] | None = None,
    edge_types: list[str] | tuple[str, ...] | set[str] | None = None,
    conflict_only: bool = False,
    expand_node_id: str | None = None,
    path_from: str | None = None,
    path_to: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    """Interactive progressive query engine over a V8 8-layer evidence network.

    Supports:
      - Typed node & edge filtering (`node_types`, `edge_types`)
      - `conflict_only` slicing with conflict jump coordinates (`paper_id`, `paragraph_id`, `ticket_hint`)
      - Progressive pagination (`offset`, `limit`, `total_nodes`, `returned_nodes`, `has_more`)
      - 1-hop neighborhood expansion (`expand_node_id`)
      - Shortest BFS evidence path tracing (`path_from`, `path_to`)
      - Cross-version comparison & independence summary
    """
    all_nodes: list[dict[str, Any]] = list(network.get('nodes') or [])
    all_edges: list[dict[str, Any]] = list(network.get('edges') or [])
    all_conflicts: list[dict[str, Any]] = list(network.get('conflicts') or [])
    nodes_by_id = {n['node_id']: n for n in all_nodes}

    safe_offset = max(0, int(offset))
    safe_limit = max(1, int(limit))

    # Normalize filters
    allowed_node_types: set[str] | None = None
    if node_types is not None:
        allowed_node_types = {
            _ENTITY_TYPE_CANONICAL.get(str(nt).strip().lower(), str(nt).strip())
            for nt in node_types
            if str(nt).strip()
        }

    allowed_edge_types: set[str] | None = None
    if edge_types is not None:
        allowed_edge_types = {str(et).strip() for et in edge_types if str(et).strip()}

    # Edge pool after edge_types and conflict_only filters
    filtered_edges = list(all_edges)
    if allowed_edge_types is not None:
        filtered_edges = [e for e in filtered_edges if e['edge_type'] in allowed_edge_types]
    if conflict_only:
        filtered_edges = [e for e in filtered_edges if e['edge_type'] in CONFLICT_EDGE_TYPES_V8]

    # Shortest BFS evidence path (computed over full edge_types-filtered graph so multi-hop tracing works cleanly)
    shortest_path: dict[str, Any] | None = None
    if path_from is not None and path_to is not None:
        path_edge_pool = [e for e in all_edges if (allowed_edge_types is None or e['edge_type'] in allowed_edge_types)]
        directed_res = _bfs_shortest_path(nodes_by_id, path_edge_pool, path_from, path_to, directed=True)
        if directed_res is not None:
            p_nodes, p_edges = directed_res
            shortest_path = {
                'from_node_id': path_from,
                'to_node_id': path_to,
                'found': True,
                'hop_count': len(p_edges),
                'traversal_mode': 'directed',
                'node_ids': p_nodes,
                'nodes': [nodes_by_id[nid] for nid in p_nodes],
                'edges': p_edges,
            }
        else:
            undir_res = _bfs_shortest_path(nodes_by_id, path_edge_pool, path_from, path_to, directed=False)
            if undir_res is not None:
                p_nodes, p_edges = undir_res
                shortest_path = {
                    'from_node_id': path_from,
                    'to_node_id': path_to,
                    'found': True,
                    'hop_count': len(p_edges),
                    'traversal_mode': 'undirected_evidence_chain',
                    'node_ids': p_nodes,
                    'nodes': [nodes_by_id[nid] for nid in p_nodes],
                    'edges': p_edges,
                }
            else:
                shortest_path = {
                    'from_node_id': path_from,
                    'to_node_id': path_to,
                    'found': False,
                    'hop_count': -1,
                    'traversal_mode': 'none',
                    'node_ids': [],
                    'nodes': [],
                    'edges': [],
                }

    # Node neighborhood expansion
    expanded_neighborhood: dict[str, Any] | None = None
    expand_node_scope: set[str] | None = None
    if expand_node_id is not None:
        center = nodes_by_id.get(expand_node_id)
        if center is None:
            expanded_neighborhood = {
                'center_node_id': expand_node_id,
                'found': False,
                'center_node': None,
                'neighbor_nodes': [],
                'incident_edges': [],
                'incoming_edges': [],
                'outgoing_edges': [],
                'degree': 0,
            }
            expand_node_scope = set()
        else:
            outgoing = [e for e in filtered_edges if e['source'] == expand_node_id]
            incoming = [e for e in filtered_edges if e['target'] == expand_node_id]
            incident = outgoing + incoming
            neighbor_ids: list[str] = []
            seen_nb: set[str] = {expand_node_id}
            for e in incident:
                other = e['target'] if e['source'] == expand_node_id else e['source']
                if other not in seen_nb and other in nodes_by_id:
                    seen_nb.add(other)
                    neighbor_ids.append(other)
            neighbor_nodes = [
                nodes_by_id[nid]
                for nid in neighbor_ids
                if allowed_node_types is None or nodes_by_id[nid]['entity_type'] in allowed_node_types
            ]
            expanded_neighborhood = {
                'center_node_id': expand_node_id,
                'found': True,
                'center_node': center,
                'neighbor_nodes': neighbor_nodes,
                'incident_edges': incident,
                'incoming_edges': incoming,
                'outgoing_edges': outgoing,
                'degree': len(incident),
            }
            expand_node_scope = {expand_node_id} | {n['node_id'] for n in neighbor_nodes}

    # Filter node list
    filtered_nodes = list(all_nodes)
    if conflict_only:
        conflict_node_ids: set[str] = set()
        for e in filtered_edges:
            conflict_node_ids.add(e['source'])
            conflict_node_ids.add(e['target'])
        for c in all_conflicts:
            jc = c.get('jump_coordinates') or {}
            for side in ('study_a', 'study_b'):
                nid = (jc.get(side) or {}).get('node_id')
                if nid:
                    conflict_node_ids.add(nid)
        filtered_nodes = [n for n in filtered_nodes if n['node_id'] in conflict_node_ids]

    if expand_node_scope is not None:
        filtered_nodes = [n for n in filtered_nodes if n['node_id'] in expand_node_scope]

    if allowed_node_types is not None:
        filtered_nodes = [
            n for n in filtered_nodes
            if n['entity_type'] in allowed_node_types or (expand_node_id and n['node_id'] == expand_node_id)
        ]

    total_nodes = len(filtered_nodes)
    paged_nodes = filtered_nodes[safe_offset:safe_offset + safe_limit]
    returned_nodes = len(paged_nodes)
    has_more = (safe_offset + returned_nodes) < total_nodes

    paged_node_ids = {n['node_id'] for n in paged_nodes}
    visible_edges = [
        e for e in filtered_edges
        if e['source'] in paged_node_ids and e['target'] in paged_node_ids
    ]

    # Conflict list with jump coordinates
    visible_conflicts = [
        {
            'study_a_id': c['study_a_id'],
            'study_b_id': c['study_b_id'],
            'conflict_class': c['conflict_class'],
            'conflict_label_zh': c.get('conflict_label_zh', ''),
            'edge_type': c.get('edge_type'),
            'is_true_conflict': c.get('is_true_conflict', False),
            'human_review_required': c.get('human_review_required', False),
            'paper_id': c.get('paper_id'),
            'paragraph_id': c.get('paragraph_id'),
            'ticket_hint': c.get('ticket_hint'),
            'jump_coordinates': c.get('jump_coordinates'),
            'explanation': c.get('explanation', ''),
        }
        for c in all_conflicts
        if (not expand_node_scope) or (
            ((c.get('jump_coordinates') or {}).get('study_a', {}).get('node_id') in expand_node_scope)
            or ((c.get('jump_coordinates') or {}).get('study_b', {}).get('node_id') in expand_node_scope)
        )
    ]

    indep = network.get('independence_analysis') or {}
    ver_cmp = network.get('version_comparisons') or {'version_shift_count': 0, 'shifts': []}

    return {
        'schema': SCHEMA_NETWORK_V2,
        'query': {
            'node_types': sorted(allowed_node_types) if allowed_node_types is not None else None,
            'edge_types': sorted(allowed_edge_types) if allowed_edge_types is not None else None,
            'conflict_only': bool(conflict_only),
            'expand_node_id': expand_node_id,
            'path_from': path_from,
            'path_to': path_to,
            'offset': safe_offset,
            'limit': safe_limit,
        },
        'total_nodes': total_nodes,
        'returned_nodes': returned_nodes,
        'has_more': has_more,
        'offset': safe_offset,
        'limit': safe_limit,
        'total_edges': len(filtered_edges),
        'returned_edges': len(visible_edges),
        'nodes': paged_nodes,
        'edges': visible_edges,
        'expanded_neighborhood': expanded_neighborhood,
        'shortest_path': shortest_path,
        'conflicts': visible_conflicts,
        'version_comparison_summary': ver_cmp,
        'independence_summary': {
            'raw_paper_count': indep.get('raw_paper_count', 0),
            'effective_independent_sources': indep.get('effective_independent_sources'),
            'verdict_counts': indep.get('verdict_counts', {}),
            'meta_analysis_overlap_count': len(network.get('meta_analysis_overlaps') or []),
        },
    }


# ---------------------------------------------------------------------------
# Cross-Paper Network Benchmark V2 Runner (`run_cross_paper_network_benchmark_v2`)
# ---------------------------------------------------------------------------
BENCHMARK_V2_METRIC_DEFINITIONS: dict[str, dict[str, str]] = {
    'conflict_classification.accuracy': {
        'label': '6 类跨论文冲突归因准确率',
        'formula': 'exact_conflict_class_matches / total_conflict_cases',
    },
    'non_naive_difference_separation.false_error_rate': {
        'label': '语境差异误判为真实冲突率（False-Error Rate，越低越好）',
        'formula': 'contextual_or_indeterminate_predicted_as_true_conflict / total_non_true_conflict_cases',
    },
    'non_naive_difference_separation.contextual_separation_accuracy': {
        'label': '四类语境差异精准分离准确率',
        'formula': 'exact_contextual_class_matches / total_contextual_difference_cases',
    },
    'independence_analysis.accuracy': {
        'label': '多信号独立性判定准确率',
        'formula': 'exact_pair_verdict_matches / total_expected_independence_pairs',
    },
    'independence_analysis.independence_unconfirmed_honesty_rate': {
        'label': '独立性未确认（independence_unconfirmed）诚实率',
        'formula': 'honest_unconfirmed_predictions / total_expected_unconfirmed_pairs',
    },
    'independence_analysis.same_author_false_non_independence_rate': {
        'label': '仅凭同作者/同机构误判非独立率（Anti-False-Positive，必须为 0.0）',
        'formula': 'same_author_non_shared_provenance_falsely_marked_non_independent / total_same_author_guard_pairs',
    },
    'meta_analysis_double_count_detection.detection_rate': {
        'label': '荟萃分析与原始研究重叠防重复计数检出率',
        'formula': 'detected_meta_overlap_cases / total_expected_meta_overlap_cases',
    },
    'version_shift_detection.detection_rate': {
        'label': '同研究跨版本（v1->v2/发表版）核心数值漂移检出率',
        'formula': 'detected_version_shift_cases / total_expected_version_shift_cases',
    },
    'interactive_graph_query.shortest_path_accuracy': {
        'label': '8 层证据网络多跳最短路径与渐进分页查询准确率',
        'formula': 'passed_graph_query_checks / total_graph_query_checks',
    },
}


def load_cross_paper_network_v2_cases(cases_path: Path | str | None = None) -> dict[str, Any]:
    """Load the frozen 14-case V8 Cross-Paper Scientific Evidence Network V2 benchmark."""
    path = Path(cases_path or DEFAULT_NETWORK_V2_CASES_PATH).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'V8 跨论文证据网络 V2 基准文件不存在：{path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError('V8 跨论文证据网络 V2 基准文件格式无效：缺少 cases 列表')
    return data


def run_cross_paper_network_benchmark_v2(
    cases_path: Path | str | None = None,
    *,
    write_receipt_path: Path | str | None = None,
) -> dict[str, Any]:
    """Execute the 14-case V8 Cross-Paper Evidence Network V2 benchmark offline.

    Zero case-ID hardcoding, zero external network calls, zero LLM calls.
    Computes strictly stratified per-task metrics across all V8 capabilities.
    """
    t_start = time.perf_counter()
    catalog = load_cross_paper_network_v2_cases(cases_path)
    cases = catalog['cases']

    # Stratified counters
    conflict_total = 0
    conflict_exact = 0
    per_class_total: dict[str, int] = {cc: 0 for cc in CONFLICT_CLASSES_V8}
    per_class_correct: dict[str, int] = {cc: 0 for cc in CONFLICT_CLASSES_V8}
    tc_tp = tc_fp = tc_fn = 0

    non_true_conflict_total = 0
    false_error_count = 0
    contextual_total = 0
    contextual_correct = 0

    indep_pair_total = 0
    indep_pair_correct = 0
    indep_range_total = 0
    indep_range_correct = 0
    unconfirmed_expected = 0
    unconfirmed_honest = 0
    same_author_guard_total = 0
    same_author_false_non_indep = 0

    meta_total = 0
    meta_detected = 0

    version_total = 0
    version_detected = 0

    graph_checks_total = 0
    graph_checks_passed = 0
    entity_layer_total = 0
    entity_layer_matched = 0

    case_results: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    contextual_classes = frozenset({
        'condition_difference',
        'population_difference',
        'method_difference',
        'statistical_definition_difference',
    })

    for case in cases:
        ct0 = time.perf_counter()
        bundle = copy.deepcopy(case['bundle'])
        network = build_evidence_network_v2(bundle)
        elapsed_ms = round((time.perf_counter() - ct0) * 1000, 2)
        latencies_ms.append(elapsed_ms)

        case_passed = True
        checks: dict[str, Any] = {}

        # 1. Conflict Classification Grading
        exp_conflict = case.get('expected_conflict')
        if isinstance(exp_conflict, dict):
            conflict_total += 1
            exp_cls = exp_conflict['conflict_class']
            per_class_total[exp_cls] = per_class_total.get(exp_cls, 0) + 1

            # Locate matching conflict comparison from network (or directly evaluate specified pair)
            pair_a = exp_conflict.get('study_a_id')
            pair_b = exp_conflict.get('study_b_id')
            matched_conflict = None
            for c in network['conflicts']:
                if (pair_a is None and pair_b is None) or ({c['study_a_id'], c['study_b_id']} == {pair_a, pair_b}):
                    matched_conflict = c
                    break
            act_cls = matched_conflict['conflict_class'] if matched_conflict else 'none'
            cls_ok = act_cls == exp_cls

            if exp_conflict.get('require_human_review'):
                if not (matched_conflict and matched_conflict.get('human_review_required')):
                    cls_ok = False
            if 'expected_edge_type' in exp_conflict:
                act_edge = matched_conflict.get('edge_type') if matched_conflict else None
                if act_edge != exp_conflict['expected_edge_type']:
                    cls_ok = False

            if cls_ok:
                conflict_exact += 1
                per_class_correct[exp_cls] = per_class_correct.get(exp_cls, 0) + 1
            else:
                case_passed = False

            # True conflict P/R/F1 & false-error rate
            if exp_cls == 'true_evidence_conflict':
                if act_cls == 'true_evidence_conflict':
                    tc_tp += 1
                else:
                    tc_fn += 1
            else:
                non_true_conflict_total += 1
                if act_cls == 'true_evidence_conflict':
                    tc_fp += 1
                    false_error_count += 1
                if exp_cls in contextual_classes:
                    contextual_total += 1
                    if act_cls == exp_cls:
                        contextual_correct += 1

            checks['conflict'] = {
                'expected': exp_cls,
                'actual': act_cls,
                'passed': cls_ok,
            }

        # 2. Multi-Signal Independence Analysis Grading
        exp_indep = case.get('expected_independence')
        if isinstance(exp_indep, dict):
            indep = network['independence_analysis']
            pair_lookup = {
                frozenset((p['paper_a_id'], p['paper_b_id'])): p
                for p in indep['pair_audit_trail']
            }
            pair_results: list[dict[str, Any]] = []
            indep_ok = True

            for ep in exp_indep.get('pairs') or []:
                indep_pair_total += 1
                p_key = frozenset((ep['paper_a_id'], ep['paper_b_id']))
                actual_pair = pair_lookup.get(p_key)
                act_v = actual_pair['verdict'] if actual_pair else None
                exp_v = ep['verdict']
                ok = act_v == exp_v

                if ep.get('require_anti_false_positive_guard'):
                    same_author_guard_total += 1
                    if act_v == 'non_independent':
                        same_author_false_non_indep += 1
                    if not (actual_pair and actual_pair.get('anti_false_positive_guard_triggered')):
                        ok = False

                if exp_v == 'independence_unconfirmed':
                    unconfirmed_expected += 1
                    if act_v == 'independence_unconfirmed' and actual_pair and actual_pair.get('verdict_zh') == INDEPENDENCE_UNCONFIRMED_LABEL:
                        unconfirmed_honest += 1
                    else:
                        ok = False

                if ok:
                    indep_pair_correct += 1
                else:
                    indep_ok = False
                    case_passed = False

                pair_results.append({
                    'pair': [ep['paper_a_id'], ep['paper_b_id']],
                    'expected': exp_v,
                    'actual': act_v,
                    'passed': ok,
                })

            # Effective independent sources range check
            range_ok = True
            if 'effective_min' in exp_indep and 'effective_max' in exp_indep:
                indep_range_total += 1
                eff = indep['effective_independent_sources']
                raw_ok = ('raw_paper_count' not in exp_indep) or (indep['raw_paper_count'] == int(exp_indep['raw_paper_count']))
                range_ok = (
                    raw_ok
                    and eff['min'] == int(exp_indep['effective_min'])
                    and eff['max'] == int(exp_indep['effective_max'])
                )
                if range_ok:
                    indep_range_correct += 1
                else:
                    indep_ok = False
                    case_passed = False

            checks['independence'] = {
                'passed': indep_ok,
                'pairs': pair_results,
                'effective_independent_sources': indep['effective_independent_sources'],
                'range_ok': range_ok,
            }

        # 3. Meta-Analysis Double-Count Overlap Grading
        exp_meta = case.get('expected_meta_overlap')
        if isinstance(exp_meta, dict):
            meta_total += 1
            overlaps = network['meta_analysis_overlaps']
            min_count = int(exp_meta.get('min_overlap_count', 1))
            meta_id = exp_meta.get('meta_analysis_paper_id')
            req_prim = set(exp_meta.get('primary_study_paper_ids') or [])
            found_prim = {
                m['primary_study_paper_id']
                for m in overlaps
                if (meta_id is None or m['meta_analysis_paper_id'] == meta_id)
            }
            edge_exists = any(e['edge_type'] == 'meta_analysis_includes' for e in network['edges'])
            m_ok = len(overlaps) >= min_count and req_prim <= found_prim and edge_exists
            if m_ok:
                meta_detected += 1
            else:
                case_passed = False
            checks['meta_overlap'] = {
                'passed': m_ok,
                'detected_count': len(overlaps),
                'matched_primaries': sorted(found_prim),
            }

        # 4. Same-Study Version Shift Grading
        exp_ver = case.get('expected_version_shift')
        if isinstance(exp_ver, dict):
            version_total += 1
            shifts = network['version_comparisons']['shifts']
            v_ok = bool(shifts)
            if v_ok:
                s0 = shifts[0]
                if exp_ver.get('require_headline_changed') and not s0.get('headline_changed'):
                    v_ok = False
                if exp_ver.get('require_numeric_change') and not s0.get('numeric_changes'):
                    v_ok = False
                if exp_ver.get('require_direction_change') and not s0.get('claim_direction_changed'):
                    v_ok = False
                if not any(e['edge_type'] == 'version_of' for e in network['edges']):
                    v_ok = False
            if v_ok:
                version_detected += 1
            else:
                case_passed = False
            checks['version_shift'] = {
                'passed': v_ok,
                'shifts_detected': len(shifts),
            }

        # 5. Interactive Graph Query (8-layer coverage, pagination, expansion, conflict_only, BFS shortest path)
        exp_graph = case.get('expected_graph_query')
        if isinstance(exp_graph, dict):
            graph_detail: dict[str, Any] = {}
            g_ok = True

            req_layers = exp_graph.get('required_entity_types') or []
            if req_layers:
                present_layers = {
                    et for et, cnt in network['summary']['entity_type_counts'].items() if cnt > 0
                }
                entity_layer_total += len(req_layers)
                matched_layers = [et for et in req_layers if et in present_layers]
                entity_layer_matched += len(matched_layers)
                layers_ok = len(matched_layers) == len(req_layers)
                graph_checks_total += 1
                if layers_ok:
                    graph_checks_passed += 1
                else:
                    g_ok = False
                graph_detail['entity_layers_ok'] = layers_ok

            if exp_graph.get('test_pagination'):
                graph_checks_total += 1
                lim = int(exp_graph.get('page_limit', 5))
                page1 = query_evidence_network_v2(network, offset=0, limit=lim)
                seen_ids = [n['node_id'] for n in page1['nodes']]
                has_more_ok = page1['has_more'] is (page1['total_nodes'] > lim)
                off = lim
                while off < page1['total_nodes']:
                    pg = query_evidence_network_v2(network, offset=off, limit=lim)
                    seen_ids.extend(n['node_id'] for n in pg['nodes'])
                    off += lim
                pag_ok = has_more_ok and len(seen_ids) == page1['total_nodes'] and len(set(seen_ids)) == page1['total_nodes']
                if pag_ok:
                    graph_checks_passed += 1
                else:
                    g_ok = False
                graph_detail['pagination_ok'] = pag_ok

            if exp_graph.get('expand_node_id'):
                graph_checks_total += 1
                exp_res = query_evidence_network_v2(network, expand_node_id=exp_graph['expand_node_id'])
                nb = exp_res['expanded_neighborhood']
                min_deg = int(exp_graph.get('min_expand_degree', 1))
                exp_ok = bool(nb and nb['found'] and nb['degree'] >= min_deg)
                if exp_ok:
                    graph_checks_passed += 1
                else:
                    g_ok = False
                graph_detail['expand_ok'] = exp_ok

            if exp_graph.get('path_from') and exp_graph.get('path_to'):
                graph_checks_total += 1
                p_res = query_evidence_network_v2(
                    network,
                    path_from=exp_graph['path_from'],
                    path_to=exp_graph['path_to'],
                )
                sp = p_res['shortest_path']
                min_hops = int(exp_graph.get('min_hops', 1))
                max_hops = int(exp_graph.get('max_hops', 10))
                p_ok = bool(sp and sp['found'] and min_hops <= sp['hop_count'] <= max_hops)
                if p_ok:
                    graph_checks_passed += 1
                else:
                    g_ok = False
                graph_detail['shortest_path_ok'] = p_ok
                graph_detail['shortest_path_hops'] = sp['hop_count'] if sp else -1

            if exp_graph.get('test_conflict_only'):
                graph_checks_total += 1
                c_res = query_evidence_network_v2(network, conflict_only=True)
                co_ok = (
                    all(e['edge_type'] in CONFLICT_EDGE_TYPES_V8 for e in c_res['edges'])
                    and all(bool(c.get('paper_id') and c.get('paragraph_id') and c.get('ticket_hint')) for c in c_res['conflicts'])
                )
                if co_ok:
                    graph_checks_passed += 1
                else:
                    g_ok = False
                graph_detail['conflict_only_ok'] = co_ok

            if not g_ok:
                case_passed = False
            checks['graph_query'] = {'passed': g_ok, **graph_detail}

        case_results.append({
            'case_id': case['case_id'],
            'category': case['category'],
            'title': case['title'],
            'passed': case_passed,
            'elapsed_ms': elapsed_ms,
            'network_summary': {
                'total_nodes': network['summary']['total_nodes'],
                'total_edges': network['summary']['total_edges'],
                'conflict_count': network['summary']['conflict_count'],
                'version_shift_count': network['summary']['version_shift_count'],
                'meta_analysis_overlap_count': network['summary']['meta_analysis_overlap_count'],
            },
            'checks': checks,
        })

    tc_precision = _safe_div(tc_tp, tc_tp + tc_fp)
    tc_recall = _safe_div(tc_tp, tc_tp + tc_fn)
    tc_f1 = _safe_div(2 * tc_precision * tc_recall, tc_precision + tc_recall)

    per_task_metrics = {
        'conflict_classification': {
            'accuracy': _safe_div(conflict_exact, conflict_total),
            'exact_matches': conflict_exact,
            'total_cases': conflict_total,
            'per_class_accuracy': {
                cc: _safe_div(per_class_correct[cc], per_class_total[cc])
                for cc in CONFLICT_CLASSES_V8
                if per_class_total[cc] > 0
            },
            'true_conflict_precision': tc_precision,
            'true_conflict_recall': tc_recall,
            'true_conflict_f1': tc_f1,
        },
        'non_naive_difference_separation': {
            'false_error_rate': _safe_div(false_error_count, non_true_conflict_total),
            'false_error_count': false_error_count,
            'non_true_conflict_total': non_true_conflict_total,
            'contextual_separation_accuracy': _safe_div(contextual_correct, contextual_total),
            'contextual_correct': contextual_correct,
            'contextual_total': contextual_total,
        },
        'independence_analysis': {
            'accuracy': _safe_div(indep_pair_correct, indep_pair_total),
            'pair_correct': indep_pair_correct,
            'pair_total': indep_pair_total,
            'effective_count_range_accuracy': _safe_div(indep_range_correct, indep_range_total),
            'independence_unconfirmed_honesty_rate': _safe_div(unconfirmed_honest, unconfirmed_expected),
            'unconfirmed_honest': unconfirmed_honest,
            'unconfirmed_expected': unconfirmed_expected,
            'same_author_false_non_independence_rate': _safe_div(same_author_false_non_indep, same_author_guard_total),
            'same_author_guard_total': same_author_guard_total,
        },
        'meta_analysis_double_count_detection': {
            'detection_rate': _safe_div(meta_detected, meta_total),
            'detected': meta_detected,
            'total': meta_total,
        },
        'version_shift_detection': {
            'detection_rate': _safe_div(version_detected, version_total),
            'detected': version_detected,
            'total': version_total,
        },
        'interactive_graph_query': {
            'check_accuracy': _safe_div(graph_checks_passed, graph_checks_total),
            'checks_passed': graph_checks_passed,
            'checks_total': graph_checks_total,
            'entity_layer_coverage_rate': _safe_div(entity_layer_matched, entity_layer_total),
        },
        'runtime': {
            'avg_latency_ms': round(sum(latencies_ms) / max(len(latencies_ms), 1), 2),
            'external_network_calls': 0,
        },
    }

    passed_cases = sum(1 for c in case_results if c['passed'])
    receipt = {
        'schema': BENCHMARK_NETWORK_V2_SCHEMA,
        'dataset_version': catalog.get('dataset_version', 'lunheng.cross-paper-network-bench.v8.0'),
        'generated_at_utc': _utc_now(),
        'total_elapsed_ms': round((time.perf_counter() - t_start) * 1000, 2),
        'total_cases': len(case_results),
        'passed_cases': passed_cases,
        'all_passed': passed_cases == len(case_results),
        'per_task_metrics': per_task_metrics,
        'metric_definitions': copy.deepcopy(BENCHMARK_V2_METRIC_DEFINITIONS),
        'case_results': case_results,
        'epistemic_notice': (
            '本 V8 跨论文科学证据网络 V2 基准在本地确定性离线运行（0 次外部联网、0 次大模型调用、零案例 ID 硬编码），'
            '分层报告 6 类冲突归因、非朴素差异分离（假报错率）、7 信号独立性与「独立性未确认」诚实率、'
            '荟萃分析防重复计数、跨版本核心数值漂移以及 8 层交互图查询实测指标。'
        ),
    }

    if write_receipt_path is not None:
        out_path = Path(write_receipt_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    return receipt


__all__ = [
    'BENCHMARK_NETWORK_V2_SCHEMA',
    'BENCHMARK_V2_METRIC_DEFINITIONS',
    'CASES_NETWORK_V2_SCHEMA',
    'CONFLICT_CLASSES_V8',
    'CONFLICT_CLASS_LABELS_ZH',
    'CONFLICT_CLASS_TO_EDGE',
    'CONFLICT_EDGE_TYPES_V8',
    'DEFAULT_NETWORK_V2_CASES_PATH',
    'DEFAULT_NETWORK_V2_RECEIPT_PATH',
    'DIFFERENT_RESULTS_NOTICE',
    'EDGE_TYPES_V8',
    'ENTITY_TYPES_V8',
    'INDEPENDENCE_HONESTY_NOTICE',
    'INDEPENDENCE_SIGNALS_V8',
    'INDEPENDENCE_UNCONFIRMED_LABEL',
    'INDEPENDENCE_VERDICTS_V8',
    'INDEPENDENCE_VERDICT_LABELS_ZH',
    'RESEARCH_CONTEXT_FIELDS',
    'SCHEMA_NETWORK_V2',
    'analyze_evidence_independence',
    'build_evidence_network_v2',
    'classify_cross_paper_conflict',
    'detect_meta_analysis_primary_overlap',
    'detect_same_study_version_shift',
    'extract_research_context',
    'load_cross_paper_network_v2_cases',
    'normalize_license_spdx',
    'query_evidence_network_v2',
    'run_cross_paper_network_benchmark_v2',
]
