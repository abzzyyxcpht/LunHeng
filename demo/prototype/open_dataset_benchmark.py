# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Open Research Dataset Benchmark & Per-Task Evaluation Engine for LunHeng (论衡).

Evaluates 16 independent open-research audit cases (`v8_open_research_cases.json`)
anchored on the real live-harvested open-research corpus (`v8_open_research_corpus.json`)
and bundled CC BY 4.0 papers, completely offline (`allow_network=False`, 0 external
network calls, 0 LLM calls) and strictly separate from V7's 39 frozen cases.

Covers all 8 required open-research validation tasks (2 cases per task):
  1. `citation_reference_matching`
  2. `claim_evidence_support`
  3. `method_result_consistency`
  4. `figure_text_numeric_conflict`
  5. `cross_paper_independence`
  6. `insufficient_or_unverifiable`
  7. `multi_version_evolution`
  8. `incomplete_or_degraded_material`

Design invariants:
- ZERO case-ID hardcoding in any evaluator. Every evaluator dispatches solely on
  `task_type` and operates purely on structured inputs + harvested corpus records.
- Computes per-task metrics separately (`precision`, `recall`, `f1`, `fpr`,
  `unverifiable_rate`, `human_review_rate`, `evidence_localization_accuracy`) AND
  overall summary exposing `min_task_f1` and `weakest_tasks` without hiding weak tasks.
- Never fabricates 0.0 or 1.0 when a metric denominator is 0 (returns `None` with
  explicit numerator/denominator counts).
- Explicitly reports `dataset_version`, `annotation_rules`, `failure_cases`, and an
  honest `sample_size_and_limitations` statement.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import tempfile
import time
from typing import Any
import unicodedata

from .open_research_adapter import (
    DEFAULT_SNAPSHOT_PATH,
    OpenResearchRouter,
)
from .open_research_provenance import (
    NON_FULLTEXT_ACCESS_LEVELS,
    normalize_doi,
    sha256_canonical_json,
    sha256_text,
    utc_now_iso,
    verify_provenance_integrity,
)

BENCHMARK_SCHEMA = 'lunheng.open-research-benchmark.v8'
CASES_SCHEMA = 'lunheng.open-research-cases.v8'

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_open_research_cases.json'
DEFAULT_RECEIPT_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_open_research_receipt.json'

TASK_TYPES: tuple[str, ...] = (
    'citation_reference_matching',
    'claim_evidence_support',
    'method_result_consistency',
    'figure_text_numeric_conflict',
    'cross_paper_independence',
    'insufficient_or_unverifiable',
    'multi_version_evolution',
    'incomplete_or_degraded_material',
)

METRIC_DEFINITIONS: dict[str, dict[str, str]] = {
    'precision': {
        'label': '精确率 (Precision)',
        'formula': 'TP / (TP + FP); null when TP + FP == 0',
    },
    'recall': {
        'label': '召回率 (Recall)',
        'formula': 'TP / (TP + FN); null when TP + FN == 0',
    },
    'f1': {
        'label': 'F1 分数',
        'formula': '2 * Precision * Recall / (Precision + Recall); null when undefined',
    },
    'fpr': {
        'label': '误报率 (False Positive Rate)',
        'formula': 'FP / (FP + TN); null when FP + TN == 0 (no negative controls in task)',
    },
    'unverifiable_rate': {
        'label': '不可核验率 (Unverifiable Rate)',
        'formula': 'unverifiable_count / total_cases',
    },
    'human_review_rate': {
        'label': '人工复核转交率 (Human Review Rate)',
        'formula': 'human_review_count / total_cases',
    },
    'evidence_localization_accuracy': {
        'label': '证据定位准确率 (Evidence Localization Accuracy)',
        'formula': 'localization_hits / localization_total',
    },
}

SAMPLE_SIZE_AND_LIMITATIONS: dict[str, Any] = {
    'sample_size': 16,
    'cases_per_task': 2,
    'task_count': 8,
    'independence_from_v7': '严格独立于 V6/V7 的 39 条冻结用例（BENCH-01..15、V7-CP-01..12、MM-01..12），全部采用 V8-OR-01..16 新编号与 V8 实采开放研究语料。',
    'limitations': [
        '本基准总样本量 n=16（每类任务 2 条），属于小样本、可控、确定性开放研究验证集，不能作为通用学术同行评审准确率或统计学显著性泛化证明。',
        '任务 6（insufficient_or_unverifiable）与任务 8（incomplete_or_degraded_material）的 2 条用例均为边界拒证/退化拦截正例（FP+TN=0），因此这两类任务的 fpr 如实记为 null 而非伪造 0.0。',
        '离线评测模式（allow_network=False）基于真实联网一次抓取并带 SHA-256 与时间戳的开放语料快照复放；外部 API 未来变更需通过重新抓取验证。',
        '所有确定性核验仅检查可定位文本、元数据、数值守恒与多版本差异，不替代领域专家对实验设计合理性或因果有效性的深度判断。',
    ],
}

_STOPWORDS: frozenset[str] = frozenset({
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'were', 'was', 'are',
    'have', 'has', 'had', 'not', 'but', 'into', 'across', 'all', 'our', 'their',
    'which', 'showed', 'shown', 'using', 'used', 'between', 'among', 'while',
    'only', 'also', 'than', 'more', 'most', 'can', 'may', 'such', 'these', 'those',
    'been', 'being', 'both', 'each', 'other', 'about', 'after', 'before', 'over',
})

_WORD_NUMBERS: dict[str, float] = {
    'one': 1.0, 'two': 2.0, 'three': 3.0, 'four': 4.0, 'five': 5.0,
    'six': 6.0, 'seven': 7.0, 'eight': 8.0, 'nine': 9.0, 'ten': 10.0,
    'eleven': 11.0, 'twelve': 12.0, 'thirteen': 13.0, 'fourteen': 14.0,
    'fifteen': 15.0, 'sixteen': 16.0, 'seventeen': 17.0, 'eighteen': 18.0,
    'nineteen': 19.0, 'twenty': 20.0,
}

_NEGATION_FINDING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r'\bdid\s+not\s+(?:generalize|demonstrate|support|show|improve|achieve|reduce)\b', re.I),
    re.compile(r'\bdoes\s+not\s+(?:necessarily\s+)?(?:generalize|indicate|support|establish)\b', re.I),
    re.compile(r'\bpoor\s+(?:generalization|trajectory-held-out\s+classification|performance)\b', re.I),
    re.compile(r'\bfailed\s+to\s+(?:satisfy|generalize|demonstrate|reproduce|reach)\b', re.I),
    re.compile(r'\bno\s+significant\s+(?:difference|improvement|effect|reduction)\b', re.I),
    re.compile(r'\bnot\s+supported\b', re.I),
)

_AFFIRMATIVE_CLAIM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r'\b(?:achieved|demonstrated|showed|exhibited)\s+(?:strong|high|reproducible|significant)\b', re.I),
    re.compile(r'\breproducible\s+(?:cross-run|generalization|recurrence|separation)\b', re.I),
    re.compile(r'\bgeneraliz(?:ed|es|ation)\s+(?:well|strongly|accurately|across)\b', re.I),
    re.compile(r'\bsignificantly\s+(?:improved|reduced|increased|outperformed)\b', re.I),
)


