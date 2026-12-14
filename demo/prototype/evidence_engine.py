# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Evidence Intelligence, 12-Node-Type Knowledge Graph & Cross-Version Invalidation Engine.

100% deterministic, offline, read-only analysis (0 LLM calls, 0 external network calls)
built directly on top of V5 ``consistency_network.analyze_consistency_network``.

Capabilities:
  1. Five-Bucket Evidence Intelligence per Claim:
     - ``direct_evidence`` (deterministic ledger/computed-facts/verbatim corroboration)
     - ``indirect_evidence`` (explicit cross-referenced tables/figures/context cues)
     - ``contradictory_evidence`` (Track A confirmed conflicts / opposing anchors)
     - ``missing_evidence`` (missing CSV/rows, metadata-only citations, dangling refs, absent denominators)
     - ``unverified_evidence`` (heuristic extractions, uncorroborated mentions, unverified citations/model cues)
  2. Transparent, Explainable Credibility Evaluation (ZERO opaque numeric scores):
     - Enforces: absence of counterevidence != sufficient evidence; undetected != passed.
     - Explicitly outputs ``证据不足，暂不能确认`` whenever direct/sufficient evidence is absent.
  3. 12-Node-Type Interactive Scientific Knowledge & Evidence Graph (zero invented edges):
     ``claim``, ``evidence``, ``counter_evidence``, ``citation``, ``figure``, ``table``,
     ``method``, ``result``, ``conclusion``, ``issue``, ``revision``, ``reviewer_comment``.
  4. Deterministic Cross-Version Evidence Invalidation Detection (all 8 invalidation types):
     ``claim_deleted``, ``scope_changed``, ``value_changed``, ``table_or_figure_changed``,
     ``citation_replaced``, ``section_moved``, ``locator_broken``, ``rebuttal_stale``.
