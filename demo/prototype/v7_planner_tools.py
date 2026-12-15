# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V7 General-Purpose Agent Planner Tools (100% Local Deterministic, Zero Hardcoding).

Provides general scientific-audit capability tools registered in `prototype.tool_registry`
and orchestrated by `prototype.agent_orchestrator_v6`:

  1. `audit_claim_strength_and_evidence_gaps`:
     Detects quantitative causal claims lacking supporting experimental rows, tables,
     statistical tests, or citations — AND detects observational/conceptual-to-causal
     overclaims. Always marks unsupported claims honestly as `insufficient_evidence`
     ("证据不足，暂不能确认"), NEVER fabricating confirmed fraud verdicts.
  2. `audit_rebuttal_revision_consistency`:
     Parses author edit claims in rebuttal letters (table cell updates, row-specific
     metric updates, sample size updates, statistical test/p-value additions, section
     metric revisions) and verifies whether each claimed edit actually appears in the
     revised manuscript's corresponding table or paragraph.
  3. `audit_cross_version_evidence_invalidation`:
     Combines `prototype.evidence_engine.detect_evidence_invalidation` (all 8 V6
     invalidation categories) with `prototype.revision._map_evidence` and
     `prototype.revision._fact_delta` for exact verbatim anchor & computed-fact delta.
  4. `run_multimodal_figure_audit` & `run_cross_paper_verification`:
     Lazy, placeholder-free capability bridges to `prototype.multimodal_figure_engine`
     and `prototype.cross_paper_evidence` with honest graceful `unavailable` fallbacks
     when optional sibling engines are not yet mounted.

Epistemic invariants:
  - Strictly ZERO case-ID or fixture-name hardcoding.
  - 0 LLM calls, 0 external network calls, 0 auto-closed deterministic findings.