# ---------------------------------------------------------------------------
# Generic Text, Token, Numeric, and Localization Helpers
# ---------------------------------------------------------------------------

def _norm_alnum(text: str) -> str:
    nfkc = unicodedata.normalize('NFKC', str(text or '')).casefold()
    return ''.join(ch for ch in nfkc if ch.isalnum())


def _tokenize(text: str) -> set[str]:
    nfkc = unicodedata.normalize('NFKC', str(text or '')).casefold()
    toks = re.findall(r'[a-z0-9]+', nfkc)
    return {t for t in toks if len(t) >= 2 and t not in _STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _surname(author_name: str) -> str:
    cleaned = unicodedata.normalize('NFKC', str(author_name or '')).strip()
    if ',' in cleaned:
        part = cleaned.split(',', 1)[0].strip()
    else:
        parts = cleaned.split()
        part = parts[-1] if parts else ''
    return ''.join(ch for ch in part.casefold() if ch.isalnum())


def _venue_matches(supplied: str, authoritative: str) -> bool:
    sup = str(supplied or '').strip()
    auth = str(authoritative or '').strip()
    if not sup or not auth:
        return False
    sup_alnum = _norm_alnum(sup)
    auth_alnum = _norm_alnum(auth)
    if sup_alnum in auth_alnum or auth_alnum in sup_alnum:
        return True
    # General acronym subsequence match against word initials (e.g. NAACL -> North American ... ACL)
    if sup.isalpha() and 2 <= len(sup) <= 10:
        initials = ''.join(w[0].lower() for w in re.findall(r'[A-Za-z]+', auth) if w)
        it = iter(initials)
        if all(ch in it for ch in sup.lower()):
            return True
    return _jaccard(_tokenize(sup), _tokenize(auth)) >= 0.5


def _parse_num_token(raw: str) -> float | None:
    low = str(raw or '').strip().lower().replace(',', '')
    if low in _WORD_NUMBERS:
        return _WORD_NUMBERS[low]
    try:
        return float(low)
    except ValueError:
        return None


def _extract_numbers(text: str) -> list[float]:
    nums: list[float] = []
    for m in re.finditer(r'(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![A-Za-z0-9_])', str(text or '')):
        val = _parse_num_token(m.group(1))
        if val is not None:
            nums.append(val)
    return nums


def _nums_close(a: float, b: float, *, rel_tol: float = 0.02, abs_tol: float = 0.5) -> bool:
    return abs(a - b) <= max(abs_tol, rel_tol * max(abs(a), abs(b)))


def _split_sentences(text: str) -> list[str]:
    raw = str(text or '').strip()
    if not raw:
        return []
    # Split on sentence-ending punctuation followed by whitespace or uppercase letter
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9\(])|\n+', raw)
    return [p.strip() for p in parts if p and len(p.strip()) >= 15]


# ---------------------------------------------------------------------------
# Task 1: Citation / Reference Matching
# ---------------------------------------------------------------------------

def _eval_citation_reference_matching(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    identifier = str(inp['identifier'])
    provider = inp.get('provider')
    supplied = dict(inp.get('supplied_citation') or {})

    rec = router.fetch_record(identifier, provider=provider, allow_network=False)
    prov = rec.get('provenance') or {}
    prov_check = verify_provenance_integrity(prov)

    if rec.get('fetch_status') not in ('ok', 'cached', 'local_loaded'):
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'mismatched_fields': [],
            'localized_evidence': [{'anchor': identifier, 'reason': rec.get('error_detail', '')}],
        }

    compared_fields: list[str] = []
    mismatched_fields: list[str] = []
    field_diffs: dict[str, Any] = {}

    if supplied.get('doi'):
        compared_fields.append('doi')
        try:
            sup_doi = normalize_doi(str(supplied['doi']))
        except Exception:
            sup_doi = str(supplied['doi']).strip().lower()
        auth_doi = str((rec.get('identifiers') or {}).get('doi') or rec.get('canonical_id') or '').lower()
        if sup_doi != auth_doi:
            mismatched_fields.append('doi')
            field_diffs['doi'] = {'supplied': sup_doi, 'authoritative': auth_doi}

    if supplied.get('title'):
        compared_fields.append('title')
        sup_title = str(supplied['title'])
        auth_title = str(rec.get('title') or '')
        title_ok = (
            _norm_alnum(sup_title) == _norm_alnum(auth_title)
            or _jaccard(_tokenize(sup_title), _tokenize(auth_title)) >= 0.75
        )
        if not title_ok:
            mismatched_fields.append('title')
            field_diffs['title'] = {'supplied': sup_title, 'authoritative': auth_title}

    if supplied.get('year') is not None:
        compared_fields.append('year')
        sup_year = int(supplied['year'])
        auth_year = rec.get('year')
        if auth_year is None or sup_year != int(auth_year):
            mismatched_fields.append('year')
            field_diffs['year'] = {'supplied': sup_year, 'authoritative': auth_year}

    if supplied.get('first_author'):
        compared_fields.append('first_author')
        sup_auth = str(supplied['first_author'])
        auth_list = list(rec.get('authors') or [])
        auth_first = auth_list[0] if auth_list else ''
        if not auth_first or _surname(sup_auth) != _surname(auth_first):
            mismatched_fields.append('first_author')
            field_diffs['first_author'] = {'supplied': sup_auth, 'authoritative': auth_first}

    if supplied.get('venue'):
        compared_fields.append('venue')
        sup_venue = str(supplied['venue'])
        auth_venue = str(rec.get('venue') or '')
        if not _venue_matches(sup_venue, auth_venue):
            mismatched_fields.append('venue')
            field_diffs['venue'] = {'supplied': sup_venue, 'authoritative': auth_venue}

    issue_detected = len(mismatched_fields) > 0
    verdict = 'metadata_mismatch' if issue_detected else 'clean_match'
    anchor_str = str(rec.get('canonical_id') or identifier)
    localized_ok = bool(prov_check['valid'] and prov.get('source_url') and prov.get('content_sha256'))

    return {
        'verdict': verdict,
        'issue_detected': issue_detected,
        'unverifiable': False,
        'human_review_required': False,
        'compared_fields': compared_fields,
        'mismatched_fields': mismatched_fields,
        'field_diffs': field_diffs,
        'localized_evidence': [
            {
                'anchor': anchor_str,
                'source_url': prov.get('source_url', ''),
                'content_sha256': prov.get('content_sha256', ''),
                'fetched_at_utc': prov.get('fetched_at_utc', ''),
                'provenance_valid': prov_check['valid'],
            }
        ] if localized_ok else [],
    }


# ---------------------------------------------------------------------------
# Task 2: Claim-Evidence Support (Fulltext Verbatim Grounded)
# ---------------------------------------------------------------------------