"""
from __future__ import annotations

import copy
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .claim_ledger import build_ledger
from .computed_facts import compute_facts
from .consistency_network import (
    SECTION_LABELS,
    SECTION_ORDER,
    _extract_source_locator,
    _paragraphs,
    _truncate,
    analyze_consistency_network,
)
from .engine import digest, review as run_review, validate_input
from .ingest import ingest_document
from .insights import rule_paragraph_id

SCHEMA = 'lunheng.evidence-intelligence.v6'
INVALIDATION_SCHEMA = 'lunheng.evidence-invalidation.v6'

INSUFFICIENT_VERDICT_LABEL = '证据不足，暂不能确认'

CREDIBILITY_VERDICT_LABELS: dict[str, str] = {
    'verified_deterministic': '确定性规则核验支持',
    'contradicted': '检出确定性反证冲突',
    'partially_supported': '存在间接线索，需作者核对',
    'insufficient_evidence': INSUFFICIENT_VERDICT_LABEL,
}

GRAPH_NODE_TYPES: tuple[str, ...] = (
    'claim',
    'evidence',
    'counter_evidence',
    'citation',
    'figure',
    'table',
    'method',
    'result',
    'conclusion',
    'issue',
    'revision',
    'reviewer_comment',
)

INVALIDATION_TYPES: tuple[str, ...] = (
    'claim_deleted',
    'scope_changed',
    'value_changed',
    'table_or_figure_changed',
    'citation_replaced',
    'section_moved',
    'locator_broken',
    'rebuttal_stale',
)

INVALIDATION_LABELS: dict[str, str] = {
    'claim_deleted': '原锚定主张已删除',
    'scope_changed': '限定词或适用范围变更',
    'value_changed': '锚定数值发生变动',
    'table_or_figure_changed': '图表数值或图题变更',
    'citation_replaced': '引文键/DOI/年份替换',
    'section_moved': '段落跨章节迁移或结构调整',
    'locator_broken': '原逐字锚点或定位失效',
    'rebuttal_stale': '审稿回复信引用已过期',
}

HONESTY_NOTICE = (
    '本模块基于 V5 科研一致性网络在本地确定性运行（0 次模型调用，0 次外部联网）。'
    '未检出反证不等于证据充分，未触发规则不等于通过或正确；'
    '任何启发式线索或模型候选均不提升为确定性事实，系统绝不自动关闭任何工单，'
    '也不生成不透明的综合可信度打分；缺少直接逐字或可复算证据时一律标注为「证据不足，暂不能确认」。'
)

INVALIDATION_HONESTY_NOTICE = (
    '跨版本证据失效检测仅基于两版稿件、工单、图表、引文与回复信的确定性逐字比对（0 次模型调用，0 次联网）。'
    '旧引文消失、数值改动或定位失效均仅用于触发「定向复核」，绝不自动将历史工单标记为已解决或已关闭。'
)

DEMO_ROOT = Path(__file__).resolve().parent.parent
QASPER_DIR = DEMO_ROOT / 'prototype' / 'data' / 'real_sources' / 'dev' / '2105-03011'
QASPER_MUTATED_PATH = QASPER_DIR / 'mutated.zip'
QASPER_REPAIRED_PATH = QASPER_DIR / 'repaired.zip'

# Patterns for deterministic numeric, denominator, citation, and scope extraction
_NUM_TOKEN_RE = re.compile(r'(?<![A-Za-z0-9_])(\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|％|[KMB]\b)?)')
_PERCENT_RE = re.compile(r'\d+(?:\.\d+)?\s*(?:%|％)')
_DENOM_CUE_RE = re.compile(
    r'\b(?:n\s*=\s*\d+|\d+\s*/\s*\d+|out\s+of\s+\d+|samples?|examples?|rows?|records?|'
    r'patients?|subjects?|questions?|papers?|articles?|pairs?|instances?|cases?|documents?|'
    r'test\s+set|train(?:ing)?\s+set)\b|'
    r'样本量?|条记录|个样本|例|篇论文|道问题|测试集|训练集|\d+\s*/\s*\d+',
    re.I,
)
_INLINE_LATEX_CITE_RE = re.compile(r'\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}')
_INLINE_REF_ID_RE = re.compile(r'(?<![A-Za-z0-9_])\[?(R\d+)\]?(?![A-Za-z0-9_])')
_INLINE_BRACKET_NUM_CITE_RE = re.compile(r'\[(\d+(?:\s*[,，\-–—]\s*\d+)*)\]')
_QUOTED_PHRASE_RE = re.compile(r'[“"]([^“”"\n]{4,240})[”"]')
_TABLE_OR_FIG_MENTION_RE = re.compile(r'\b(?:Table|Tab\.|Figure|Fig\.)\s*([A-Za-z]?\d+(?:\.\d+)?)\b|(?:表|图)\s*([A-Za-z]?\d+(?:\.\d+)?)', re.I)

# Bilingual scope & qualifier terms for scope_changed detection and context bias warning
_SCOPE_TERM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('non-significant', re.compile(r'\b(?:non[- ]?significant|insignificant|not\s+statistically\s+significant)\b|不显著|无显著', re.I)),
    ('significant', re.compile(r'(?<!non-)(?<!non )(?<!in)\b(?:statistically\s+)?significant(?:ly)?\b|(?<![不无])显著(?:地|性)?', re.I)),
    ('large', re.compile(r'\blarge(?:r|st)?\b|大样本|大型', re.I)),
    ('small', re.compile(r'\bsmall(?:er|est)?\b|小样本|小型', re.I)),
    ('subset', re.compile(r'\bsubsets?\b|子集', re.I)),
    ('all', re.compile(r'\b(?:all|every|entire|across\s+all|in\s+all\s+cases|outperforms?\s+all)\b|所有来源|所有|全部|全面超越', re.I)),
    ('universal', re.compile(r'\b(?:universal(?:ly)?|generaliz(?:e|es|ing|ation)|state-of-the-art|sota)\b|普遍适用|普遍有效|泛化|外推', re.I)),
    ('only_limited', re.compile(r'\b(?:only|limited|preliminary|bounded|partial(?:ly)?|marginal(?:ly)?|restricted)\b|仅限|仅|局限|部分|初步', re.I)),
    ('global', re.compile(r'\b(?:global(?:ly)?|multi[- ]?site|external|real[- ]?world)\b|全局|多站点|外部', re.I)),
    ('local', re.compile(r'\b(?:local(?:ly)?|single[- ]?site|synthetic|controlled\s+fixture)\b|局部|单站点|合成', re.I)),
)
_WORD_TOKEN_RE = re.compile(r'[a-z0-9]+|[\u4e00-\u9fff]')


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _norm_ws(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _tokenize_overlap(text: str) -> set[str]:
    return set(_WORD_TOKEN_RE.findall(str(text or '').lower()))


def _jaccard(a: str, b: str) -> float:
    ta, tb = _tokenize_overlap(a), _tokenize_overlap(b)
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _extract_numeric_tokens(text: str, *, keep_years: bool = False) -> list[str]:
    tokens: list[str] = []
    for m in _NUM_TOKEN_RE.finditer(str(text or '')):
        tok = re.sub(r'\s+', '', m.group(1)).replace('％', '%')
        if not keep_years and re.fullmatch(r'(?:19|20)\d{2}', tok):
            continue
        tokens.append(tok)
    return tokens


def _extract_scope_terms(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    raw = str(text or '')
    for canonical, pat in _SCOPE_TERM_PATTERNS:
        hits = pat.findall(raw)
        if hits:
            counts[canonical] += len(hits)
    return counts


def _extract_inline_citation_keys(text: str) -> list[str]:
    raw = str(text or '')
    keys: list[str] = []
    for m in _INLINE_LATEX_CITE_RE.finditer(raw):
        for part in m.group(1).split(','):
            k = part.strip()
            if k:
                keys.append(k)
    for m in _INLINE_REF_ID_RE.finditer(raw):
        keys.append(m.group(1))
    for m in _INLINE_BRACKET_NUM_CITE_RE.finditer(raw):
        for part in re.split(r'[,，]', m.group(1)):
            k = part.strip()
            if k:
                keys.append(f'[{k}]')
    return sorted(set(keys))


def _extract_table_cells(para: dict[str, Any]) -> list[list[str]]:
    text = str(para.get('text') or '')
    table = _as_dict(para.get('table'))
    cells = table.get('cells')
    if isinstance(cells, list) and cells:
        rows: list[list[str]] = []
        for row in cells:
            if not isinstance(row, list):
                continue
            rvals: list[str] = []
            for span in row:
                if (
                    isinstance(span, (list, tuple))
                    and len(span) == 2
                    and isinstance(span[0], int)
                    and isinstance(span[1], int)
                    and 0 <= span[0] <= span[1] <= len(text)
                ):
                    rvals.append(_norm_ws(text[span[0]:span[1]]))
            if rvals:
                rows.append(rvals)
        if rows:
            return rows
    lines = [ln.strip() for ln in text.splitlines()[1:] if ln.strip()]
    return [[_norm_ws(c) for c in ln.split('|')] for ln in lines]


def _safe_review_ledger_facts(
    document: dict[str, Any],
    provided_review: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    if isinstance(provided_review, dict):
        review_obj = provided_review
    else:
        try:
            validate_input(document)
            review_obj = run_review(copy.deepcopy(document))
        except ValueError:
            review_obj = {'findings': [], 'roles': []}

    try:
        ledger_obj = build_ledger(document)
    except ValueError:
        ledger_obj = {'mentions': [], 'excluded': [], 'stats': {}}

    facts_obj: dict[str, Any] | None = None
    try:
        facts_obj = compute_facts(document)
    except ValueError:
        facts_obj = None

    return review_obj, ledger_obj, facts_obj


def _make_evidence_item(
    *,
    evidence_id: str,
    bucket: str,
    kind: str,
    summary: str,
    quote: str = '',
    paragraph_id: str | None = None,
    source_locator: dict[str, Any] | None = None,
    provenance: str = 'deterministic_fact',
    finding_id: str | None = None,
    reference_id: str | None = None,
) -> dict[str, Any]:
    return {
        'evidence_id': evidence_id,
        'bucket': bucket,
        'kind': kind,
        'summary': summary,
        'quote': _truncate(quote, 220) if quote else '',
        'paragraph_id': paragraph_id,
        'source_locator': source_locator,
        'provenance': provenance,
        'finding_id': finding_id,
        'reference_id': reference_id,
    }


def _normalize_rebuttal_entries(rebuttal: Any) -> list[dict[str, Any]]:
    """Normalize flexible rebuttal inputs (str | list | dict) into indexed records."""
    if rebuttal is None:
        return []
    raw_items: list[Any] = []
    if isinstance(rebuttal, str):
        if rebuttal.strip():
            raw_items = [{'id': 'REB-1', 'text': rebuttal.strip()}]
    elif isinstance(rebuttal, list):
        raw_items = rebuttal
    elif isinstance(rebuttal, dict):
        for key in ('items', 'entries', 'responses', 'rebuttals'):
            if isinstance(rebuttal.get(key), list):
                raw_items = rebuttal[key]
                break
        else:
            if any(rebuttal.get(k) for k in ('text', 'response', 'author_response', 'markdown', 'reviewer_comment')):
                raw_items = [rebuttal]

    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        if isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            normalized.append({
                'index': idx,
                'id': f'REB-{idx + 1}',
                'finding_id': None,
                'paragraph_ids': [],
                'reviewer_comment': '',
                'text': text,
                'quotes': [],
                'cited_values': [],
            })
        elif isinstance(item, dict):
            text = str(
                item.get('response')
                or item.get('author_response')
                or item.get('text')
                or item.get('draft_response')
                or item.get('markdown')
                or ''
            ).strip()
            reviewer_comment = str(
                item.get('reviewer_comment')
                or item.get('comment')
                or item.get('question')
                or item.get('title')
                or ''
            ).strip()
            if not text and not reviewer_comment:
                continue
            pids: list[str] = []
            if isinstance(item.get('paragraph_id'), str) and item['paragraph_id'].strip():
                pids.append(item['paragraph_id'].strip())
            for p in _as_list(item.get('paragraph_ids')):
                if isinstance(p, str) and p.strip() and p.strip() not in pids:
                    pids.append(p.strip())
            for anc in _as_list(item.get('anchors')):
                if isinstance(anc, dict):
                    apid = rule_paragraph_id(anc) or anc.get('paragraph_id')
                    if isinstance(apid, str) and apid.strip() and apid.strip() not in pids:
                        pids.append(apid.strip())
            quotes: list[str] = []
            for qk in ('quote', 'quoted_text', 'anchor_quote'):
                if isinstance(item.get(qk), str) and item[qk].strip():
                    quotes.append(item[qk].strip())
            for q in _as_list(item.get('quotes')):
                if isinstance(q, str) and q.strip() and q.strip() not in quotes:
                    quotes.append(q.strip())
            cited_values = [str(v).strip() for v in _as_list(item.get('cited_values')) if str(v).strip()]
            if isinstance(item.get('cited_value'), (str, int, float)) and str(item['cited_value']).strip():
                cv = str(item['cited_value']).strip()
                if cv not in cited_values:
                    cited_values.append(cv)
            fid = item.get('finding_id')
            normalized.append({
                'index': idx,
                'id': str(item.get('id') or f'REB-{idx + 1}'),
                'finding_id': str(fid).strip() if isinstance(fid, str) and fid.strip() else None,
                'paragraph_ids': pids,
                'reviewer_comment': reviewer_comment,
                'text': text,
                'quotes': quotes,
                'cited_values': cited_values,
            })
    return normalized


def _paragraph_parent_headings(paragraphs: list[dict[str, Any]]) -> dict[str, str]:
    """Track immediate parent heading text for each paragraph."""
    parents: dict[str, str] = {}
    current_heading = ''
    for para in paragraphs:
        pid = para['id']
        if para.get('kind') == 'heading':
            current_heading = _norm_ws(para.get('text') or '')
            parents[pid] = current_heading
        else:
            parents[pid] = current_heading
    return parents


# ---------------------------------------------------------------------------
# Module 1: Cross-Version Evidence Invalidation Detection (8 types)
# ---------------------------------------------------------------------------
def detect_evidence_invalidation(
    previous_document: dict[str, Any],
    previous_review: dict[str, Any] | None,
    current_document: dict[str, Any],
    current_review: dict[str, Any] | None = None,
    rebuttal: Any = None,
) -> dict[str, Any]:
    """Deterministically detect all 8 cross-version evidence invalidation types.

    Zero LLM calls, zero external network calls, never mutates inputs, and never
    auto-closes prior findings.
    """
    if not isinstance(previous_document, dict) or not isinstance(previous_document.get('manuscript'), dict):
        raise ValueError('previous_document 必须包含有效的 manuscript 对象。')
    if not isinstance(current_document, dict) or not isinstance(current_document.get('manuscript'), dict):
        raise ValueError('current_document 必须包含有效的 manuscript 对象。')

    prev_rev, _, prev_facts = _safe_review_ledger_facts(previous_document, previous_review)
    curr_rev, _, curr_facts = _safe_review_ledger_facts(current_document, current_review)

    prev_v5 = analyze_consistency_network(previous_document, review=prev_rev)
    curr_v5 = analyze_consistency_network(current_document, review=curr_rev)

    prev_paras = _paragraphs(previous_document)
    curr_paras = _paragraphs(current_document)
    prev_by_id = {p['id']: p for p in prev_paras}
    curr_by_id = {p['id']: p for p in curr_paras}

    prev_locs = {p['id']: _extract_source_locator(p) for p in prev_paras}
    curr_locs = {p['id']: _extract_source_locator(p) for p in curr_paras}

    prev_psec = prev_v5['paragraph_sections']
    curr_psec = curr_v5['paragraph_sections']
    prev_headings = _paragraph_parent_headings(prev_paras)
    curr_headings = _paragraph_parent_headings(curr_paras)

    curr_by_norm_text: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in curr_paras:
        nt = _norm_ws(p.get('text') or '')
        if nt:
            curr_by_norm_text[nt].append(p)
    all_curr_text = '\n'.join(str(p.get('text') or '') for p in curr_paras)

    prev_claims = prev_v5['claim_matrix']
    prev_findings = [f for f in _as_list(prev_rev.get('findings')) if isinstance(f, dict) and f.get('id')]

    # Build lookup maps from paragraph_id -> claim_ids & finding_ids in previous version
    prev_claims_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for clm in prev_claims:
        prev_claims_by_pid[clm['paragraph_id']].append(clm)

    prev_findings_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    prev_finding_by_id: dict[str, dict[str, Any]] = {}
    for f in prev_findings:
        fid = str(f['id'])
        prev_finding_by_id[fid] = f
        for anc in _as_list(f.get('anchors')):
            if isinstance(anc, dict):
                apid = rule_paragraph_id(anc)
                if apid and apid in prev_by_id:
                    if f not in prev_findings_by_pid[apid]:
                        prev_findings_by_pid[apid].append(f)

    # Set of anchored paragraphs worth inspecting closely (claims + findings + references + fig/table refs + all content paras)
    anchored_pids: list[str] = []
    seen_apids: set[str] = set()
    for pid in (
        [c['paragraph_id'] for c in prev_claims]
        + list(prev_findings_by_pid.keys())
        + [r.get('paragraph_id') for r in _as_list(previous_document.get('references')) if isinstance(r, dict)]
        + [p['id'] for p in prev_paras if p.get('kind') not in ('heading', 'reference', 'code')]
    ):
        if isinstance(pid, str) and pid in prev_by_id and pid not in seen_apids:
            seen_apids.add(pid)
            anchored_pids.append(pid)

    invalidated_items: list[dict[str, Any]] = []
    dedup_keys: set[tuple[str, str, str]] = set()

    def add_invalidation(
        *,
        inv_type: str,
        severity: str,
        claim_id: str | None,
        finding_ids: list[str],
        rebuttal_indices: list[int],
        before_locator: dict[str, Any] | None,
        after_locator: dict[str, Any] | None,
        before_excerpt: str,
        after_excerpt: str,
        reason: str,
        recommended_action: str,
        dedup_tag: str,
    ) -> None:
        key = (inv_type, claim_id or '', dedup_tag)
        if key in dedup_keys:
            return
        dedup_keys.add(key)
        inv_id = f'INV-{len(invalidated_items) + 1:03d}'
        clean_fids = list(dict.fromkeys(str(x) for x in finding_ids if x))
        clean_rebs = sorted(set(int(x) for x in rebuttal_indices))
        target_pids = list(dict.fromkeys(
            pid for pid in (
                (before_locator or {}).get('paragraph_id'),
                (after_locator or {}).get('paragraph_id'),
            )
            if isinstance(pid, str) and pid
        ))
        invalidated_items.append({
            'invalidation_id': inv_id,
            'invalidation_type': inv_type,
            'invalidation_label': INVALIDATION_LABELS.get(inv_type, inv_type),
            'severity': severity,
            'claim_id': claim_id,
            'finding_ids': clean_fids,
            'rebuttal_indices': clean_rebs,
            'before_locator': before_locator,
            'after_locator': after_locator,
            'before_excerpt': _truncate(before_excerpt, 240),
            'after_excerpt': _truncate(after_excerpt, 240),
            'reason': reason,
            'recommended_action': recommended_action,
            'targeted_recheck_payload': {
                'scope': 'targeted_recheck',
                'invalidation_id': inv_id,
                'invalidation_types': [inv_type],
                'paragraph_ids': target_pids,
                'claim_ids': [claim_id] if claim_id else [],
                'finding_ids': clean_fids,
                'rebuttal_indices': clean_rebs,
                'auto_close_allowed': False,
            },
        })

    # Helper to find relocated counterpart of a previous paragraph when exact text moved
    def resolve_paragraph_counterpart(old_pid: str) -> tuple[dict[str, Any] | None, str]:
        """Returns (current_para, match_mode: 'same_id' | 'relocated_exact' | 'missing')."""
        old_p = prev_by_id[old_pid]
        old_norm = _norm_ws(old_p.get('text') or '')
        if old_pid in curr_by_id:
            return curr_by_id[old_pid], 'same_id'
        if old_norm and old_norm in curr_by_norm_text:
            return curr_by_norm_text[old_norm][0], 'relocated_exact'
        return None, 'missing'

    # -----------------------------------------------------------------------
    # 1. claim_deleted
    # -----------------------------------------------------------------------
    for clm in prev_claims:
        pid = clm['paragraph_id']
        cid = clm['claim_id']
        old_p = prev_by_id.get(pid)
        if not old_p:
            continue
        fids = list(clm.get('related_finding_ids') or [])
        ctext = _norm_ws(clm.get('claim_text') or '')
        curr_p, mode = resolve_paragraph_counterpart(pid)

        if mode == 'missing':
            # Paragraph vanished and claim text doesn't appear anywhere in current manuscript
            still_present = bool(ctext and len(ctext) >= 12 and ctext in _norm_ws(all_curr_text))
            if not still_present:
                add_invalidation(
                    inv_type='claim_deleted',
                    severity='high' if fids else 'medium',
                    claim_id=cid,
                    finding_ids=fids,
                    rebuttal_indices=[],
                    before_locator=prev_locs[pid],
                    after_locator=None,
                    before_excerpt=ctext or str(old_p.get('text') or ''),
                    after_excerpt='（修订稿中未检出原段落及该主张原文）',
                    reason=f'原锚定主张 {cid}（{pid}）在修订稿中已被删除，原文不再出现；删除主张不自动关闭历史工单。',
                    recommended_action='核对删除原因并对关联工单执行定向复核，确认相关数据或结论是否仍需说明。',
                    dedup_tag=f'{pid}:missing',
                )
        elif mode == 'same_id' and curr_p is not None:
            new_text = _norm_ws(curr_p.get('text') or '')
            old_text = _norm_ws(old_p.get('text') or '')
            if new_text != old_text and ctext:
                # Check if the specific claim sentence was removed from this paragraph (and nowhere else)
                quote_present = ctext[:40] in new_text or ctext in _norm_ws(all_curr_text)
                sim = _jaccard(ctext, new_text)
                if not quote_present and sim < 0.25:
                    add_invalidation(
                        inv_type='claim_deleted',
                        severity='high' if fids else 'medium',
                        claim_id=cid,
                        finding_ids=fids,
                        rebuttal_indices=[],
                        before_locator=prev_locs[pid],
                        after_locator=curr_locs[curr_p['id']],
                        before_excerpt=ctext,
                        after_excerpt=new_text,
                        reason=f'段落 {pid} 已大幅重写，原锚定主张 {cid} 的核心陈述在修订稿中已消失（词面重合度 {sim:.2f}）。',
                        recommended_action='人工复核该主张是否已撤回或转移至其他章节，不可自动视为旧问题已解决。',
                        dedup_tag=f'{pid}:rewritten',
                    )

    # -----------------------------------------------------------------------
    # 2. scope_changed (manuscript claim_scope + anchored paragraph qualifiers)
    # -----------------------------------------------------------------------
    prev_scope = (previous_document.get('manuscript') or {}).get('claim_scope', 'unspecified')
    curr_scope = (current_document.get('manuscript') or {}).get('claim_scope', 'unspecified')
    if prev_scope != curr_scope:
        scope_fids = [f['id'] for f in prev_findings if f.get('role') == 'scope' or str(f.get('id', '')).startswith('scope.')]
        scope_claim = next((c for c in prev_claims if c['claim_type'] == 'scope'), None)
        add_invalidation(
            inv_type='scope_changed',
            severity='high',
            claim_id=scope_claim['claim_id'] if scope_claim else None,
            finding_ids=scope_fids,
            rebuttal_indices=[],
            before_locator=prev_locs.get(scope_claim['paragraph_id']) if scope_claim else None,
            after_locator=curr_locs.get(scope_claim['paragraph_id']) if scope_claim and scope_claim['paragraph_id'] in curr_locs else None,
            before_excerpt=f'manuscript.claim_scope = {prev_scope}',
            after_excerpt=f'manuscript.claim_scope = {curr_scope}',
            reason=f'稿件结构化适用范围由「{prev_scope}」变更为「{curr_scope}」，原有外推边界结论已失效，须重新核对站点覆盖。',
            recommended_action='对主张边界规则（scope.generalization）及结论段落执行定向复核。',
            dedup_tag='manuscript.claim_scope',
        )

    for pid in anchored_pids:
        old_p = prev_by_id[pid]
        if old_p.get('kind') == 'table':
            continue
        curr_p, mode = resolve_paragraph_counterpart(pid)
        if curr_p is None or mode != 'same_id':
            continue
        old_text = str(old_p.get('text') or '')
        new_text = str(curr_p.get('text') or '')
        if _norm_ws(old_text) == _norm_ws(new_text):
            continue
        old_terms = _extract_scope_terms(old_text)
        new_terms = _extract_scope_terms(new_text)
        if old_terms != new_terms:
            added = sorted((new_terms - old_terms).keys())
            removed = sorted((old_terms - new_terms).keys())
            clms = prev_claims_by_pid.get(pid, [])
            fids = [f['id'] for f in prev_findings_by_pid.get(pid, [])]
            for c in clms:
                fids.extend(c.get('related_finding_ids') or [])
            delta_parts = []
            if removed:
                delta_parts.append(f"移除限定词：{', '.join(removed)}")
            if added:
                delta_parts.append(f"新增限定词：{', '.join(added)}")
            add_invalidation(
                inv_type='scope_changed',
                severity='high' if fids else 'medium',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_locs[pid],
                after_locator=curr_locs[curr_p['id']],
                before_excerpt=old_text,
                after_excerpt=new_text,
                reason=f'锚定段落 {pid} 中的限定词/范围修饰发生变动（{"；".join(delta_parts)}），原有主张适用边界需重新评估。',
                recommended_action='核对新限定词是否与实验子集、统计显著性及站点覆盖一致，发起定向复核。',
                dedup_tag=f'scope:{pid}',
            )

    # -----------------------------------------------------------------------
    # 3. value_changed (anchored paragraphs/tables + structured experiment)
    # -----------------------------------------------------------------------
    for pid in anchored_pids:
        old_p = prev_by_id[pid]
        curr_p, mode = resolve_paragraph_counterpart(pid)
        if curr_p is None or mode != 'same_id':
            continue
        old_text = str(old_p.get('text') or '')
        new_text = str(curr_p.get('text') or '')
        if _norm_ws(old_text) == _norm_ws(new_text):
            continue
        old_nums = _extract_numeric_tokens(old_text)
        new_nums = _extract_numeric_tokens(new_text)
        if old_nums != new_nums:
            clms = prev_claims_by_pid.get(pid, [])
            fids = [f['id'] for f in prev_findings_by_pid.get(pid, [])]
            for c in clms:
                fids.extend(c.get('related_finding_ids') or [])
            removed_vals = list((Counter(old_nums) - Counter(new_nums)).elements())
            added_vals = list((Counter(new_nums) - Counter(old_nums)).elements())
            add_invalidation(
                inv_type='value_changed',
                severity='high',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_locs[pid],
                after_locator=curr_locs[curr_p['id']],
                before_excerpt=old_text,
                after_excerpt=new_text,
                reason=(
                    f'锚定段落/表格 {pid} 的数值序列发生变动'
                    f'（旧值：{", ".join(removed_vals[:6]) or "—"} → 新值：{", ".join(added_vals[:6]) or "—"}），'
                    f'历史核对结果已失效。'
                ),
                recommended_action='重新运行数值一致性与统计复算检查，确认正文、表格与实验记录三方一致。',
                dedup_tag=f'value:{pid}',
            )

    # Also detect structured experiment value changes (reported_accuracy / computed accuracy / counts)
    prev_exp = _as_dict(previous_document.get('experiment'))
    curr_exp = _as_dict(current_document.get('experiment'))
    exp_changes: list[str] = []
    if prev_exp.get('reported_accuracy') != curr_exp.get('reported_accuracy'):
        exp_changes.append(f"reported_accuracy: {prev_exp.get('reported_accuracy')} → {curr_exp.get('reported_accuracy')}")
    if len(_as_list(prev_exp.get('train_ids'))) != len(_as_list(curr_exp.get('train_ids'))):
        exp_changes.append(f"train_ids 条数: {len(_as_list(prev_exp.get('train_ids')))} → {len(_as_list(curr_exp.get('train_ids')))}")
    if len(_as_list(prev_exp.get('test_rows'))) != len(_as_list(curr_exp.get('test_rows'))):
        exp_changes.append(f"test_rows 条数: {len(_as_list(prev_exp.get('test_rows')))} → {len(_as_list(curr_exp.get('test_rows')))}")
    elif prev_facts and curr_facts:
        p_acc = next((f.get('exact_fraction') for f in prev_facts['facts'] if f['id'] == 'accuracy'), None)
        c_acc = next((f.get('exact_fraction') for f in curr_facts['facts'] if f['id'] == 'accuracy'), None)
        if p_acc != c_acc:
            exp_changes.append(f"逐行复算准确率: {p_acc} → {c_acc}")
    if exp_changes:
        exp_fids = [f['id'] for f in prev_findings if f.get('role') in ('data', 'statistics')]
        add_invalidation(
            inv_type='value_changed',
            severity='high',
            claim_id=None,
            finding_ids=exp_fids,
            rebuttal_indices=[],
            before_locator={'paragraph_id': 'experiment', 'source_path': 'experiment', 'label': 'experiment 结构化记录'},
            after_locator={'paragraph_id': 'experiment', 'source_path': 'experiment', 'label': 'experiment 结构化记录'},
            before_excerpt=f"旧实验记录：reported={prev_exp.get('reported_accuracy')}, train={len(_as_list(prev_exp.get('train_ids')))}, test={len(_as_list(prev_exp.get('test_rows')))}",
            after_excerpt=f"新实验记录：reported={curr_exp.get('reported_accuracy')}, train={len(_as_list(curr_exp.get('train_ids')))}, test={len(_as_list(curr_exp.get('test_rows')))}",
            reason=f'结构化实验记录数值已变更（{"；".join(exp_changes)}），基于旧记录的计算事实已失效。',
            recommended_action='重新执行计算事实与统计复核，核对正文与表格中的同步更新情况。',
            dedup_tag='value:experiment',
        )

    # -----------------------------------------------------------------------
    # 4. table_or_figure_changed
    # -----------------------------------------------------------------------
    prev_fta = prev_v5['figure_table_audit']
    curr_fta = curr_v5['figure_table_audit']

    prev_tables_by_id = {t['id']: t for t in prev_fta['defined_tables']}
    curr_tables_by_id = {t['id']: t for t in curr_fta['defined_tables']}
    for tid, prev_tbl in prev_tables_by_id.items():
        tpid = prev_tbl['paragraph_id']
        curr_tbl = curr_tables_by_id.get(tid)
        clms = prev_claims_by_pid.get(tpid, [])
        fids = [f['id'] for f in prev_findings_by_pid.get(tpid, [])]
        for ref_pid in prev_tbl.get('referenced_by_paragraph_ids', []):
            for rf in prev_findings_by_pid.get(ref_pid, []):
                if rf['id'] not in fids:
                    fids.append(rf['id'])
        if curr_tbl is None:
            add_invalidation(
                inv_type='table_or_figure_changed',
                severity='high',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_tbl['source_locator'],
                after_locator=None,
                before_excerpt=prev_tbl['caption'] or str(prev_by_id[tpid].get('text') or ''),
                after_excerpt=f'（修订稿中未检出 {tid} 定义）',
                reason=f'{tid}（{tpid}）在修订稿中已移除或重编号，所有引用该表的正文主张与账本对照均已失效。',
                recommended_action='核查正文对该表的交叉引用，并重新对关联数值主张执行定向复核。',
                dedup_tag=f'table_removed:{tid}',
            )
            continue

        old_p = prev_by_id.get(tpid)
        new_p = curr_by_id.get(curr_tbl['paragraph_id'])
        if not old_p or not new_p:
            continue
        old_cells = _extract_table_cells(old_p)
        new_cells = _extract_table_cells(new_p)
        caption_changed = _norm_ws(prev_tbl.get('caption') or '') != _norm_ws(curr_tbl.get('caption') or '')
        cells_changed = old_cells != new_cells
        if caption_changed or cells_changed:
            changed_details: list[str] = []
            if caption_changed:
                changed_details.append('表题已修改')
            if cells_changed:
                diff_cells: list[str] = []
                max_r = max(len(old_cells), len(new_cells))
                for r_i in range(max_r):
                    r_old = old_cells[r_i] if r_i < len(old_cells) else []
                    r_new = new_cells[r_i] if r_i < len(new_cells) else []
                    max_c = max(len(r_old), len(r_new))
                    for c_i in range(max_c):
                        v_old = r_old[c_i] if c_i < len(r_old) else '∅'
                        v_new = r_new[c_i] if c_i < len(r_new) else '∅'
                        if v_old != v_new:
                            diff_cells.append(f'R{r_i + 1}C{c_i + 1}: {v_old} → {v_new}')
                changed_details.append(f"单元格变动（{'; '.join(diff_cells[:4]) or '行列结构变化'}）")
            add_invalidation(
                inv_type='table_or_figure_changed',
                severity='high' if (cells_changed or fids) else 'medium',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_tbl['source_locator'],
                after_locator=curr_tbl['source_locator'],
                before_excerpt=str(old_p.get('text') or ''),
                after_excerpt=str(new_p.get('text') or ''),
                reason=f'{tid}（{tpid}）发生实质变更：{"；".join(changed_details)}。',
                recommended_action='重新核对所有引用该表的正文主张与数值一致性账本。',
                dedup_tag=f'table_changed:{tid}',
            )

    prev_figs_by_id = {f['id']: f for f in prev_fta['defined_figures']}
    curr_figs_by_id = {f['id']: f for f in curr_fta['defined_figures']}
    for fig_id, prev_fig in prev_figs_by_id.items():
        fpid = prev_fig['paragraph_id']
        curr_fig = curr_figs_by_id.get(fig_id)
        fids = [f['id'] for f in prev_findings_by_pid.get(fpid, [])]
        if curr_fig is None:
            add_invalidation(
                inv_type='table_or_figure_changed',
                severity='medium',
                claim_id=None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_fig['source_locator'],
                after_locator=None,
                before_excerpt=prev_fig['caption'],
                after_excerpt=f'（修订稿中未检出 {fig_id} 图题）',
                reason=f'{fig_id}（{fpid}）在修订稿中已移除或重编号，需复核正文引用是否形成悬空引用。',
                recommended_action='检查图表交叉引用台账并同步更新正文中的图号引用。',
                dedup_tag=f'fig_removed:{fig_id}',
            )
        elif _norm_ws(prev_fig.get('caption') or '') != _norm_ws(curr_fig.get('caption') or ''):
            add_invalidation(
                inv_type='table_or_figure_changed',
                severity='medium',
                claim_id=None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_fig['source_locator'],
                after_locator=curr_fig['source_locator'],
                before_excerpt=prev_fig['caption'],
                after_excerpt=curr_fig['caption'],
                reason=f'{fig_id}（{fpid}）的图题表述发生变更，引用该图的正文解读需重新核对。',
                recommended_action='对照新图题与正文解读段落执行定向复核。',
                dedup_tag=f'fig_changed:{fig_id}',
            )

    # -----------------------------------------------------------------------
    # 5. citation_replaced (structured references + inline citation keys)
    # -----------------------------------------------------------------------
    prev_refs = [r for r in _as_list(previous_document.get('references')) if isinstance(r, dict) and r.get('id')]
    curr_refs = [r for r in _as_list(current_document.get('references')) if isinstance(r, dict) and r.get('id')]
    prev_ref_by_id = {str(r['id']): r for r in prev_refs}
    curr_ref_by_id = {str(r['id']): r for r in curr_refs}
    curr_refs_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in curr_refs:
        if isinstance(r.get('paragraph_id'), str):
            curr_refs_by_pid[r['paragraph_id']].append(r)

    for rid, pref in prev_ref_by_id.items():
        rpid = pref.get('paragraph_id') if isinstance(pref.get('paragraph_id'), str) else None
        cref = curr_ref_by_id.get(rid)
        rel_fids = [f'references.{rid}'] if f'references.{rid}' in prev_finding_by_id else []
        clm = prev_claims_by_pid.get(rpid, [None])[0] if rpid else None
        if cref is None:
            replacements = [r['id'] for r in curr_refs_by_pid.get(rpid or '', []) if r['id'] != rid]
            repl_note = f"同段替换为 {', '.join(replacements)}" if replacements else '在修订稿参考文献列表中已移除'
            add_invalidation(
                inv_type='citation_replaced',
                severity='high' if rel_fids else 'medium',
                claim_id=clm['claim_id'] if clm else None,
                finding_ids=rel_fids,
                rebuttal_indices=[],
                before_locator=prev_locs.get(rpid) if rpid in prev_locs else {'paragraph_id': rid, 'label': f'引文 {rid}'},
                after_locator=curr_locs.get(rpid) if rpid and rpid in curr_locs else None,
                before_excerpt=f"{rid}: {pref.get('title', '')} ({pref.get('year', '')}) DOI={pref.get('doi', '')}",
                after_excerpt=(
                    '; '.join(f"{r['id']}: {r.get('title', '')} ({r.get('year', '')}) DOI={r.get('doi', '')}" for r in curr_refs_by_pid.get(rpid or '', []))
                    or f'（引文 {rid} 已移除）'
                ),
                reason=f'原引文 {rid}（{repl_note}），此前引文核验或支持关系记录已失效。',
                recommended_action='对替换后的引文重新核对 DOI 元数据与全文支持关系。',
                dedup_tag=f'ref_removed:{rid}',
            )
        else:
            changed_fields: list[str] = []
            for field in ('doi', 'year', 'title', 'authors'):
                if str(pref.get(field) or '').strip() != str(cref.get(field) or '').strip():
                    changed_fields.append(f"{field}: {pref.get(field) or '—'} → {cref.get(field) or '—'}")
            if changed_fields:
                add_invalidation(
                    inv_type='citation_replaced',
                    severity='high' if rel_fids else 'medium',
                    claim_id=clm['claim_id'] if clm else None,
                    finding_ids=rel_fids,
                    rebuttal_indices=[],
                    before_locator=prev_locs.get(rpid) if rpid in prev_locs else {'paragraph_id': rid, 'label': f'引文 {rid}'},
                    after_locator=curr_locs.get(cref.get('paragraph_id') or '') or (curr_locs.get(rpid) if rpid in curr_locs else None),
                    before_excerpt=f"{rid}: {pref.get('title', '')} ({pref.get('year', '')}) DOI={pref.get('doi', '')}",
                    after_excerpt=f"{rid}: {cref.get('title', '')} ({cref.get('year', '')}) DOI={cref.get('doi', '')}",
                    reason=f'引文 {rid} 的元数据发生替换（{"；".join(changed_fields)}），原有引文核验结果已失效。',
                    recommended_action='重新发起 DOI 元数据核验并核对新文献是否支撑对应主张。',
                    dedup_tag=f'ref_changed:{rid}',
                )

    # Inline citation key changes inside anchored paragraphs
    for pid in anchored_pids:
        old_p = prev_by_id[pid]
        curr_p, mode = resolve_paragraph_counterpart(pid)
        if curr_p is None or mode != 'same_id':
            continue
        old_cites = _extract_inline_citation_keys(str(old_p.get('text') or ''))
        new_cites = _extract_inline_citation_keys(str(curr_p.get('text') or ''))
        if old_cites != new_cites and (old_cites or new_cites):
            clms = prev_claims_by_pid.get(pid, [])
            fids = [f['id'] for f in prev_findings_by_pid.get(pid, [])]
            add_invalidation(
                inv_type='citation_replaced',
                severity='medium',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_locs[pid],
                after_locator=curr_locs[curr_p['id']],
                before_excerpt=str(old_p.get('text') or ''),
                after_excerpt=str(curr_p.get('text') or ''),
                reason=f'段落 {pid} 中的行内引文键由 {old_cites or ["无"]} 变更为 {new_cites or ["无"]}。',
                recommended_action='核对新引文键对应的参考文献条目及支持关系。',
                dedup_tag=f'inline_cite:{pid}',
            )

    # -----------------------------------------------------------------------
    # 6. section_moved
    # -----------------------------------------------------------------------
    for pid in anchored_pids:
        old_p = prev_by_id[pid]
        curr_p, mode = resolve_paragraph_counterpart(pid)
        if curr_p is None:
            continue
        new_pid = curr_p['id']
        old_sec = prev_psec.get(pid, 'body')
        new_sec = curr_psec.get(new_pid, 'body')
        old_head = prev_headings.get(pid, '')
        new_head = curr_headings.get(new_pid, '')
        if old_sec != new_sec or (old_head and new_head and old_head != new_head):
            clms = prev_claims_by_pid.get(pid, [])
            fids = [f['id'] for f in prev_findings_by_pid.get(pid, [])]
            for c in clms:
                fids.extend(c.get('related_finding_ids') or [])
            old_lbl = f"{SECTION_LABELS.get(old_sec, old_sec)}（{old_head or pid}）"
            new_lbl = f"{SECTION_LABELS.get(new_sec, new_sec)}（{new_head or new_pid}）"
            add_invalidation(
                inv_type='section_moved',
                severity='medium',
                claim_id=clms[0]['claim_id'] if clms else None,
                finding_ids=fids,
                rebuttal_indices=[],
                before_locator=prev_locs[pid],
                after_locator=curr_locs[new_pid],
                before_excerpt=f'[{old_lbl}] {_truncate(old_p.get("text", ""), 160)}',
                after_excerpt=f'[{new_lbl}] {_truncate(curr_p.get("text", ""), 160)}',
                reason=f'原段落 {pid} 的章节归属或小节结构发生迁移：{old_lbl} → {new_lbl}。',
                recommended_action='核对章节语境变化是否影响论证角色、表格交叉引用及审稿回复信中的章节坐标。',
                dedup_tag=f'sec_move:{pid}->{new_pid}',
            )

    # -----------------------------------------------------------------------
    # 7. locator_broken (finding anchors + deterministic claim locators)
    # -----------------------------------------------------------------------
    for finding in prev_findings:
        fid = str(finding['id'])
        for idx_a, anc in enumerate(_as_list(finding.get('anchors'))):
            if not isinstance(anc, dict):
                continue
            apid = rule_paragraph_id(anc)
            if not apid or apid not in prev_by_id:
                continue
            old_loc = prev_locs[apid]
            old_sp = str(anc.get('source_path') or old_loc.get('source_path') or '').strip()
            quote = str(anc.get('quote') or '').strip()
            start = anc.get('start')
            end = anc.get('end')
            clms = prev_claims_by_pid.get(apid, [])
            cid = clms[0]['claim_id'] if clms else None

            if apid not in curr_by_id:
                add_invalidation(
                    inv_type='locator_broken',
                    severity='high',
                    claim_id=cid,
                    finding_ids=[fid],
                    rebuttal_indices=[],
                    before_locator=old_loc,
                    after_locator=None,
                    before_excerpt=quote or str(prev_by_id[apid].get('text') or ''),
                    after_excerpt=f'（修订稿中不存在段落编号 {apid}）',
                    reason=f'工单 {fid} 的原锚点段落 {apid}（{old_loc["label"]}）在修订稿中已失效，无法按原坐标定位。',
                    recommended_action='重新运行本机规则预审以建立新版本逐字锚点，不可据此关闭原工单。',
                    dedup_tag=f'loc_missing:{fid}:{apid}',
                )
                continue

            curr_p = curr_by_id[apid]
            curr_loc = curr_locs[apid]
            curr_sp = str(curr_loc.get('source_path') or '').strip()
            curr_text = str(curr_p.get('text') or '')

            broken_reasons: list[str] = []
            if old_sp and curr_sp and old_sp != curr_sp:
                broken_reasons.append(f'源文件路径变更（{old_sp} → {curr_sp}）')
            if quote:
                exact_span_ok = (
                    isinstance(start, int)
                    and isinstance(end, int)
                    and 0 <= start < end <= len(curr_text)
                    and curr_text[start:end] == quote
                )
                verbatim_in_para = quote in curr_text
                if not verbatim_in_para:
                    broken_reasons.append(f'逐字引文 “{quote}” 不再存在于段落 {apid}')
                elif isinstance(start, int) and isinstance(end, int) and not exact_span_ok:
                    broken_reasons.append(f'逐字引文 “{quote}” 的原字符区间 [{start}:{end}] 已偏移')

            if broken_reasons:
                add_invalidation(
                    inv_type='locator_broken',
                    severity='high',
                    claim_id=cid,
                    finding_ids=[fid],
                    rebuttal_indices=[],
                    before_locator=old_loc,
                    after_locator=curr_loc,
                    before_excerpt=quote or str(prev_by_id[apid].get('text') or ''),
                    after_excerpt=curr_text,
                    reason=f'工单 {fid} 在 {apid} 的逐字锚点失效：{"；".join(broken_reasons)}。',
                    recommended_action='发起定向复核以在修订稿中重建逐字锚点并核查原问题状态。',
                    dedup_tag=f'loc_broken:{fid}:{apid}:{idx_a}',
                )

    # Also catch deterministic claims whose source_path changed or paragraph_id disappeared (without finding)
    for clm in prev_claims:
        if clm.get('provenance_tag') != 'deterministic_fact':
            continue
        pid = clm['paragraph_id']
        if pid not in prev_by_id:
            continue
        old_loc = prev_locs[pid]
        if pid not in curr_by_id:
            add_invalidation(
                inv_type='locator_broken',
                severity='medium',
                claim_id=clm['claim_id'],
                finding_ids=list(clm.get('related_finding_ids') or []),
                rebuttal_indices=[],
                before_locator=old_loc,
                after_locator=None,
                before_excerpt=clm['claim_text'],
                after_excerpt=f'（修订稿中不存在段落编号 {pid}）',
                reason=f'主张 {clm["claim_id"]} 的原定位坐标 {old_loc["label"]} 在修订稿中已断裂。',
                recommended_action='重新扫描修订稿以更新主张坐标与证据绑定。',
                dedup_tag=f'claim_loc_missing:{pid}',
            )
        else:
            curr_loc = curr_locs[pid]
            if old_loc['source_path'] and curr_loc['source_path'] and old_loc['source_path'] != curr_loc['source_path']:
                add_invalidation(
                    inv_type='locator_broken',
                    severity='medium',
                    claim_id=clm['claim_id'],
                    finding_ids=list(clm.get('related_finding_ids') or []),
                    rebuttal_indices=[],
                    before_locator=old_loc,
                    after_locator=curr_loc,
                    before_excerpt=f"{old_loc['label']} · {clm['claim_text']}",
                    after_excerpt=f"{curr_loc['label']} · {curr_by_id[pid].get('text', '')}",
                    reason=f'主张 {clm["claim_id"]} 的源文件路径发生变更（{old_loc["source_path"]} → {curr_loc["source_path"]}），原坐标已失效。',
                    recommended_action='更新主张与回复信中的源文件行号定位。',
                    dedup_tag=f'claim_sp_changed:{pid}',
                )

    # -----------------------------------------------------------------------
    # 8. rebuttal_stale
    # -----------------------------------------------------------------------
    reb_entries = _normalize_rebuttal_entries(rebuttal)
    all_prev_pids_sorted = sorted(prev_by_id.keys(), key=len, reverse=True)

    for entry in reb_entries:
        idx = entry['index']
        reb_text = entry['text']
        combined = f"{entry['reviewer_comment']}\n{reb_text}"

        # Identify referenced paragraph_ids (explicit + finding anchors + text mentions)
        ref_pids: list[str] = list(entry['paragraph_ids'])
        ref_fids: list[str] = [entry['finding_id']] if entry['finding_id'] else []
        if entry['finding_id'] and entry['finding_id'] in prev_finding_by_id:
            for anc in _as_list(prev_finding_by_id[entry['finding_id']].get('anchors')):
                if isinstance(anc, dict):
                    apid = rule_paragraph_id(anc)
                    if apid and apid in prev_by_id and apid not in ref_pids:
                        ref_pids.append(apid)
        for cand_pid in all_prev_pids_sorted:
            if len(cand_pid) >= 2 and re.search(rf'(?<![A-Za-z0-9_-]){re.escape(cand_pid)}(?![A-Za-z0-9_-])', combined):
                if cand_pid not in ref_pids:
                    ref_pids.append(cand_pid)
        # Also resolve Table N / Figure N mentions in rebuttal to their paragraph_ids
        for m in _TABLE_OR_FIG_MENTION_RE.finditer(combined):
            num = (m.group(1) or m.group(2) or '').upper()
            if not num:
                continue
            for kind_prefix, tbl_map in (('Table', prev_tables_by_id), ('Figure', prev_figs_by_id)):
                if f'{kind_prefix} {num}' in tbl_map:
                    tpid = tbl_map[f'{kind_prefix} {num}']['paragraph_id']
                    if tpid not in ref_pids:
                        ref_pids.append(tpid)

        explicit_quotes = list(entry['quotes'])
        for qm in _QUOTED_PHRASE_RE.finditer(reb_text):
            q = qm.group(1).strip()
            if q and q not in explicit_quotes:
                explicit_quotes.append(q)

        reb_nums = list(dict.fromkeys(entry['cited_values'] + _extract_numeric_tokens(reb_text)))

        stale_reasons: list[str] = []
        primary_before_loc: dict[str, Any] | None = None
        primary_after_loc: dict[str, Any] | None = None
        primary_before_exc = reb_text
        primary_after_exc = ''
        linked_claim_id: str | None = None

        # Check explicit quotes against current manuscript
        for q in explicit_quotes:
            if q not in all_curr_text:
                stale_reasons.append(f'回复信逐字引用的片段 “{_truncate(q, 60)}” 在修订稿中已不存在')
                if not primary_after_exc:
                    primary_after_exc = '（修订稿中未检出该回复引文）'

        # Check each referenced paragraph
        for rpid in ref_pids:
            if rpid not in prev_by_id:
                continue
            if primary_before_loc is None:
                primary_before_loc = prev_locs[rpid]
            if linked_claim_id is None and prev_claims_by_pid.get(rpid):
                linked_claim_id = prev_claims_by_pid[rpid][0]['claim_id']
            for rf in prev_findings_by_pid.get(rpid, []):
                if rf['id'] not in ref_fids:
                    ref_fids.append(rf['id'])

            old_txt = str(prev_by_id[rpid].get('text') or '')
            if rpid not in curr_by_id:
                stale_reasons.append(f'回复信引用的段落 {rpid} 在修订稿中已被删除或重编号')
                primary_after_exc = primary_after_exc or f'（段落 {rpid} 已不存在）'
                continue

            curr_txt = str(curr_by_id[rpid].get('text') or '')
            if primary_after_loc is None:
                primary_after_loc = curr_locs[rpid]
            if _norm_ws(old_txt) != _norm_ws(curr_txt):
                old_p_nums = set(_extract_numeric_tokens(old_txt))
                curr_p_nums = set(_extract_numeric_tokens(curr_txt))
                # Check if rebuttal cites numbers that are absent from the current paragraph
                missing_cited_nums = [
                    v for v in reb_nums
                    if v not in curr_p_nums and (v in old_p_nums or v in entry['cited_values'])
                ]
                if missing_cited_nums:
                    stale_reasons.append(
                        f'回复信在 {rpid} 处引用的数值 {", ".join(missing_cited_nums[:4])} 与修订稿当前内容不一致'
                    )
                    primary_after_exc = curr_txt
                elif not explicit_quotes and not reb_nums:
                    stale_reasons.append(f'回复信引用的段落 {rpid} 正文已在修订稿中发生变更，须重新核对回复表述')
                    primary_after_exc = curr_txt
                elif entry['cited_values'] and any(v not in curr_txt for v in entry['cited_values']):
                    stale_reasons.append(f'回复信声明的核对值在当前段落 {rpid} 中未匹配')
                    primary_after_exc = curr_txt
                elif old_p_nums != curr_p_nums and not (set(reb_nums) & (curr_p_nums - old_p_nums)):
                    stale_reasons.append(f'回复信指向的段落 {rpid} 数值已发生新变更，回复内容尚未同步最新数值')
                    primary_after_exc = curr_txt

        # Even if no paragraph_id matched, check cited_values explicitly against current manuscript
        if not ref_pids and entry['cited_values']:
            absent_vals = [v for v in entry['cited_values'] if v not in all_curr_text]
            if absent_vals:
                stale_reasons.append(f'回复信中引用的数值 {", ".join(absent_vals[:4])} 在修订稿中未检出')
                primary_after_exc = '（修订稿全文未检出对应数值）'

        if stale_reasons:
            add_invalidation(
                inv_type='rebuttal_stale',
                severity='high',
                claim_id=linked_claim_id,
                finding_ids=ref_fids,
                rebuttal_indices=[idx],
                before_locator=primary_before_loc or {'paragraph_id': entry['id'], 'label': f"回复信条目 #{idx + 1}"},
                after_locator=primary_after_loc,
                before_excerpt=primary_before_exc,
                after_excerpt=primary_after_exc or '（对应修订稿段落已变更，须同步刷新回复信）',
                reason=f"回复信条目 #{idx + 1}（{entry['id']}）已过期：{'；'.join(dict.fromkeys(stale_reasons))}。",
                recommended_action='重新核对修订稿最新原文与数值，刷新该条审稿回复信并保留定向复核记录。',
                dedup_tag=f'rebuttal:{idx}',
            )

    # Aggregate summary metrics
    affected_claim_ids = list(dict.fromkeys(
        item['claim_id'] for item in invalidated_items if item.get('claim_id')
    ))
    affected_finding_ids = list(dict.fromkeys(
        fid for item in invalidated_items for fid in item.get('finding_ids', [])
    ))
    affected_paragraph_ids = list(dict.fromkeys(
        pid
        for item in invalidated_items
        for pid in item.get('targeted_recheck_payload', {}).get('paragraph_ids', [])
    ))
    affected_rebuttal_indices = sorted({
        ridx for item in invalidated_items for ridx in item.get('rebuttal_indices', [])
    })
    counts_by_type = {t: 0 for t in INVALIDATION_TYPES}
    for item in invalidated_items:
        t = item['invalidation_type']
        if t in counts_by_type:
            counts_by_type[t] += 1

    types_detected = [t for t in INVALIDATION_TYPES if counts_by_type[t] > 0]
    high_sev_count = sum(1 for item in invalidated_items if item['severity'] == 'high')

    return {
        'ok': True,
        'schema_version': INVALIDATION_SCHEMA,
        'llm_called': False,
        'network_called': False,
        'previous_input_hash': digest(previous_document),
        'current_input_hash': digest(current_document),
        'previous_title': str((previous_document.get('manuscript') or {}).get('title') or '旧版稿件'),
        'current_title': str((current_document.get('manuscript') or {}).get('title') or '当前稿件'),
        'invalidated_items': invalidated_items,
        'affected_claim_ids': affected_claim_ids,
        'affected_finding_ids': affected_finding_ids,
        'affected_paragraph_ids': affected_paragraph_ids,
        'affected_rebuttal_indices': affected_rebuttal_indices,
        'affected_rebuttal_count': len(affected_rebuttal_indices),
        'counts_by_type': counts_by_type,
        'summary': {
            'total_invalidations': len(invalidated_items),
            'high_severity_count': high_sev_count,
            'affected_claim_count': len(affected_claim_ids),
            'affected_finding_count': len(affected_finding_ids),
            'affected_rebuttal_count': len(affected_rebuttal_indices),
            'types_detected': types_detected,
            'requires_targeted_recheck': len(invalidated_items) > 0,
        },
        'honesty_notice': INVALIDATION_HONESTY_NOTICE,
    }


# ---------------------------------------------------------------------------
# Module 2: V6 Claim Evidence Buckets & Explainable Credibility
# ---------------------------------------------------------------------------
def _enrich_claims(
    document: dict[str, Any],
    v5: dict[str, Any],
    review_obj: dict[str, Any],
    ledger_obj: dict[str, Any],
    facts_obj: dict[str, Any] | None,
    updated_at: str,
) -> list[dict[str, Any]]:
    paragraphs = _paragraphs(document)
    para_by_id = {p['id']: p for p in paragraphs}
    locators = {p['id']: _extract_source_locator(p) for p in paragraphs}

    findings = [f for f in _as_list(review_obj.get('findings')) if isinstance(f, dict) and f.get('id')]
    finding_by_id = {str(f['id']): f for f in findings}

    experiment = _as_dict(document.get('experiment'))
    test_rows = _as_list(experiment.get('test_rows'))
    train_ids = _as_list(experiment.get('train_ids'))
    sites = _as_list(experiment.get('sites'))
    claim_scope = (document.get('manuscript') or {}).get('claim_scope', 'unspecified')

    references = [r for r in _as_list(document.get('references')) if isinstance(r, dict) and r.get('id')]
    refs_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ref in references:
        if isinstance(ref.get('paragraph_id'), str):
            refs_by_pid[ref['paragraph_id']].append(ref)

    fta = v5['figure_table_audit']
    tables_referencing_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tbl in fta['defined_tables']:
        for rpid in tbl.get('referenced_by_paragraph_ids', []):
            tables_referencing_pid[rpid].append(tbl)
    figs_referencing_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fig in fta['defined_figures']:
        for rpid in fig.get('referenced_by_paragraph_ids', []):
            figs_referencing_pid[rpid].append(fig)
    dangling_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in fta['dangling_references']:
        for rpid in d.get('paragraph_ids', []):
            dangling_by_pid[rpid].append(d)

    # Index computed facts by ID
    facts_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(facts_obj, dict):
        for f in _as_list(facts_obj.get('facts')):
            if isinstance(f, dict) and f.get('id'):
                facts_by_id[str(f['id'])] = f

    # Index explicit model candidates if present in review (NEVER promoted to direct_evidence!)
    model_cands_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    semantic = _as_dict(review_obj.get('semantic'))
    for group_key in ('findings', 'withheld_findings'):
        for cand in _as_list(semantic.get(group_key)):
            if isinstance(cand, dict) and isinstance(cand.get('paragraph_id'), str):
                model_cands_by_pid[cand['paragraph_id']].append(cand)

    # Index explicit author triage confirmations if present in review
    triage_by_target: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in _as_list(review_obj.get('triage')):
        if isinstance(ev, dict):
            key = str(ev.get('finding_id') or ev.get('candidate_id') or ev.get('claim_id') or '')
            if key:
                triage_by_target[key].append(ev)

    # Index reproducibility matches by paragraph
    repro_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for facet in _as_list(v5['reproducibility_profile'].get('facets')):
        if isinstance(facet, dict) and facet.get('status') == 'detected':
            for m in _as_list(facet.get('matches')):
                if isinstance(m, dict) and isinstance(m.get('paragraph_id'), str):
                    repro_by_pid[m['paragraph_id']].append({
                        'key': facet['key'],
                        'label': facet['label'],
                        'matched_text': m.get('matched_text', ''),
                        'excerpt': m.get('excerpt', ''),
                    })

    # Index ledger typed mentions by paragraph
    ledger_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in _as_list(ledger_obj.get('mentions')):
        if isinstance(m, dict) and m.get('status') == 'typed' and isinstance(m.get('paragraph_id'), str):
            ledger_by_pid[m['paragraph_id']].append(m)

    v6_claims: list[dict[str, Any]] = []

    for row in v5['claim_matrix']:
        cid = row['claim_id']
        pid = row['paragraph_id']
        para = para_by_id.get(pid, {})
        para_text = str(para.get('text') or '')
        loc = row['source_locator']
        sec_key = row['section']
        sec_label = row['section_label']
        ctype = row['claim_type']
        ctext = row['claim_text']
        prov_tag = row['provenance_tag']
        rel_fids = list(row.get('related_finding_ids') or [])
        rel_findings = [finding_by_id[fid] for fid in rel_fids if fid in finding_by_id]

        direct_ev: list[dict[str, Any]] = []
        indirect_ev: list[dict[str, Any]] = []
        contra_ev: list[dict[str, Any]] = []
        missing_ev: list[dict[str, Any]] = []
        unverified_ev: list[dict[str, Any]] = []

        ev_counter = 0

        def next_ev_id(prefix: str) -> str:
            nonlocal ev_counter
            ev_counter += 1
            return f'{cid}-{prefix}-{ev_counter:02d}'

        # --- Linked citations ---
        linked_refs: list[dict[str, Any]] = []
        seen_rids: set[str] = set()
        for ref in refs_by_pid.get(pid, []):
            rid = str(ref['id'])
            if rid not in seen_rids:
                seen_rids.add(rid)
                linked_refs.append(ref)
        for ref in references:
            rid = str(ref['id'])
            if rid not in seen_rids and re.search(rf'(?<![A-Za-z0-9_]){re.escape(rid)}(?![A-Za-z0-9_])', para_text):
                seen_rids.add(rid)
                linked_refs.append(ref)

        citations_out = [
            {
                'reference_id': str(r['id']),
                'title': str(r.get('title') or ''),
                'doi': str(r.get('doi') or ''),
                'year': r.get('year'),
                'authors': r.get('authors') or '',
                'access': str(r.get('access') or 'metadata-only'),
                'has_excerpt': bool(r.get('excerpt')),
                'verified_full_text': False,
                'paragraph_id': r.get('paragraph_id'),
            }
            for r in linked_refs
        ]

        # --- 1. Contradictory Evidence (strictly Track A confirmed conflicts) ---
        seen_contra_keys: set[tuple[str, str]] = set()
        for cf in _as_list(row.get('counterevidence_or_conflicts')):
            if not isinstance(cf, dict):
                continue
            cf_fid = str(cf.get('finding_id') or '')
            cf_status = str(cf.get('status') or '')
            op_pid = cf.get('opposing_paragraph_id') or None
            op_quote = str(cf.get('opposing_quote') or '')
            if cf_status == 'confirmed':
                ck = (cf_fid, f'{op_pid}:{op_quote}')
                if ck not in seen_contra_keys:
                    seen_contra_keys.add(ck)
                    contra_ev.append(_make_evidence_item(
                        evidence_id=next_ev_id('CNT'),
                        bucket='contradictory_evidence',
                        kind='deterministic_conflict',
                        summary=str(cf.get('summary') or cf_fid),
                        quote=op_quote,
                        paragraph_id=op_pid if op_pid in para_by_id else pid,
                        source_locator=cf.get('opposing_source_locator') or loc,
                        provenance='deterministic_fact',
                        finding_id=cf_fid or None,
                    ))
            elif cf_status == 'unverified':
                # Unverified conflicts are NOT confirmed counterevidence!
                unverified_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('UNV'),
                    bucket='unverified_evidence',
                    kind='unverified_conflict_candidate',
                    summary=f"待核实数值差异：{cf.get('summary') or cf_fid}（需确认两处是否指同一子指标/子集）",
                    quote=op_quote,
                    paragraph_id=op_pid if op_pid in para_by_id else pid,
                    source_locator=cf.get('opposing_source_locator') or loc,
                    provenance='deterministic_fact',
                    finding_id=cf_fid or None,
                ))

        for f in rel_findings:
            fid = str(f['id'])
            fst = str(f.get('status') or '')
            if fst == 'confirmed':
                if not any(item['finding_id'] == fid for item in contra_ev):
                    ev_summary = '; '.join(
                        f"{e.get('label')}: {e.get('value')}"
                        for e in _as_list(f.get('evidence'))[:3]
                        if isinstance(e, dict)
                    )
                    contra_ev.append(_make_evidence_item(
                        evidence_id=next_ev_id('CNT'),
                        bucket='contradictory_evidence',
                        kind=f"track_a_{f.get('role') or 'rule'}",
                        summary=str(f.get('title') or fid),
                        quote=ev_summary or str(f.get('detail') or ''),
                        paragraph_id=pid,
                        source_locator=loc,
                        provenance='deterministic_fact',
                        finding_id=fid,
                    ))
            elif fst in ('resolved', 'clear'):
                direct_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('DIR'),
                    bucket='direct_evidence',
                    kind='deterministic_rule_verified',
                    summary=f"确定性规则核验通过：{f.get('title') or fid}",
                    quote=str(f.get('resolution') or f.get('detail') or ''),
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='deterministic_fact',
                    finding_id=fid,
                ))
            elif fst == 'unverified':
                missing_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('MIS'),
                    bucket='missing_evidence',
                    kind=f"track_a_unverified_{f.get('role') or 'rule'}",
                    summary=str(f.get('title') or fid),
                    quote=str(f.get('detail') or ''),
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='deterministic_fact',
                    finding_id=fid,
                ))

        # --- 2. Direct Evidence (corroborated ledger / computed facts) ---
        corroborated_table_pids: set[str] = set()
        for sa in _as_list(row.get('supporting_anchors')):
            if not isinstance(sa, dict):
                continue
            sa_kind = str(sa.get('kind') or '')
            sa_label = str(sa.get('label') or '')
            sa_pid = sa.get('paragraph_id')
            # Real cross-source corroborator from claim_ledger (table or records matching prose)
            if sa_kind in ('table', 'records') and (sa_pid != pid or sa_label.startswith('一致数值对照')):
                if isinstance(sa_pid, str):
                    corroborated_table_pids.add(sa_pid)
                direct_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('DIR'),
                    bucket='direct_evidence',
                    kind=f'ledger_corroboration_{sa_kind}',
                    summary=sa_label or f'与 {sa_pid} 逐字数值一致对照',
                    quote=str(sa.get('quote') or ''),
                    paragraph_id=sa_pid if isinstance(sa_pid, str) and sa_pid in para_by_id else None,
                    source_locator=sa.get('source_locator'),
                    provenance='deterministic_fact',
                ))

        # Computed facts direct support (ONLY when verified compatible/clear!)
        acc_cmp = facts_by_id.get('accuracy.reported_comparison')
        if (
            acc_cmp
            and acc_cmp.get('status') == 'clear'
            and ctype == 'quantitative'
            and any(k in ctext.lower() for k in ('accuracy', 'acc', '准确率', '正确率'))
        ):
            acc_fact = facts_by_id.get('accuracy', {})
            direct_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('DIR'),
                bucket='direct_evidence',
                kind='computed_fact_accuracy',
                summary=f"逐行实验记录复算一致：{acc_fact.get('exact_fraction')} ({acc_cmp.get('actual_percent')}%) 与报告值一致",
                quote=f"correct={acc_fact.get('correct_count')}/{acc_fact.get('total_count')}, reported={acc_cmp.get('reported_percent')}%",
                paragraph_id=None,
                source_locator={'paragraph_id': 'experiment.test_rows', 'source_path': 'experiment.test_rows', 'label': 'experiment.test_rows'},
                provenance='deterministic_fact',
            ))

        split_fact = facts_by_id.get('split.overlap')
        if (
            split_fact
            and split_fact.get('status') == 'clear'
            and (ctype == 'methodological' or any(k in ctext.lower() for k in ('disjoint', 'non-overlapping', '互不重叠', '交集为空', '训练集', '测试集')))
        ):
            direct_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('DIR'),
                bucket='direct_evidence',
                kind='computed_fact_split',
                summary=f"训练/测试 ID 精确交集为 0（train={split_fact.get('train_count')}, test={split_fact.get('test_count')}）",
                quote=f"overlap_count=0 (train={split_fact.get('train_count')}, test={split_fact.get('test_count')})",
                paragraph_id=None,
                source_locator={'paragraph_id': 'experiment.train_ids', 'source_path': 'experiment.train_ids', 'label': 'experiment.train_ids'},
                provenance='deterministic_fact',
            ))

        # --- 3. Indirect Evidence (strict contextual cues: explicit table/fig ref in paragraph, author excerpt, same-paragraph repro detail) ---
        for tbl in tables_referencing_pid.get(pid, []):
            if tbl['paragraph_id'] in corroborated_table_pids:
                continue
            indirect_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('IND'),
                bucket='indirect_evidence',
                kind='cross_referenced_table',
                summary=f"本段显式交叉引用已定义表格 {tbl['id']}（{tbl['paragraph_id']}），但尚未形成单元格级逐字复算",
                quote=tbl.get('caption') or '',
                paragraph_id=tbl['paragraph_id'],
                source_locator=tbl['source_locator'],
                provenance='deterministic_fact',
            ))
        for fig in figs_referencing_pid.get(pid, []):
            indirect_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('IND'),
                bucket='indirect_evidence',
                kind='cross_referenced_figure',
                summary=f"本段显式交叉引用已定义图示 {fig['id']}（{fig['paragraph_id']}）",
                quote=fig.get('caption') or '',
                paragraph_id=fig['paragraph_id'],
                source_locator=fig['source_locator'],
                provenance='deterministic_fact',
            ))
        for ref in linked_refs:
            if ref.get('excerpt'):
                indirect_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('IND'),
                    bucket='indirect_evidence',
                    kind='author_supplied_excerpt',
                    summary=f"作者为引文 {ref['id']} 提供了局部摘录（尚未核验原文全文真实性）",
                    quote=str(ref.get('excerpt') or ''),
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='heuristic_extraction',
                    reference_id=str(ref['id']),
                ))
        if ctype == 'methodological':
            for rm in repro_by_pid.get(pid, [])[:2]:
                indirect_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('IND'),
                    bucket='indirect_evidence',
                    kind='reproducibility_cue',
                    summary=f"本段检出可复现性要素「{rm['label']}」描述线索（未做外部数据验证）",
                    quote=rm.get('excerpt') or rm.get('matched_text') or '',
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='heuristic_extraction',
                ))

        # --- 4. Missing Evidence (explicit gaps) ---
        for dang in dangling_by_pid.get(pid, []):
            missing_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('MIS'),
                bucket='missing_evidence',
                kind='dangling_figure_or_table_ref',
                summary=f"段落引用了未在稿件中定义的 {dang['id']}（悬空引用）",
                quote=dang.get('reason') or '',
                paragraph_id=pid,
                source_locator=loc,
                provenance='deterministic_fact',
            ))

        if ctype == 'quantitative':
            if not test_rows and not direct_ev:
                missing_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('MIS'),
                    bucket='missing_evidence',
                    kind='missing_experiment_records',
                    summary='未提供逐行实验预测记录（experiment.test_rows 为空），无法对该数值主张执行确定性逐行复算。',
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='deterministic_fact',
                ))
            if _PERCENT_RE.search(ctext) and not _DENOM_CUE_RE.search(para_text) and not direct_ev:
                missing_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('MIS'),
                    bucket='missing_evidence',
                    kind='missing_denominator_or_baseline',
                    summary='主张包含百分比/指标数值，但所在段落未检出明确分母/样本量或直接对照表格。',
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='heuristic_extraction',
                ))

        if ctype == 'scope' and (claim_scope == 'global' or len(sites) <= 1):
            if not any(item.get('finding_id') == 'scope.generalization' for item in missing_ev + contra_ev):
                missing_ev.append(_make_evidence_item(
                    evidence_id=next_ev_id('MIS'),
                    bucket='missing_evidence',
                    kind='missing_external_validation',
                    summary='外推/普遍适用类主张缺少多站点或外部独立验证证据。',
                    paragraph_id=pid,
                    source_locator=loc,
                    provenance='deterministic_fact',
                ))

        for ref in linked_refs:
            rid = str(ref['id'])
            if not ref.get('excerpt') or str(ref.get('access') or 'metadata-only') == 'metadata-only':
                if not any(item.get('finding_id') == f'references.{rid}' for item in missing_ev):
                    missing_ev.append(_make_evidence_item(
                        evidence_id=next_ev_id('MIS'),
                        bucket='missing_evidence',
                        kind='missing_citation_full_text',
                        summary=f"引文 {rid} 仅有元数据或未核验全文，缺少可验证原文页码与支持关系证据。",
                        quote=str(ref.get('title') or ''),
                        paragraph_id=pid,
                        source_locator=loc,
                        provenance='deterministic_fact',
                        reference_id=rid,
                    ))

        # --- 5. Unverified Evidence (heuristic cues, uncorroborated mentions, unverified citations, model candidates) ---
        if prov_tag == 'heuristic_extraction':
            unverified_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('UNV'),
                bucket='unverified_evidence',
                kind='heuristic_claim_extraction',
                summary='该主张由本地正则/模式启发式摘取，仅作作者自查定位，尚未经确定性记录证实。',
                quote=ctext,
                paragraph_id=pid,
                source_locator=loc,
                provenance='heuristic_extraction',
            ))
        elif not direct_ev and not contra_ev and ledger_by_pid.get(pid):
            unverified_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('UNV'),
                bucket='unverified_evidence',
                kind='uncorroborated_ledger_mention',
                summary='主张账本在正文读取到带类型数值，但稿件表格与实验记录中无匹配项可供双向印证。',
                quote=ctext,
                paragraph_id=pid,
                source_locator=loc,
                provenance='deterministic_fact',
            ))

        for ref in linked_refs:
            rid = str(ref['id'])
            unverified_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('UNV'),
                bucket='unverified_evidence',
                kind='unverified_citation_metadata',
                summary=f"引文 {rid}（DOI: {ref.get('doi') or '未提供'}）尚未完成全文支持关系核验。",
                quote=str(ref.get('title') or ''),
                paragraph_id=pid,
                source_locator=loc,
                provenance='deterministic_fact',
                reference_id=rid,
            ))

        # Model candidates (if any passed via review['semantic']) stay strictly in unverified_evidence!
        pid_model_cands = model_cands_by_pid.get(pid, [])
        for mc in pid_model_cands:
            unverified_ev.append(_make_evidence_item(
                evidence_id=next_ev_id('UNV'),
                bucket='unverified_evidence',
                kind='model_candidate_unverified',
                summary=f"模型辅助候选意见（非确定性事实，须人工复核）：{mc.get('title') or mc.get('id')}",
                quote=str(mc.get('quote') or ''),
                paragraph_id=pid,
                source_locator=loc,
                provenance='model_inference',
            ))

        # --- Verification method, model involvement, rule status, human confirmation ---
        has_det_basis = prov_tag == 'deterministic_fact' or bool(rel_findings) or bool(direct_ev) or bool(contra_ev)
        if prov_tag == 'deterministic_fact' and not any(x['provenance'] == 'heuristic_extraction' for x in direct_ev + indirect_ev):
            verification_method = 'deterministic_rule'
        elif prov_tag == 'heuristic_extraction' and not rel_findings and not direct_ev and not contra_ev:
            verification_method = 'heuristic_scan'
        else:
            verification_method = 'hybrid'

        model_involvement = 'model_candidate_unverified' if pid_model_cands else 'none_offline'

        if any(f.get('status') == 'confirmed' for f in rel_findings) or contra_ev:
            rule_status = 'conflict_confirmed'
        elif any(f.get('status') == 'unverified' for f in rel_findings):
            rule_status = 'unverified_gap'
        elif (rel_findings and all(f.get('status') in ('resolved', 'clear') for f in rel_findings)) or direct_ev:
            rule_status = 'verified_clear'
        else:
            rule_status = 'not_rule_covered'

        # Human confirmation status: NEVER auto-close findings!
        has_open_finding = any(f.get('status') in ('confirmed', 'unverified') for f in rel_findings)
        author_confirmed = False
        if not has_open_finding:
            for key in [cid] + rel_fids:
                for tev in triage_by_target.get(key, []):
                    if str(tev.get('action') or '').lower() in ('accept', 'confirmed', 'confirm', 'verified'):
                        author_confirmed = True
                        break

        if direct_ev and not contra_ev and not has_open_finding and not missing_ev:
            human_confirmation_status = 'resolved_by_rule'
        elif author_confirmed:
            human_confirmation_status = 'confirmed_by_author'
        else:
            human_confirmation_status = 'pending_author'

        # --- Transparent, Explainable Credibility (NO opaque numeric score!) ---
        has_direct = len(direct_ev) > 0
        has_indirect = len(indirect_ev) > 0
        has_counter = len(contra_ev) > 0
        has_unverified_finding = any(f.get('status') == 'unverified' for f in rel_findings)
        citation_error = bool(dangling_by_pid.get(pid)) or (
            ctype == 'citation' and (not linked_refs or any(not c['verified_full_text'] for c in citations_out))
        ) or any(f.get('role') == 'references' for f in rel_findings)

        scope_terms = _extract_scope_terms(ctext)
        context_bias_warning = bool(
            ctype == 'scope'
            or (claim_scope == 'global' and len(sites) <= 1)
            or bool({'all', 'universal', 'large', 'small', 'only_limited'} & set(scope_terms.keys()))
            or (prov_tag == 'heuristic_extraction' and not has_direct)
        )

        if has_direct:
            source_reliability = 'deterministic_records_or_table'
        elif has_indirect and (tables_referencing_pid.get(pid) or figs_referencing_pid.get(pid)):
            source_reliability = 'verbatim_manuscript_with_table_ref'
        elif linked_refs:
            source_reliability = 'metadata_only_or_excerpt'
        else:
            source_reliability = 'unverified_prose_only'

        if has_counter:
            cred_level = 'contradicted'
        elif has_direct and not has_unverified_finding:
            cred_level = 'verified_deterministic'
        elif has_indirect and not has_unverified_finding and not (ctype == 'citation' and all(not c['verified_full_text'] for c in citations_out)):
            cred_level = 'partially_supported'
        else:
            cred_level = 'insufficient_evidence'

        verdict_label = CREDIBILITY_VERDICT_LABELS[cred_level]
        requires_human = cred_level != 'verified_deterministic' or bool(missing_ev) or bool(unverified_ev) or has_counter

        if cred_level == 'contradicted':
            explanation = (
                f'轨道 A 确定性规则已检出 {len(contra_ev)} 条直接反证/数值冲突，'
                f'必须回到逐字原文与表格/实验记录逐项核对，系统不自动关闭工单。'
            )
        elif cred_level == 'verified_deterministic':
            explanation = (
                f'已由 {len(direct_ev)} 条确定性直接证据（表格逐字对照或逐行复算事实）核验一致，'
                f'且未检出确定性反证；注意规则一致仅说明已提交记录自洽，不证明原始数据真实性。'
            )
        elif cred_level == 'partially_supported':
            explanation = (
                f'当前存在 {len(indirect_ev)} 条间接上下文线索（如正文显式图表引用或方法描述），'
                f'但缺少单元格级或逐行记录的直接确定性核验，仍须作者人工核对确认。'
            )
        else:
            explanation = (
                f'当前直接证据为 0 条'
                f'（缺失证据 {len(missing_ev)} 条，未核实线索 {len(unverified_ev)} 条）。'
                f'未检出反证不等于证据充分，未触发规则不等于核验通过，故判定为「{INSUFFICIENT_VERDICT_LABEL}」，须作者补证或人工确认。'
            )

        factors_list = [
            {
                'key': 'has_direct_verbatim_basis',
                'label': '直接逐字/复算证据支撑',
                'value': has_direct,
                'reason': f'检出 {len(direct_ev)} 条直接确定性证据。' if has_direct else '未检出可直接复算或逐字印证的支撑记录。',
            },
            {
                'key': 'deterministic_rule_checked',
                'label': '确定性规则核查覆盖',
                'value': has_det_basis,
                'reason': '已纳入轨道 A 规则或主张账本确定性核查。' if has_det_basis else '仅由结构启发式扫描摘取，未触发规则核查（未触发≠通过）。',
            },
            {
                'key': 'source_reliability',
                'label': '证据来源可靠性层级',
                'value': source_reliability,
                'reason': {
                    'deterministic_records_or_table': '来源于结构化实验逐行记录或表格逐字对照。',
                    'verbatim_manuscript_with_table_ref': '来源于正文逐字片段及显式图表引用，缺少逐行复算。',
                    'metadata_only_or_excerpt': '仅含引文元数据或作者局部摘录，未核验全文。',
                    'unverified_prose_only': '仅有孤立正文叙述，缺少独立表格或实验记录佐证。',
                }[source_reliability],
            },
            {
                'key': 'context_bias_warning',
                'label': '语境限定与外推偏倚警示',
                'value': context_bias_warning,
                'reason': '含范围限定词/外推表述或单源启发式叙述，须防范过度概括或子集混用。' if context_bias_warning else '未检出明显外推或限定词偏倚信号。',
            },
            {
                'key': 'has_counterevidence',
                'label': '是否存在确定性反证',
                'value': has_counter,
                'reason': f'检出 {len(contra_ev)} 条确定性反证/冲突。' if has_counter else '当前未检出确定性反证（注意：无反证不等于证据充分）。',
            },
            {
                'key': 'citation_error_detected',
                'label': '引文或图表引用异常',
                'value': citation_error,
                'reason': '存在悬空图表引用或未核验全文的引文缺口。' if citation_error else '本主张所在段落未检出悬空图表或未核验引文报错。',
            },
            {
                'key': 'requires_human_confirmation',
                'label': '是否须作者人工确认',
                'value': requires_human,
                'reason': '存在缺口、冲突或未核实线索，须作者人工确认，系统不自动关闭。' if requires_human else '当前确定性核验一致且无缺口，但科学真实性仍由作者最终负责。',
            },
        ]

        v6_claims.append({
            'claim_id': cid,
            'paragraph_id': pid,
            'source_locator': loc,
            'section_key': sec_key,
            'section_label': sec_label,
            'claim_type': ctype,
            'claim_text': ctext,
            'extracted_values': list(row.get('extracted_values') or []),
            'evidence_status': row['evidence_status'],
            'provenance_tag': prov_tag,
            'related_finding_ids': rel_fids,
            'evidence_buckets': {
                'direct_evidence': direct_ev,
                'indirect_evidence': indirect_ev,
                'contradictory_evidence': contra_ev,
                'missing_evidence': missing_ev,
                'unverified_evidence': unverified_ev,
            },
            'citations': citations_out,
            'verification_method': verification_method,
            'model_involvement': model_involvement,
            'rule_status': rule_status,
            'human_confirmation_status': human_confirmation_status,
            'updated_at': updated_at,
            'invalidated': False,
            'invalidation_ids': [],
            'credibility': {
                'level': cred_level,
                'verdict_label': verdict_label,
                'explanation': explanation,
                'absence_of_counterevidence_is_not_proof': True,
                'has_direct_verbatim_basis': has_direct,
                'deterministic_rule_checked': has_det_basis,
                'source_reliability': source_reliability,
                'context_bias_warning': context_bias_warning,
                'has_counterevidence': has_counter,
                'citation_error_detected': citation_error,
                'requires_human_confirmation': requires_human,
                'factors': factors_list,
            },
        })

    return v6_claims


# ---------------------------------------------------------------------------
# Module 3: 12-Node-Type Interactive Knowledge & Evidence Graph
# ---------------------------------------------------------------------------
def _build_knowledge_graph(
    document: dict[str, Any],
    v5: dict[str, Any],
    v6_claims: list[dict[str, Any]],
    review_obj: dict[str, Any],
    facts_obj: dict[str, Any] | None,
    *,
    revision: dict[str, Any] | None = None,
    rebuttal: Any = None,
    invalidation_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    paragraphs = _paragraphs(document)
    para_by_id = {p['id']: p for p in paragraphs}
    para_sections = v5['paragraph_sections']
    locators = {p['id']: _extract_source_locator(p) for p in paragraphs}

    nodes: list[dict[str, Any]] = []
    node_map: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_keys: set[tuple[str, str, str]] = set()

    def add_node(
        *,
        node_id: str,
        node_type: str,
        label: str,
        summary: str,
        paragraph_id: str | None = None,
        finding_id: str | None = None,
        section_key: str | None = None,
        evidence_gap: bool = False,
        invalidated: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> str:
        assert node_type in GRAPH_NODE_TYPES, f'Unsupported node type: {node_type}'
        if node_id not in node_map:
            node: dict[str, Any] = {
                'id': node_id,
                'type': node_type,
                'label': _truncate(label, 90),
                'summary': _truncate(summary, 240),
                'paragraph_id': paragraph_id,
                'finding_id': finding_id,
                'section_key': section_key,
                'evidence_gap': bool(evidence_gap),
                'invalidated': bool(invalidated),
            }
            if extra:
                node.update(extra)
            node_map[node_id] = node
            nodes.append(node)
        else:
            if evidence_gap:
                node_map[node_id]['evidence_gap'] = True
            if invalidated:
                node_map[node_id]['invalidated'] = True
        return node_id

    def add_edge(
        source: str,
        target: str,
        relation: str,
        provenance: str,
        reason: str,
        trace_evidence: dict[str, Any],
    ) -> None:
        if source == target or source not in node_map or target not in node_map:
            return
        if provenance not in ('deterministic_fact', 'structural_link'):
            provenance = 'structural_link'
        key = (source, target, relation)
        if key in edge_keys:
            return
        edge_keys.add(key)
        edges.append({
            'id': f'KE-{len(edges) + 1:03d}',
            'source': source,
            'target': target,
            'relation': relation,
            'provenance': provenance,
            'reason': reason,
            'trace_evidence': trace_evidence,
        })

    # 1. `claim` nodes
    claims_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    claim_by_id: dict[str, dict[str, Any]] = {}
    for clm in v6_claims:
        cid = clm['claim_id']
        pid = clm['paragraph_id']
        cred = clm['credibility']
        has_gap = cred['level'] in ('insufficient_evidence', 'contradicted') or len(clm['evidence_buckets']['missing_evidence']) > 0
        cnid = add_node(
            node_id=f'claim:{cid}',
            node_type='claim',
            label=f"{cid} · {pid}",
            summary=clm['claim_text'],
            paragraph_id=pid,
            finding_id=clm['related_finding_ids'][0] if clm['related_finding_ids'] else None,
            section_key=clm['section_key'],
            evidence_gap=has_gap,
            extra={
                'claim_id': cid,
                'claim_type': clm['claim_type'],
                'credibility_level': cred['level'],
                'verdict_label': cred['verdict_label'],
                'source_locator': clm['source_locator'],
            },
        )
        claims_by_pid[pid].append(clm)
        claim_by_id[cid] = clm

        # 2. `evidence` nodes from real direct_evidence & indirect_evidence
        for dev in clm['evidence_buckets']['direct_evidence']:
            enid = add_node(
                node_id=f"evidence:{dev['evidence_id']}",
                node_type='evidence',
                label=f"直接证据 · {dev['kind']}",
                summary=dev['summary'],
                paragraph_id=dev['paragraph_id'],
                finding_id=dev['finding_id'],
                section_key=para_sections.get(dev['paragraph_id']) if dev['paragraph_id'] in para_sections else clm['section_key'],
                evidence_gap=False,
                extra={'bucket': 'direct_evidence', 'quote': dev['quote'], 'source_locator': dev['source_locator']},
            )
            add_edge(
                cnid,
                enid,
                'supported_by',
                'deterministic_fact',
                f"主张 {cid} 获得确定性直接证据支撑：{dev['summary']}",
                {'claim_id': cid, 'evidence_id': dev['evidence_id'], 'paragraph_id': dev['paragraph_id'] or pid},
            )

        for iev in clm['evidence_buckets']['indirect_evidence']:
            # Avoid duplicating pure table/figure references that already become table/figure nodes unless excerpt/repro
            if iev['kind'] in ('cross_referenced_table', 'cross_referenced_figure'):
                continue
            enid = add_node(
                node_id=f"evidence:{iev['evidence_id']}",
                node_type='evidence',
                label=f"间接线索 · {iev['kind']}",
                summary=iev['summary'],
                paragraph_id=iev['paragraph_id'],
                finding_id=iev['finding_id'],
                section_key=para_sections.get(iev['paragraph_id']) if iev['paragraph_id'] in para_sections else clm['section_key'],
                evidence_gap=True,
                extra={'bucket': 'indirect_evidence', 'quote': iev['quote'], 'source_locator': iev['source_locator']},
            )
            add_edge(
                cnid,
                enid,
                'indirectly_cued_by',
                'structural_link',
                f"主张 {cid} 存在间接线索：{iev['summary']}",
                {'claim_id': cid, 'evidence_id': iev['evidence_id'], 'paragraph_id': iev['paragraph_id'] or pid},
            )

        # 3. `counter_evidence` nodes from real contradictory_evidence
        for cev in clm['evidence_buckets']['contradictory_evidence']:
            ce_nid = add_node(
                node_id=f"counter_evidence:{cev['evidence_id']}",
                node_type='counter_evidence',
                label=f"反证冲突 · {cev['finding_id'] or pid}",
                summary=f"{cev['summary']}{(' — ' + cev['quote']) if cev['quote'] else ''}",
                paragraph_id=cev['paragraph_id'],
                finding_id=cev['finding_id'],
                section_key=para_sections.get(cev['paragraph_id']) if cev['paragraph_id'] in para_sections else clm['section_key'],
                evidence_gap=True,
                extra={'quote': cev['quote'], 'source_locator': cev['source_locator']},
            )
            add_edge(
                cnid,
                ce_nid,
                'contradicted_by',
                'deterministic_fact',
                f"主张 {cid} 检出确定性反证：{cev['summary']}",
                {'claim_id': cid, 'evidence_id': cev['evidence_id'], 'finding_id': cev['finding_id'], 'paragraph_id': cev['paragraph_id'] or pid},
            )

    # 4. `table` nodes & `figure` nodes (from real V5 figure_table_audit)
    fta = v5['figure_table_audit']
    table_node_by_pid: dict[str, str] = {}
    for tbl in fta['defined_tables']:
        tpid = tbl['paragraph_id']
        tnid = add_node(
            node_id=f'table:{tpid}',
            node_type='table',
            label=f"{tbl['id']} ({tpid})",
            summary=tbl['caption'] or tbl['id'],
            paragraph_id=tpid,
            section_key=tbl['section'],
            evidence_gap=not tbl['referenced'],
            extra={'table_id': tbl['id'], 'referenced': tbl['referenced'], 'source_locator': tbl['source_locator']},
        )
        table_node_by_pid[tpid] = tnid
        for citing_pid in tbl.get('referenced_by_paragraph_ids', []):
            for clm in claims_by_pid.get(citing_pid, []):
                add_edge(
                    f"claim:{clm['claim_id']}",
                    tnid,
                    'references_table',
                    'structural_link',
                    f"主张 {clm['claim_id']}（{citing_pid}）显式引用 {tbl['id']}",
                    {'claim_id': clm['claim_id'], 'citing_paragraph_id': citing_pid, 'table_paragraph_id': tpid, 'table_id': tbl['id']},
                )
        for clm in claims_by_pid.get(tpid, []):
            add_edge(
                f"claim:{clm['claim_id']}",
                tnid,
                'shared_paragraph',
                'deterministic_fact',
                f"主张 {clm['claim_id']} 直接提取自 {tbl['id']}（{tpid}）",
                {'claim_id': clm['claim_id'], 'paragraph_id': tpid, 'table_id': tbl['id']},
            )

    # Also carry over V5 traceable shared_metric edges between claims and tables
    for e in v5['impact_network']['edges']:
        if e['edge_type'] == 'shared_metric':
            if e['source'] in node_map and e['target'] in node_map:
                add_edge(
                    e['source'],
                    e['target'],
                    'shared_metric',
                    'deterministic_fact',
                    e['reason'],
                    e['trace_evidence'],
                )

    for fig in fta['defined_figures']:
        fpid = fig['paragraph_id']
        fnid = add_node(
            node_id=f'figure:{fpid}',
            node_type='figure',
            label=f"{fig['id']} ({fpid})",
            summary=fig['caption'] or fig['id'],
            paragraph_id=fpid,
            section_key=fig['section'],
            evidence_gap=not fig['referenced'],
            extra={'figure_id': fig['id'], 'referenced': fig['referenced'], 'source_locator': fig['source_locator']},
        )
        for citing_pid in fig.get('referenced_by_paragraph_ids', []):
            for clm in claims_by_pid.get(citing_pid, []):
                add_edge(
                    f"claim:{clm['claim_id']}",
                    fnid,
                    'references_figure',
                    'structural_link',
                    f"主张 {clm['claim_id']}（{citing_pid}）显式引用 {fig['id']}",
                    {'claim_id': clm['claim_id'], 'citing_paragraph_id': citing_pid, 'figure_paragraph_id': fpid, 'figure_id': fig['id']},
                )

    for dang in fta['dangling_references']:
        ntype = 'table' if dang['kind'] == 'table' else 'figure'
        dnid = add_node(
            node_id=f"{ntype}:dangling:{dang['id']}",
            node_type=ntype,
            label=f"{dang['id']}（未定义/悬空）",
            summary=dang['reason'],
            paragraph_id=dang['paragraph_ids'][0] if dang.get('paragraph_ids') else None,
            section_key=para_sections.get(dang['paragraph_ids'][0]) if dang.get('paragraph_ids') else None,
            evidence_gap=True,
            extra={'dangling': True},
        )
        for rpid in dang.get('paragraph_ids', []):
            for clm in claims_by_pid.get(rpid, []):
                add_edge(
                    f"claim:{clm['claim_id']}",
                    dnid,
                    'references_table' if ntype == 'table' else 'references_figure',
                    'deterministic_fact',
                    dang['reason'],
                    {'claim_id': clm['claim_id'], 'citing_paragraph_id': rpid, 'dangling_id': dang['id']},
                )

    # 5. `citation` nodes (strictly from real document['references'])
    ref_node_by_id: dict[str, str] = {}
    for ref in _as_list(document.get('references')):
        if not isinstance(ref, dict) or not ref.get('id'):
            continue
        rid = str(ref['id'])
        rpid = ref.get('paragraph_id') if isinstance(ref.get('paragraph_id'), str) else None
        cnid = add_node(
            node_id=f'citation:{rid}',
            node_type='citation',
            label=f"引文 {rid}" + (f" ({ref.get('year')})" if ref.get('year') else ''),
            summary=f"{ref.get('title') or rid} · DOI={ref.get('doi') or '未提供'}（未核验全文）",
            paragraph_id=rpid if rpid in para_by_id else None,
            finding_id=f'references.{rid}',
            section_key=para_sections.get(rpid) if rpid in para_sections else 'references',
            evidence_gap=True,  # Metadata-only / unverified full text is always an evidence gap
            extra={'reference_id': rid, 'doi': ref.get('doi') or '', 'access': ref.get('access') or 'metadata-only'},
        )
        ref_node_by_id[rid] = cnid
        if rpid and rpid in claims_by_pid:
            for clm in claims_by_pid[rpid]:
                add_edge(
                    f"claim:{clm['claim_id']}",
                    cnid,
                    'cites',
                    'deterministic_fact',
                    f"主张 {clm['claim_id']}（{rpid}）引用参考文献 {rid}",
                    {'claim_id': clm['claim_id'], 'paragraph_id': rpid, 'reference_id': rid},
                )

    # 6. `method` nodes (strictly from real methodological claims or detected reproducibility facets)
    method_facets = {'dataset_named', 'data_split_stated', 'baselines_compared', 'hyperparameters_or_seed', 'compute_environment'}
    method_node_ids: list[tuple[str, str]] = []  # (node_id, paragraph_id)
    for facet in _as_list(v5['reproducibility_profile'].get('facets')):
        if not isinstance(facet, dict) or facet.get('key') not in method_facets or facet.get('status') != 'detected':
            continue
        matches = _as_list(facet.get('matches'))
        if not matches:
            continue
        first_m = matches[0]
        mpid = first_m.get('paragraph_id')
        if not isinstance(mpid, str) or mpid not in para_by_id:
            continue
        mnid = add_node(
            node_id=f"method:{facet['key']}",
            node_type='method',
            label=f"方法要素 · {facet['label']}",
            summary=first_m.get('excerpt') or facet.get('note') or facet['label'],
            paragraph_id=mpid,
            section_key=first_m.get('section') or para_sections.get(mpid),
            evidence_gap=False,
            extra={'facet_key': facet['key'], 'matched_paragraph_ids': facet.get('matched_paragraph_ids', []), 'source_locator': first_m.get('source_locator')},
        )
        method_node_ids.append((mnid, mpid))
        for m in matches:
            p_m = m.get('paragraph_id')
            for clm in claims_by_pid.get(p_m, []):
                add_edge(
                    f"claim:{clm['claim_id']}",
                    mnid,
                    'derived_from_method',
                    'structural_link',
                    f"主张 {clm['claim_id']} 所在段落 {p_m} 包含方法要素「{facet['label']}」",
                    {'claim_id': clm['claim_id'], 'paragraph_id': p_m, 'facet_key': facet['key']},
                )

    for clm in v6_claims:
        if clm['claim_type'] == 'methodological':
            mpid = clm['paragraph_id']
            mnid = add_node(
                node_id=f'method:{mpid}',
                node_type='method',
                label=f"方法设定 · {mpid}",
                summary=clm['claim_text'],
                paragraph_id=mpid,
                section_key=clm['section_key'],
                evidence_gap=clm['credibility']['level'] in ('insufficient_evidence', 'contradicted'),
                extra={'source_locator': clm['source_locator']},
            )
            add_edge(
                f"claim:{clm['claim_id']}",
                mnid,
                'derived_from_method',
                'structural_link',
                f"方法主张 {clm['claim_id']} 锚定于 {mpid}",
                {'claim_id': clm['claim_id'], 'paragraph_id': mpid},
            )

    # 7. `result` nodes (strictly from real computed_facts with test_rows or quantitative results-section claims)
    if isinstance(facts_obj, dict) and _as_list((document.get('experiment') or {}).get('test_rows')):
        acc_f = next((f for f in _as_list(facts_obj.get('facts')) if isinstance(f, dict) and f.get('id') == 'accuracy'), None)
        acc_cmp = next((f for f in _as_list(facts_obj.get('facts')) if isinstance(f, dict) and f.get('id') == 'accuracy.reported_comparison'), None)
        if acc_f:
            rnid = add_node(
                node_id='result:computed:accuracy',
                node_type='result',
                label=f"逐行复算结果 · {acc_f.get('exact_fraction')}",
                summary=f"基于 {acc_f.get('total_count')} 条测试样本逐行复算：准确率 {acc_f.get('exact_fraction')}（{acc_f.get('percent')}%）",
                paragraph_id=None,
                finding_id='statistics.accuracy' if acc_cmp and acc_cmp.get('status') != 'clear' else None,
                section_key='results',
                evidence_gap=bool(acc_cmp and acc_cmp.get('status') != 'clear'),
                extra={'exact_fraction': acc_f.get('exact_fraction'), 'total_count': acc_f.get('total_count')},
            )
            for clm in v6_claims:
                if clm['claim_type'] == 'quantitative' and (
                    'statistics.accuracy' in clm['related_finding_ids']
                    or any(d['kind'] == 'computed_fact_accuracy' for d in clm['evidence_buckets']['direct_evidence'])
                ):
                    add_edge(
                        f"claim:{clm['claim_id']}",
                        rnid,
                        'reports_result',
                        'deterministic_fact',
                        f"数值主张 {clm['claim_id']} 对应逐行实验复算结果 {acc_f.get('exact_fraction')}",
                        {'claim_id': clm['claim_id'], 'fact_id': 'accuracy'},
                    )

    for clm in v6_claims:
        if clm['section_key'] == 'results' and clm['claim_type'] == 'quantitative':
            rpid = clm['paragraph_id']
            rnid = add_node(
                node_id=f'result:{rpid}',
                node_type='result',
                label=f"实验结果 · {rpid}",
                summary=clm['claim_text'],
                paragraph_id=rpid,
                finding_id=clm['related_finding_ids'][0] if clm['related_finding_ids'] else None,
                section_key='results',
                evidence_gap=clm['credibility']['level'] in ('insufficient_evidence', 'contradicted'),
                extra={'source_locator': clm['source_locator']},
            )
            add_edge(
                f"claim:{clm['claim_id']}",
                rnid,
                'reports_result',
                'structural_link',
                f"结果章节主张 {clm['claim_id']} 报告实验结果（{rpid}）",
                {'claim_id': clm['claim_id'], 'paragraph_id': rpid, 'section_key': 'results'},
            )

    # 8. `conclusion` nodes (strictly from real discussion/limitations/scope claims)
    for clm in v6_claims:
        if clm['section_key'] in ('discussion', 'limitations') or clm['claim_type'] == 'scope':
            cpid = clm['paragraph_id']
            conc_nid = add_node(
                node_id=f'conclusion:{cpid}',
                node_type='conclusion',
                label=f"结论/边界 · {clm['section_label']} ({cpid})",
                summary=clm['claim_text'],
                paragraph_id=cpid,
                finding_id=clm['related_finding_ids'][0] if clm['related_finding_ids'] else None,
                section_key=clm['section_key'],
                evidence_gap=clm['credibility']['level'] in ('insufficient_evidence', 'contradicted'),
                extra={'source_locator': clm['source_locator']},
            )
            add_edge(
                f"claim:{clm['claim_id']}",
                conc_nid,
                'supports_conclusion',
                'structural_link',
                f"主张 {clm['claim_id']} 归属结论/范围边界陈述（{cpid}）",
                {'claim_id': clm['claim_id'], 'paragraph_id': cpid, 'section_key': clm['section_key']},
            )

    # 9. `issue` nodes (strictly from real Track A findings)
    issue_node_by_fid: dict[str, str] = {}
    for finding in _as_list(review_obj.get('findings')):
        if not isinstance(finding, dict) or not finding.get('id'):
            continue
        fid = str(finding['id'])
        fst = str(finding.get('status') or 'unverified')
        first_pid = next(
            (rule_paragraph_id(a) for a in _as_list(finding.get('anchors')) if isinstance(a, dict) and rule_paragraph_id(a) in para_by_id),
            None,
        )
        inid = add_node(
            node_id=f'issue:{fid}',
            node_type='issue',
            label=str(finding.get('title') or fid),
            summary=str(finding.get('detail') or finding.get('title') or fid),
            paragraph_id=first_pid,
            finding_id=fid,
            section_key=para_sections.get(first_pid) if first_pid in para_sections else None,
            evidence_gap=fst in ('confirmed', 'unverified'),
            extra={'severity': str(finding.get('severity') or 'medium'), 'status': fst, 'role': str(finding.get('role') or '')},
        )
        issue_node_by_fid[fid] = inid

        # Link issue -> anchored tables / claims / citations / computed result strictly from real anchors
        for anc in _as_list(finding.get('anchors')):
            if not isinstance(anc, dict):
                continue
            apid = rule_paragraph_id(anc)
            if apid and apid in table_node_by_pid:
                add_edge(
                    inid,
                    table_node_by_pid[apid],
                    'anchored_by_issue',
                    'deterministic_fact',
                    f"规则工单 {fid} 直接锚定表格 {apid}",
                    {'finding_id': fid, 'paragraph_id': apid},
                )
            if anc.get('kind') == 'reference' and str(anc.get('ref') or '') in ref_node_by_id:
                rid = str(anc['ref'])
                add_edge(
                    inid,
                    ref_node_by_id[rid],
                    'anchored_by_issue',
                    'deterministic_fact',
                    f"引文工单 {fid} 锚定参考文献 {rid}",
                    {'finding_id': fid, 'reference_id': rid},
                )
        for clm in v6_claims:
            if fid in clm['related_finding_ids']:
                add_edge(
                    inid,
                    f"claim:{clm['claim_id']}",
                    'anchored_by_issue',
                    'deterministic_fact',
                    f"规则工单 {fid} 关联主张 {clm['claim_id']}（{clm['paragraph_id']}）",
                    {'finding_id': fid, 'claim_id': clm['claim_id'], 'paragraph_id': clm['paragraph_id']},
                )
        if fid == 'statistics.accuracy' and 'result:computed:accuracy' in node_map:
            add_edge(
                inid,
                'result:computed:accuracy',
                'anchored_by_issue',
                'deterministic_fact',
                f'工单 {fid} 锚定逐行复算结果',
                {'finding_id': fid, 'fact_id': 'accuracy'},
            )

    # 10. `reviewer_comment` nodes (ONLY from real rebuttal / reviewer_comments / semantic findings)
    reb_entries = _normalize_rebuttal_entries(rebuttal)
    reb_node_by_idx: dict[int, str] = {}
    for entry in reb_entries:
        idx = entry['index']
        rid = entry['id']
        rpid = next((p for p in entry['paragraph_ids'] if p in para_by_id), None)
        rfid = entry['finding_id'] if entry['finding_id'] in issue_node_by_fid else None
        rc_nid = add_node(
            node_id=f'reviewer_comment:{rid}',
            node_type='reviewer_comment',
            label=f"回复/审稿意见 · {rid}",
            summary=entry['reviewer_comment'] or entry['text'],
            paragraph_id=rpid,
            finding_id=rfid,
            section_key=para_sections.get(rpid) if rpid in para_sections else None,
            evidence_gap=False,
            extra={'rebuttal_index': idx, 'response_excerpt': _truncate(entry['text'], 160)},
        )
        reb_node_by_idx[idx] = rc_nid
        if rfid and rfid in issue_node_by_fid:
            add_edge(
                rc_nid,
                issue_node_by_fid[rfid],
                'addressed_by_comment',
                'structural_link',
                f"回复/审稿意见 {rid} 回应工单 {rfid}",
                {'rebuttal_id': rid, 'finding_id': rfid},
            )
        for p in entry['paragraph_ids']:
            for clm in claims_by_pid.get(p, []):
                add_edge(
                    rc_nid,
                    f"claim:{clm['claim_id']}",
                    'addressed_by_comment',
                    'structural_link',
                    f"回复/审稿意见 {rid} 引用段落 {p} 中的主张 {clm['claim_id']}",
                    {'rebuttal_id': rid, 'claim_id': clm['claim_id'], 'paragraph_id': p},
                )

    for idx_rc, rc in enumerate(_as_list(review_obj.get('reviewer_comments'))):
        if not isinstance(rc, dict):
            continue
        rc_id = str(rc.get('id') or f'RC-{idx_rc + 1}')
        rpid = rc.get('paragraph_id') if isinstance(rc.get('paragraph_id'), str) and rc['paragraph_id'] in para_by_id else None
        rfid = rc.get('finding_id') if isinstance(rc.get('finding_id'), str) else None
        rc_nid = add_node(
            node_id=f'reviewer_comment:{rc_id}',
            node_type='reviewer_comment',
            label=str(rc.get('title') or f'审稿意见 {rc_id}'),
            summary=str(rc.get('text') or rc.get('comment') or rc_id),
            paragraph_id=rpid,
            finding_id=rfid,
            section_key=para_sections.get(rpid) if rpid in para_sections else None,
            evidence_gap=True,
        )
        if rfid and rfid in issue_node_by_fid:
            add_edge(rc_nid, issue_node_by_fid[rfid], 'addressed_by_comment', 'structural_link', f'审稿意见 {rc_id} 关联工单 {rfid}', {'comment_id': rc_id, 'finding_id': rfid})
        if rpid:
            for clm in claims_by_pid.get(rpid, []):
                add_edge(rc_nid, f"claim:{clm['claim_id']}", 'addressed_by_comment', 'structural_link', f'审稿意见 {rc_id} 指向主张 {clm["claim_id"]}', {'comment_id': rc_id, 'claim_id': clm['claim_id'], 'paragraph_id': rpid})

    semantic = _as_dict(review_obj.get('semantic'))
    for cand in _as_list(semantic.get('findings')):
        if not isinstance(cand, dict) or not cand.get('id'):
            continue
        mc_id = str(cand['id'])
        mpid = cand.get('paragraph_id') if isinstance(cand.get('paragraph_id'), str) and cand['paragraph_id'] in para_by_id else None
        rc_nid = add_node(
            node_id=f'reviewer_comment:model:{mc_id}',
            node_type='reviewer_comment',
            label=f"模型审稿候选 · {mc_id}",
            summary=str(cand.get('title') or cand.get('reason') or mc_id),
            paragraph_id=mpid,
            section_key=para_sections.get(mpid) if mpid in para_sections else None,
            evidence_gap=True,
            extra={'model_candidate': True, 'not_deterministic_fact': True},
        )
        if mpid:
            for clm in claims_by_pid.get(mpid, []):
                add_edge(rc_nid, f"claim:{clm['claim_id']}", 'addressed_by_comment', 'structural_link', f'模型审稿候选 {mc_id} 锚定段落 {mpid}', {'candidate_id': mc_id, 'claim_id': clm['claim_id'], 'paragraph_id': mpid})

    # 11. `revision` nodes (ONLY from real invalidation_report, revision report, or review events)
    if isinstance(invalidation_report, dict) and invalidation_report.get('invalidated_items'):
        affected_pids_set = set(invalidation_report.get('affected_paragraph_ids') or [])
        affected_fids_set = set(invalidation_report.get('affected_finding_ids') or [])
        affected_cids_set = set(invalidation_report.get('affected_claim_ids') or [])
        affected_rebs_set = set(invalidation_report.get('affected_rebuttal_indices') or [])

        # Flag affected claims and existing nodes
        for clm in v6_claims:
            clm_invs = [
                item['invalidation_id']
                for item in invalidation_report['invalidated_items']
                if item.get('claim_id') == clm['claim_id']
                or clm['paragraph_id'] in item.get('targeted_recheck_payload', {}).get('paragraph_ids', [])
                or bool(set(clm['related_finding_ids']) & set(item.get('finding_ids', [])))
            ]
            if clm_invs:
                clm['invalidated'] = True
                clm['invalidation_ids'] = list(dict.fromkeys(clm_invs))

        for node in nodes:
            if (
                (node.get('paragraph_id') and node['paragraph_id'] in affected_pids_set)
                or (node.get('finding_id') and node['finding_id'] in affected_fids_set)
                or (node.get('claim_id') and node['claim_id'] in affected_cids_set)
                or (node.get('rebuttal_index') is not None and node['rebuttal_index'] in affected_rebs_set)
            ):
                node['invalidated'] = True

        for item in invalidation_report['invalidated_items']:
            inv_id = item['invalidation_id']
            after_pid = (item.get('after_locator') or {}).get('paragraph_id')
            before_pid = (item.get('before_locator') or {}).get('paragraph_id')
            anchor_pid = after_pid if after_pid in para_by_id else (before_pid if before_pid in para_by_id else None)
            rev_nid = add_node(
                node_id=f'revision:{inv_id}',
                node_type='revision',
                label=f"{inv_id} · {item['invalidation_label']}",
                summary=item['reason'],
                paragraph_id=anchor_pid,
                finding_id=item['finding_ids'][0] if item.get('finding_ids') else None,
                section_key=para_sections.get(anchor_pid) if anchor_pid in para_sections else None,
                evidence_gap=True,
                invalidated=True,
                extra={'invalidation_type': item['invalidation_type'], 'severity': item['severity']},
            )
            # Connect revision node strictly to affected existing nodes
            linked_any = False
            if anchor_pid and anchor_pid in table_node_by_pid:
                add_edge(rev_nid, table_node_by_pid[anchor_pid], 'invalidated_by_revision', 'deterministic_fact', item['reason'], {'invalidation_id': inv_id, 'paragraph_id': anchor_pid})
                linked_any = True
            if anchor_pid:
                for clm in claims_by_pid.get(anchor_pid, []):
                    add_edge(rev_nid, f"claim:{clm['claim_id']}", 'invalidated_by_revision', 'deterministic_fact', item['reason'], {'invalidation_id': inv_id, 'claim_id': clm['claim_id'], 'paragraph_id': anchor_pid})
                    linked_any = True
            for fid in item.get('finding_ids', []):
                if fid in issue_node_by_fid:
                    add_edge(rev_nid, issue_node_by_fid[fid], 'invalidated_by_revision', 'deterministic_fact', item['reason'], {'invalidation_id': inv_id, 'finding_id': fid})
                    linked_any = True
            for ridx in item.get('rebuttal_indices', []):
                if ridx in reb_node_by_idx:
                    add_edge(rev_nid, reb_node_by_idx[ridx], 'invalidated_by_revision', 'deterministic_fact', item['reason'], {'invalidation_id': inv_id, 'rebuttal_index': ridx})
                    linked_any = True
            if not linked_any and item.get('claim_id') and f"claim:{item['claim_id']}" in node_map:
                add_edge(rev_nid, f"claim:{item['claim_id']}", 'invalidated_by_revision', 'deterministic_fact', item['reason'], {'invalidation_id': inv_id, 'claim_id': item['claim_id']})
    elif isinstance(revision, dict):
        if isinstance(revision.get('items'), list) and revision['items']:
            rev_nid = add_node(
                node_id='revision:track-report',
                node_type='revision',
                label=f"修订对照基线 ({len(revision['items'])} 项追踪)",
                summary=f"当前工作区已绑定修订对照基线，共追踪 {len(revision['items'])} 条历史意见。",
                evidence_gap=any(isinstance(x, dict) and x.get('requires_recheck') for x in revision['items']),
            )
            for item in revision['items'][:8]:
                if not isinstance(item, dict):
                    continue
                for ev in _as_list(item.get('evidence')):
                    orig_pid = _as_dict(ev.get('original')).get('paragraph_id') if isinstance(ev, dict) else None
                    if orig_pid and orig_pid in claims_by_pid:
                        for clm in claims_by_pid[orig_pid]:
                            add_edge(rev_nid, f"claim:{clm['claim_id']}", 'invalidated_by_revision', 'structural_link', f"修订基线追踪段落 {orig_pid}", {'paragraph_id': orig_pid, 'claim_id': clm['claim_id']})
        elif isinstance(revision.get('manuscript'), dict):
            add_node(
                node_id='revision:comparison-target',
                node_type='revision',
                label=f"对照修订稿 · {revision['manuscript'].get('title') or '修订稿'}",
                summary='已提供对照修订稿快照用于版本增量比较。',
                evidence_gap=False,
            )

    counts_by_type = {t: 0 for t in GRAPH_NODE_TYPES}
    for n in nodes:
        counts_by_type[n['type']] += 1
    types_present = [t for t in GRAPH_NODE_TYPES if counts_by_type[t] > 0]

    return {
        'node_types': list(GRAPH_NODE_TYPES),
        'nodes': nodes,
        'edges': edges,
        'stats': {
            'node_count': len(nodes),
            'edge_count': len(edges),
            'node_types_present': types_present,
            'counts_by_type': counts_by_type,
            'evidence_gap_count': sum(1 for n in nodes if n['evidence_gap']),
            'invalidated_count': sum(1 for n in nodes if n['invalidated']),
        },
    }


# ---------------------------------------------------------------------------
# Public Entry Points
# ---------------------------------------------------------------------------
def analyze_evidence_intelligence(
    document: dict[str, Any],
    review: dict[str, Any] | None = None,
    *,
    revision: dict[str, Any] | None = None,
    previous_document: dict[str, Any] | None = None,
    previous_review: dict[str, Any] | None = None,
    rebuttal: Any = None,
) -> dict[str, Any]:
    """Run V6 Evidence Intelligence & 12-Node-Type Knowledge Graph analysis.

    Builds directly on V5 ``consistency_network.analyze_consistency_network``.
    Always 0 LLM calls and 0 external network calls; never mutates inputs.
    """
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('证据智能分析需要包含 manuscript 对象的有效文档。')

    updated_at = _now_iso()
    review_obj, ledger_obj, facts_obj = _safe_review_ledger_facts(document, review)
    v5 = analyze_consistency_network(document, review=review_obj, revision=revision)

    v6_claims = _enrich_claims(document, v5, review_obj, ledger_obj, facts_obj, updated_at)

    invalidation_report: dict[str, Any] | None = None
    if isinstance(previous_document, dict) and isinstance(previous_document.get('manuscript'), dict):
        invalidation_report = detect_evidence_invalidation(
            previous_document,
            previous_review,
            document,
            current_review=review_obj,
            rebuttal=rebuttal,
        )

    knowledge_graph = _build_knowledge_graph(
        document,
        v5,
        v6_claims,
        review_obj,
        facts_obj,
        revision=revision,
        rebuttal=rebuttal,
        invalidation_report=invalidation_report,
    )

    level_counts = Counter(c['credibility']['level'] for c in v6_claims)
    pending_author_count = sum(1 for c in v6_claims if c['human_confirmation_status'] == 'pending_author')
    gap_claim_count = sum(
        1 for c in v6_claims
        if c['credibility']['level'] in ('insufficient_evidence', 'contradicted')
        or len(c['evidence_buckets']['missing_evidence']) > 0
    )

    summary = {
        'claim_count': len(v6_claims),
        'verified_deterministic_count': level_counts.get('verified_deterministic', 0),
        'contradicted_count': level_counts.get('contradicted', 0),
        'partially_supported_count': level_counts.get('partially_supported', 0),
        'insufficient_evidence_count': level_counts.get('insufficient_evidence', 0),
        'pending_author_count': pending_author_count,
        'evidence_gap_claim_count': gap_claim_count,
        'graph_node_count': knowledge_graph['stats']['node_count'],
        'graph_edge_count': knowledge_graph['stats']['edge_count'],
        'graph_node_types_present': len(knowledge_graph['stats']['node_types_present']),
        'invalidation_count': (
            invalidation_report['summary']['total_invalidations']
            if isinstance(invalidation_report, dict)
            else 0
        ),
    }

    return {
        'ok': True,
        'schema_version': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'input_hash': v5['input_hash'],
        'manuscript_title': v5['manuscript_title'],
        'updated_at': updated_at,
        'summary': summary,
        'claims': v6_claims,
        'knowledge_graph': knowledge_graph,
        'invalidation_report': invalidation_report,
        'consistency_network_summary': v5['summary'],
        'sections': v5['sections'],
        'figure_table_audit': v5['figure_table_audit'],
        'reproducibility_profile': v5['reproducibility_profile'],
        'honesty_notice': HONESTY_NOTICE,
    }


def run_qasper_invalidation_demo() -> dict[str, Any]:
    """Run deterministic cross-version invalidation on built-in QASPER mutated → repaired pair.

    Executes 0 LLM calls and 0 external network calls. Includes a realistic prior
    rebuttal draft referencing the pre-fix Table 6 value (91.4%) so reviewers can
    inspect value_changed, table_or_figure_changed, locator_broken, and rebuttal_stale
    end-to-end with one click.
    """
    if not QASPER_MUTATED_PATH.is_file():
        raise FileNotFoundError(f'内置 QASPER 初稿文件缺失：{QASPER_MUTATED_PATH}')
    if not QASPER_REPAIRED_PATH.is_file():
        raise FileNotFoundError(f'内置 QASPER 修复稿文件缺失：{QASPER_REPAIRED_PATH}')

    prev_doc = ingest_document('qasper-2105-03011-mutated.zip', QASPER_MUTATED_PATH.read_bytes())['document']
    curr_doc = ingest_document('qasper-2105-03011-repaired.zip', QASPER_REPAIRED_PATH.read_bytes())['document']
    prev_rev = run_review(copy.deepcopy(prev_doc))
    curr_rev = run_review(copy.deepcopy(curr_doc))

    sample_rebuttal = [
        {
            'id': 'REB-QASPER-1',
            'finding_id': 'ledger.table_conflict.accuracy.test.auditprobe',
            'paragraph_ids': ['PG1-T6', 'PG1-P49'],
            'reviewer_comment': 'Table 6 reports 91.4% for AuditProbe while PG1-P49 reports 92.4%.',
            'response': 'We note that Table 6 (PG1-T6) currently lists "AuditProbe (ours) | 91.4" on CIFAR-10 and will verify which figure matches the controlled run.',
            'quoted_text': 'AuditProbe (ours) | 91.4',
            'cited_values': ['91.4'],
        }
    ]

    report = detect_evidence_invalidation(
        prev_doc,
        prev_rev,
        curr_doc,
        current_review=curr_rev,
        rebuttal=sample_rebuttal,
    )
    report['mode'] = 'qasper_demo'
    report['demo_metadata'] = {
        'paper': 'QASPER (arXiv:2105.03011)',
        'previous_fixture': 'mutated.zip',
        'current_fixture': 'repaired.zip',
        'llm_calls': 0,
        'network_calls': 0,
    }
    return report