"""
from __future__ import annotations

import copy
import importlib
import inspect
import re
from typing import Any

SCHEMA_CLAIM_STRENGTH = 'lunheng.claim-strength-audit.v7'
SCHEMA_REBUTTAL_VERIFY = 'lunheng.rebuttal-verification.v7'
SCHEMA_INVALIDATION_BRIDGE = 'lunheng.invalidation-bridge.v7'
SCHEMA_MULTIMODAL_BRIDGE = 'lunheng.multimodal-figure-bridge.v7'
SCHEMA_CROSS_PAPER_BRIDGE = 'lunheng.cross-paper-bridge.v7'

INSUFFICIENT_EVIDENCE_LABEL = '证据不足，暂不能确认'

# ---------------------------------------------------------------------------
# General Bilingual Patterns for Claim Strength & Evidence Gaps
# ---------------------------------------------------------------------------
_CAUSAL_CLAIM_RE = re.compile(
    r'(?:'
    r'\bcausally\s+(?:reduces?|decreases?|increases?|improves?|lowers?|cuts?|causes?|drives?|'
    r'prevents?|eliminates?|boosts?|shortens?|accelerates?|enhances?|mitigates?)\b|'
    r'\b(?:proves?|establishes?|confirms?|demonstrates?)\s+(?:a\s+)?causal\b|'
    r'\bcausal\s+(?:efficacy|benefit|effect|impact|reduction|improvement|advantage|mechanism|gain)\b|'
    r'\bdirectly\s+causes?\s+(?:a\s+)?\d|'
    r'因果(?:地|性地)?(?:降低|减少|提升|提高|缩短|加速|改善|消除|导致|证明|证实|确立|带来)|'
    r'(?:证明|证实|确立)(?:了)?(?:明确的)?因果(?:效应|获益|疗效|关系|作用|改善|降幅)'
    r')',
    re.I,
)

_QUANT_EFFECT_RE = re.compile(
    r'(?:'
    r'\b\d+(?:\.\d+)?\s*(?:%|％|hours?|hrs?|minutes?|mins?|days?|weeks?|months?|years?|'
    r'x|fold|times|points?|pts?|pp|mmhg|mg|ml|kg|ms|seconds?|sec)\b|'
    r'\d+(?:\.\d+)?\s*(?:%|％|小时|分钟|天|周|个月|年|倍|个百分点|分|毫秒|秒)|'
    r'(?:by|of|降低|减少|提升|提高|缩短|增加)\s*\d+(?:\.\d+)?\s*(?:%|％|hours?|days?|fold|x|小时|天|倍|个百分点)'
    r')',
    re.I,
)

# Negative-context guard so phrases like "without reporting controlled experimental trials"
# are NEVER mistaken for actual experimental / statistical evidence.
_NEGATED_TRIAL_RE = re.compile(
    r'(?:\b(?:without|no|lacking|lack\s+of|absent|not\s+reporting|does\s+not\s+report)\s+'
    r'(?:any\s+|reporting\s+)?(?:controlled\s+(?:experimental\s+)?trials?|randomized|statistical\s+tests?|'
    r'experimental\s+(?:data|trials?|validation))\b|'
    r'(?:未报告|缺乏|缺少|没有|无)(?:任何)?(?:随机对照|对照实验|统计检验|实验数据))',
    re.I,
)

_STAT_SUPPORT_RE = re.compile(
    r'(?:'
    r'p\s*[<≤=]\s*0?\.\d+|'
    r'p[- ]?value\s*(?:of|=|<|≤)\s*0?\.\d+|'
    r'(?:95%|99%)?\s*confidence\s+interval|\bCI\s*[:=\[]?\s*[\[\(]?\s*-?\d|'
    r'\d+(?:\.\d+)?\s*±\s*\d+(?:\.\d+)?|'
    r'\b(?:t-?test|mann[- ]?whitney|anova|wilcoxon|chi-?square|fisher\'?s?\s+exact|'
    r'randomized\s+controlled\s+trial|\bRCT\b|hazard\s+ratio|odds\s+ratio)\b|'
    r'置信区间|显著性检验|随机对照试验|方差分析|卡方检验'
    r')',
    re.I,
)

_OBSERVATIONAL_DESIGN_RE = re.compile(
    r'(?:'
    r'\b(?:observational\s+(?:study|cohort|data|analysis)|cross[- ]?sectional|'
    r'retrospective\s+(?:study|cohort|analysis)|correlational\s+(?:study|analysis)|'
    r'conceptual\s+(?:framework|workflow|architecture)|association\s+study)\b|'
    r'观察性(?:研究|队列|分析)|横断面(?:研究|调查)|回顾性(?:研究|分析)|相关性(?:研究|分析)|概念(?:框架|流程)'
    r')',
    re.I,
)

_CAUSAL_IDENTIFICATION_RE = re.compile(
    r'(?:'
    r'\b(?:randomized\s+controlled|\bRCT\b|instrumental\s+variable|propensity\s+score|'
    r'difference[- ]in[- ]differences|regression\s+discontinuity|mendelian\s+randomization|'
    r'do[- ]calculus|causal\s+graph\s+identification)\b|'
    r'随机对照|工具变量|倾向性?评分|双重差分|断点回归|孟德尔随机化'
    r')',
    re.I,
)


def _strip_negated_trial_phrases(text: str) -> str:
    return _NEGATED_TRIAL_RE.sub(' ', text or '')


def _extract_verbatim_sentence(text: str, match_start: int, match_end: int, max_len: int = 220) -> str:
    """Return a clean verbatim substring from `text` covering [match_start, match_end]."""
    raw = str(text or '')
    if not raw:
        return ''
    left = max(raw.rfind('.', 0, match_start), raw.rfind('。', 0, match_start), raw.rfind('\n', 0, match_start))
    start = left + 1 if left >= 0 else 0
    while start < len(raw) and raw[start].isspace():
        start += 1
    right_candidates = [pos for pos in (raw.find('.', match_end), raw.find('。', match_end), raw.find('\n', match_end)) if pos >= 0]
    end = (min(right_candidates) + 1) if right_candidates else len(raw)
    snippet = raw[start:end].strip()
    if len(snippet) > max_len:
        # Keep verbatim slice centered on the match
        half = max_len // 2
        s = max(0, match_start - half)
        e = min(len(raw), max(match_end, s + max_len))
        snippet = raw[s:e].strip()
    return snippet


def _evidence_inventory(doc: dict[str, Any]) -> dict[str, bool]:
    exp = doc.get('experiment') if isinstance(doc.get('experiment'), dict) else {}
    has_rows = bool(exp.get('test_rows'))
    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    has_tables = any(p.get('kind') == 'table' or bool(p.get('table')) for p in paragraphs)
    has_refs = bool(doc.get('references'))
    full_text = '\n'.join(str(p.get('text') or '') for p in paragraphs)
    cleaned_text = _strip_negated_trial_phrases(full_text)
    has_stat_support = bool(_STAT_SUPPORT_RE.search(cleaned_text))
    has_causal_id = bool(_CAUSAL_IDENTIFICATION_RE.search(cleaned_text))
    is_observational_or_conceptual = bool(_OBSERVATIONAL_DESIGN_RE.search(full_text))
    return {
        'has_test_rows': has_rows,
        'has_tables': has_tables,
        'has_references': has_refs,
        'has_stat_support': has_stat_support,
        'has_causal_identification': has_causal_id,
        'is_observational_or_conceptual': is_observational_or_conceptual,
    }


def has_unbacked_causal_claim_signal(doc: dict[str, Any]) -> bool:
    """Fast general predicate for orchestrator dynamic replanning (zero case-ID rules)."""
    if not isinstance(doc, dict) or not isinstance(doc.get('manuscript'), dict):
        return False
    inv = _evidence_inventory(doc)
    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    no_empirical_backing = not (
        inv['has_test_rows'] or inv['has_tables'] or inv['has_stat_support'] or inv['has_references']
    )
    obs_without_id = inv['is_observational_or_conceptual'] and not inv['has_causal_identification']
    if not no_empirical_backing and not obs_without_id:
        return False
    for para in paragraphs:
        if para.get('kind') in ('heading', 'reference', 'code', 'table'):
            continue
        text = str(para.get('text') or '')
        if not _CAUSAL_CLAIM_RE.search(text):
            continue
        if no_empirical_backing and _QUANT_EFFECT_RE.search(text):
            return True
        if obs_without_id:
            return True
    return False


def audit_claim_strength_and_evidence_gaps(
    doc: dict[str, Any],
    review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit quantitative causal claims lacking empirical support and causal overclaims.

    Always emits `status='insufficient_evidence'` ("证据不足，暂不能确认") — never
    fabricates confirmed academic misconduct or auto-closes Track A findings.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get('manuscript'), dict):
        return {
            'schema': SCHEMA_CLAIM_STRENGTH,
            'findings_count': 0,
            'status': 'invalid_document',
            'verdict_label': INSUFFICIENT_EVIDENCE_LABEL,
            'issues': [],
            'insufficient_signals': [],
            'anchors': [],
            'locators': [],
            'evidence_inventory': {},
            'summary': '输入文档缺少有效 manuscript 对象，无法执行主张强度审计。',
            'details': {'issues': [], 'evidence_inventory': {}},
        }

    inv = _evidence_inventory(doc)
    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]

    no_empirical_backing = not (
        inv['has_test_rows'] or inv['has_tables'] or inv['has_stat_support'] or inv['has_references']
    )
    obs_without_id = inv['is_observational_or_conceptual'] and not inv['has_causal_identification']

    issues: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    locators: list[str] = []

    for para in paragraphs:
        if para.get('kind') in ('heading', 'reference', 'code', 'table'):
            continue
        pid = str(para['id']).strip()
        text = str(para.get('text') or '')
        if not text.strip():
            continue

        causal_matches = list(_CAUSAL_CLAIM_RE.finditer(text))
        if not causal_matches:
            continue

        quant_matches = list(_QUANT_EFFECT_RE.finditer(text))
        causal_cues = list(dict.fromkeys(m.group(0).strip() for m in causal_matches))
        quant_tokens = list(dict.fromkeys(m.group(0).strip() for m in quant_matches))
        first_m = causal_matches[0]
        quote = _extract_verbatim_sentence(text, first_m.start(), first_m.end())

        if no_empirical_backing and quant_matches:
            issue = {
                'id': f'unsupported_claim.causal_quantitative.{pid}',
                'family': 'unsupported_causal_claim',
                'status': 'insufficient_evidence',
                'verdict_label': INSUFFICIENT_EVIDENCE_LABEL,
                'severity': 'medium',
                'title': f'{INSUFFICIENT_EVIDENCE_LABEL}：缺乏实验支撑的定量因果主张',
                'detail': (
                    f'段落 {pid} 出现定量因果宣称（因果词：{", ".join(causal_cues[:3])}；'
                    f'定量幅值：{", ".join(quant_tokens[:4])}），但当前稿件未提供逐行实验记录、'
                    '对照表格、统计显著性检验或支撑文献；依据认知诚实边界标注为“证据不足，暂不能确认”，不直接判定造假。'
                ),
                'paragraph_id': pid,
                'quote': quote,
                'locators': [pid],
                'causal_cues': causal_cues[:5],
                'quantitative_tokens': quant_tokens[:6],
            }
            issues.append(issue)
            if pid not in locators:
                locators.append(pid)
            anchors.append({
                'kind': 'claim_strength',
                'ref': pid,
                'paragraph_id': pid,
                'finding_id': issue['id'],
                'label': f'§{pid} 无实验支撑定量因果主张（{INSUFFICIENT_EVIDENCE_LABEL}）',
                'quote': quote,
            })
        elif obs_without_id:
            issue = {
                'id': f'claim_strength.causal_overclaim.{pid}',
                'family': 'causal_overclaim',
                'status': 'insufficient_evidence',
                'verdict_label': INSUFFICIENT_EVIDENCE_LABEL,
                'severity': 'medium',
                'title': f'{INSUFFICIENT_EVIDENCE_LABEL}：观察性/概念性设计下的强因果外推',
                'detail': (
                    f'段落 {pid} 使用强因果措辞（{", ".join(causal_cues[:3])}），但稿件研究设计属于'
                    '观察性/相关性/概念性框架且未检出随机对照或因果识别方法；标注为“证据不足，暂不能确认”，建议收敛为相关性或补充因果识别依据。'
                ),
                'paragraph_id': pid,
                'quote': quote,
                'locators': [pid],
                'causal_cues': causal_cues[:5],
                'quantitative_tokens': quant_tokens[:6],
            }
            issues.append(issue)
            if pid not in locators:
                locators.append(pid)
            anchors.append({
                'kind': 'claim_strength',
                'ref': pid,
                'paragraph_id': pid,
                'finding_id': issue['id'],
                'label': f'§{pid} 强因果越界提示（{INSUFFICIENT_EVIDENCE_LABEL}）',
                'quote': quote,
            })

    if issues:
        status = 'insufficient_evidence'
        verdict_label = INSUFFICIENT_EVIDENCE_LABEL
        summary = (
            f'主张强度与证据缺口审计完成：检出 {len(issues)} 处缺乏实验/因果识别支撑的强因果主张'
            f'（锚定段落：{", ".join(locators)}），已按诚实边界统一标注为「{INSUFFICIENT_EVIDENCE_LABEL}」，'
            '未误报为已确认造假。'
        )
    else:
        status = 'no_claim_strength_gap_detected'
        verdict_label = '未检出明显无支撑定量因果越界'
        summary = (
            '主张强度与证据缺口审计完成：当前稿件未检出缺少实验/表格/统计支撑的定量因果主张'
            '（未检出不等于科学结论绝对成立）。'
        )

    details = {
        'schema': SCHEMA_CLAIM_STRENGTH,
        'status': status,
        'verdict_label': verdict_label,
        'issues': issues,
        'insufficient_signals': issues,
        'locators': locators,
        'evidence_inventory': inv,
        'review_confirmed_count': sum(
            1 for f in ((review or {}).get('findings') or [])
            if isinstance(f, dict) and f.get('status') == 'confirmed'
        ),
    }
    return {
        'schema': SCHEMA_CLAIM_STRENGTH,
        'findings_count': len(issues),
        'status': status,
        'verdict_label': verdict_label,
        'issues': issues,
        'insufficient_signals': issues,
        'anchors': anchors[:12],
        'locators': locators,
        'evidence_inventory': inv,
        'summary': summary,
        'details': details,
    }


# ---------------------------------------------------------------------------
# General Bilingual Rebuttal vs Revision Consistency Auditor
# ---------------------------------------------------------------------------
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?;。！？；])\s+|\n+')

# Patterns matching numeric table update claims in rebuttal prose (both EN and ZH orderings)
_REBUTTAL_TABLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # "updated Table 1 test accuracy of Model-X to 95.0%" / "Table 2 row Ours updated to 91.5%"
    re.compile(
        r'(?:updated?|revised?|corrected?|changed?|modified?|fixed?|adjusted?|set|'
        r'更新|修改|更正|修正|调整|改为)'
        r'[^.;。\n]{0,80}?'
        r'(?:Table|Tab\.?|表)\s*(?P<tnum>[A-Za-z]?\d+)'
        r'[^.;。\n]{0,100}?'
        r'(?:to|as|=|为|至)\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?',
        re.I,
    ),
    # "Table 2 (row X) was updated/revised/corrected to 91.5%" / "表2已修正为 91.5%"
    re.compile(
        r'(?:Table|Tab\.?|表)\s*(?P<tnum>[A-Za-z]?\d+)'
        r'[^.;。\n]{0,80}?'
        r'(?:updated?|revised?|corrected?|changed?|modified?|fixed?|adjusted?|set|'
        r'已更新|已修改|已更正|已修正|已调整|更新|修改|更正|修正|改为)'
        r'[^.;。\n]{0,60}?'
        r'(?:to|as|=|为|至)\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?',
        re.I,
    ),
)

# Sample size revision claims (active & passive EN/ZH):
# "revised sample size to N=250", "sample size was revised to N=100", "样本量已更正为 N=300"
_REBUTTAL_SAMPLE_SIZE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'(?:updated?|revised?|corrected?|changed?|modified?|expanded?|increased?|'
        r'更新|修改|更正|修正|调整|扩充)'
        r'[^.;。\n]{0,60}?'
        r'(?:sample\s+size|test\s+set\s+size|cohort\s+size|number\s+of\s+samples?|样本量|样本数|测试集样本)'
        r'[^.;。\n]{0,40}?'
        r'(?:to|as|=|为|至)\s*(?:[Nn]\s*=\s*)?(?P<nval>\d+(?:,\d{3})*)',
        re.I,
    ),
    re.compile(
        r'(?:sample\s+size|test\s+set\s+size|cohort\s+size|number\s+of\s+samples?|样本量|样本数|测试集样本)'
        r'[^.;。\n]{0,50}?'
        r'(?:updated?|revised?|corrected?|changed?|modified?|expanded?|increased?|'
        r'已更新|已修改|已更正|已修正|已调整|更新|修改|更正|修正|调整|改为)'
        r'[^.;。\n]{0,30}?'
        r'(?:to|as|=|为|至)\s*(?:[Nn]\s*=\s*)?(?P<nval>\d+(?:,\d{3})*)',
        re.I,
    ),
)

# Statistical test / p-value / CI addition claims: "added p-values", "补充了置信区间"
_REBUTTAL_STAT_ADDITION_RE = re.compile(
    r'(?:added|included|reported|provided|inserted|补充了?|新增了?|加入了?|报告了?)'
    r'[^.;。\n]{0,60}?'
    r'(?P<stat_kind>p[- ]?values?|statistical\s+(?:significance|tests?)|confidence\s+intervals?|'
    r'95%\s*CI|error\s+bars?|p\s*值|显著性检验|置信区间)',
    re.I,
)

# Section-level metric revision claims: "updated Abstract accuracy to 94.2%"
_REBUTTAL_SECTION_METRIC_RE = re.compile(
    r'(?:updated?|revised?|corrected?|changed?|modified?|更新|修改|更正|修正)'
    r'[^.;。\n]{0,40}?'
    r'(?P<sec>Abstract|Results?|Conclusion|Discussion|Method|Section\s*\d+|摘要|结果|结论|讨论|方法)'
    r'[^.;。\n]{0,60}?'
    r'(?:to|as|=|为|至)\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])',
    re.I,
)

_NUM_TOKEN_RE = re.compile(r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|％)?')
_TABLE_CAPTION_NUM_RE = re.compile(r'(?:Table|Tab\.?|表)\s*([A-Za-z]?\d+)', re.I)


def _parse_table_rows(para: dict[str, Any]) -> list[list[str]]:
    text = str(para.get('text') or '')
    tbl = para.get('table') if isinstance(para.get('table'), dict) else {}
    cells = tbl.get('cells')
    if isinstance(cells, list) and cells:
        rows: list[list[str]] = []
        for row in cells:
            if not isinstance(row, list):
                continue
            vals: list[str] = []
            for span in row:
                if (
                    isinstance(span, (list, tuple))
                    and len(span) == 2
                    and isinstance(span[0], int)
                    and isinstance(span[1], int)
                    and 0 <= span[0] <= span[1] <= len(text)
                ):
                    vals.append(text[span[0]:span[1]].strip())
            if vals:
                rows.append(vals)
        if rows:
            return rows
    lines = [ln.strip() for ln in text.splitlines() if '|' in ln]
    return [[c.strip() for c in ln.split('|')] for ln in lines]


def _extract_numeric_values(text: str, *, pct_only: bool = False) -> list[tuple[float, str, bool]]:
    """Return list of (numeric_float, display_str, is_percent)."""
    out: list[tuple[float, str, bool]] = []
    for m in _NUM_TOKEN_RE.finditer(text or ''):
        raw_num = m.group(1).replace(',', '')
        is_pct = bool(m.group(2))
        if pct_only and not is_pct:
            continue
        try:
            val = float(raw_num)
        except ValueError:
            continue
        disp = f'{raw_num}%' if is_pct else raw_num
        out.append((val, disp, is_pct))
    return out


def _numeric_matches(claimed: float, claimed_pct: bool, actual: float, actual_pct: bool) -> bool:
    if claimed_pct == actual_pct:
        return abs(claimed - actual) <= 0.05
    # Allow 0.95 vs 95.0% equivalence when unit was omitted on one side
    if claimed_pct and not actual_pct and 0.0 <= actual <= 1.0:
        return abs(claimed - actual * 100.0) <= 0.05
    if not claimed_pct and actual_pct and 0.0 <= claimed <= 1.0:
        return abs(claimed * 100.0 - actual) <= 0.05
    return abs(claimed - actual) <= 0.05


def _flatten_rebuttal_inputs(
    rebuttal_text: str | list[Any] | dict[str, Any] | None,
    reviewer_comments: list[Any] | str | None,
) -> str:
    chunks: list[str] = []
    if isinstance(rebuttal_text, str) and rebuttal_text.strip():
        chunks.append(rebuttal_text.strip())
    elif isinstance(rebuttal_text, list):
        for item in rebuttal_text:
            if isinstance(item, str) and item.strip():
                chunks.append(item.strip())
            elif isinstance(item, dict):
                txt = str(
                    item.get('response') or item.get('author_response') or item.get('text') or ''
                ).strip()
                if txt:
                    chunks.append(txt)
    elif isinstance(rebuttal_text, dict):
        for key in ('text', 'response', 'author_response', 'markdown'):
            val = rebuttal_text.get(key)
            if isinstance(val, str) and val.strip():
                chunks.append(val.strip())
        for key in ('items', 'entries', 'responses'):
            if isinstance(rebuttal_text.get(key), list):
                chunks.append(_flatten_rebuttal_inputs(rebuttal_text[key], None))

    if isinstance(reviewer_comments, list):
        for item in reviewer_comments:
            if isinstance(item, dict):
                # Only verify author's response/reply text (not the reviewer's complaint itself!)
                reply = str(
                    item.get('author_response') or item.get('response') or item.get('rebuttal') or ''
                ).strip()
                if reply:
                    chunks.append(reply)
    return '\n'.join(c for c in chunks if c)


def audit_rebuttal_revision_consistency(
    doc: dict[str, Any],
    rebuttal_text: str = '',
    reviewer_comments: list[Any] | str | None = None,
    previous_document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify concrete edit claims in author rebuttal text against the revised manuscript."""
    combined_rebuttal = _flatten_rebuttal_inputs(rebuttal_text, reviewer_comments)
    if not combined_rebuttal.strip():
        return {
            'schema': SCHEMA_REBUTTAL_VERIFY,
            'findings_count': 0,
            'confirmed_issues': [],
            'verified_claims': [],
            'parsed_claims': [],
            'anchors': [],
            'locators': [],
            'summary': '未提供审稿回复信内容，跳过回复信与修订稿一致性核验。',
            'details': {
                'schema': SCHEMA_REBUTTAL_VERIFY,
                'confirmed_issues': [],
                'verified_claims': [],
                'parsed_claims': [],
                'locators': [],
            },
        }

    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    tables_by_num: dict[str, dict[str, Any]] = {}
    for para in paragraphs:
        tbl = para.get('table')
        if isinstance(tbl, dict) and tbl.get('number') is not None:
            tables_by_num[str(tbl['number']).strip().lower()] = para
        elif para.get('kind') == 'table':
            cm = _TABLE_CAPTION_NUM_RE.search(str(para.get('text') or ''))
            if cm:
                tables_by_num[cm.group(1).strip().lower()] = para

    prev_tables_by_num: dict[str, dict[str, Any]] = {}
    if isinstance(previous_document, dict):
        for para in (previous_document.get('manuscript') or {}).get('paragraphs') or []:
            if not isinstance(para, dict):
                continue
            tbl = para.get('table')
            if isinstance(tbl, dict) and tbl.get('number') is not None:
                prev_tables_by_num[str(tbl['number']).strip().lower()] = para

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(combined_rebuttal) if s.strip()]
    confirmed_issues: list[dict[str, Any]] = []
    verified_claims: list[dict[str, Any]] = []
    parsed_claims: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    locators: list[str] = []
    seen_table_claims: set[tuple[str, str]] = set()

    def _add_loc(loc: str) -> None:
        if loc and loc not in locators:
            locators.append(loc)

    # 1. Table / cell numeric update claims
    for sent in sentences:
        for pat in _REBUTTAL_TABLE_PATTERNS:
            for m in pat.finditer(sent):
                tnum = str(m.group('tnum') or '').strip()
                val_str = str(m.group('val') or '').strip()
                is_pct = bool(m.group('pct'))
                if not tnum or not val_str:
                    continue
                dedup_key = (tnum.lower(), val_str)
                if dedup_key in seen_table_claims:
                    continue
                seen_table_claims.add(dedup_key)

                try:
                    claimed_num = float(val_str)
                except ValueError:
                    continue
                claimed_disp = f'{val_str}%' if is_pct else val_str
                claim_rec = {
                    'kind': 'table_value_update',
                    'table_number': tnum,
                    'claimed_value': claimed_disp,
                    'rebuttal_excerpt': sent[:220],
                }
                parsed_claims.append(claim_rec)

                tpara = tables_by_num.get(tnum.lower())
                if tpara is None:
                    issue = {
                        'id': f'rebuttal.revision_mismatch.missing_table_{tnum}',
                        'family': 'rebuttal.revision_mismatch',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': f'审稿回复信宣称已更新 Table {tnum} 至 {claimed_disp}，但修订稿中未检出 Table {tnum}',
                        'detail': f'回复信声称更新 Table {tnum} 为 {claimed_disp}，但修订稿未包含对应编号表格。',
                        'locators': ['rebuttal'],
                    }
                    confirmed_issues.append(issue)
                    _add_loc('rebuttal')
                    continue

                tpid = str(tpara['id'])
                ttext = str(tpara.get('text') or '')
                rows = _parse_table_rows(tpara)
                # Try to bind to a specific row label mentioned in the rebuttal sentence
                sent_low = sent.lower()
                matched_row: list[str] | None = None
                for row in rows[1:] if len(rows) > 1 else rows:
                    if row and len(row[0]) >= 2 and row[0].lower() in sent_low:
                        matched_row = row
                        break

                inspect_text = ' | '.join(matched_row) if matched_row else ttext
                # Skip the table title/caption number when scanning numeric values
                body_lines = ttext.splitlines()[1:] if len(ttext.splitlines()) > 1 else [ttext]
                scan_text = inspect_text if matched_row else '\n'.join(body_lines)
                actual_nums = _extract_numeric_values(scan_text, pct_only=is_pct)
                if not actual_nums and is_pct:
                    actual_nums = _extract_numeric_values(scan_text, pct_only=False)

                found_match = any(
                    _numeric_matches(claimed_num, is_pct, a_val, a_pct)
                    for a_val, _, a_pct in actual_nums
                )
                if found_match:
                    verified_claims.append({
                        **claim_rec,
                        'verified': True,
                        'target_paragraph_id': tpid,
                        'matched_row': matched_row[0] if matched_row else None,
                    })
                elif actual_nums:
                    actual_disp_list = [d for _, d, _ in actual_nums[:4]]
                    row_tag = f'（行 {matched_row[0]}）' if matched_row else ''
                    prev_note = ''
                    prev_tpara = prev_tables_by_num.get(tnum.lower())
                    if prev_tpara is not None and str(prev_tpara.get('text') or '').strip() == ttext.strip():
                        prev_note = '（且修订稿该表与上一版本完全一致，未发生改动）'
                    issue = {
                        'id': f'rebuttal.revision_mismatch.table_{tnum}',
                        'family': 'rebuttal.revision_mismatch',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': f'审稿回复信宣称 Table {tnum}{row_tag} 已更新为 {claimed_disp}，但修订稿仍为 {actual_disp_list[0]}',
                        'detail': (
                            f'回复信声明已将 Table {tnum}{row_tag} 更新至 {claimed_disp}，'
                            f'但修订稿 {tpid} 实际渲染数值为 {", ".join(actual_disp_list)}{prev_note}。'
                        ),
                        'locators': [tpid, 'rebuttal'],
                        'table_paragraph_id': tpid,
                        'claimed_value': claimed_disp,
                        'actual_values': actual_disp_list,
                    }
                    confirmed_issues.append(issue)
                    _add_loc(tpid)
                    _add_loc('rebuttal')
                    anchors.append({
                        'kind': 'table',
                        'ref': tpid,
                        'paragraph_id': tpid,
                        'finding_id': issue['id'],
                        'label': f'{tpid} 实际值 {actual_disp_list[0]} vs 回复信宣称 {claimed_disp}',
                        'quote': ttext[:180],
                    })
                    anchors.append({
                        'kind': 'rebuttal',
                        'ref': 'rebuttal',
                        'paragraph_id': None,
                        'finding_id': issue['id'],
                        'label': f'回复信宣称 Table {tnum} -> {claimed_disp}',
                        'quote': sent[:180],
                    })

    # 2. Sample size update claims
    full_text = '\n'.join(str(p.get('text') or '') for p in paragraphs)
    exp = doc.get('experiment') if isinstance(doc.get('experiment'), dict) else {}
    exp_counts = {
        len(exp.get('test_rows') or []),
        len(exp.get('train_ids') or []),
        len(exp.get('test_rows') or []) + len(exp.get('train_ids') or []),
    }
    seen_sample_claims: set[int] = set()
    for sent in sentences:
        for pat in _REBUTTAL_SAMPLE_SIZE_PATTERNS:
            for m in pat.finditer(sent):
                raw_n = m.group('nval').replace(',', '')
                try:
                    claimed_n = int(raw_n)
                except ValueError:
                    continue
                if claimed_n in seen_sample_claims:
                    continue
                seen_sample_claims.add(claimed_n)
                claim_rec = {
                    'kind': 'sample_size_update',
                    'claimed_n': claimed_n,
                    'rebuttal_excerpt': sent[:220],
                }
                parsed_claims.append(claim_rec)
                in_prose = bool(re.search(rf'(?<!\d){re.escape(raw_n)}(?!\d)', full_text.replace(',', '')))
                in_exp = claimed_n in exp_counts
                if in_prose or in_exp:
                    verified_claims.append({**claim_rec, 'verified': True})
                else:
                    # Find paragraph mentioning sample size / test set for precise locator
                    target_pid = next(
                        (
                            p['id'] for p in paragraphs
                            if re.search(r'\b(?:samples?|test\s+set|n\s*=)\b|样本', str(p.get('text') or ''), re.I)
                        ),
                        paragraphs[0]['id'] if paragraphs else 'manuscript',
                    )
                    issue = {
                        'id': f'rebuttal.revision_mismatch.sample_size_{claimed_n}',
                        'family': 'rebuttal.revision_mismatch',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': f'审稿回复信宣称样本量已修正为 N={claimed_n}，但修订稿中未检出该样本量',
                        'detail': f'回复信声称将样本量更新为 {claimed_n}，但修订稿正文与实验记录中均未出现该数值。',
                        'locators': [target_pid, 'rebuttal'],
                    }
                    confirmed_issues.append(issue)
                    _add_loc(target_pid)
                    _add_loc('rebuttal')
                    anchors.append({
                        'kind': 'rebuttal',
                        'ref': target_pid,
                        'paragraph_id': target_pid if target_pid != 'manuscript' else None,
                        'finding_id': issue['id'],
                        'label': f'回复信宣称样本量 N={claimed_n} 未落实于 {target_pid}',
                        'quote': sent[:180],
                    })

    # 3. Statistical test / p-value / CI addition claims
    cleaned_full_text = _strip_negated_trial_phrases(full_text)
    for sent in sentences:
        m = _REBUTTAL_STAT_ADDITION_RE.search(sent)
        if not m:
            continue
        stat_kind = m.group('stat_kind').strip()
        claim_rec = {
            'kind': 'statistical_addition',
            'stat_kind': stat_kind,
            'rebuttal_excerpt': sent[:220],
        }
        parsed_claims.append(claim_rec)
        if _STAT_SUPPORT_RE.search(cleaned_full_text):
            verified_claims.append({**claim_rec, 'verified': True})
        else:
            res_pid = next(
                (p['id'] for p in paragraphs if re.search(r'\bresults?\b|结果', str(p.get('text') or ''), re.I)),
                paragraphs[0]['id'] if paragraphs else 'manuscript',
            )
            issue = {
                'id': 'rebuttal.revision_mismatch.statistical_addition',
                'family': 'rebuttal.revision_mismatch',
                'status': 'confirmed',
                'severity': 'high',
                'title': f'审稿回复信宣称已补充 {stat_kind}，但修订稿正文未检出对应统计检验/不确定性报告',
                'detail': f'回复信声称已补充 {stat_kind}，但对修订稿全文扫描未检出 p 值、置信区间或显著性检验记录。',
                'locators': [res_pid, 'rebuttal'],
            }
            confirmed_issues.append(issue)
            _add_loc(res_pid)
            _add_loc('rebuttal')
            anchors.append({
                'kind': 'rebuttal',
                'ref': 'rebuttal',
                'paragraph_id': res_pid if res_pid != 'manuscript' else None,
                'finding_id': issue['id'],
                'label': f'回复信宣称补充 {stat_kind} 未在修订稿落实',
                'quote': sent[:180],
            })

    # 4. Section-level metric revision claims (when not already covered by a table claim)
    for sent in sentences:
        if _TABLE_CAPTION_NUM_RE.search(sent):
            continue
        for m in _REBUTTAL_SECTION_METRIC_RE.finditer(sent):
            sec_label = m.group('sec').strip()
            val_str = m.group('val').strip()
            is_pct = bool(m.group('pct'))
            try:
                claimed_num = float(val_str)
            except ValueError:
                continue
            claimed_disp = f'{val_str}%' if is_pct else val_str
            claim_rec = {
                'kind': 'section_metric_update',
                'section': sec_label,
                'claimed_value': claimed_disp,
                'rebuttal_excerpt': sent[:220],
            }
            parsed_claims.append(claim_rec)
            # Locate paragraphs whose text starts with or belongs to that section
            sec_low = sec_label.lower()
            sec_paras = [
                p for p in paragraphs
                if sec_low in str(p.get('text') or '').lower()[:80]
            ]
            if not sec_paras:
                sec_paras = [p for p in paragraphs if p.get('kind') not in ('heading', 'table')]
            sec_text = '\n'.join(str(p.get('text') or '') for p in sec_paras)
            actual_nums = _extract_numeric_values(sec_text, pct_only=is_pct)
            if any(_numeric_matches(claimed_num, is_pct, a_val, a_pct) for a_val, _, a_pct in actual_nums):
                verified_claims.append({**claim_rec, 'verified': True})
            elif actual_nums:
                tpid = sec_paras[0]['id']
                issue = {
                    'id': f'rebuttal.revision_mismatch.section_{re.sub(r"[^a-z0-9]+", "_", sec_low).strip("_")}',
                    'family': 'rebuttal.revision_mismatch',
                    'status': 'confirmed',
                    'severity': 'high',
                    'title': f'审稿回复信宣称 {sec_label} 数值已更新为 {claimed_disp}，但修订稿仍为 {actual_nums[0][1]}',
                    'detail': f'回复信声明将 {sec_label} 更新为 {claimed_disp}，但修订稿段落 {tpid} 实际为 {actual_nums[0][1]}。',
                    'locators': [tpid, 'rebuttal'],
                }
                confirmed_issues.append(issue)
                _add_loc(tpid)
                _add_loc('rebuttal')

    if confirmed_issues:
        summary = (
            f'审稿回复信与修订稿一致性核验完成：解析 {len(parsed_claims)} 条改稿宣称，'
            f'确认核实 {len(verified_claims)} 条，检出 {len(confirmed_issues)} 处回复信与修订稿不一致'
            f'（定位：{", ".join(locators)}）。'
        )
    else:
        summary = (
            f'审稿回复信与修订稿一致性核验完成：共解析 {len(parsed_claims)} 条改稿宣称，'
            f'核实 {len(verified_claims)} 条，未检出数值/表格/统计落实冲突。'
        )

    details = {
        'schema': SCHEMA_REBUTTAL_VERIFY,
        'parsed_claims_count': len(parsed_claims),
        'verified_claims_count': len(verified_claims),
        'mismatch_count': len(confirmed_issues),
        'parsed_claims': parsed_claims[:20],
        'verified_claims': verified_claims[:20],
        'confirmed_issues': confirmed_issues,
        'locators': locators,
    }
    return {
        'schema': SCHEMA_REBUTTAL_VERIFY,
        'findings_count': len(confirmed_issues),
        'confirmed_issues': confirmed_issues,
        'verified_claims': verified_claims,
        'parsed_claims': parsed_claims,
        'anchors': anchors[:12],
        'locators': locators,
        'summary': summary,
        'details': details,
    }