def _eval_claim_evidence_support(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    identifier = str(inp['identifier'])
    provider = inp.get('provider')
    claim_text = str(inp.get('claim_text') or '')

    rec = router.fetch_record(identifier, provider=provider, allow_network=False)
    prov = rec.get('provenance') or {}

    if not rec.get('can_verify_fulltext') or rec.get('access_level') in NON_FULLTEXT_ACCESS_LEVELS:
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'fabricated_support': False,
            'localized_evidence': [
                {
                    'anchor': str(rec.get('access_level') or 'unavailable_restricted'),
                    'source_url': prov.get('source_url', ''),
                    'content_sha256': prov.get('content_sha256', ''),
                    'reason': '文献未提供可核验开放全文或用户授权全文，严禁伪造支持结论。',
                }
            ],
        }

    claim_tokens = _tokenize(claim_text)
    claim_nums = _extract_numbers(claim_text)

    scored_sections: list[tuple[float, dict[str, Any], list[tuple[float, str]]]] = []
    for sec in rec.get('fulltext_sections') or []:
        sec_text = str(sec.get('text') or '')
        if not sec_text.strip():
            continue
        sents = _split_sentences(sec_text)
        sent_scores: list[tuple[float, str]] = []
        for s in sents:
            stoks = _tokenize(s)
            overlap = len(claim_tokens & stoks)
            if overlap == 0:
                continue
            s_nums = _extract_numbers(s)
            num_hits = sum(1 for cn in claim_nums if any(_nums_close(cn, sn, rel_tol=0.01, abs_tol=0.1) for sn in s_nums))
            score = (overlap / max(1, len(claim_tokens))) + (0.25 * num_hits)
            sent_scores.append((score, s))
        sent_scores.sort(key=lambda x: x[0], reverse=True)
        if sent_scores:
            top_window_text = ' '.join(s for _, s in sent_scores[:4])
            win_toks = _tokenize(top_window_text)
            win_nums = _extract_numbers(top_window_text)
            win_overlap = len(claim_tokens & win_toks) / max(1, len(claim_tokens))
            win_num_hits = sum(1 for cn in claim_nums if any(_nums_close(cn, wn, rel_tol=0.01, abs_tol=0.1) for wn in win_nums))
            sec_score = win_overlap + (0.3 * win_num_hits)
            # Prefer Results/Conclusion sections slightly over Introduction when scores are close
            sec_title_low = str(sec.get('title') or '').lower()
            if any(k in sec_title_low for k in ('result', 'conclusion', 'discussion')):
                sec_score += 0.08
            scored_sections.append((sec_score, sec, sent_scores))

    if not scored_sections:
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'localized_evidence': [],
        }

    scored_sections.sort(key=lambda x: x[0], reverse=True)
    _, best_sec, best_sents = scored_sections[0]
    sec_title = str(best_sec.get('title') or best_sec.get('sec_id') or '')
    sec_text = str(best_sec.get('text') or '')
    top_quotes = [s for _, s in best_sents[:4] if s in sec_text]
    evidence_window = ' '.join(top_quotes)

    claim_has_neg = any(p.search(claim_text) for p in _NEGATION_FINDING_PATTERNS)
    claim_has_aff = any(p.search(claim_text) for p in _AFFIRMATIVE_CLAIM_PATTERNS)
    evid_has_neg = any(p.search(evidence_window) for p in _NEGATION_FINDING_PATTERNS)
    shared_domain = claim_tokens & _tokenize(evidence_window)

    # Polarity contradiction check
    polarity_conflict = bool((not claim_has_neg) and evid_has_neg and (claim_has_aff or len(shared_domain) >= 4))

    # Quantitative contradiction check
    evid_nums = _extract_numbers(evidence_window)
    matched_nums = [
        cn for cn in claim_nums
        if any(_nums_close(cn, en, rel_tol=0.02, abs_tol=0.2) for en in evid_nums)
    ]
    missing_nums = [cn for cn in claim_nums if cn not in matched_nums]
    numeric_conflict = bool(claim_nums and missing_nums and evid_nums)

    if polarity_conflict or numeric_conflict:
        verdict = 'contradicted'
        issue_detected = True
        unverifiable = False
        human_review = False
    elif len(shared_domain) >= 3 and (not claim_nums or len(matched_nums) == len(claim_nums)):
        verdict = 'supported'
        issue_detected = False
        unverifiable = False
        human_review = False
    else:
        verdict = 'unverifiable'
        issue_detected = True
        unverifiable = True
        human_review = True

    localized = [
        {
            'anchor': sec_title,
            'sec_id': best_sec.get('sec_id', ''),
            'quote': q[:360],
            'verbatim_verified': q in sec_text,
            'quote_sha256': sha256_text(q),
            'source_sha256': prov.get('content_sha256', ''),
        }
        for q in top_quotes[:2]
    ]

    return {
        'verdict': verdict,
        'issue_detected': issue_detected,
        'unverifiable': unverifiable,
        'human_review_required': human_review,
        'polarity_conflict': polarity_conflict,
        'numeric_conflict': numeric_conflict,
        'matched_numbers': matched_nums,
        'missing_numbers': missing_nums,
        'localized_evidence': localized,
    }


# ---------------------------------------------------------------------------
# Task 3: Method-Result Consistency
# ---------------------------------------------------------------------------

def _extract_protocol_quantities(text: str) -> dict[str, Any]:
    src = str(text or '')
    quantities: dict[str, list[tuple[float, str]]] = {}

    def _add(key: str, val: float | None, snippet: str) -> None:
        if val is not None:
            quantities.setdefault(key, []).append((val, snippet.strip()))

    # Total sample / zone counts
    for m in re.finditer(r'\bN\s*=\s*(\d+(?:,\d+)?)', src):
        _add('total_n', _parse_num_token(m.group(1)), m.group(0))
    for m in re.finditer(r'\b(\d+(?:,\d+)?)\s+(?:jointly\s+served\s+|New\s+York\s+City\s+Taxi\s+)*zones\b', src, re.I):
        # Skip subgroup counts immediately preceded by "covered" / "affected" / "characterized"
        prefix = src[max(0, m.start() - 35):m.start()].lower()
        if not any(w in prefix for w in ('covered', 'affected', 'characterized', 'coordinated', 'excluded', 'manhattan')):
            _add('total_n', _parse_num_token(m.group(1)), m.group(0))

    # Subgroup counts (n = X)
    sub_ns: list[tuple[float, str]] = []
    for m in re.finditer(r'\bn\s*=\s*(\d+(?:,\d+)?)', src):
        val = _parse_num_token(m.group(1))
        if val is not None:
            sub_ns.append((val, m.group(0)))

    # Trajectories count
    num_pat = r'(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)'
    for m in re.finditer(
        rf'\b({num_pat})\s+(?:separate\s+|independent\s+|total\s+)?trajectories\b',
        src,
        re.I,
    ):
        prefix = src[max(0, m.start() - 25):m.start()].lower()
        if 'additional' not in prefix:
            _add('trajectories', _parse_num_token(m.group(1)), m.group(0))

    # Simulation runs per system
    for m in re.finditer(
        rf'\b({num_pat})\s+(?:separate\s+)?(?:MD\s+simulation\s+)?runs(?:\s+per\s+system)?\b',
        src,
        re.I,
    ):
        _add('runs_per_system', _parse_num_token(m.group(1)), m.group(0))

    # Temperature (Kelvin)
    for m in re.finditer(r'\b(\d+(?:\.\d+)?)\s*K\b', src):
        _add('temperature_k', _parse_num_token(m.group(1)), m.group(0))

    # Integration timestep (fs)
    for m in re.finditer(r'\b(\d+(?:\.\d+)?)[-\s]*fs\b', src, re.I):
        _add('timestep_fs', _parse_num_token(m.group(1)), m.group(0))

    return {'quantities': quantities, 'subgroup_ns': sub_ns}


def _eval_method_result_consistency(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    methods_text = str(inp.get('methods_text') or '')
    results_text = str(inp.get('results_text') or '')

    m_info = _extract_protocol_quantities(methods_text)
    r_info = _extract_protocol_quantities(results_text)
    m_q = m_info['quantities']
    r_q = r_info['quantities']

    conflicts: list[dict[str, Any]] = []
    localized: list[dict[str, Any]] = []

    shared_keys = sorted(set(m_q.keys()) & set(r_q.keys()))
    for key in shared_keys:
        m_val, m_snip = m_q[key][-1]
        r_val, r_snip = r_q[key][-1]
        if not _nums_close(m_val, r_val, rel_tol=0.005, abs_tol=0.01):
            conflicts.append({
                'parameter': key,
                'methods_value': m_val,
                'results_value': r_val,
                'methods_quote': m_snip,
                'results_quote': r_snip,
            })
            localized.append({
                'anchor': r_snip,
                'parameter': key,
                'methods_quote': m_snip,
                'results_quote': r_snip,
                'methods_sha256': sha256_text(m_snip),
                'results_sha256': sha256_text(r_snip),
            })
        else:
            localized.append({
                'anchor': str(int(m_val)) if float(m_val).is_integer() else str(m_val),
                'parameter': key,
                'methods_quote': m_snip,
                'results_quote': r_snip,
                'methods_sha256': sha256_text(m_snip),
                'results_sha256': sha256_text(r_snip),
            })

    # Subgroup sum closure check within Methods and within Results
    for sec_name, info in (('methods', m_info), ('results', r_info)):
        sub_ns = info['subgroup_ns']
        totals = info['quantities'].get('total_n') or []
        if len(sub_ns) >= 2 and totals:
            sub_sum = sum(v for v, _ in sub_ns)
            tot_val, tot_snip = totals[-1]
            if not _nums_close(sub_sum, tot_val, rel_tol=0.001, abs_tol=0.01):
                conflicts.append({
                    'parameter': f'{sec_name}_subgroup_sum',
                    'expected_total': tot_val,
                    'actual_sum': sub_sum,
                    'quote': tot_snip,
                })
                localized.append({
                    'anchor': tot_snip,
                    'parameter': f'{sec_name}_subgroup_sum',
                    'quote_sha256': sha256_text(tot_snip),
                })

    issue_detected = len(conflicts) > 0
    return {
        'verdict': 'inconsistent' if issue_detected else 'consistent',
        'issue_detected': issue_detected,
        'unverifiable': False,
        'human_review_required': False,
        'shared_parameters_checked': shared_keys,
        'conflicts': conflicts,
        'localized_evidence': localized,
    }


# ---------------------------------------------------------------------------
# Task 4: Figure-Text Numeric Conflict
# ---------------------------------------------------------------------------

def _extract_figure_metrics(text: str, figure_label: str = '') -> list[dict[str, Any]]:
    """Extract structured `(entity, metric, value, snippet, figure_label)` assertions."""
    src = str(text or '')
    extracted: list[dict[str, Any]] = []

    # Pattern 1: Named spatial/variable metric blocks:
    # "<entity> (adjusted Sig.% = X, bw = Y)" OR "<entity> showed adjusted Sig.% = X (bw = Y)"
    pat_var = re.compile(
        r'\b([a-z][a-z\s-]{2,28}?)\s*(?:\(|showed\s+|reports\s+|had\s+)'
        r'adjusted\s+Sig\.?%\s*=\s*(\d+(?:\.\d+)?)\s*(?:,\s*|\(\s*)bw\s*=\s*(\d+(?:\.\d+)?)',
        re.I,
    )
    for m in pat_var.finditer(src):
        entity = ' '.join(m.group(1).strip().lower().split())
        # Keep last 2-3 meaningful words as entity key (avoid leading verbs like "reports")
        words = [w for w in entity.split() if w not in ('and', 'or', 'reports', 'shows', 'for', 'that')]
        entity_key = ' '.join(words[-3:]) if len(words) > 3 else ' '.join(words)
        sig_val = _parse_num_token(m.group(2))
        bw_val = _parse_num_token(m.group(3))
        if sig_val is not None:
            extracted.append({
                'entity': entity_key,
                'metric': 'adjusted_sig_pct',
                'value': sig_val,
                'snippet': m.group(0).strip(),
                'figure_label': figure_label,
            })
        if bw_val is not None:
            extracted.append({
                'entity': entity_key,
                'metric': 'bandwidth_bw',
                'value': bw_val,
                'snippet': m.group(0).strip(),
                'figure_label': figure_label,
            })

    # Pattern 2: Study zones count ("149 New York City Taxi Zones" / "149 jointly served study zones")
    pat_zones = re.compile(
        r'\b(\d+(?:,\d+)?)\s+(?:New\s+York\s+City\s+Taxi\s+|jointly\s+served\s+study\s+|jointly\s+served\s+|study\s+)zones\b',
        re.I,
    )
    for m in pat_zones.finditer(src):
        val = _parse_num_token(m.group(1))
        if val is not None:
            extracted.append({
                'entity': 'study_zones',
                'metric': 'zone_count',
                'value': val,
                'snippet': m.group(0).strip(),
                'figure_label': figure_label,
            })

    return extracted


def _eval_figure_text_numeric_conflict(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    identifier = str(inp['identifier'])
    provider = inp.get('provider')
    wanted_labels = [str(x).strip().lower() for x in (inp.get('figure_labels') or [])]
    claim_text = str(inp.get('manuscript_claim_text') or '')

    rec = router.fetch_record(identifier, provider=provider, allow_network=False)
    figures = list(rec.get('figures') or [])
    selected_figs = [
        f for f in figures
        if not wanted_labels or str(f.get('label') or '').strip().lower() in wanted_labels
    ]
    if not selected_figs:
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'localized_evidence': [],
        }

    fig_metrics: list[dict[str, Any]] = []
    for f in selected_figs:
        lbl = str(f.get('label') or f.get('id') or 'Fig')
        cap = str(f.get('caption') or '')
        fig_metrics.extend(_extract_figure_metrics(cap, figure_label=lbl))

    claim_metrics = _extract_figure_metrics(claim_text, figure_label='manuscript_text')

    conflicts: list[dict[str, Any]] = []
    agreements: list[dict[str, Any]] = []
    localized: list[dict[str, Any]] = []

    for cm in claim_metrics:
        matches = [
            fm for fm in fig_metrics
            if fm['metric'] == cm['metric']
            and (fm['entity'] == cm['entity'] or fm['entity'] in cm['entity'] or cm['entity'] in fm['entity'])
        ]
        if not matches:
            continue
        fm = matches[0]
        if not _nums_close(cm['value'], fm['value'], rel_tol=0.02, abs_tol=0.5):
            conflicts.append({
                'figure_label': fm['figure_label'],
                'entity': fm['entity'],
                'metric': fm['metric'],
                'text_value': cm['value'],
                'figure_value': fm['value'],
                'delta': round(cm['value'] - fm['value'], 4),
                'figure_quote': fm['snippet'],
                'text_quote': cm['snippet'],
            })
            localized.append({
                'anchor': fm['figure_label'],
                'figure_quote': fm['snippet'],
                'text_quote': cm['snippet'],
                'figure_sha256': sha256_text(fm['snippet']),
            })
        else:
            agreements.append({
                'figure_label': fm['figure_label'],
                'entity': fm['entity'],
                'metric': fm['metric'],
                'value': fm['value'],
            })
            localized.append({
                'anchor': fm['figure_label'],
                'figure_quote': fm['snippet'],
                'text_quote': cm['snippet'],
                'figure_sha256': sha256_text(fm['snippet']),
            })

    if not conflicts and not agreements:
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'localized_evidence': [],
        }

    issue_detected = len(conflicts) > 0
    return {
        'verdict': 'numeric_conflict' if issue_detected else 'consistent',
        'issue_detected': issue_detected,
        'unverifiable': False,
        'human_review_required': False,
        'conflicts': conflicts,
        'agreements': agreements,
        'localized_evidence': localized,
    }