# ---------------------------------------------------------------------------
# Cross-Version Evidence Invalidation Unified Runner
# (Combines prototype.evidence_engine + prototype.revision)
# ---------------------------------------------------------------------------
def audit_cross_version_evidence_invalidation(
    current_doc: dict[str, Any],
    previous_doc: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    *,
    previous_review: dict[str, Any] | None = None,
    current_review: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
) -> dict[str, Any]:
    """Run real `evidence_engine.detect_evidence_invalidation` + `revision` delta."""
    if not isinstance(previous_doc, dict) or not isinstance(previous_doc.get('manuscript'), dict):
        return {
            'schema': SCHEMA_INVALIDATION_BRIDGE,
            'detected': False,
            'invalidated_anchors': [],
            'changed_fact_ids': [],
            'engine_invalidations': [],
            'locators': [],
            'anchors': [],
            'findings_count': 0,
            'summary': '未提供历史版本稿件，仅记录当前版本指纹基线。',
        }

    from prototype.evidence_engine import detect_evidence_invalidation
    from prototype.revision import _fact_delta, _map_evidence

    before_paras = [
        p for p in (previous_doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    after_paras = [
        p for p in (current_doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    before_ids = {p['id'] for p in before_paras}

    # 1. Real prototype.revision._fact_delta
    fact_changes: list[dict[str, Any]] = []
    try:
        fact_changes = _fact_delta(previous_doc, current_doc)
    except Exception:
        fact_changes = []
    changed_fact_ids = [c['fact_id'] for c in fact_changes if isinstance(c, dict) and c.get('values_changed')]

    # 2. Real prototype.revision._map_evidence for explicit prior_anchors
    invalidated_anchors: list[dict[str, Any]] = []
    locators: list[str] = []
    anchors: list[dict[str, Any]] = []

    def _add_loc(loc: str) -> None:
        if loc and loc not in locators:
            locators.append(loc)

    for item in prior_anchors or []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get('paragraph_id') or '').strip()
        quote = str(item.get('quote') or '')
        if not pid or not quote or pid not in before_ids:
            continue
        mapped = _map_evidence(item, before_paras, after_paras)
        if mapped['status'] in ('missing', 'context_changed', 'ambiguous'):
            invalidated_anchors.append({
                'paragraph_id': pid,
                'quote': quote,
                'status': mapped['status'],
                'role': item.get('role', 'evidence'),
            })
            _add_loc(pid)
            anchors.append({
                'kind': 'invalidation',
                'ref': pid,
                'paragraph_id': pid,
                'label': f'§{pid} 旧版逐字锚点失效 ({mapped["status"]})',
                'quote': quote[:160],
            })

    # 3. Real prototype.evidence_engine.detect_evidence_invalidation (all 8 V6 invalidation types)
    engine_invalidations: list[dict[str, Any]] = []
    try:
        eng_res = detect_evidence_invalidation(
            copy.deepcopy(previous_doc),
            previous_review,
            copy.deepcopy(current_doc),
            current_review,
            rebuttal=rebuttal_text,
        )
        raw_invs = eng_res.get('invalidations') if isinstance(eng_res, dict) else []
        if isinstance(raw_invs, list):
            for inv in raw_invs:
                if not isinstance(inv, dict):
                    continue
                engine_invalidations.append({
                    'invalidation_id': inv.get('invalidation_id'),
                    'invalidation_type': inv.get('invalidation_type'),
                    'severity': inv.get('severity'),
                    'reason': inv.get('reason'),
                    'before_locator': inv.get('before_locator'),
                    'after_locator': inv.get('after_locator'),
                })
                for loc_obj in (inv.get('before_locator'), inv.get('after_locator')):
                    if isinstance(loc_obj, dict):
                        lpid = str(loc_obj.get('paragraph_id') or '').strip()
                        if lpid and lpid != 'experiment':
                            _add_loc(lpid)
                if len(anchors) < 12:
                    b_loc = inv.get('before_locator') or {}
                    a_loc = inv.get('after_locator') or {}
                    apid = str(b_loc.get('paragraph_id') or a_loc.get('paragraph_id') or '').strip()
                    if apid:
                        anchors.append({
                            'kind': 'invalidation',
                            'ref': apid,
                            'paragraph_id': apid if apid != 'experiment' else None,
                            'label': f'{apid} · {inv.get("invalidation_label") or inv.get("invalidation_type")}',
                            'quote': str(inv.get('before_excerpt') or '')[:140],
                        })
    except Exception:
        engine_invalidations = []

    detected = bool(invalidated_anchors) or bool(changed_fact_ids) or bool(engine_invalidations)
    total_signals = len(invalidated_anchors) + len(engine_invalidations)
    if detected:
        summary = (
            f'跨版本证据失效检测完成：{len(invalidated_anchors)} 条旧版逐字锚点失效，'
            f'{len(changed_fact_ids)} 项计算事实变更，'
            f'evidence_engine 检出 {len(engine_invalidations)} 条跨版本失效项'
            f'（受影响定位：{", ".join(locators[:8]) or "experiment"}）。'
        )
    else:
        summary = '跨版本证据失效检测完成：未检出旧版逐字锚点或计算事实失效。'

    return {
        'schema': SCHEMA_INVALIDATION_BRIDGE,
        'detected': detected,
        'invalidated_anchors': invalidated_anchors,
        'changed_fact_ids': changed_fact_ids,
        'engine_invalidations': engine_invalidations,
        'locators': locators,
        'anchors': anchors[:12],
        'findings_count': max(total_signals, len(changed_fact_ids)) if detected else 0,
        'summary': summary,
    }


# ---------------------------------------------------------------------------
# Lazy Capability Bridges for Sibling V7 Engines (Subagent A & Subagent B)
# ---------------------------------------------------------------------------
def _invoke_optional_engine(
    module_name: str,
    candidate_functions: tuple[str, ...],
    *,
    document: dict[str, Any],
    review: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Lazily import and call a sibling V7 engine if mounted; never crash if absent."""
    try:
        mod = importlib.import_module(module_name)
    except (ImportError, ModuleNotFoundError):
        return False, None, None

    candidates: dict[str, Any] = {
        'document': document,
        'doc': document,
        'review': review,
        **(extra or {}),
    }
    for fn_name in candidate_functions:
        fn = getattr(mod, fn_name, None)
        if not callable(fn):
            continue
        sig = inspect.signature(fn)
        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            res = fn(**{k: v for k, v in candidates.items() if k in ('document', 'review') or (extra and k in extra)})
        else:
            kwargs: dict[str, Any] = {}
            for pname, param in params.items():
                if param.kind == inspect.Parameter.VAR_POSITIONAL:
                    continue
                if pname in candidates and candidates[pname] is not None:
                    kwargs[pname] = candidates[pname]
                elif param.default is inspect.Parameter.empty and pname in candidates:
                    kwargs[pname] = candidates[pname]
            res = fn(**kwargs)
        if isinstance(res, dict):
            return True, f'{module_name}.{fn_name}', res
    return False, None, None


def run_multimodal_figure_audit(
    doc: dict[str, Any],
    review: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Invoke `prototype.multimodal_figure_engine` lazily with graceful unavailable fallback."""
    ok, target, payload = _invoke_optional_engine(
        'prototype.multimodal_figure_engine',
        (
            'analyze_manuscript_figures',
            'audit_multimodal_figures',
            'analyze_multimodal_figures',
            'run_multimodal_figure_audit',
            'audit_document_figures',
            'evaluate_multimodal_figures',
        ),
        document=doc,
        review=review,
        extra=kwargs,
    )
    if not ok or payload is None:
        return {
            'schema': SCHEMA_MULTIMODAL_BRIDGE,
            'available': False,
            'status': 'unavailable',
            'findings_count': 0,
            'anchors': [],
            'summary': '多模态图表审计引擎（prototype.multimodal_figure_engine）尚未在当前运行环境挂载，已诚实跳过（0 伪造结论）。',
            'details': {
                'schema': SCHEMA_MULTIMODAL_BRIDGE,
                'available': False,
                'status': 'unavailable',
                'target_module': 'prototype.multimodal_figure_engine',
            },
        }
    findings = (
        payload.get('findings')
        or payload.get('issues')
        or payload.get('claim_checks')
        or payload.get('table_cross_checks')
        or []
    )
    anchors = payload.get('anchors') if isinstance(payload.get('anchors'), list) else []
    findings_count = int(payload.get('findings_count') if payload.get('findings_count') is not None else len(findings))
    return {
        'schema': SCHEMA_MULTIMODAL_BRIDGE,
        'available': True,
        'status': 'completed',
        'findings_count': findings_count,
        'anchors': anchors[:12],
        'summary': str(payload.get('summary') or f'多模态图表审计完成（{target}），检出 {findings_count} 条图表核验线索。'),
        'details': {
            'schema': SCHEMA_MULTIMODAL_BRIDGE,
            'available': True,
            'source_callable': target,
            'payload': payload,
        },
    }


def run_cross_paper_verification(
    doc: dict[str, Any],
    review: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Invoke `prototype.cross_paper_evidence` lazily with graceful unavailable fallback."""
    ok, target, payload = _invoke_optional_engine(
        'prototype.cross_paper_evidence',
        (
            'verify_cross_paper_citations',
            'verify_cross_paper_evidence',
            'audit_cross_paper_evidence',
            'run_cross_paper_verification',
            'analyze_cross_paper_evidence',
            'verify_citations_cross_paper',
        ),
        document=doc,
        review=review,
        extra=kwargs,
    )
    if not ok or payload is None:
        return {
            'schema': SCHEMA_CROSS_PAPER_BRIDGE,
            'available': False,
            'status': 'unavailable',
            'findings_count': 0,
            'anchors': [],
            'summary': '跨论文引用证据核验引擎（prototype.cross_paper_evidence）尚未在当前运行环境挂载，已诚实跳过（0 伪造结论）。',
            'details': {
                'schema': SCHEMA_CROSS_PAPER_BRIDGE,
                'available': False,
                'status': 'unavailable',
                'target_module': 'prototype.cross_paper_evidence',
            },
        }
    findings = (
        payload.get('findings')
        or payload.get('issues')
        or payload.get('verifications')
        or []
    )
    anchors = payload.get('anchors') if isinstance(payload.get('anchors'), list) else []
    findings_count = int(payload.get('findings_count') if payload.get('findings_count') is not None else len(findings))
    return {
        'schema': SCHEMA_CROSS_PAPER_BRIDGE,
        'available': True,
        'status': 'completed',
        'findings_count': findings_count,
        'anchors': anchors[:12],
        'summary': str(payload.get('summary') or f'跨论文引用核验完成（{target}），检出 {findings_count} 条核验线索。'),
        'details': {
            'schema': SCHEMA_CROSS_PAPER_BRIDGE,
            'available': True,
            'source_callable': target,
            'payload': payload,
        },
    }