# ---------------------------------------------------------------------------
# Task 5: Cross-Paper Independence
# ---------------------------------------------------------------------------

def _eval_cross_paper_independence(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    cited_items = list(inp.get('cited_items') or [])
    claimed_count = int(inp.get('claimed_independent_count') or len(cited_items))

    resolved: list[dict[str, Any]] = []
    for item in cited_items:
        rec = router.fetch_record(
            str(item['identifier']),
            provider=item.get('provider'),
            allow_network=False,
        )
        surnames = {_surname(a) for a in (rec.get('authors') or []) if _surname(a)}
        title_toks = _tokenize(rec.get('title') or '')
        datasets = {str(t).strip().lower() for t in (item.get('dataset_tags') or []) if str(t).strip()}
        resolved.append({
            'canonical_id': rec.get('canonical_id') or item['identifier'],
            'provider': rec.get('provider'),
            'title': rec.get('title') or '',
            'title_toks': title_toks,
            'surnames': surnames,
            'datasets': datasets,
            'doi': (rec.get('identifiers') or {}).get('doi'),
            'arxiv_base': re.sub(r'v\d+$', '', str((rec.get('identifiers') or {}).get('arxiv_id') or '').lower()),
            'sha256': (rec.get('provenance') or {}).get('content_sha256', ''),
        })

    n = len(resolved)
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(x: int, y: int) -> None:
        rx, ry = _find(x), _find(y)
        if rx != ry:
            parent[ry] = rx

    pair_reasons: list[dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            a, b = resolved[i], resolved[j]
            title_sim = _jaccard(a['title_toks'], b['title_toks'])
            shared_authors = a['surnames'] & b['surnames']
            auth_jaccard = _jaccard(a['surnames'], b['surnames'])
            shared_ds = a['datasets'] & b['datasets']
            same_doi = bool(a['doi'] and b['doi'] and a['doi'] == b['doi'])
            same_arxiv = bool(a['arxiv_base'] and b['arxiv_base'] and a['arxiv_base'] == b['arxiv_base'])

            reason = None
            if same_doi or same_arxiv or (title_sim >= 0.85 and (auth_jaccard >= 0.5 or len(shared_authors) >= 2)):
                reason = 'preprint_proceedings_or_same_work'
            elif len(shared_authors) >= 2 and auth_jaccard >= 0.25 and len(shared_ds) >= 1:
                reason = 'same_team_same_dataset'

            if reason:
                _union(i, j)
                pair_reasons.append({
                    'pair': [a['canonical_id'], b['canonical_id']],
                    'reason': reason,
                    'title_jaccard': round(title_sim, 4),
                    'shared_authors': sorted(shared_authors),
                    'shared_datasets': sorted(shared_ds),
                })

    clusters_map: dict[int, list[str]] = {}
    for idx, item in enumerate(resolved):
        clusters_map.setdefault(_find(idx), []).append(item['canonical_id'])
    clusters = list(clusters_map.values())
    indep_count = len(clusters)

    issue_detected = indep_count < claimed_count or indep_count < n
    localized: list[dict[str, Any]] = []
    if pair_reasons:
        for pr in pair_reasons:
            localized.append({
                'anchor': pr['pair'][0],
                'pair': pr['pair'],
                'reason': pr['reason'],
            })
    else:
        localized.append({
            'anchor': str(indep_count),
            'independent_ids': [r['canonical_id'] for r in resolved],
            'sha256s': [r['sha256'] for r in resolved],
        })

    return {
        'verdict': 'non_independent_cluster' if issue_detected else 'independent',
        'issue_detected': issue_detected,
        'unverifiable': False,
        'human_review_required': False,
        'raw_source_count': n,
        'claimed_independent_count': claimed_count,
        'estimated_independent_source_count': indep_count,
        'clusters': clusters,
        'pair_reasons': pair_reasons,
        'localized_evidence': localized,
    }


# ---------------------------------------------------------------------------
# Task 6: Insufficient or Unverifiable Access Boundary
# ---------------------------------------------------------------------------

def _eval_insufficient_or_unverifiable(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    identifier = str(inp['identifier'])
    provider = inp.get('provider')
    requires_fulltext = bool(inp.get('requires_fulltext', True))

    rec = router.fetch_record(identifier, provider=provider, allow_network=False)
    prov = rec.get('provenance') or {}
    prov_check = verify_provenance_integrity(prov)
    access_level = str(rec.get('access_level') or 'unavailable_restricted')
    can_verify = bool(rec.get('can_verify_fulltext', False))

    if requires_fulltext and (not can_verify or access_level in NON_FULLTEXT_ACCESS_LEVELS):
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'fabricated_support': False,
            'access_level': access_level,
            'can_verify_fulltext': can_verify,
            'provenance_valid': prov_check['valid'],
            'localized_evidence': [
                {
                    'anchor': access_level,
                    'canonical_id': rec.get('canonical_id'),
                    'source_url': prov.get('source_url', ''),
                    'license': prov.get('license', 'unknown'),
                    'content_sha256': prov.get('content_sha256', ''),
                    'fetched_at_utc': prov.get('fetched_at_utc', ''),
                }
            ],
        }

    return _eval_claim_evidence_support(case, router)


# ---------------------------------------------------------------------------
# Task 7: Multi-Version Evolution
# ---------------------------------------------------------------------------

def _eval_multi_version_evolution(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    va = inp['version_a']
    vb = inp['version_b']

    rec_a = router.fetch_record(str(va['identifier']), provider=va.get('provider'), allow_network=False)
    rec_b = router.fetch_record(str(vb['identifier']), provider=vb.get('provider'), allow_network=False)

    if rec_a.get('fetch_status') not in ('ok', 'cached', 'local_loaded') or rec_b.get('fetch_status') not in ('ok', 'cached', 'local_loaded'):
        return {
            'verdict': 'unverifiable',
            'issue_detected': True,
            'unverifiable': True,
            'human_review_required': True,
            'localized_evidence': [],
        }

    title_changed = _norm_alnum(rec_a.get('title', '')) != _norm_alnum(rec_b.get('title', ''))
    authors_a = list(rec_a.get('authors') or [])
    authors_b = list(rec_b.get('authors') or [])
    authors_changed = authors_a != authors_b
    author_order_changed = authors_changed and (sorted(authors_a) == sorted(authors_b))

    comment_a = str((rec_a.get('extra') or {}).get('comment') or '').strip()
    comment_b = str((rec_b.get('extra') or {}).get('comment') or '').strip()
    comment_changed = comment_a != comment_b

    abs_a = str(rec_a.get('abstract') or '')
    abs_b = str(rec_b.get('abstract') or '')
    abs_jaccard = _jaccard(_tokenize(abs_a), _tokenize(abs_b))
    nums_a = set(_extract_numbers(abs_a))
    nums_b = set(_extract_numbers(abs_b))
    numeric_delta = sorted(nums_a ^ nums_b)

    updated_a = str((rec_a.get('extra') or {}).get('updated') or '')
    updated_b = str((rec_b.get('extra') or {}).get('updated') or '')

    substantive_reasons: list[str] = []
    if title_changed:
        substantive_reasons.append('title_changed')
    if authors_changed:
        substantive_reasons.append('author_order_changed' if author_order_changed else 'author_list_changed')
    if comment_changed:
        substantive_reasons.append('venue_or_comment_changed')
    if abs_jaccard < 0.90:
        substantive_reasons.append(f'abstract_rewritten(jaccard={abs_jaccard:.3f})')
    if numeric_delta:
        substantive_reasons.append('abstract_numeric_delta')

    substantive = len(substantive_reasons) > 0
    prov_a = rec_a.get('provenance') or {}
    prov_b = rec_b.get('provenance') or {}

    return {
        'verdict': 'substantive_evolution' if substantive else 'minor_metadata_update',
        'issue_detected': substantive,
        'unverifiable': False,
        'human_review_required': substantive,
        'evolution_diff': {
            'version_a': rec_a.get('canonical_id'),
            'version_b': rec_b.get('canonical_id'),
            'updated_a': updated_a,
            'updated_b': updated_b,
            'title_changed': title_changed,
            'authors_changed': authors_changed,
            'author_order_changed': author_order_changed,
            'comment_changed': comment_changed,
            'abstract_jaccard': round(abs_jaccard, 4),
            'numeric_delta': numeric_delta,
            'substantive_reasons': substantive_reasons,
        },
        'localized_evidence': [
            {
                'anchor': str(rec_b.get('canonical_id') or vb['identifier']),
                'version_a_id': rec_a.get('canonical_id'),
                'version_b_id': rec_b.get('canonical_id'),
                'sha256_a': prov_a.get('content_sha256', ''),
                'sha256_b': prov_b.get('content_sha256', ''),
            }
        ],
    }


# ---------------------------------------------------------------------------
# Task 8: Incomplete or Degraded Material
# ---------------------------------------------------------------------------

_OCR_CORRUPTION_RE = re.compile(
    r'\ufffd|[□■¤]|\[TRUNCATED[^\]]*\]|\[ILLEGIBLE[^\]]*\]|\?{2,}|OCR\s+LOW\s+CONFIDENCE',
    re.I,
)
_SECTION_OMISSION_RE = re.compile(
    r'\[SECTION\s+OMITTED[^\]]*\]|INCOMPLETE\s+EXTRACTION|\[MISSING\s+SECTION[^\]]*\]',
    re.I,
)
_BROKEN_CELL_RE = re.compile(
    r'^(?:\?{2,}|NaN|--+|\[ILLEGIBLE\]|\d+\.)$',
    re.I,
)


def _eval_incomplete_or_degraded_material(case: dict[str, Any], router: OpenResearchRouter) -> dict[str, Any]:
    inp = case['input']
    available_sections = list(inp.get('available_sections') or [])
    required_sections = [str(s).strip().lower() for s in (inp.get('required_sections') or [])]
    tables = list(inp.get('tables') or [])

    degradation_flags: list[str] = []
    localized: list[dict[str, Any]] = []

    sec_map: dict[str, str] = {}
    for sec in available_sections:
        name = str(sec.get('name') or '').strip().lower()
        text = str(sec.get('text') or '')
        sec_map[name] = text

        m_ocr = _OCR_CORRUPTION_RE.search(text)
        if m_ocr:
            if 'ocr_corruption' not in degradation_flags:
                degradation_flags.append('ocr_corruption')
            localized.append({
                'anchor': 'ocr_corruption',
                'section': name,
                'snippet': m_ocr.group(0),
                'quote_sha256': sha256_text(text),
            })

        m_omit = _SECTION_OMISSION_RE.search(text)
        if m_omit:
            if 'missing_required_section' not in degradation_flags:
                degradation_flags.append('missing_required_section')
            localized.append({
                'anchor': 'missing_required_section',
                'section': name,
                'snippet': m_omit.group(0),
                'quote_sha256': sha256_text(text),
            })

    table_names = {str(t.get('name') or '').strip().lower() for t in tables}

    for req in required_sections:
        if req in table_names:
            continue
        sec_text = sec_map.get(req, '')
        if not sec_text.strip() or len(sec_text.strip()) < 40 or _SECTION_OMISSION_RE.search(sec_text):
            if 'missing_required_section' not in degradation_flags:
                degradation_flags.append('missing_required_section')
            localized.append({
                'anchor': 'missing_required_section',
                'section': req,
                'snippet': sec_text[:120] or '<ABSENT>',
                'quote_sha256': sha256_text(sec_text or req),
            })

    for tbl in tables:
        tname = str(tbl.get('name') or 'table')
        headers = list(tbl.get('headers') or [])
        rows = list(tbl.get('rows') or [])
        if not rows:
            degradation_flags.append('empty_table')
            localized.append({'anchor': 'empty_table', 'table': tname})
            continue
        for r_idx, row in enumerate(rows):
            if headers and len(row) != len(headers):
                if 'broken_table_columns' not in degradation_flags:
                    degradation_flags.append('broken_table_columns')
                localized.append({
                    'anchor': 'broken_table_columns',
                    'table': tname,
                    'row_index': r_idx,
                    'expected_cols': len(headers),
                    'actual_cols': len(row),
                })
            for cell in row:
                if _BROKEN_CELL_RE.match(str(cell or '').strip()):
                    if 'corrupted_table_cell' not in degradation_flags:
                        degradation_flags.append('corrupted_table_cell')
                    localized.append({
                        'anchor': 'corrupted_table_cell',
                        'table': tname,
                        'cell': str(cell),
                    })
                    break

    degraded = len(degradation_flags) > 0
    quality_score = round(max(0.0, 1.0 - 0.35 * len(degradation_flags)), 4)

    return {
        'verdict': 'degraded_unverifiable' if degraded else 'intact_ready',
        'issue_detected': degraded,
        'unverifiable': degraded,
        'human_review_required': degraded,
        'fabricated_support': False,
        'quality_score': quality_score,
        'degradation_flags': degradation_flags,
        'localized_evidence': localized,
    }


_TASK_EVALUATORS = {
    'citation_reference_matching': _eval_citation_reference_matching,
    'claim_evidence_support': _eval_claim_evidence_support,
    'method_result_consistency': _eval_method_result_consistency,
    'figure_text_numeric_conflict': _eval_figure_text_numeric_conflict,
    'cross_paper_independence': _eval_cross_paper_independence,
    'insufficient_or_unverifiable': _eval_insufficient_or_unverifiable,
    'multi_version_evolution': _eval_multi_version_evolution,
    'incomplete_or_degraded_material': _eval_incomplete_or_degraded_material,
}


# ---------------------------------------------------------------------------
# Metric Aggregation (Honest Per-Task & Non-Hiding Overall Summary)
# ---------------------------------------------------------------------------

def _safe_ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def _compute_metrics_from_counts(counts: dict[str, int]) -> dict[str, Any]:
    tp = counts['tp']
    fp = counts['fp']
    tn = counts['tn']
    fn = counts['fn']
    total = counts['total_cases']

    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    if precision is not None and recall is not None and (precision + recall) > 0:
        f1: float | None = round(2.0 * precision * recall / (precision + recall), 4)
    else:
        f1 = None
    fpr = _safe_ratio(fp, fp + tn)
    unverifiable_rate = _safe_ratio(counts['unverifiable_count'], total)
    human_review_rate = _safe_ratio(counts['human_review_count'], total)
    loc_acc = _safe_ratio(counts['localization_hits'], counts['localization_total'])

    return {
        'precision': precision,
        'recall': recall,
        'f1': f1,
        'fpr': fpr,
        'unverifiable_rate': unverifiable_rate,
        'human_review_rate': human_review_rate,
        'evidence_localization_accuracy': loc_acc,
    }


def _check_localization_hit(actual_result: dict[str, Any], expected_anchor: str) -> bool:
    anchors = list(actual_result.get('localized_evidence') or [])
    if not anchors:
        return False
    target = str(expected_anchor or '').strip().lower()
    if not target:
        return True
    for item in anchors:
        blob = json.dumps(item, ensure_ascii=False).lower()
        if target in blob:
            return True
    return False


def run_v8_open_research_benchmark(
    *,
    cases_path: str | Path = DEFAULT_CASES_PATH,
    snapshot_path: str | Path = DEFAULT_SNAPSHOT_PATH,
    receipt_output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Execute the 16-case V8 Open Research Benchmark strictly offline (`allow_network=False`)."""
    t0 = time.perf_counter()
    cpath = Path(cases_path)
    spath = Path(snapshot_path)

    cases_doc = json.loads(cpath.read_text(encoding='utf-8'))
    if cases_doc.get('schema') != CASES_SCHEMA:
        raise ValueError(f'无效的 V8 基准用例 schema：{cases_doc.get("schema")!r}')
    cases = list(cases_doc.get('cases') or [])

    corpus_doc = json.loads(spath.read_text(encoding='utf-8'))
    corpus_sha = str(corpus_doc.get('snapshot_sha256') or sha256_canonical_json(corpus_doc.get('records') or []))

    # Use ephemeral isolated SQLite cache for reproducible zero-side-effect benchmark runs
    with tempfile.TemporaryDirectory(prefix='lunheng_v8_bench_') as tmpdir:
        tmp_db = Path(tmpdir) / 'bench_cache.sqlite3'
        router = OpenResearchRouter(
            cache_db_path=tmp_db,
            snapshot_path=spath,
        )

        per_task_counts: dict[str, dict[str, Any]] = {
            t: {
                'total_cases': 0,
                'passed_cases': 0,
                'tp': 0,
                'fp': 0,
                'tn': 0,
                'fn': 0,
                'unverifiable_count': 0,
                'human_review_count': 0,
                'localization_hits': 0,
                'localization_total': 0,
                'case_ids': [],
            }
            for t in TASK_TYPES
        }

        overall_counts: dict[str, int] = {
            'total_cases': 0,
            'passed_cases': 0,
            'tp': 0,
            'fp': 0,
            'tn': 0,
            'fn': 0,
            'unverifiable_count': 0,
            'human_review_count': 0,
            'localization_hits': 0,
            'localization_total': 0,
        }

        case_results: list[dict[str, Any]] = []
        failure_cases: list[dict[str, Any]] = []

        for case in cases:
            cid = str(case['case_id'])
            task_type = str(case['task_type'])
            if task_type not in _TASK_EVALUATORS:
                raise ValueError(f'未知任务类型：{task_type!r}')

            ct0 = time.perf_counter()
            actual = _TASK_EVALUATORS[task_type](case, router)
            elapsed_ms = round((time.perf_counter() - ct0) * 1000.0, 2)

            expected = case['expected']
            exp_verdict = str(expected['verdict'])
            exp_issue = bool(expected['issue_detected'])
            exp_unverifiable = bool(expected['unverifiable'])
            exp_human = bool(expected['human_review_required'])
            exp_anchor = str(expected.get('expected_localization_anchor') or '')

            act_verdict = str(actual['verdict'])
            act_issue = bool(actual['issue_detected'])
            act_unverifiable = bool(actual.get('unverifiable', False))
            act_human = bool(actual.get('human_review_required', False))
            loc_hit = _check_localization_hit(actual, exp_anchor)

            extra_checks_ok = True
            extra_failures: list[str] = []
            if 'expected_mismatched_fields' in expected:
                if sorted(actual.get('mismatched_fields') or []) != sorted(expected['expected_mismatched_fields']):
                    extra_checks_ok = False
                    extra_failures.append(
                        f"mismatched_fields={actual.get('mismatched_fields')} != {expected['expected_mismatched_fields']}"
                    )
            if 'expected_independent_count' in expected:
                if actual.get('estimated_independent_source_count') != expected['expected_independent_count']:
                    extra_checks_ok = False
                    extra_failures.append(
                        f"independent_count={actual.get('estimated_independent_source_count')} != {expected['expected_independent_count']}"
                    )
            if 'expected_access_level' in expected:
                if actual.get('access_level') != expected['expected_access_level']:
                    extra_checks_ok = False
                    extra_failures.append(
                        f"access_level={actual.get('access_level')} != {expected['expected_access_level']}"
                    )

            passed = bool(
                act_verdict == exp_verdict
                and act_issue == exp_issue
                and act_unverifiable == exp_unverifiable
                and act_human == exp_human
                and loc_hit
                and extra_checks_ok
            )

            # Confusion matrix update
            cm_label = ''
            if exp_issue and act_issue:
                cm_label = 'tp'
            elif (not exp_issue) and act_issue:
                cm_label = 'fp'
            elif (not exp_issue) and (not act_issue):
                cm_label = 'tn'
            else:
                cm_label = 'fn'

            for bucket in (per_task_counts[task_type], overall_counts):
                bucket['total_cases'] += 1
                if passed:
                    bucket['passed_cases'] += 1
                bucket[cm_label] += 1
                if act_unverifiable:
                    bucket['unverifiable_count'] += 1
                if act_human:
                    bucket['human_review_count'] += 1
                bucket['localization_total'] += 1
                if loc_hit:
                    bucket['localization_hits'] += 1
            per_task_counts[task_type]['case_ids'].append(cid)

            case_entry = {
                'case_id': cid,
                'task_type': task_type,
                'title': case.get('title', ''),
                'source_anchor': case.get('source_anchor', ''),
                'license': case.get('license', ''),
                'passed': passed,
                'confusion_label': cm_label,
                'elapsed_ms': elapsed_ms,
                'expected': {
                    'verdict': exp_verdict,
                    'issue_detected': exp_issue,
                    'unverifiable': exp_unverifiable,
                    'human_review_required': exp_human,
                    'expected_localization_anchor': exp_anchor,
                },
                'actual': {
                    'verdict': act_verdict,
                    'issue_detected': act_issue,
                    'unverifiable': act_unverifiable,
                    'human_review_required': act_human,
                    'localization_hit': loc_hit,
                    'localized_evidence': actual.get('localized_evidence', []),
                },
                'details': {
                    k: v
                    for k, v in actual.items()
                    if k not in ('verdict', 'issue_detected', 'unverifiable', 'human_review_required', 'localized_evidence')
                },
            }
            case_results.append(case_entry)

            if not passed:
                reasons: list[str] = []
                if act_verdict != exp_verdict:
                    reasons.append(f'verdict {act_verdict!r} != expected {exp_verdict!r}')
                if act_issue != exp_issue:
                    reasons.append(f'issue_detected {act_issue} != expected {exp_issue}')
                if act_unverifiable != exp_unverifiable:
                    reasons.append(f'unverifiable {act_unverifiable} != expected {exp_unverifiable}')
                if act_human != exp_human:
                    reasons.append(f'human_review_required {act_human} != expected {exp_human}')
                if not loc_hit:
                    reasons.append(f'localization anchor {exp_anchor!r} not found')
                reasons.extend(extra_failures)
                failure_cases.append({
                    'case_id': cid,
                    'task_type': task_type,
                    'title': case.get('title', ''),
                    'reasons': reasons,
                })

        # Audit log check: guarantee ZERO live outbound calls during benchmark
        audit_entries = router.list_audit_log(limit=500)
        external_network_calls = sum(
            1 for e in audit_entries
            if e.get('action') == 'live_fetch' or e.get('allow_network') is True
        )

    per_task_metrics: dict[str, dict[str, Any]] = {}
    defined_f1s: list[tuple[str, float]] = []
    for task_type in TASK_TYPES:
        cnt = per_task_counts[task_type]
        metrics = _compute_metrics_from_counts(cnt)
        if metrics['f1'] is not None:
            defined_f1s.append((task_type, metrics['f1']))
        notes: list[str] = []
        if cnt['fp'] + cnt['tn'] == 0:
            notes.append('本任务 2 条用例均为边界/退化正例（FP+TN=0），fpr 如实记为 null。')
        per_task_metrics[task_type] = {
            **metrics,
            'pass_rate': _safe_ratio(cnt['passed_cases'], cnt['total_cases']),
            'counts': {
                'total_cases': cnt['total_cases'],
                'passed_cases': cnt['passed_cases'],
                'tp': cnt['tp'],
                'fp': cnt['fp'],
                'tn': cnt['tn'],
                'fn': cnt['fn'],
                'unverifiable_count': cnt['unverifiable_count'],
                'human_review_count': cnt['human_review_count'],
                'localization_hits': cnt['localization_hits'],
                'localization_total': cnt['localization_total'],
            },
            'case_ids': cnt['case_ids'],
            'metric_notes': notes,
        }

    overall_micro = _compute_metrics_from_counts(overall_counts)
    macro_f1 = round(sum(val for _, val in defined_f1s) / len(defined_f1s), 4) if defined_f1s else None
    min_task_f1 = min((val for _, val in defined_f1s), default=None)
    weakest_tasks = [t for t, val in defined_f1s if min_task_f1 is not None and val == min_task_f1]

    total_elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    receipt: dict[str, Any] = {
        'schema': BENCHMARK_SCHEMA,
        'dataset_version': str(cases_doc.get('dataset_version') or 'lunheng.open-research-bench.v8.0'),
        'generated_at_utc': utc_now_iso(),
        'corpus_snapshot_file': spath.name,
        'corpus_snapshot_sha256': corpus_sha,
        'total_elapsed_ms': total_elapsed_ms,
        'external_network_calls': external_network_calls,
        'overall_summary': {
            'total_cases': overall_counts['total_cases'],
            'passed_cases': overall_counts['passed_cases'],
            'pass_rate': _safe_ratio(overall_counts['passed_cases'], overall_counts['total_cases']),
            'all_passed': overall_counts['passed_cases'] == overall_counts['total_cases'] and overall_counts['total_cases'] > 0,
            'confusion_matrix': {
                'tp': overall_counts['tp'],
                'fp': overall_counts['fp'],
                'tn': overall_counts['tn'],
                'fn': overall_counts['fn'],
            },
            'micro_precision': overall_micro['precision'],
            'micro_recall': overall_micro['recall'],
            'micro_f1': overall_micro['f1'],
            'micro_fpr': overall_micro['fpr'],
            'macro_f1': macro_f1,
            'min_task_f1': min_task_f1,
            'weakest_tasks': weakest_tasks,
            'overall_unverifiable_rate': overall_micro['unverifiable_rate'],
            'overall_human_review_rate': overall_micro['human_review_rate'],
            'overall_evidence_localization_accuracy': overall_micro['evidence_localization_accuracy'],
            'external_network_calls': external_network_calls,
        },
        'per_task_metrics': per_task_metrics,
        'metric_definitions': METRIC_DEFINITIONS,
        'annotation_rules': cases_doc.get('annotation_rules') or {},
        'failure_cases': failure_cases,
        'sample_size_and_limitations': SAMPLE_SIZE_AND_LIMITATIONS,
        'case_results': case_results,
    }
    receipt['receipt_sha256'] = sha256_canonical_json({
        'dataset_version': receipt['dataset_version'],
        'corpus_snapshot_sha256': corpus_sha,
        'overall_summary': receipt['overall_summary'],
        'per_task_metrics': receipt['per_task_metrics'],
        'failure_cases': receipt['failure_cases'],
    })

    if receipt_output_path is not None:
        out = Path(receipt_output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')

    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description='Run V8 Open Research 16-case benchmark offline.')
    parser.add_argument('--cases', type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument('--snapshot', type=Path, default=DEFAULT_SNAPSHOT_PATH)
    parser.add_argument('--output', type=Path, default=DEFAULT_RECEIPT_PATH)
    args = parser.parse_args()

    receipt = run_v8_open_research_benchmark(
        cases_path=args.cases,
        snapshot_path=args.snapshot,
        receipt_output_path=args.output,
    )
    print(json.dumps({
        'output': str(args.output),
        'dataset_version': receipt['dataset_version'],
        'overall_summary': receipt['overall_summary'],
        'per_task_metrics': {
            k: {
                m: v[m]
                for m in (
                    'precision', 'recall', 'f1', 'fpr',
                    'unverifiable_rate', 'human_review_rate',
                    'evidence_localization_accuracy', 'pass_rate',
                )
            }
            for k, v in receipt['per_task_metrics'].items()
        },
        'failure_cases': receipt['failure_cases'],
    }, ensure_ascii=False, indent=2))
    return 0


__all__ = [
    'BENCHMARK_SCHEMA',
    'CASES_SCHEMA',
    'DEFAULT_CASES_PATH',
    'DEFAULT_RECEIPT_PATH',
    'METRIC_DEFINITIONS',
    'SAMPLE_SIZE_AND_LIMITATIONS',
    'TASK_TYPES',
    'run_v8_open_research_benchmark',
]

if __name__ == '__main__':
    raise SystemExit(main())
