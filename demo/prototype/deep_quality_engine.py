# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V7 Deep Research Quality Audit Engine (Sections 5 & 7).

100% deterministic, offline, stdlib-only + existing LunHeng prototype modules
(0 LLM calls, 0 external network calls, 0 automatic manuscript rewrites):

  1. Claim-Strength vs Evidence-Strength Matcher (`analyze_claim_strength`):
     Detects 6 scientific epistemic mismatches (bilingual EN + ZH) and emits
     cautious phrasing suggestions while strictly enforcing
     `auto_rewrite_applied: False`.
  2. Extended Statistical Reporting Consistency Checker (`audit_statistical_reporting`):
     Extracts reported statistics across paragraphs, tables, and optional
     `figures_report`, performs deterministic formula recomputations where
     mathematically valid (SE vs SD/sqrt(N), 95% CI vs mean +/- z/t*SE,
     CI bounds ordering, p-value bounds & p vs 95% CI null-crossing), and tags
     EVERY check with the mandatory 4-class epistemic verification boundary:
       - `directly_recomputable`
       - `requires_raw_data`
       - `consistency_check_only`
       - `requires_biostatistician_review`
  3. Actionable Reproducibility Gap Checklist (`audit_reproducibility_gaps`):
     Extends V6's 8-dim `reproducibility_profile` across all 8 Section-5.3
     facets with severity, detection status, grounded locators, and concrete
     remediation actions.
  4. Pre-Submission 12-Area Consistency Audit (`run_deep_quality_audit`),
     Venue Template Diff Alert (`diff_venue_templates`), and
     Submission Delivery Bundle Checker (`check_submission_delivery_bundle`).
"""
from __future__ import annotations

import copy
import math
from pathlib import Path
import re
from typing import Any

from .consistency_network import (
    REPRODUCIBILITY_ABSENT_LABEL,
    SECTION_LABELS,
    analyze_consistency_network,
)
from .engine import compare_reported_accuracy, digest, review as run_review, validate_input
from .submission_readiness import evaluate_submission_readiness
from .venue_templates import (
    BUILTIN_TEMPLATES,
    evaluate_venue_gap_analysis,
    get_template,
)

SCHEMA = 'lunheng.deep-quality.v7'

HONESTY_NOTICE = (
    '本引擎完全在本机确定性运行（0 次大模型调用，0 次联网请求，绝不自动改写稿件原文）。'
    '所有主张-证据强度提示、统计复算、可复现性缺口与交付包结构检查均严格标注验证边界：'
    '无逐行原始数据时绝不宣称完成原始统计复算；模板比对结果标注 is_official_requirement=False'
    '（仅作参考指南，非出版方官方要求）；文件存在性检查绝不代表内容已通过合规审查。'
)

# ---------------------------------------------------------------------------
# Constants & Taxonomies
# ---------------------------------------------------------------------------

VALID_CLAIM_RISK_TYPES: tuple[str, ...] = (
    'correlation_as_causation',
    'small_sample_overgeneralization',
    'observational_causal_language',
    'stat_vs_practical_significance',
    'exploratory_as_confirmatory',
    'limitation_conclusion_conflict',
)

CLAIM_RISK_LABELS: dict[str, str] = {
    'correlation_as_causation': '相关结果推导为因果结论',
    'small_sample_overgeneralization': '小样本/单中心研究过度外推为普遍结论',
    'observational_causal_language': '观察性/回顾性研究使用强干预性因果措辞',
    'stat_vs_practical_significance': '统计显著性与微小效应量/实际临床价值混淆',
    'exploratory_as_confirmatory': '探索性/事后/亚组分析表述为确证性证明',
    'limitation_conclusion_conflict': '局限性章节重大隐患与结论强断言相冲突',
}

VALID_VERIFICATION_BOUNDARIES: tuple[str, ...] = (
    'directly_recomputable',
    'requires_raw_data',
    'consistency_check_only',
    'requires_biostatistician_review',
)

VERIFICATION_BOUNDARY_LABELS: dict[str, str] = {
    'directly_recomputable': '可直接数学复算（由报告汇总量或逐行测试记录确定性验算）',
    'requires_raw_data': '需逐行原始数据（缺少个体级原始记录，无法复算精确检验统计量或分布假设）',
    'consistency_check_only': '仅内部一致性交叉核对（跨章节/表格/图表报告数值比对）',
    'requires_biostatistician_review': '需生物统计专家复核（涉及多因素/生存/多重检验等复杂设计假设）',
}

SECTION_53_REPRO_FACETS: tuple[str, ...] = (
    'experimental_conditions',
    'key_parameters',
    'software_versions',
    'data_processing_steps',
    'exclusion_criteria',
    'sample_provenance',
    'statistical_methods',
    'code_data_access',
)

CONSISTENCY_12_AREAS: tuple[tuple[str, str], ...] = (
    ('abstract_body', '摘要与正文一致性'),
    ('body_conclusion', '正文与结论一致性'),
    ('body_tables', '正文与表格一致性'),
    ('body_figures', '正文与插图一致性'),
    ('body_references', '正文与参考文献一致性'),
    ('methods_results', '方法与结果一致性'),
    ('statistics_data', '统计报告与实验数据一致性'),
    ('ethics_statements', '伦理、利益冲突与数据合规声明'),
    ('author_info', '作者署名、贡献与致谢信息'),
    ('supplementary_materials', '补充材料与附录一致性'),
    ('venue_template', '目标期刊/会议参考模板适配'),
    ('rebuttal_completeness', '审稿意见回复与修订闭环完整度'),
)

SUBMISSION_BUNDLE_ITEMS: tuple[tuple[str, str, bool, tuple[str, ...]], ...] = (
    ('main_manuscript', '主稿件正文', True, ('.pdf', '.docx', '.doc', '.tex', '.zip', '.md')),
    ('figures', '独立高清插图文件', True, ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.eps', '.svg', '.pdf')),
    ('supplementary', '补充材料 / 附录 / Reporting Summary', False, ('.pdf', '.docx', '.xlsx', '.csv', '.zip', '.tex')),
    ('cover_letter', '投稿信 (Cover Letter)', True, ('.pdf', '.docx', '.doc', '.txt', '.md', '.tex')),
    ('author_statement', '作者贡献声明 (CRediT / Authorship)', True, ('.pdf', '.docx', '.doc', '.txt', '.md', '.tex')),
    ('ethics_statement', '伦理审查声明 / IRB 批件', True, ('.pdf', '.docx', '.doc', '.txt', '.md', '.png', '.jpg')),
    ('data_statement', '数据与代码可用性声明', True, ('.pdf', '.docx', '.doc', '.txt', '.md', '.tex')),
    ('coi_statement', '利益冲突披露声明 (COI / ICMJE)', True, ('.pdf', '.docx', '.doc', '.txt', '.md', '.tex')),
    ('rebuttal_letter', '审稿意见逐点回复信 (Rebuttal)', False, ('.pdf', '.docx', '.doc', '.txt', '.md', '.tex')),
)

# Exact two-tailed 95% Student-t critical values for df = 1..30 (alpha = 0.05)
_T_CRIT_95_TABLE: dict[int, float] = {
    1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
    6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
    11: 2.2010, 12: 2.1788, 13: 2.1604, 14: 2.1448, 15: 2.1314,
    16: 2.1199, 17: 2.1098, 18: 2.1009, 19: 2.0930, 20: 2.0860,
    21: 2.0796, 22: 2.0739, 23: 2.0687, 24: 2.0639, 25: 2.0595,
    26: 2.0555, 27: 2.0518, 28: 2.0484, 29: 2.0452, 30: 2.0423,
}

# ---------------------------------------------------------------------------
# Utility Helpers
# ---------------------------------------------------------------------------


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean_text(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _excerpt(text: Any, max_len: int = 220) -> str:
    cleaned = _clean_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + '…'


def _paragraphs(document: dict[str, Any]) -> list[dict[str, Any]]:
    manuscript = _as_dict(document.get('manuscript'))
    return [
        p for p in _as_list(manuscript.get('paragraphs'))
        if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'].strip()
    ]


def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 1.96
    if df in _T_CRIT_95_TABLE:
        return _T_CRIT_95_TABLE[df]
    # Cornish-Fisher expansion accurate to < 1e-4 for df > 30
    z = 1.959963984540054
    return z + (z**3 + z) / (4.0 * df) + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df * df)


def _safe_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    text = str(raw).strip().replace(',', '').replace('−', '-')
    if not text:
        return None
    try:
        val = float(text)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def _ensure_consistency_and_review(
    document: dict[str, Any],
    review: dict[str, Any] | None,
    consistency_network: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    effective_review = review
    if effective_review is None and isinstance(document.get('experiment'), dict):
        try:
            validate_input(document)
            effective_review = run_review(copy.deepcopy(document))
        except (ValueError, KeyError, TypeError):
            effective_review = None
    cn = (
        consistency_network
        if isinstance(consistency_network, dict) and isinstance(consistency_network.get('paragraph_sections'), dict)
        else analyze_consistency_network(document, review=effective_review)
    )
    return effective_review, cn


# ===========================================================================
# 1. Claim-Strength vs Evidence-Strength Matcher
# ===========================================================================

_RE_CAUSAL_NEGATION = re.compile(
    r'(?:\b(?:does\s+not|do\s+not|did\s+not|cannot|can\s+not|could\s+not|fails?\s+to|unable\s+to)\s+'
    r'(?:imply|prove|establish|demonstrate|confirm|indicate|support)\s+(?:causation|causality|a\s+causal|efficacy)|'
    r'\b(?:not\s+causal|non-?causal|precludes?\s+causal\s+inference|correlation\s+is\s+not\s+causation|'
    r'merely\s+correlational|only\s+associated|associational\s+rather\s+than\s+causal)\b|'
    r'不代表因果|并非因果|不能证明因果|无法确立因果|不能推断因果|仅表明相关而非因果|无法证明疗效)',
    re.I,
)

# EA-05: Pre-match EN/ZH negation scope window (45 chars / <=6 tokens within same sentence)
_RE_NEGATION_SCOPE = re.compile(
    r'(?:\b(?:(?:do|does|did|can|could|may|might|will|would|should)\s+not|'
    r'cannot|can\'t|don\'t|doesn\'t|didn\'t|won\'t|wouldn\'t|couldn\'t|'
    r'never|neither|nor|fails?\s+to|failed\s+to|unable\s+to|insufficient\s+to|'
    r'precludes?|without\s+(?:proving|establishing|showing|implying|claiming)|'
    r'no\s+evidence\s+(?:that|of)|not\s+(?:necessarily|sufficient\s+to|intended\s+to|meant\s+to|prove|establish|cause|imply))\b|'
    r'并不|不能|无法|并未|并非|不足以|尚不能|未能|并没有|不可|不代表|难以证明|无法证明|不能证明|不表明|不意味着)',
    re.I,
)

# Hedged modal qualifiers before causal phrases (e.g. "can result in", "may lead to", "would cause ... to")
_RE_HEDGED_MODAL_PREFIX = re.compile(
    r'(?:\b(?:can|could|may|might|would)\s+(?:also\s+|potentially\s+|sometimes\s+|occasionally\s+)?)$',
    re.I,
)

# EA-03: Ethics/consent/compensation boilerplate and conditional clauses excluded from universal overgeneralization
_RE_ETHICS_BOILERPLATE = re.compile(
    r'(?:\ball\s+(?:human\s+)?(?:annotators?|raters?|evaluators?|reviewers?|participants?|subjects?|patients?|volunteers?)\s+'
    r'(?:were\s+|have\s+been\s+|provided\s+|gave\s+|signed\s+)?'
    r'(?:compensated|paid|consented|informed|recruited|enrolled|screened|instructed|blinded|randomized|written\s+informed\s+consent)\b|'
    r'\b(?:informed\s+consent|IRB|ethics\s+committee|ethical\s+approval|compensated\s+for\s+their)\b|'
    r'所有(?:受试者|患者|参与者|标注员)均(?:签署|获得|知情同意|获得报酬))',
    re.I,
)
_RE_CONDITIONAL_ALL_CASES = re.compile(
    r'\bin\s+all\s+cases\s+(?:when|where|in\s+which|that\s+(?:fail|occur|lack|miss))\b',
    re.I,
)


def _split_sentences_with_spans(text: str) -> list[tuple[int, int, str]]:
    """Split text into sentence-level spans (EN/ZH punctuation or paragraph-break line splits)."""
    if not text:
        return []
    spans: list[tuple[int, int, str]] = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        is_break = False
        if ch in '。！？；':
            is_break = True
        elif ch in '.!?;':
            # Avoid splitting on decimals (0.05), common abbreviations (e.g., i.e., Fig., et al., vs., Dr., No.)
            prev_tok = text[max(0, i - 10): i + 1]
            next_ch = text[i + 1] if i + 1 < n else ''
            if ch == '.' and (
                (i > 0 and text[i - 1].isdigit() and next_ch.isdigit())
                or re.search(r'\b(?:e\.g|i\.e|et\s+al|Fig|Figs|Eq|Tab|vs|Dr|Prof|No|al)\.$', prev_tok, re.I)
            ):
                is_break = False
            elif next_ch in ('', ' ', '\n', '\r', '\t', '"', "'", ')', ']', '”', '’'):
                is_break = True
        elif ch == '\n':
            # Treat double newlines or figure/section line breaks as sentence boundaries in page-merged PDFs
            if i + 1 < n and text[i + 1] == '\n':
                is_break = True
            else:
                # Check if next line looks like a new heading/caption/label (e.g. Decision:, Claim, Abstract)
                nxt = text[i + 1: i + 32].lstrip()
                if re.match(r'^(?:Abstract|Introduction|Methods?|Results?|Discussion|Conclusion|References|Figure\s+\d|Table\s+\d|Decision:|Claim\b|Rationale\b)', nxt):
                    is_break = True
        if is_break:
            seg = text[start: i + 1]
            if seg.strip():
                spans.append((start, i + 1, seg))
            start = i + 1
        i += 1
    if start < n and text[start:].strip():
        spans.append((start, n, text[start:]))
    return spans or [(0, n, text)]


def _has_preceding_negation(
    text: str,
    match_start: int,
    *,
    window_chars: int = 45,
    max_en_tokens: int = 6,
) -> bool:
    """Check whether an EN/ZH negator appears within 45 chars / <=6 tokens before `match_start` in the same sentence."""
    prefix = text[max(0, match_start - window_chars): match_start]
    # Bound window to the current sentence so an earlier sentence's negation never leaks forward
    boundary = re.search(r'[.!?。！？；;][^.!?。！？；;]*$', prefix)
    if boundary:
        prefix = prefix[boundary.start() + 1:]
    for m_neg in _RE_NEGATION_SCOPE.finditer(prefix):
        after_neg = prefix[m_neg.end():]
        en_words = re.findall(r'[A-Za-z0-9\'-]+', after_neg)
        zh_chars = re.findall(r'[\u4e00-\u9fff]', after_neg)
        if len(en_words) <= max_en_tokens and len(zh_chars) <= 14:
            return True
    return False


def _find_non_negated_causal_match(
    pattern: re.Pattern[str],
    text: str,
    *,
    skip_hedged_modal: bool = False,
) -> re.Match[str] | None:
    """Return the first regex match in `text` not negated in its pre-match scope (and optionally not modal-hedged)."""
    for m in pattern.finditer(text):
        if _has_preceding_negation(text, m.start()):
            continue
        if skip_hedged_modal:
            pre = text[max(0, m.start() - 28): m.start()]
            if _RE_HEDGED_MODAL_PREFIX.search(pre):
                continue
        return m
    return None


def _find_sentence_window_corr_causal(
    text: str,
) -> tuple[re.Match[str], re.Match[str]] | None:
    """Find a (correlation_match, causal_match) pair within the same or adjacent <=2 sentences (EA-02)."""
    sent_spans = _split_sentences_with_spans(text)
    corr_hits: list[tuple[int, int, re.Match[str]]] = []
    causal_hits: list[tuple[int, int, re.Match[str]]] = []
    for s_idx, (s_start, _s_end, seg) in enumerate(sent_spans):
        for mc in _RE_CORR_EVIDENCE.finditer(seg):
            corr_hits.append((s_idx, s_start + mc.start(), mc))
        for mk in _RE_CAUSAL_CLAIM.finditer(seg):
            abs_pos = s_start + mk.start()
            if _has_preceding_negation(text, abs_pos):
                continue
            pre = text[max(0, abs_pos - 28): abs_pos]
            if _RE_HEDGED_MODAL_PREFIX.search(pre):
                continue
            causal_hits.append((s_idx, abs_pos, mk))
    for k_idx, k_pos, mk in causal_hits:
        for c_idx, c_pos, mc in corr_hits:
            if abs(k_idx - c_idx) <= 1 and abs(k_pos - c_pos) <= 350:
                return mc, mk
    return None

_RE_CORR_EVIDENCE = re.compile(
    r'(?:\b(?:correlat(?:ion|ed|es|ing)|pearson(?:\'s)?|spearman(?:\'s)?|kendall(?:\'s)?|'
    r'associated\s+with|association\s+between|linked\s+to|link\s+between|co-?occur(?:s|red|rence)?|'
    r'bivariate\s+relationship)\b|'
    r'(?<![A-Za-z])r\s*=\s*-?0?\.\d+|'
    r'相关性|正相关|负相关|相关系数|显著相关|关联性|与.{1,12}相关)',
    re.I,
)

_RE_CAUSAL_CLAIM = re.compile(
    r'(?:\b(?:causes?|caused|causally\s+(?:drives?|increases?|decreases?|induces?|produces?|leads?)|'
    r'proves?\s+(?:that|causation|causality|a\s+causal)|proved\s+(?:that|causation|causality)|'
    r'proven\s+to\s+(?:cause|drive|produce|lead)|leads?\s+(?:directly\s+)?to|results?\s+in|'
    r'directly\s+(?:produces?|induces?|triggers?|determines?)|establishes?\s+causality|'
    r'causal\s+(?:proof|effect\s+is\s+proven|driver))\b|'
    r'导致|引起|直接造成|证明因果|证明了.{0,12}因果|确立了?因果|因果关系得以证明|决定了)',
    re.I,
)

_RE_SMALL_N_EXTRACT = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(\d{1,4})\b|'
    r'\b(\d{1,3})\s+(?:patients?|subjects?|participants?|cases?|samples?|records?|volunteers?|animals?|mice|rats)\b|'
    r'(\d{1,3})\s*(?:例|名|位|个|条)(?:患者|受试者|参与者|病例|样本|记录))',
)

_RE_SMALL_SAMPLE_QUAL = re.compile(
    r'(?:\b(?:pilot\s+study|pilot\s+cohort|single[- ]?center(?:ed)?|single[- ]?site|'
    r'small\s+(?:sample|cohort|dataset|study)|preliminary\s+cohort|feasibility\s+study|'
    r'case\s+series|convenience\s+sample)\b|'
    r'小样本|单中心|单站点|先导研究|预实验|初步队列|有限样本)',
    re.I,
)

_RE_UNIVERSAL_CLAIM = re.compile(
    r'(?:\b(?:all\s+(?:patients?|populations?|sources?|cohorts?|hospitals?|settings?|humans?|individuals?)|'
    r'universally\s+(?:applicable|effective|valid|generalizable)|universal\s+(?:applicability|validity|efficacy)|'
    r'generalizes?\s+to\s+all|in\s+all\s+cases|across\s+all\s+(?:populations?|cohorts?|domains?|centers?|settings?)|'
    r'applicable\s+to\s+everyone|every\s+patient|broadly\s+generalizable\s+to\s+all)\b|'
    r'所有人群|所有患者|所有来源|普遍适用|全面适用|普适性?|任何人群|所有临床场景|全部患者|广泛适用于所有)',
    re.I,
)

_RE_GENERALIZATION_NEGATION = re.compile(
    r'(?:\b(?:does\s+not|cannot|may\s+not|might\s+not)\s+(?:generalize|apply)\s+to\s+all|'
    r'\bnot\s+universally\s+applicable\b|'
    r'不可推广至所有|不普遍适用|不能外推至所有|并非普遍适用)',
    re.I,
)

_RE_OBSERVATIONAL_DESIGN = re.compile(
    r'(?:\b(?:observational\s+(?:study|cohort|analysis|data|design)|retrospective\s+(?:study|cohort|analysis|review|data)|'
    r'cross[- ]?sectional\s+(?:study|survey|analysis|data)|case[- ]?control\s+study|'
    r'cohort\s+study|registry[- ]?based|electronic\s+health\s+records?|\bEHR\b|non[- ]?randomized|'
    r'real[- ]?world\s+observational)\b|'
    r'观察性研究|回顾性研究|回顾性分析|回顾性队列|横断面研究|病例对照研究|非随机研究|队列研究)',
    re.I,
)

_RE_RCT_DESIGN = re.compile(
    r'(?:\b(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|\bRCT\b|'
    r'double[- ]?blind\s+randomized|placebo[- ]?controlled\s+trial)\b|'
    r'随机对照试验|双盲随机对照)',
    re.I,
)

_RE_INTERVENTIONAL_CAUSAL = re.compile(
    r'(?:\b(?:prevents?\s+(?:death|mortality|disease|stroke|recurrence|infection|hospitalization)|'
    r'cures?|eliminates?\s+(?:risk|mortality|disease)|proves?\s+(?:treatment\s+)?efficacy|'
    r'reduces?\s+mortality\s+by|directly\s+(?:lowers?|reduces?|prevents?|improves?\s+survival)|'
    r'treatment\s+causes?|drug\s+causes?|intervention\s+(?:causes?|proves?|definitively\s+reduces?)|'
    r'confirms?\s+(?:a\s+)?causal\s+(?:effect|benefit))\b|'
    r'治疗导致|直接降低死亡率|有效预防并治愈|证明了?(?:干预|治疗)?疗效|确证因果效应|直接降低.{0,8}风险|使患者免于)',
    re.I,
)

_RE_SMALL_R = re.compile(r'(?<![A-Za-z])r\s*=\s*(-?0?\.\d+)', re.I)
_RE_SMALL_D = re.compile(r"(?:cohen'?s?\s*)?(?<![A-Za-z])d\s*=\s*(-?0?\.\d+)", re.I)
_RE_SMALL_R2 = re.compile(r'(?:R\^?2|R²|eta\^?2|η²)\s*=\s*(0?\.\d+)', re.I)
_RE_TINY_PCT_GAIN = re.compile(
    r'(?:(?:gain|improv\w*|increas\w*|differ\w*|reduc\w*|margin|effect|提升|提高|增加|降低|差值|差异|绝对获益)[^.;。；]{0,25}?'
    r'(?P<pct>0\.\d+)\s*(?:%|％|percentage\s+points?|个百分点)|'
    r'(?P<pct2>0\.\d+)\s*(?:%|％|percentage\s+points?|个百分点)\s*'
    r'(?:gain|improvement|increase|difference|reduction|higher|lower|提升|提高|增幅|差异))',
    re.I,
)
_RE_STAT_SIG_CUE = re.compile(
    r'(?:\bp\s*[<≤=]\s*0?\.(?:0[0-4]\d*|05|00\d*)\b|\bstatistically\s+significant\b|统计(?:学)?显著|显著差异)',
    re.I,
)
_RE_LARGE_N = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(\d{1,3}(?:,\d{3})+|\d{3,7})\b|'
    r'\b(\d{1,3}(?:,\d{3})+|\d{3,7})\s+(?:patients?|subjects?|samples?|participants?|records?)\b|'
    r'(\d{1,3}(?:,\d{3})+|\d{3,7})\s*(?:例|名|条)(?:患者|样本|记录))'
)
_RE_GRANDIOSE_PRACTICAL = re.compile(
    r'(?:\b(?:breakthrough|clinically\s+transformative|transformative|huge\s+(?:clinical|practical|impact|gain|effect)|'
    r'massive\s+(?:improvement|impact|benefit)|dramatic(?:ally)?\s+(?:improves?|impact|benefit)|'
    r'paradigm[- ]?shifting|revolutionary|major\s+clinical\s+(?:impact|benefit|breakthrough)|'
    r'substantial\s+clinical\s+benefit|game[- ]?changing|profound\s+clinical\s+significance)\b|'
    r'巨大突破|重大突破|临床变革|革命性|极大临床价值|颠覆性|重大临床意义|巨大临床获益|显著临床变革)',
    re.I,
)
_RE_PRACTICAL_NEGATION = re.compile(
    r'(?:\b(?:clinically\s+negligible|limited\s+clinical\s+significance|small\s+practical\s+effect|'
    r'not\s+clinically\s+meaningful|modest\s+effect\s+size|trivial\s+effect)\b|'
    r'临床意义有限|实际效应微小|效应量较小|不具临床意义)',
    re.I,
)

_RE_EXPLORATORY_CUE = re.compile(
    r'(?:\b(?:post[- ]?hoc|exploratory\s+(?:analysis|study|findings?|results?|evaluation)|'
    r'subgroup\s+analysis|secondary\s+analysis|preliminary\s+(?:analysis|study|results?|findings?)|'
    r'hypothesis[- ]?generating|unplanned\s+analysis|ad[- ]?hoc\s+analysis)\b|'
    r'事后分析|探索性分析|亚组分析|二次分析|初步分析|初步研究|假设生成)',
    re.I,
)
_RE_CONFIRMATORY_CLAIM = re.compile(
    r'(?:\b(?:definitively\s+(?:proves?|confirms?|establishes?|demonstrates?)|'
    r'definitive\s+proof|confirmatory\s+(?:proof|evidence|confirmation)|'
    r'conclusively\s+(?:proves?|demonstrates?|confirms?|establishes?)|'
    r'proves?\s+definitively|establishes?\s+definitively|confirmed\s+beyond\s+doubt|'
    r'confirms?\s+(?:treatment\s+)?efficacy\s+definitively)\b|'
    r'确证性证明|决定性证明|充分确证|确凿证明|最终确认|确证了.{0,12}(?:疗效|效果|结论|假设))',
    re.I,
)
_RE_EXPLORATORY_NEGATION = re.compile(
    r'(?:\b(?:requires?\s+(?:prospective\s+)?confirmatory|needs?\s+further\s+confirmation|'
    r'should\s+be\s+interpreted\s+(?:cautiously|as\s+exploratory)|hypothesis[- ]?generating\s+only)\b|'
    r'尚需确证性|需要前瞻性验证|仅作探索性参考|需谨慎解读)',
    re.I,
)

_LIMITATION_THREAT_RULES: tuple[tuple[str, str, re.Pattern[str], re.Pattern[str], re.Pattern[str]], ...] = (
    (
        'no_external_validation',
        '缺乏外部验证/单中心局限',
        re.compile(
            r'(?:\b(?:no\s+external\s+validation|lack\s+of\s+external\s+validation|without\s+external\s+validation|'
            r'not\s+externally\s+validated|single[- ]?center(?:ed)?|single[- ]?site)\b|'
            r'未进行外部验证|缺乏外部验证|无外部验证|单中心|缺少外部队列)',
            re.I,
        ),
        re.compile(
            r'(?:\b(?:ready\s+for\s+(?:widespread\s+|broad\s+|routine\s+)?clinical\s+(?:deployment|adoption|use)|'
            r'generalizes?\s+across\s+(?:all|diverse)\s+(?:centers?|hospitals?|populations?)|'
            r'externally\s+validated|universally\s+applicable|broadly\s+validated)\b|'
            r'可直接推广至多中心|广泛临床部署|普遍适用|已充分外部验证|可直接应用于各医疗中心)',
            re.I,
        ),
        re.compile(r'\b(?:pending|after|once|before|requires?)\s+external\s+validation\b|待外部验证|需进一步外部验证', re.I),
    ),
    (
        'small_sample',
        '小样本/效能不足局限',
        re.compile(
            r'(?:\b(?:small\s+sample(?:\s+size)?|small\s+cohort|limited\s+sample\s+size|underpowered)\b|'
            r'样本量较小|样本量有限|小样本|统计效能不足)',
            re.I,
        ),
        re.compile(
            r'(?:\b(?:all\s+patients|population[- ]?wide|universally\s+effective|'
            r'conclusively\s+establishes?|definitively\s+proves?)\b|'
            r'适用于所有患者|普遍有效|全人群适用|确凿证明)',
            re.I,
        ),
        re.compile(r'\b(?:larger\s+(?:cohorts?|studies|samples?)\s+are\s+needed|pending\s+larger)\b|尚需大样本验证', re.I),
    ),
    (
        'missing_control',
        '缺少对照组局限',
        re.compile(
            r'(?:\b(?:no\s+control\s+(?:group|arm)|missing\s+control|without\s+a?\s*control\s+(?:group|arm)|'
            r'lack\s+of\s+(?:a\s+)?control\s+(?:group|arm)|single[- ]?arm)\b|'
            r'缺少对照组|无对照组|缺乏对照|单臂研究)',
            re.I,
        ),
        re.compile(
            r'(?:\b(?:proves?\s+(?:treatment\s+)?efficacy|definitively\s+demonstrates?\s+(?:treatment\s+)?(?:effect|efficacy|superiority)|'
            r'superior\s+to\s+standard\s+care|outperforms?\s+standard\s+therapy\s+definitively)\b|'
            r'确证(?:了)?(?:干预|治疗)疗效|优于常规治疗|证明疗效显著优于对照)',
            re.I,
        ),
        re.compile(r'\b(?:controlled\s+trials?\s+are\s+needed|requires?\s+a?\s*control)\b|尚需随机对照', re.I),
    ),
    (
        'retrospective_confounding',
        '回顾性/未设盲/混杂偏倚局限',
        re.compile(
            r'(?:\b(?:retrospective\s+design|unblinded|unmeasured\s+confounding|selection\s+bias|observational\s+design)\b|'
            r'回顾性设计|未设盲|未测量混杂|选择偏倚|观察性局限)',
            re.I,
        ),
        re.compile(
            r'(?:\b(?:proves?\s+causality|definitively\s+establishes?\s+causal|unbiased\s+causal\s+effect|eliminates?\s+bias)\b|'
            r'确证因果|证明因果关系|消除偏倚|无偏因果效应)',
            re.I,
        ),
        re.compile(r'\b(?:cannot\s+rule\s+out\s+confounding|causal\s+inference\s+is\s+limited)\b|无法排除混杂', re.I),
    ),
)


def _extract_small_n_values(text: str) -> list[int]:
    values: list[int] = []
    for m in _RE_SMALL_N_EXTRACT.finditer(text):
        raw = m.group(1) or m.group(2) or m.group(3)
        if raw:
            val = int(raw)
            if 1 <= val < 30:
                values.append(val)
    return values


def _extract_large_n_values(text: str) -> list[int]:
    values: list[int] = []
    for m in _RE_LARGE_N.finditer(text):
        raw = (m.group(1) or m.group(2) or m.group(3) or '').replace(',', '')
        if raw.isdigit():
            val = int(raw)
            if val >= 500:
                values.append(val)
    return values


def _extract_tiny_effect_cues(text: str) -> list[str]:
    cues: list[str] = []
    for m in _RE_SMALL_R.finditer(text):
        val = _safe_float(m.group(1))
        if val is not None and abs(val) < 0.15:
            cues.append(f'r = {m.group(1)} (|r| < 0.15)')
    for m in _RE_SMALL_D.finditer(text):
        val = _safe_float(m.group(1))
        if val is not None and abs(val) < 0.20:
            cues.append(f'd = {m.group(1)} (|d| < 0.20)')
    for m in _RE_SMALL_R2.finditer(text):
        val = _safe_float(m.group(1))
        if val is not None and val < 0.02:
            cues.append(f'{m.group(0)} (< 0.02)')
    for m in _RE_TINY_PCT_GAIN.finditer(text):
        raw_pct = m.group('pct') or m.group('pct2')
        val = _safe_float(raw_pct)
        if val is not None and 0 < val < 1.0:
            cues.append(f'绝对增幅 {raw_pct}% (< 1%)')
    return cues


def analyze_claim_strength(
    document: dict[str, Any],
    *,
    review: dict[str, Any] | None = None,
    consistency_network: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect 6 scientific epistemic mismatches between claim strength and evidence strength.

    Strictly read-only: NEVER modifies or auto-rewrites manuscript text (`auto_rewrite_applied: False`).
    """
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('analyze_claim_strength 需要包含 manuscript 对象的有效文档。')

    _, cn = _ensure_consistency_and_review(document, review, consistency_network)
    paragraphs = _paragraphs(document)
    para_sections: dict[str, str] = cn.get('paragraph_sections', {})
    exp = _as_dict(document.get('experiment'))
    manuscript = _as_dict(document.get('manuscript'))

    prose_paras = [p for p in paragraphs if p.get('kind') not in ('heading', 'reference', 'code', 'table') and not p.get('table')]

    # Gather document-wide evidence context for cross-section checks
    corr_evidence_paras: list[tuple[str, str]] = []
    obs_design_paras: list[tuple[str, str]] = []
    rct_paras: list[str] = []
    small_sample_paras: list[tuple[str, str]] = []
    tiny_effect_paras: list[tuple[str, list[str], bool, list[int]]] = []
    exploratory_paras: list[tuple[str, str]] = []
    limitation_threats: dict[str, list[tuple[str, str, str]]] = {}

    for p in prose_paras:
        pid = p['id']
        text = str(p.get('text') or '')
        sec = para_sections.get(pid, 'body')

        m_corr = _RE_CORR_EVIDENCE.search(text)
        if m_corr:
            corr_evidence_paras.append((pid, m_corr.group(0)))

        m_obs = _RE_OBSERVATIONAL_DESIGN.search(text)
        if m_obs:
            obs_design_paras.append((pid, m_obs.group(0)))
        if _RE_RCT_DESIGN.search(text):
            rct_paras.append(pid)

        small_ns = _extract_small_n_values(text)
        m_small_q = _RE_SMALL_SAMPLE_QUAL.search(text)
        if small_ns or m_small_q:
            cue = ', '.join(
                ([f'N={n}' for n in small_ns[:2]]) + ([m_small_q.group(0)] if m_small_q else [])
            )
            small_sample_paras.append((pid, cue))

        tiny_cues = _extract_tiny_effect_cues(text)
        has_sig = bool(_RE_STAT_SIG_CUE.search(text))
        large_ns = _extract_large_n_values(text)
        if tiny_cues:
            tiny_effect_paras.append((pid, tiny_cues, has_sig, large_ns))

        m_exp = _RE_EXPLORATORY_CUE.search(text)
        if m_exp:
            exploratory_paras.append((pid, m_exp.group(0)))

        is_lim_para = sec == 'limitations' or bool(
            re.search(r'\b(?:limitations?|caveats?|drawbacks?|weaknesses?)\b|局限性?|研究局限|不足之处', text, re.I)
        )
        if is_lim_para:
            for threat_key, threat_label, threat_pat, _, _ in _LIMITATION_THREAT_RULES:
                mt = threat_pat.search(text)
                if mt:
                    limitation_threats.setdefault(threat_key, []).append((pid, mt.group(0), threat_label))

    # Structured experiment small-sample / single-site fallback
    test_rows = _as_list(exp.get('test_rows'))
    sites = _as_list(exp.get('sites'))
    structured_small_cues: list[str] = []
    if 0 < len(test_rows) < 30:
        structured_small_cues.append(f'experiment.test_rows N={len(test_rows)} (< 30)')
    if len(set(str(s) for s in sites if str(s).strip())) == 1:
        structured_small_cues.append(f'单站点样本 ({sites[0]})')

    items: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    counters: dict[str, int] = {rt: 0 for rt in VALID_CLAIM_RISK_TYPES}

    def add_risk(
        risk_type: str,
        risk_level: str,
        para: dict[str, Any],
        risk_reason: str,
        evidence_basis: str,
        cautious_suggestion: str,
        evidence_details: dict[str, Any],
    ) -> None:
        pid = para['id']
        dedupe = (risk_type, pid)
        if dedupe in seen_keys:
            return
        seen_keys.add(dedupe)
        counters[risk_type] += 1
        sec = para_sections.get(pid, 'body')
        items.append({
            'risk_id': f'csm_{risk_type}_{counters[risk_type]:02d}',
            'risk_type': risk_type,
            'risk_type_label': CLAIM_RISK_LABELS[risk_type],
            'risk_level': risk_level,
            'locator': pid,
            'locator_detail': {
                'paragraph_id': pid,
                'section': sec,
                'section_label': SECTION_LABELS.get(sec, sec),
                'source_path': str(para.get('source_path') or ''),
            },
            'original_text': _excerpt(para.get('text', ''), 260),
            'risk_reason': risk_reason,
            'evidence_basis': evidence_basis,
            'evidence_details': evidence_details,
            'cautious_suggestion': cautious_suggestion,
            'auto_rewrite_applied': False,
        })

    # Per-paragraph & cross-section evaluation for all 6 mismatches
    for p in prose_paras:
        pid = p['id']
        text = str(p.get('text') or '')
        sec = para_sections.get(pid, 'body')
        is_conclusion_like = sec in ('abstract', 'discussion', 'results', 'body')

        # 1. correlation_as_causation (EA-02 sentence-level window + EA-05 negation scope)
        if not _RE_CAUSAL_NEGATION.search(text):
            local_pair = _find_sentence_window_corr_causal(text)
            if local_pair is not None:
                m_corr_local, m_causal_local = local_pair
                add_risk(
                    'correlation_as_causation',
                    'high',
                    p,
                    '同一段落基于相关性/关联分析证据使用了因果性结论措辞，可能超出统计设计的推断边界。',
                    f'同段 (§{pid}) 检出相关线索「{m_corr_local.group(0)}」与因果断言「{m_causal_local.group(0)}」。',
                    '建议将因果动词替换为关联性表述（如 "is associated with / correlates with / 与……呈显著相关"），并在讨论中注明尚需干预或随机对照证据以确立因果关系。',
                    {
                        'matched_evidence_cues': [m_corr_local.group(0)],
                        'matched_claim_cues': [m_causal_local.group(0)],
                        'related_locators': [pid],
                    },
                )
            else:
                m_causal = _find_non_negated_causal_match(
                    _RE_CAUSAL_CLAIM, text, skip_hedged_modal=True
                )
                if m_causal and corr_evidence_paras and not rct_paras and sec in ('abstract', 'discussion'):
                    ev_pid, ev_cue = corr_evidence_paras[0]
                    add_risk(
                        'correlation_as_causation',
                        'high',
                        p,
                        '稿件方法/结果以相关性分析为主，但摘要/结论段落采用了因果性结论措辞。',
                        f'上游段落 (§{ev_pid}) 报告相关性线索「{ev_cue}」，而 §{pid} 使用因果断言「{m_causal.group(0)}」。',
                        '建议在摘要与结论中保持与相关性分析一致的克制表述，明确区分“统计关联”与“因果机制”。',
                        {
                            'matched_evidence_cues': [ev_cue],
                            'matched_claim_cues': [m_causal.group(0)],
                            'related_locators': [ev_pid, pid],
                        },
                    )

        # 2. small_sample_overgeneralization (EA-03 boilerplate/conditional exclusion & claim-section scoping)
        m_univ = None
        for cand_u in _RE_UNIVERSAL_CLAIM.finditer(text):
            # Exclude ethics/consent/compensation boilerplate around universal quantifier
            ctx_u = text[max(0, cand_u.start() - 30): min(len(text), cand_u.end() + 90)]
            if _RE_ETHICS_BOILERPLATE.search(ctx_u):
                continue
            if _RE_CONDITIONAL_ALL_CASES.search(text[max(0, cand_u.start() - 5): min(len(text), cand_u.end() + 30)]):
                continue
            m_univ = cand_u
            break
        if m_univ and not _RE_GENERALIZATION_NEGATION.search(text):
            local_ns = _extract_small_n_values(text)
            local_sq = _RE_SMALL_SAMPLE_QUAL.search(text)
            ev_parts: list[str] = []
            rel_locs: list[str] = []
            if local_ns or local_sq:
                ev_parts.append(f'同段 (§{pid}) 小样本/单中心线索：' + ', '.join(([f'N={n}' for n in local_ns]) + ([local_sq.group(0)] if local_sq else [])))
                rel_locs.append(pid)
            elif small_sample_paras and (
                sec in ('abstract', 'discussion', 'conclusion', 'body')
                or bool(re.search(
                    r'\b(?:therefore|thus|hence|consequently|in\s+conclusion|proves?|cures?|universally|generalizes?\s+to\s+all|broadly\s+generalizable)\b|'
                    r'因此|综上所述|普遍适用|普适性',
                    text,
                    re.I,
                ))
            ):
                sp_pid, sp_cue = small_sample_paras[0]
                ev_parts.append(f'稿件 §{sp_pid} 报告小样本/单中心特征（{sp_cue}）')
                rel_locs.extend([sp_pid, pid])
            if structured_small_cues and (
                local_ns or local_sq or sec in ('abstract', 'discussion', 'conclusion', 'body')
                or bool(re.search(r'\b(?:therefore|thus|hence|in\s+conclusion|proves?|cures?|universally)\b|因此|综上所述|普遍适用', text, re.I))
            ):
                ev_parts.append('结构化实验记录：' + '；'.join(structured_small_cues))
            if ev_parts:
                add_risk(
                    'small_sample_overgeneralization',
                    'high',
                    p,
                    '研究样本量较小（N < 30）或来源于单一中心/先导队列，但结论使用“普遍适用/所有人群”等全称外推措辞。',
                    '；'.join(ev_parts) + f'；§{pid} 检出普遍外推措辞「{m_univ.group(0)}」。',
                    '建议将适用范围限定于本研究纳入的特定人群/中心与样本特征，补充“仍需多中心大样本外部验证”的限定语。',
                    {
                        'matched_evidence_cues': ev_parts,
                        'matched_claim_cues': [m_univ.group(0)],
                        'related_locators': list(dict.fromkeys(rel_locs or [pid])),
                    },
                )

        # 3. observational_causal_language (EA-05 negation scope)
        m_interv = _find_non_negated_causal_match(_RE_INTERVENTIONAL_CAUSAL, text)
        if m_interv and not _RE_CAUSAL_NEGATION.search(text):
            m_obs_local = _RE_OBSERVATIONAL_DESIGN.search(text)
            if m_obs_local:
                add_risk(
                    'observational_causal_language',
                    'high',
                    p,
                    '观察性/回顾性/横断面研究设计无法排除未测量混杂偏倚，却使用了强干预性因果疗效表述。',
                    f'同段 (§{pid}) 标明观察性设计「{m_obs_local.group(0)}」，同时使用强干预因果措辞「{m_interv.group(0)}」。',
                    '建议改用观察性研究规范措辞（如 "was associated with lower mortality / 与较低死亡风险相关"），避免使用“预防/治愈/证明疗效”等干预性因果结论。',
                    {
                        'matched_evidence_cues': [m_obs_local.group(0)],
                        'matched_claim_cues': [m_interv.group(0)],
                        'related_locators': [pid],
                    },
                )
            elif obs_design_paras and not rct_paras and is_conclusion_like:
                obs_pid, obs_cue = obs_design_paras[0]
                add_risk(
                    'observational_causal_language',
                    'high',
                    p,
                    '稿件研究设计为观察性/回顾性研究，但结果/结论段落采用了强干预性因果疗效表述。',
                    f'§{obs_pid} 声明研究设计为「{obs_cue}」，而 §{pid} 使用干预性因果措辞「{m_interv.group(0)}」。',
                    '建议按 STROBE 等观察性研究报告规范降调结论强度，说明潜在混杂因素并建议开展前瞻性随机对照试验验证。',
                    {
                        'matched_evidence_cues': [obs_cue],
                        'matched_claim_cues': [m_interv.group(0)],
                        'related_locators': [obs_pid, pid],
                    },
                )

        # 4. stat_vs_practical_significance
        m_grand = _RE_GRANDIOSE_PRACTICAL.search(text)
        if m_grand and not _RE_PRACTICAL_NEGATION.search(text):
            local_tiny = _extract_tiny_effect_cues(text)
            local_sig = bool(_RE_STAT_SIG_CUE.search(text))
            local_large_n = _extract_large_n_values(text)
            if local_tiny and (local_sig or local_large_n):
                n_note = f'，且样本量较大（N={local_large_n[0]}）' if local_large_n else ''
                add_risk(
                    'stat_vs_practical_significance',
                    'high',
                    p,
                    '仅依据统计显著性（p < 0.05）将微小效应量（如 |r|<0.15、|d|<0.20 或 <1% 绝对提升）渲染为重大/颠覆性实际突破。',
                    f'同段 (§{pid}) 报告微小效应量（{", ".join(local_tiny)}）与显著性线索{n_note}，却使用夸大实践价值措辞「{m_grand.group(0)}」。',
                    '建议如实报告效应量及 95% 置信区间，明确区分“统计学显著”与“临床/实际最小重要差异 (MCID)”，避免夸大实际获益幅度。',
                    {
                        'matched_evidence_cues': local_tiny,
                        'matched_claim_cues': [m_grand.group(0)],
                        'related_locators': [pid],
                    },
                )
            elif tiny_effect_paras and is_conclusion_like:
                te_pid, te_cues, te_sig, te_ns = tiny_effect_paras[0]
                if te_sig or te_ns:
                    add_risk(
                        'stat_vs_practical_significance',
                        'medium',
                        p,
                        '上游结果仅显示微小效应量与统计显著性，但讨论/结论使用了重大临床突破等强价值表述。',
                        f'§{te_pid} 报告微小效应量（{", ".join(te_cues)}），而 §{pid} 使用强价值表述「{m_grand.group(0)}」。',
                        '建议结合具体效应量大小与实际应用场景边界审慎评估临床/工程价值。',
                        {
                            'matched_evidence_cues': te_cues,
                            'matched_claim_cues': [m_grand.group(0)],
                            'related_locators': [te_pid, pid],
                        },
                    )

        # 5. exploratory_as_confirmatory
        m_conf = _RE_CONFIRMATORY_CLAIM.search(text)
        if m_conf and not _RE_EXPLORATORY_NEGATION.search(text):
            m_exp_local = _RE_EXPLORATORY_CUE.search(text)
            if m_exp_local:
                add_risk(
                    'exploratory_as_confirmatory',
                    'high',
                    p,
                    '事后分析/探索性分析/亚组分析存在多重比较与假阳性膨胀风险，不应表述为确证性或决定性证明。',
                    f'同段 (§{pid}) 标明探索性属性「{m_exp_local.group(0)}」，同时使用确证性断言「{m_conf.group(0)}」。',
                    '建议明确将此类结果定位为“假设生成/探索性发现 (hypothesis-generating)”，说明多重检验校正情况并强调需独立前瞻性研究确证。',
                    {
                        'matched_evidence_cues': [m_exp_local.group(0)],
                        'matched_claim_cues': [m_conf.group(0)],
                        'related_locators': [pid],
                    },
                )
            elif exploratory_paras and is_conclusion_like:
                ep_pid, ep_cue = exploratory_paras[0]
                add_risk(
                    'exploratory_as_confirmatory',
                    'medium',
                    p,
                    '方法/结果标明该分析属于探索性/事后/亚组分析，但摘要/结论将其表述为确证性证明。',
                    f'§{ep_pid} 注明「{ep_cue}」，而 §{pid} 使用确证性断言「{m_conf.group(0)}」。',
                    '建议在结论中同步保留探索性/初步发现限定，避免将未预注册的次要或亚组结果升级为确证性结论。',
                    {
                        'matched_evidence_cues': [ep_cue],
                        'matched_claim_cues': [m_conf.group(0)],
                        'related_locators': [ep_pid, pid],
                    },
                )

        # 6. limitation_conclusion_conflict
        is_lim_self = sec == 'limitations'
        if limitation_threats and not is_lim_self and sec in ('discussion', 'abstract', 'body'):
            for threat_key, threat_label, _, conflict_pat, caveat_pat in _LIMITATION_THREAT_RULES:
                if threat_key not in limitation_threats:
                    continue
                if caveat_pat.search(text):
                    continue
                mc = conflict_pat.search(text)
                if not mc:
                    continue
                lim_pid, lim_cue, _ = limitation_threats[threat_key][0]
                if lim_pid == pid:
                    continue
                add_risk(
                    'limitation_conclusion_conflict',
                    'high',
                    p,
                    f'局限性章节 (§{lim_pid}) 已明确指出「{threat_label}」，但结论/摘要 (§{pid}) 忽略或直接违背该限定并作出强断言。',
                    f'局限性 §{lim_pid} 指出「{lim_cue}」，而结论/摘要 §{pid} 断言「{mc.group(0)}」且未附带对应限定。',
                    '建议在结论与摘要中与局限性章节保持逻辑一致，删去超出已验证边界的强推广措辞并显式加入对应前提条件。',
                    {
                        'threat_key': threat_key,
                        'limitation_locator': lim_pid,
                        'matched_evidence_cues': [lim_cue],
                        'matched_claim_cues': [mc.group(0)],
                        'related_locators': [lim_pid, pid],
                    },
                )

    # Fallback check if manuscript.claim_scope == 'global' with small sample / single site
    if (
        manuscript.get('claim_scope') == 'global'
        and (small_sample_paras or structured_small_cues)
        and counters['small_sample_overgeneralization'] == 0
        and prose_paras
    ):
        target_p = prose_paras[-1]
        for p in prose_paras:
            if para_sections.get(p['id']) == 'discussion' or p['id'] == 'P4':
                target_p = p
                break
        cues = ([f'§{pid}: {c}' for pid, c in small_sample_paras[:2]]) + structured_small_cues
        add_risk(
            'small_sample_overgeneralization',
            'medium',
            target_p,
            '稿件声明主张范围为全局外推 (claim_scope=global)，但当前样本量有限或仅来自单站点。',
            f'manuscript.claim_scope="global"，而样本证据仅含：{"；".join(cues)}。',
            '建议审视结论范围声明，若无独立多中心外部验证，请将主张范围限定于当前研究样本与场景。',
            {
                'matched_evidence_cues': cues,
                'matched_claim_cues': ['claim_scope=global'],
                'related_locators': [target_p['id']],
            },
        )

    level_counts = {'high': 0, 'medium': 0, 'low': 0}
    for it in items:
        level_counts[it['risk_level']] = level_counts.get(it['risk_level'], 0) + 1

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'auto_rewrite_applied': False,
        'items': items,
        'summary': {
            'total_risks': len(items),
            'high_count': level_counts['high'],
            'medium_count': level_counts['medium'],
            'low_count': level_counts['low'],
            'by_risk_type': dict(counters),
        },
        'honesty_notice': (
            '主张-证据强度匹配基于确定性双语科研修辞与方法学规则运行（0 次大模型调用），'
            '所有改写建议均仅供作者参考，绝不自动改写原文（auto_rewrite_applied=False）。'
        ),
    }


# ===========================================================================
# 2. Extended Statistical Reporting Consistency Checker
# ===========================================================================

_NUM_PAT = r'-?\d+(?:,\d{3})*(?:\.\d+)?'

_RE_STAT_N = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(\d+(?:,\d{3})*)\b|'
    r'\bsample\s+size\s*(?:of|was|is|=|:)?\s*(\d+(?:,\d{3})*)\b|'
    r'样本量\s*(?:为|为\s*[Nn]\s*=|[Nn]\s*=|=|:|：)?\s*(\d+(?:,\d{3})*))',
    re.I,
)
_RE_STAT_MEAN_PM_SD = re.compile(
    rf'(?:(?:mean\s*(?:±|\+/-)\s*(?:SD|standard\s+deviation)|均值\s*±\s*标准差)\s*(?:of|was|is|=|:|：)?\s*'
    rf'(?P<m1>{_NUM_PAT})\s*(?:±|\+/-)\s*(?P<sd1>\d+(?:\.\d+)?)|'
    rf'(?P<m2>{_NUM_PAT})\s*(?:±|\+/-)\s*(?P<sd2>\d+(?:\.\d+)?)\s*\(\s*(?:SD|standard\s+deviation|标准差)\s*\))',
    re.I,
)
_RE_STAT_MEAN_PM_SE = re.compile(
    rf'(?:(?:mean\s*(?:±|\+/-)\s*(?:SE|SEM|standard\s+error)|均值\s*±\s*标准误)\s*(?:of|was|is|=|:|：)?\s*'
    rf'(?P<m1>{_NUM_PAT})\s*(?:±|\+/-)\s*(?P<se1>\d+(?:\.\d+)?)|'
    rf'(?P<m2>{_NUM_PAT})\s*(?:±|\+/-)\s*(?P<se2>\d+(?:\.\d+)?)\s*\(\s*(?:SE|SEM|standard\s+error|标准误)\s*\))',
    re.I,
)
_RE_STAT_MEAN_PAREN_SD = re.compile(
    rf'(?:mean\s*\(\s*SD\s*\)\s*(?:of|was|is|=|:)?\s*(?P<m1>{_NUM_PAT})\s*\(\s*(?P<sd1>\d+(?:\.\d+)?)\s*\)|'
    rf'(?P<m2>{_NUM_PAT})\s*\(\s*SD\s*=?\s*(?P<sd2>\d+(?:\.\d+)?)\s*\))',
    re.I,
)
_RE_STAT_MEAN = re.compile(
    rf'(?:(?<![A-Za-z])(?:mean|M)\s*(?:=|was|is|:)\s*(?P<v1>{_NUM_PAT})|均值\s*(?:为|=|:|：)?\s*(?P<v2>{_NUM_PAT}))',
    re.I,
)
_RE_STAT_SD = re.compile(
    rf'(?:(?<![A-Za-z])(?:SD|standard\s+deviation)\s*(?:=|was|is|:)\s*(?P<v1>\d+(?:\.\d+)?)|'
    rf'标准差\s*(?:为|=|:|：)?\s*(?P<v2>\d+(?:\.\d+)?))',
    re.I,
)
_RE_STAT_SE = re.compile(
    rf'(?:(?<![A-Za-z])(?:SE|SEM|standard\s+error)\s*(?:=|was|is|:)\s*(?P<v1>\d+(?:\.\d+)?)|'
    rf'标准误\s*(?:为|=|:|：)?\s*(?P<v2>\d+(?:\.\d+)?))',
    re.I,
)
_RE_STAT_CI95 = re.compile(
    r'(?:95\s*[%％]\s*(?:CI|C\.I\.|confidence\s+interval|置信区间)\s*(?:of|was|is|=|:|：)?\s*'
    r'[\[(]?\s*(?P<lo>-?\d+(?:\.\d+)?)\s*(?P<lo_pct>[%％])?\s*'
    r'(?:,|;|to|至|到|–|—|\s-\s|(?<=\d)-(?=-?\d)|(?<=[%％])\s*-\s*)\s*'
    r'(?P<hi>-?\d+(?:\.\d+)?)\s*(?P<hi_pct>[%％])?\s*[\])]?)',
    re.I,
)
# EA-04: Full scientific notation p-value extraction (10^-3, 10^{-3}, 2.1 x 10^-4, 2.1 × 10^{-4}, 1e-4, 10⁻³)
_SUPERSCRIPT_DIGIT_MAP = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺', '0123456789-+')
_RE_STAT_PVAL = re.compile(
    r'(?<![A-Za-z])p(?:\s*-?\s*value)?\s*(?P<op><=|>=|<|>|≤|≥|=)\s*'
    r'(?:'
    r'(?P<mant>-?\d+(?:\.\d+)?)\s*(?:[×xX*]|\\times)\s*10\s*\^\s*\{?\s*(?P<exp1>[+-]?\d+)\s*\}?'
    r'|(?P<mant_sup>-?\d+(?:\.\d+)?)\s*[×xX*]\s*10(?P<sup1>[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)'
    r'|10\s*\^\s*\{?\s*(?P<exp2>[+-]?\d+)\s*\}?'
    r'|10(?P<sup2>[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)'
    r'|(?P<val>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
    r')',
    re.I,
)


def _parse_pvalue_match(m: re.Match[str]) -> float | None:
    """Evaluate matched p-value including caret/LaTeX/superscript/e-notation scientific formats."""
    gd = m.groupdict()
    try:
        if gd.get('mant') is not None and gd.get('exp1') is not None:
            val = float(gd['mant']) * (10.0 ** int(gd['exp1']))
            return val if math.isfinite(val) else None
        if gd.get('mant_sup') is not None and gd.get('sup1') is not None:
            exp_i = int(gd['sup1'].translate(_SUPERSCRIPT_DIGIT_MAP))
            val = float(gd['mant_sup']) * (10.0 ** exp_i)
            return val if math.isfinite(val) else None
        if gd.get('exp2') is not None:
            val = 10.0 ** int(gd['exp2'])
            return val if math.isfinite(val) else None
        if gd.get('sup2') is not None:
            exp_i = int(gd['sup2'].translate(_SUPERSCRIPT_DIGIT_MAP))
            val = 10.0 ** exp_i
            return val if math.isfinite(val) else None
        return _safe_float(gd.get('val'))
    except (ValueError, OverflowError):
        return None
_RE_STAT_EFFECT = re.compile(
    r"(?:(?P<kind_d>Cohen'?s?\s*d|(?<![A-Za-z])d)\s*=\s*(?P<val_d>-?\d+(?:\.\d+)?)|"
    r"(?P<kind_r>(?<![A-Za-z])(?:Pearson'?s?\s*|Spearman'?s?\s*)?r)\s*=\s*(?P<val_r>-?\d+(?:\.\d+)?)|"
    r"(?P<kind_or>(?<![A-Za-z])(?:aOR|OR|odds\s+ratio))\s*(?:=|:|of)?\s*(?P<val_or>\d+(?:\.\d+)?)|"
    r"(?P<kind_hr>(?<![A-Za-z])(?:aHR|HR|hazard\s+ratio))\s*(?:=|:|of)?\s*(?P<val_hr>\d+(?:\.\d+)?)|"
    r"(?P<kind_rr>(?<![A-Za-z])(?:aRR|RR|risk\s+ratio|IRR))\s*(?:=|:|of)?\s*(?P<val_rr>\d+(?:\.\d+)?)|"
    r"(?P<kind_auc>(?<![A-Za-z])(?:AUROC|ROC[- ]?AUC|AUC))\s*(?:=|:|of|was|is)?\s*(?P<val_auc>\d+(?:\.\d+)?)\s*(?P<pct_auc>[%％])?|"
    r"(?P<kind_f1>(?<![A-Za-z])(?:macro[- ]?|micro[- ]?|weighted[- ]?)?F1(?:[- ]?score)?)\s*(?:=|:|of|was|is)?\s*(?P<val_f1>\d+(?:\.\d+)?)\s*(?P<pct_f1>[%％])?|"
    r"(?P<kind_md>(?<![A-Za-z])(?:mean\s+difference|MD|beta|β|差值))\s*(?:=|:|of|was|is)?\s*(?P<val_md>-?\d+(?:\.\d+)?))",
    re.I,
)

_RE_STAT_METHODS: tuple[tuple[str, bool, re.Pattern[str]], ...] = (
    ('t-test', False, re.compile(r'\b(?:(?:independent|paired|student\'?s?|welch\'?s?|two[- ]?sample)\s+)?t[- ]?tests?\b|t\s*检验', re.I)),
    ('ANOVA', True, re.compile(r'\b(?:(?:one[- ]?way|two[- ]?way|repeated[- ]?measures?)\s+)?ANOVA\b|方差分析', re.I)),
    ('chi-square', False, re.compile(r'\b(?:chi[- ]?square(?:d)?|χ²|fisher\'?s?\s+exact)\b|卡方检验|Fisher精确检验', re.I)),
    ('Mann-Whitney', False, re.compile(r'\b(?:mann[- ]?whitney(?:\s+u)?|wilcoxon|kruskal[- ]?wallis)\b|曼-惠特尼|秩和检验', re.I)),
    ('Cox', True, re.compile(r'\b(?:cox\s+(?:proportional\s+hazards?|regression|model)|kaplan[- ]?meier|log[- ]?rank|subdistribution\s+hazard)\b|Cox\s*(?:比例风险|回归)', re.I)),
    ('regression', True, re.compile(r'\b(?:(?:multivariate|multivariable|logistic|linear|poisson|mixed[- ]?effects?|hierarchical|propensity\s+score)\s+(?:regression|model|analysis|matching)|GEE|IPTW)\b|多因素回归|逻辑回归|线性回归|混合效应模型|倾向性评分', re.I)),
    ('multiple-testing', True, re.compile(r'\b(?:bonferroni|benjamini[- ]?hochberg|FDR|false\s+discovery\s+rate|holm|tukey|multiple\s+(?:comparisons?|testing))\b|多重检验|多重比较|Bonferroni|FDR校正', re.I)),
)


def _extract_clause_stats(text: str, locator: str) -> dict[str, Any]:
    """Extract statistical quantities from a single paragraph, clause, or table row."""
    ns: list[int] = []
    for m in _RE_STAT_N.finditer(text):
        raw = (m.group(1) or m.group(2) or m.group(3) or '').replace(',', '')
        if raw.isdigit():
            val = int(raw)
            if val > 0:
                ns.append(val)

    means: list[float] = []
    mean_spans: list[tuple[int, int, float]] = []
    sds: list[float] = []
    ses: list[float] = []

    for m in _RE_STAT_MEAN_PM_SD.finditer(text):
        mv = _safe_float(m.group('m1') or m.group('m2'))
        sdv = _safe_float(m.group('sd1') or m.group('sd2'))
        if mv is not None:
            means.append(mv)
            mean_spans.append((m.start(), m.end(), mv))
        if sdv is not None:
            sds.append(sdv)

    for m in _RE_STAT_MEAN_PM_SE.finditer(text):
        mv = _safe_float(m.group('m1') or m.group('m2'))
        sev = _safe_float(m.group('se1') or m.group('se2'))
        if mv is not None:
            means.append(mv)
            mean_spans.append((m.start(), m.end(), mv))
        if sev is not None:
            ses.append(sev)

    for m in _RE_STAT_MEAN_PAREN_SD.finditer(text):
        mv = _safe_float(m.group('m1') or m.group('m2'))
        sdv = _safe_float(m.group('sd1') or m.group('sd2'))
        if mv is not None:
            means.append(mv)
            mean_spans.append((m.start(), m.end(), mv))
        if sdv is not None:
            sds.append(sdv)

    for m in _RE_STAT_MEAN.finditer(text):
        mv = _safe_float(m.group('v1') or m.group('v2'))
        if mv is not None and mv not in means:
            means.append(mv)
            mean_spans.append((m.start(), m.end(), mv))

    for m in _RE_STAT_SD.finditer(text):
        sdv = _safe_float(m.group('v1') or m.group('v2'))
        if sdv is not None and sdv not in sds:
            sds.append(sdv)

    for m in _RE_STAT_SE.finditer(text):
        sev = _safe_float(m.group('v1') or m.group('v2'))
        if sev is not None and sev not in ses:
            ses.append(sev)

    cis: list[dict[str, Any]] = []
    for m in _RE_STAT_CI95.finditer(text):
        lo = _safe_float(m.group('lo'))
        hi = _safe_float(m.group('hi'))
        if lo is not None and hi is not None:
            cis.append({
                'lo': lo,
                'hi': hi,
                'raw': m.group(0).strip(),
                'locator': locator,
                'is_percent': bool(m.group('lo_pct') or m.group('hi_pct')),
                'start': m.start(),
                'end': m.end(),
            })

    pvals: list[dict[str, Any]] = []
    for m in _RE_STAT_PVAL.finditer(text):
        pv = _parse_pvalue_match(m)
        if pv is not None:
            pvals.append({'op': m.group('op'), 'value': pv, 'raw': m.group(0).strip(), 'locator': locator})

    effects: list[dict[str, Any]] = []
    for m in _RE_STAT_EFFECT.finditer(text):
        gd = m.groupdict()
        for key, canonical, is_ratio in (
            ('d', 'd', False),
            ('r', 'r', False),
            ('or', 'OR', True),
            ('hr', 'HR', True),
            ('rr', 'RR', True),
            ('auc', 'AUC', False),
            ('f1', 'F1', False),
            ('md', 'MD', False),
        ):
            raw_v = gd.get(f'val_{key}')
            if raw_v is not None:
                val = _safe_float(raw_v)
                if val is not None:
                    is_pct = bool(gd.get(f'pct_{key}'))
                    norm_val = val / 100.0 if (is_pct or (canonical in ('AUC', 'F1') and val > 1.0)) else val
                    effects.append({
                        'metric': canonical,
                        'raw_label': (gd.get(f'kind_{key}') or canonical).strip(),
                        'value': val,
                        'normalized_value': norm_val,
                        'is_percent': is_pct,
                        'is_ratio': is_ratio,
                        'locator': locator,
                        'start': m.start(),
                        'end': m.end(),
                    })
                break

    methods: list[dict[str, Any]] = []
    for mname, is_complex, mpat in _RE_STAT_METHODS:
        mm = mpat.search(text)
        if mm:
            methods.append({
                'method': mname,
                'is_complex_biostat': is_complex,
                'matched': mm.group(0),
                'locator': locator,
            })

    return {
        'locator': locator,
        'text': text,
        'sample_sizes': ns,
        'means': means,
        'mean_spans': mean_spans,
        'sds': sds,
        'ses': ses,
        'ci_95s': cis,
        'p_values': pvals,
        'effect_sizes': effects,
        'statistical_methods': methods,
    }


def _extract_table_row_units(para: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn structured table rows into stat-extraction units using column headers."""
    table = _as_dict(para.get('table'))
    headers = [str(h or '').strip() for h in _as_list(table.get('headers'))]
    rows = _as_list(table.get('rows'))
    if not headers or not rows:
        return []
    pid = para['id']
    units: list[dict[str, Any]] = []
    for r_idx, row in enumerate(rows, start=1):
        if not isinstance(row, list):
            continue
        parts: list[str] = []
        for c_idx, cell in enumerate(row):
            if c_idx >= len(headers):
                break
            hdr = headers[c_idx]
            val = str(cell or '').strip()
            if not val:
                continue
            hdr_l = hdr.lower()
            if re.fullmatch(r'n|sample\s*size|样本量', hdr_l):
                parts.append(f'N = {val}')
            elif re.search(r'\bmean\b|均值', hdr_l) and not re.search(r'±|sd|se', hdr_l):
                parts.append(f'mean = {val}')
            elif re.fullmatch(r'sd|std\.?|standard\s+deviation|标准差', hdr_l):
                parts.append(f'SD = {val}')
            elif re.fullmatch(r'se|sem|standard\s+error|标准误', hdr_l):
                parts.append(f'SE = {val}')
            elif re.search(r'95\s*%\s*ci|ci\s*\(95%\)|置信区间', hdr_l):
                parts.append(f'95% CI {val}')
            elif re.search(r'\bp[- ]?val|p\s*值|^p$', hdr_l):
                if re.match(r'^[<>≤≥=]', val):
                    parts.append(f'p {val}')
                else:
                    parts.append(f'p = {val}')
            elif re.search(r'\b(?:or|aor|odds\s+ratio)\b', hdr_l):
                parts.append(f'OR = {val}')
            elif re.search(r'\b(?:hr|ahr|hazard\s+ratio)\b', hdr_l):
                parts.append(f'HR = {val}')
            elif re.search(r'\b(?:auc|auroc)\b', hdr_l):
                parts.append(f'AUC = {val}')
            elif re.search(r'\bf1\b', hdr_l):
                parts.append(f'F1 = {val}')
            else:
                parts.append(f'{hdr}: {val}')
        if parts:
            synthetic_line = '; '.join(parts)
            unit = _extract_clause_stats(synthetic_line, f'{pid}#row{r_idx}')
            unit['paragraph_id'] = pid
            unit['is_table'] = True
            units.append(unit)
    return units


def _extract_figures_report_metrics(figures_report: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Flexibly extract reported metric values from an optional figures_report dict."""
    if not isinstance(figures_report, dict):
        return []
    entries: list[dict[str, Any]] = []
    candidates: list[Any] = []
    for key in ('figures', 'items', 'panels', 'charts', 'results'):
        if isinstance(figures_report.get(key), list):
            candidates.extend(figures_report[key])

    for idx, item in enumerate(candidates, start=1):
        if not isinstance(item, dict):
            continue
        fig_id = str(item.get('figure_id') or item.get('id') or item.get('label') or f'Figure_{idx}')
        # Explicit metrics dict/list
        metrics = item.get('metrics') or item.get('extracted_metrics') or item.get('values')
        if isinstance(metrics, dict):
            for mk, mv in metrics.items():
                val = _safe_float(mv)
                if val is not None:
                    canon = _canonical_stat_metric(str(mk))
                    if canon:
                        entries.append({
                            'figure_id': fig_id,
                            'metric': canon,
                            'value': val,
                            'normalized_value': val / 100.0 if (canon in ('AUC', 'F1', 'accuracy') and val > 1.0) else val,
                            'source': 'figures_report.metrics',
                        })
        elif isinstance(metrics, list):
            for mobj in metrics:
                if not isinstance(mobj, dict):
                    continue
                canon = _canonical_stat_metric(str(mobj.get('metric') or mobj.get('name') or ''))
                val = _safe_float(mobj.get('value'))
                if canon and val is not None:
                    entries.append({
                        'figure_id': fig_id,
                        'metric': canon,
                        'value': val,
                        'normalized_value': val / 100.0 if (canon in ('AUC', 'F1', 'accuracy') and val > 1.0) else val,
                        'source': 'figures_report.metrics',
                    })
        # Also parse caption/ocr_text/annotations if present
        text_blob = ' '.join(
            str(item.get(k) or '')
            for k in ('caption', 'ocr_text', 'text', 'summary', 'title')
            if item.get(k)
        )
        if text_blob.strip():
            u = _extract_clause_stats(text_blob, fig_id)
            for ef in u['effect_sizes']:
                entries.append({
                    'figure_id': fig_id,
                    'metric': ef['metric'],
                    'value': ef['value'],
                    'normalized_value': ef['normalized_value'],
                    'source': 'figures_report.text',
                })
            for n_val in u['sample_sizes']:
                entries.append({
                    'figure_id': fig_id,
                    'metric': 'N',
                    'value': float(n_val),
                    'normalized_value': float(n_val),
                    'source': 'figures_report.text',
                })
    return entries


def _canonical_stat_metric(name: str) -> str | None:
    low = name.strip().lower()
    if not low:
        return None
    if 'auroc' in low or 'auc' in low:
        return 'AUC'
    if 'f1' in low:
        return 'F1'
    if low in ('or', 'aor', 'odds_ratio', 'odds ratio'):
        return 'OR'
    if low in ('hr', 'ahr', 'hazard_ratio', 'hazard ratio'):
        return 'HR'
    if low in ('rr', 'arr', 'risk_ratio', 'risk ratio'):
        return 'RR'
    if low in ('r', 'pearson_r', 'spearman_r', 'correlation'):
        return 'r'
    if low in ('d', 'cohen_d', "cohen's d"):
        return 'd'
    if low in ('n', 'sample_size', 'samples'):
        return 'N'
    if 'accuracy' in low or low == 'acc':
        return 'accuracy'
    return None


def audit_statistical_reporting(
    document: dict[str, Any],
    *,
    review: dict[str, Any] | None = None,
    figures_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extended statistical reporting extraction, formula recomputation, and 4-class boundary audit."""
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('audit_statistical_reporting 需要包含 manuscript 对象的有效文档。')

    paragraphs = _paragraphs(document)
    exp = _as_dict(document.get('experiment'))
    test_rows = _as_list(exp.get('test_rows'))

    units: list[dict[str, Any]] = []
    for p in paragraphs:
        pid = p['id']
        if p.get('kind') in ('heading', 'reference', 'code'):
            continue
        if p.get('kind') == 'table' or isinstance(p.get('table'), dict):
            row_units = _extract_table_row_units(p)
            if row_units:
                units.extend(row_units)
            else:
                u = _extract_clause_stats(str(p.get('text') or ''), pid)
                u['paragraph_id'] = pid
                u['is_table'] = True
                units.append(u)
        else:
            u = _extract_clause_stats(str(p.get('text') or ''), pid)
            u['paragraph_id'] = pid
            u['is_table'] = False
            units.append(u)

    fig_metrics = _extract_figures_report_metrics(figures_report)

    extracted = {
        'sample_sizes': [
            {'locator': u['locator'], 'value': v} for u in units for v in u['sample_sizes']
        ],
        'means': [{'locator': u['locator'], 'value': v} for u in units for v in u['means']],
        'sds': [{'locator': u['locator'], 'value': v} for u in units for v in u['sds']],
        'ses': [{'locator': u['locator'], 'value': v} for u in units for v in u['ses']],
        'ci_95s': [c for u in units for c in u['ci_95s']],
        'p_values': [pv for u in units for pv in u['p_values']],
        'effect_sizes': [ef for u in units for ef in u['effect_sizes']],
        'statistical_methods': [m for u in units for m in u['statistical_methods']],
        'figure_metrics': fig_metrics,
    }

    checks: list[dict[str, Any]] = []
    check_seq = 0

    def add_check(
        check_type: str,
        status: str,
        severity: str,
        verification_boundary: str,
        locator: str,
        detail: str,
        evidence: dict[str, Any],
        action_hint: str,
    ) -> None:
        nonlocal check_seq
        assert verification_boundary in VALID_VERIFICATION_BOUNDARIES
        check_seq += 1
        checks.append({
            'check_id': f'stat_{check_type}_{check_seq:02d}',
            'check_type': check_type,
            'status': status,
            'severity': severity,
            'verification_boundary': verification_boundary,
            'verification_boundary_label': VERIFICATION_BOUNDARY_LABELS[verification_boundary],
            'locator': locator,
            'detail': detail,
            'evidence': evidence,
            'action_hint': action_hint,
        })

    # 1. Per-unit mathematical formula recomputations (directly_recomputable)
    for u in units:
        loc = u['locator']
        ns = u['sample_sizes']
        means = u['means']
        sds = u['sds']
        ses = u['ses']
        cis = u['ci_95s']
        pvals = u['p_values']
        effects = u['effect_sizes']

        # 1a. SE vs SD / sqrt(N) consistency check (>10% relative discrepancy => conflict)
        if ns and sds and ses:
            n_val = ns[0]
            sd_val = sds[0]
            se_val = ses[0]
            if n_val > 0 and sd_val > 0 and se_val > 0:
                expected_se = sd_val / math.sqrt(n_val)
                rel_diff = abs(se_val - expected_se) / max(expected_se, 1e-12)
                if rel_diff > 0.10:
                    add_check(
                        'se_sd_sqrt_n_consistency',
                        'conflict',
                        'high',
                        'directly_recomputable',
                        loc,
                        f'报告标准误 SE={se_val:.4g} 与由 SD={sd_val:.4g}、N={n_val} 复算得到的 SE=SD/√N={expected_se:.4g} 相对偏差达 {rel_diff * 100:.1f}%（超过 10% 阈值）。',
                        {
                            'formula': 'SE = SD / sqrt(N)',
                            'n': n_val,
                            'sd': sd_val,
                            'reported_se': se_val,
                            'expected_se': round(expected_se, 6),
                            'relative_discrepancy': round(rel_diff, 4),
                        },
                        '核对是否误将 SD 与 SE 混淆、写错样本量 N 或表格排版抄录错误。',
                    )
                else:
                    add_check(
                        'se_sd_sqrt_n_consistency',
                        'consistent',
                        'info',
                        'directly_recomputable',
                        loc,
                        f'SE={se_val:.4g} 与 SD/√N={expected_se:.4g}（SD={sd_val:.4g}, N={n_val}）数学一致（相对偏差 {rel_diff * 100:.1f}% ≤ 10%）。',
                        {
                            'formula': 'SE = SD / sqrt(N)',
                            'n': n_val,
                            'sd': sd_val,
                            'reported_se': se_val,
                            'expected_se': round(expected_se, 6),
                            'relative_discrepancy': round(rel_diff, 4),
                        },
                        '无需修改；若后续更新样本量请同步复算。',
                    )

        # 1b. 95% CI ordering & formula consistency checks
        for ci in cis:
            lo, hi = ci['lo'], ci['hi']
            if lo >= hi:
                add_check(
                    'ci_bounds_ordering',
                    'conflict',
                    'high',
                    'directly_recomputable',
                    loc,
                    f'95% 置信区间下限 ({lo}) 不小于上限 ({hi})，区间书写非法。',
                    {'ci_95': [lo, hi], 'raw': ci['raw']},
                    '修正 95% CI 上下限顺序或数值录入错误。',
                )
                continue

            # Point estimate inside CI check (EA-09: strictly bind each CI to its preceding point estimate,
            # within <=25 chars before "(" or "95% CI", NEVER pairing post-CI standardized effects like Cohen's d!)
            point_val: float | None = None
            point_name = ''
            is_linear_mean = False
            u_text = str(u.get('text') or '')
            ci_start = ci.get('start')

            if u.get('is_table') or not isinstance(ci_start, int):
                if means:
                    point_val = means[0]
                    point_name = 'mean'
                    is_linear_mean = True
                elif effects:
                    point_val = effects[0]['value']
                    point_name = effects[0]['metric']
            else:
                # Walk backwards past whitespace and immediate punctuation "(" / "[" / "," / ";" / ":" before "95% CI"
                pre_anchor = ci_start
                while pre_anchor > 0 and u_text[pre_anchor - 1] in ' \t([（,;:：':
                    pre_anchor -= 1
                pre_clause_start = 0
                for b_ch in ('.', '!', '?', '。', '！', '？'):
                    pos_b = u_text.rfind(b_ch, 0, pre_anchor)
                    if pos_b >= 0 and not (
                        b_ch == '.' and pos_b > 0 and u_text[pos_b - 1].isdigit()
                        and pos_b + 1 < len(u_text) and u_text[pos_b + 1].isdigit()
                    ):
                        pre_clause_start = max(pre_clause_start, pos_b + 1)

                # 1) Nearest named effect strictly BEFORE ci_start within <=25 chars of pre_anchor
                pre_effects = [
                    ef for ef in effects
                    if isinstance(ef.get('end'), int)
                    and pre_clause_start <= ef['start']
                    and ef['end'] <= ci_start
                    and (pre_anchor - ef['end']) <= 25
                ]
                # 2) Nearest named mean strictly BEFORE ci_start in the same sentence
                pre_means = [
                    (ms_s, ms_e, mv) for (ms_s, ms_e, mv) in (u.get('mean_spans') or [])
                    if pre_clause_start <= ms_s and ms_e <= ci_start
                ]
                # 3) Immediate raw-unit / percentage numeric point estimate within <=25 chars before "(" / "95% CI"
                imm_win_start = max(pre_clause_start, pre_anchor - 25)
                imm_prefix = u_text[imm_win_start: pre_anchor]
                m_imm = re.search(
                    r'(?P<num>-?\d+(?:\.\d+)?)\s*(?:%|％|mmHg|m/s|mg/dL|mg|kg|cm|mm|m|ms|s|min|hours?|days?|weeks?|months?|years?|points?|pts?)?\s*$',
                    imm_prefix,
                    re.I,
                )
                imm_val: float | None = None
                if m_imm:
                    before_num = imm_prefix[: m_imm.start()]
                    # Exclude dispersion/sample/p-value labels (SD=, SE=, N=, n=, p=, df=)
                    if not re.search(r'(?:SD|SE|SEM|IQR|df|(?<![A-Za-z])[Nn]|(?<![A-Za-z])p(?:\s*-?\s*value)?)\s*(?:=|:|<|>|≤|≥|of|was|is)?\s*$', before_num, re.I):
                        imm_val = _safe_float(m_imm.group('num'))

                if pre_effects:
                    best_ef = max(pre_effects, key=lambda ef: ef['end'])
                    point_val = best_ef['value']
                    point_name = best_ef['metric']
                elif pre_means:
                    best_m = max(pre_means, key=lambda item: item[1])
                    # If an immediately preceding different raw value (not SD/SE) sits closer than the mean, prefer it
                    if imm_val is not None and abs(imm_val - best_m[2]) > 1e-9 and (pre_anchor - best_m[1]) > 25:
                        point_val = imm_val
                        point_name = 'point_estimate'
                    else:
                        point_val = best_m[2]
                        point_name = 'mean'
                        is_linear_mean = True
                elif imm_val is not None:
                    point_val = imm_val
                    point_name = 'point_estimate'
                # Otherwise: NEVER fall back to any effect size appearing AFTER ci_start (such as post-CI Cohen's d)!

            if point_val is not None:
                tol = 1e-6
                if not (lo - tol < point_val < hi + tol):
                    add_check(
                        'ci_point_estimate_ordering',
                        'conflict',
                        'high',
                        'directly_recomputable',
                        loc,
                        f'点估计值 {point_name}={point_val} 未落在报告的 95% CI [{lo}, {hi}] 内部（不满足 ci_lo < {point_name} < ci_hi）。',
                        {
                            'point_estimate_name': point_name,
                            'point_estimate': point_val,
                            'ci_95': [lo, hi],
                        },
                        '核对点估计与 95% CI 是否对应同一指标或存在抄录错位。',
                    )
                else:
                    add_check(
                        'ci_point_estimate_ordering',
                        'consistent',
                        'info',
                        'directly_recomputable',
                        loc,
                        f'点估计值 {point_name}={point_val} 位于 95% CI [{lo}, {hi}] 内部。',
                        {
                            'point_estimate_name': point_name,
                            'point_estimate': point_val,
                            'ci_95': [lo, hi],
                        },
                        '点估计与置信区间上下界顺序一致。',
                    )

            # Formula check: mean +/- 1.96*SE (or t*SE) when mean and (SE or SD+N) available
            if is_linear_mean and point_val is not None:
                eff_se: float | None = None
                se_src = ''
                if ses and ses[0] > 0:
                    eff_se = ses[0]
                    se_src = 'reported_se'
                elif sds and ns and sds[0] > 0 and ns[0] > 1:
                    eff_se = sds[0] / math.sqrt(ns[0])
                    se_src = 'sd_over_sqrt_n'

                if eff_se is not None and eff_se > 0:
                    z_half = 1.96 * eff_se
                    t_crit = _t_critical_95(ns[0] - 1) if (ns and ns[0] > 1) else 1.96
                    t_half = t_crit * eff_se
                    rep_half = (hi - lo) / 2.0
                    rep_mid = (hi + lo) / 2.0
                    z_rel = abs(rep_half - z_half) / max(z_half, 1e-12)
                    t_rel = abs(rep_half - t_half) / max(t_half, 1e-12)
                    best_rel = min(z_rel, t_rel)
                    center_shift = abs(rep_mid - point_val)
                    half_tol_abs = max(0.05, 0.15 * max(z_half, t_half))

                    if (best_rel > 0.15 and abs(rep_half - z_half) > 0.05 and abs(rep_half - t_half) > 0.05) or (
                        center_shift > half_tol_abs
                    ):
                        add_check(
                            'ci_mean_se_formula',
                            'conflict',
                            'high',
                            'directly_recomputable',
                            loc,
                            f'报告 95% CI [{lo}, {hi}]（半宽 {rep_half:.3g}）与基于 mean={point_val}、SE={eff_se:.3g} '
                            f'复算的 mean ± 1.96×SE=[{point_val - z_half:.3g}, {point_val + z_half:.3g}]'
                            f'（或 t 临界值半宽 {t_half:.3g}）不一致。',
                            {
                                'formula': 'mean +/- 1.96 * SE (or t_{0.975, df} * SE)',
                                'mean': point_val,
                                'se': round(eff_se, 6),
                                'se_source': se_src,
                                'reported_ci_95': [lo, hi],
                                'expected_z_ci_95': [round(point_val - z_half, 4), round(point_val + z_half, 4)],
                                'expected_t_ci_95': [round(point_val - t_half, 4), round(point_val + t_half, 4)],
                                'relative_half_width_diff': round(best_rel, 4),
                            },
                            '核对置信区间计算口径（是否使用 bootstrap/非对称区间、误用 SD 代替 SE，或存在排版录入错误）。',
                        )
                    else:
                        add_check(
                            'ci_mean_se_formula',
                            'consistent',
                            'info',
                            'directly_recomputable',
                            loc,
                            f'报告 95% CI [{lo}, {hi}] 与 mean ± z/t×SE 复算区间相容（半宽相对偏差 {best_rel * 100:.1f}%）。',
                            {
                                'formula': 'mean +/- 1.96 * SE (or t_{0.975, df} * SE)',
                                'mean': point_val,
                                'se': round(eff_se, 6),
                                'reported_ci_95': [lo, hi],
                                'expected_z_ci_95': [round(point_val - z_half, 4), round(point_val + z_half, 4)],
                            },
                            '95% CI 与均值/标准误公式复算相容。',
                        )

        # 1c. p-value bounds check (0 <= p <= 1)
        for pv in pvals:
            val = pv['value']
            if val < 0.0 or val > 1.0:
                add_check(
                    'p_value_bounds',
                    'conflict',
                    'high',
                    'directly_recomputable',
                    loc,
                    f'报告 p 值「{pv["raw"]}」超出数学有效区间 [0, 1]，存在明显统计报告错误。',
                    {'p_value': pv},
                    '核对原始统计软件输出并修正越界 p 值。',
                )

        # 1d. p < 0.05 vs 95% CI crossing null (0 for diff/effect, 1 for OR/HR/RR)
        if cis and pvals:
            ci = cis[0]
            pv = pvals[0]
            lo, hi = ci['lo'], ci['hi']
            pval = pv['value']
            op = pv['op']
            if 0.0 <= pval <= 1.0 and lo < hi:
                has_ratio = any(ef['is_ratio'] for ef in effects)
                has_diff_effect = any(ef['metric'] in ('MD', 'd', 'r') for ef in effects) or bool(
                    re.search(r'\b(?:difference|delta|beta|β|slope|change|effect|diff)\b|差值|回归系数|效应量', u['text'], re.I)
                )
                null_val: float | None = None
                null_kind = ''
                if has_ratio:
                    null_val = 1.0
                    null_kind = '比值类效应量 (OR/HR/RR，无效值=1)'
                elif has_diff_effect or (lo < 0.0 < hi):
                    null_val = 0.0
                    null_kind = '差值/相关性/回归效应量 (无效值=0)'

                if null_val is not None:
                    p_is_sig = (op in ('<', '<=', '≤') and pval <= 0.05) or (op == '=' and pval < 0.049)
                    p_is_nonsig = (op in ('>', '>=', '≥') and pval >= 0.05) or (op == '=' and pval > 0.055)
                    ci_strictly_crosses_null = (lo < null_val - 1e-6) and (hi > null_val + 1e-6)
                    ci_strictly_excludes_null = (lo > null_val + 1e-4) or (hi < null_val - 1e-4)

                    if p_is_sig and ci_strictly_crosses_null:
                        add_check(
                            'p_value_ci_null_consistency',
                            'conflict',
                            'high',
                            'directly_recomputable',
                            loc,
                            f'显著性矛盾：报告「{pv["raw"]}」（p < 0.05），但对应 95% CI [{lo}, {hi}] 跨越无效值 {null_val}（{null_kind}）。',
                            {
                                'p_value': pv,
                                'ci_95': [lo, hi],
                                'null_value': null_val,
                                'null_kind': null_kind,
                            },
                            '核对 p 值与 95% CI 是否来自不同检验方法（如单侧/双侧、校正前后）或存在抄录矛盾。',
                        )
                    elif p_is_nonsig and ci_strictly_excludes_null:
                        add_check(
                            'p_value_ci_null_consistency',
                            'conflict',
                            'high',
                            'directly_recomputable',
                            loc,
                            f'显著性矛盾：报告「{pv["raw"]}」（p > 0.05 不显著），但对应 95% CI [{lo}, {hi}] 严格排除无效值 {null_val}（{null_kind}）。',
                            {
                                'p_value': pv,
                                'ci_95': [lo, hi],
                                'null_value': null_val,
                                'null_kind': null_kind,
                            },
                            '核对 p 值与 95% CI 是否匹配同一模型/检验口径，并修正不一致处。',
                        )
                    else:
                        add_check(
                            'p_value_ci_null_consistency',
                            'consistent',
                            'info',
                            'directly_recomputable',
                            loc,
                            f'报告「{pv["raw"]}」与 95% CI [{lo}, {hi}] 对无效值 {null_val} 的包含方向一致。',
                            {
                                'p_value': pv,
                                'ci_95': [lo, hi],
                                'null_value': null_val,
                            },
                            'p 值显著性方向与 95% CI 无效值检验方向一致。',
                        )

    # 2. Raw experiment.test_rows recomputation (directly_recomputable) vs requires_raw_data boundary
    reported_acc = exp.get('reported_accuracy')
    if test_rows and reported_acc is not None:
        try:
            correct = sum(1 for r in test_rows if isinstance(r, dict) and r.get('y_true') == r.get('y_pred'))
            cmp = compare_reported_accuracy(correct, len(test_rows), reported_acc, exp.get('reported_accuracy_decimals'))
            add_check(
                'raw_test_rows_accuracy_recomputation',
                'consistent' if cmp['compatible'] else 'conflict',
                'info' if cmp['compatible'] else 'high',
                'directly_recomputable',
                'experiment.test_rows',
                (
                    f'基于 {len(test_rows)} 条逐行预测记录直接复算准确率={cmp["actual_percent"]:.2f}%，与报告值 {cmp["reported_percent"]:.2f}% 相容。'
                    if cmp['compatible']
                    else f'基于 {len(test_rows)} 条逐行预测记录直接复算准确率={cmp["actual_percent"]:.2f}%，与报告值 {cmp["reported_percent"]:.2f}% 不一致。'
                ),
                cmp,
                '若复算不一致，请核对实验 CSV 逐行预测记录及表格/正文数值。',
            )
        except ValueError:
            pass
    elif extracted['p_values'] or extracted['statistical_methods'] or extracted['effect_sizes']:
        first_loc = (
            extracted['p_values'][0]['locator']
            if extracted['p_values']
            else (
                extracted['statistical_methods'][0]['locator']
                if extracted['statistical_methods']
                else extracted['effect_sizes'][0]['locator']
            )
        )
        add_check(
            'raw_data_test_statistic_boundary',
            'not_recomputable',
            'info',
            'requires_raw_data',
            first_loc,
            '当前未提供个体级原始数据行（raw subject-level data），因此无法独立复算精确假设检验统计量、正态性/方差齐性前提及原始 p 值；绝不宣称已完成原始数据复算。',
            {
                'raw_rows_count': len(test_rows),
                'reported_p_values_count': len(extracted['p_values']),
                'reported_methods': sorted({m['method'] for m in extracted['statistical_methods']}),
            },
            '如需独立复算假设检验统计量与原始 p 值，请上传脱敏个体级数据文件或分析脚本。',
        )

    # 3. Cross-section / table / figure numeric consistency (consistency_check_only)
    metric_mentions: dict[str, list[dict[str, Any]]] = {}
    for u in units:
        for ef in u['effect_sizes']:
            if ef['metric'] in ('AUC', 'F1', 'OR', 'HR', 'RR'):
                metric_mentions.setdefault(ef['metric'], []).append({
                    'locator': u['locator'],
                    'value': ef['value'],
                    'normalized': ef['normalized_value'],
                    'source': 'table' if u['is_table'] else 'prose',
                })
    for fm in fig_metrics:
        if fm['metric'] in ('AUC', 'F1', 'OR', 'HR', 'RR', 'accuracy'):
            metric_mentions.setdefault(fm['metric'], []).append({
                'locator': fm['figure_id'],
                'value': fm['value'],
                'normalized': fm['normalized_value'],
                'source': 'figure',
            })

    for metric_name, mentions in metric_mentions.items():
        if len(mentions) < 2:
            continue
        # Compare cross-source pairs (e.g. prose vs table, prose/table vs figure)
        distinct_sources = {m['source'] for m in mentions}
        if len(distinct_sources) >= 2:
            vals = [m['normalized'] for m in mentions]
            spread = max(vals) - min(vals)
            tol = 0.015 if metric_name in ('AUC', 'F1', 'accuracy') else 0.05
            locs = [m['locator'] for m in mentions[:4]]
            if spread > tol:
                add_check(
                    f'cross_source_{metric_name.lower()}_consistency',
                    'conflict',
                    'medium',
                    'consistency_check_only',
                    locs[0],
                    f'跨载体数值差异（仅内部一致性核对）：指标 {metric_name} 在 {" / ".join(locs)} 中分别出现 '
                    + '、'.join(f'{m["locator"]}={m["value"]}' for m in mentions[:4])
                    + '，差异超出常规舍入容差。',
                    {'metric': metric_name, 'mentions': mentions[:6], 'spread': round(spread, 5)},
                    '逐处核对正文、表格与插图中的同指标数值，若对应不同分组或模型变体请显式标注限定语。',
                )
            else:
                add_check(
                    f'cross_source_{metric_name.lower()}_consistency',
                    'consistent',
                    'info',
                    'consistency_check_only',
                    locs[0],
                    f'跨载体内部一致性核对通过：指标 {metric_name} 在 {" / ".join(locs)} 间数值一致。',
                    {'metric': metric_name, 'mentions': mentions[:6], 'spread': round(spread, 5)},
                    '跨正文/表格/图表引用保持一致。',
                )

    # 4. Complex biostatistical design review boundary (requires_biostatistician_review)
    complex_methods = [m for m in extracted['statistical_methods'] if m['is_complex_biostat']]
    if complex_methods:
        uniq_methods = sorted({m['method'] for m in complex_methods})
        first_loc = complex_methods[0]['locator']
        add_check(
            'complex_biostatistical_design_review',
            'needs_review',
            'medium',
            'requires_biostatistician_review',
            first_loc,
            f'稿件采用复杂统计建模或多重比较方法（{", ".join(uniq_methods)}），涉及比例风险假设、多重检验校正、共线性或分层结构验证，需领域生物统计专家人工签核。',
            {
                'detected_methods': uniq_methods,
                'locators': sorted({m['locator'] for m in complex_methods})[:6],
            },
            '投稿前请由生物统计学家或方法学合作者复核模型前提假设检验（如 PH 检验、交互项、多重比较校正与缺失值处理）。',
        )

    by_boundary = {b: 0 for b in VALID_VERIFICATION_BOUNDARIES}
    status_counts = {'consistent': 0, 'conflict': 0, 'needs_review': 0, 'not_recomputable': 0}
    for c in checks:
        by_boundary[c['verification_boundary']] += 1
        status_counts[c['status']] = status_counts.get(c['status'], 0) + 1

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'extracted_statistics': extracted,
        'checks': checks,
        'summary': {
            'total_checks': len(checks),
            'conflict_count': status_counts['conflict'],
            'consistent_count': status_counts['consistent'],
            'needs_review_count': status_counts['needs_review'],
            'not_recomputable_count': status_counts['not_recomputable'],
            'by_verification_boundary': by_boundary,
            'raw_data_provided': bool(test_rows),
        },
        'honesty_notice': (
            '统计报告核查严格区分 4 类验证边界（directly_recomputable / requires_raw_data / '
            'consistency_check_only / requires_biostatistician_review）；缺少个体级原始数据时绝不宣称复算原始检验统计量。'
        ),
    }


# ===========================================================================
# 3. Actionable Reproducibility Gap Checklist (8 Section-5.3 Facets)
# ===========================================================================

_REPRO_53_SPECS: tuple[dict[str, Any], ...] = (
    {
        'facet': 'experimental_conditions',
        'label': '实验条件与硬件/运行环境',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:gpu|tpu|a100|h100|v100|rtx\s*\d+|nvidia|cuda|cpu\s+cores?|ram|vram|'
            r'temperature\s+of|°c|celsius|incubator|humidity|protocol|controlled\s+environment|'
            r'experimental\s+(?:setup|conditions?|environment)|hardware\s+configuration)\b|'
            r'实验条件|实验环境|显卡|算力|硬件配置|培养条件|温度|运行环境',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:experiments?|experimental\s+setting|linux|windows|server|cluster)\b|实验设置', re.I),
        'remediation_missing': '补充实验硬件/物理环境细节（如 GPU/CPU 型号、内存、实验温度/培养条件、采集设备与实验耗时）。',
        'remediation_partial': '已提及一般实验设置，建议补全具体硬件型号/计算资源或物理实验环境参数以确保他人可复现。',
    },
    {
        'facet': 'key_parameters',
        'label': '关键参数、超参数与随机种子',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:learning\s+rate|batch\s+size|epochs?|random\s+seed|seed\s*[=:]\s*\d+|'
            r'hyper-?parameters?|weight\s+decay|dropout|optimizer|adamw?|sgd|dosage|concentration|'
            r'threshold\s*[=:]|sampling\s+rate|iteration\s+count|beam\s+size|temperature\s*[=:])\b|'
            r'学习率|批大小|随机种子|超参数|优化器|训练轮数|剂量|浓度|阈值|迭代次数',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:default\s+parameters?|tuned\s+parameters?|parameter\s+settings?)\b|参数设置|默认参数', re.I),
        'remediation_missing': '明确列出所有关键参数取值（学习率、批大小、轮数、随机种子或实验剂量/浓度/阈值），避免仅写“默认参数”。',
        'remediation_partial': '仅提及使用默认或调优参数但缺少具体数值，建议在方法或补充材料表格中列出完整参数清单及随机种子。',
    },
    {
        'facet': 'software_versions',
        'label': '软件、分析工具与精确版本号',
        'missing_severity': 'medium',
        'full_pattern': re.compile(
            r'(?:\b(?:python|pytorch|torch|tensorflow|jax|scikit-learn|sklearn|scipy|numpy|pandas|'
            r'transformers|cuda|r\s+version|r\s+|spss|stata|sas|graphpad\s+prism|matlab|imagej|fiji|'
            r'fsl|spm|freesurfer)\s*(?:v(?:ersion)?\.?\s*)?\d+(?:\.\d+){1,2}\b|'
            r'(?:Python|PyTorch|R|SPSS|Stata|SAS|MATLAB|CUDA)\s*(?:版本\s*)?v?\d+\.\d+)',
            re.I,
        ),
        'partial_pattern': re.compile(
            r'\b(?:python|pytorch|tensorflow|jax|scikit-learn|scipy|spss|stata|sas|graphpad\s+prism|matlab|r\s+software|r\s+package)\b|'
            r'使用\s*(?:R|SPSS|Python|PyTorch|MATLAB)',
            re.I,
        ),
        'remediation_missing': '补充核心分析软件、深度学习框架与统计包名称及精确版本号（如 Python 3.11、PyTorch 2.3.1、R 4.3.2、SPSS 27.0）。',
        'remediation_partial': '已提及软件或框架名称但未检出精确版本号，建议补充具体主次版本号以消除版本漂移风险。',
    },
    {
        'facet': 'data_processing_steps',
        'label': '数据预处理与清洗步骤',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:normaliz(?:ed|ation|ing)|standardiz(?:ed|ation|ing)|z-?score|imput(?:ed|ation)|'
            r'missing\s+values?\s+(?:were|are)\s+(?:imputed|handled|removed)|tokeniz(?:ed|ation)|'
            r'bandpass\s+filter|artifact\s+removal|deduplicat(?:ed|ion)|data\s+(?:cleaning|preprocessing|augmentation)|'
            r'resampl(?:ed|ing)|log[- ]?transform(?:ed|ation)?|quality\s+control)\b|'
            r'数据预处理|数据清洗|标准化|归一化|缺失值(?:插补|填补|处理)|去重|滤波|数据增强|质量控制',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:preprocessed|cleaned\s+data|data\s+processing)\b|预处理|清洗后', re.I),
        'remediation_missing': '详述原始数据到分析数据的完整转换步骤（缺失值处理、归一化/标准化方式、异常值处理、分词/滤波与质量控制）。',
        'remediation_partial': '已提及经过预处理，但缺少具体变换方法与缺失值处理策略，建议补充可复现的逐步流程。',
    },
    {
        'facet': 'exclusion_criteria',
        'label': '样本纳入与排除标准',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:exclusion\s+criteria|inclusion\s+criteria|inclusion\s+and\s+exclusion|'
            r'excluded\s+(?:if|due\s+to|because|from|\d+)|filtered\s+out|dropped\s+due\s+to|'
            r'eligible\s+(?:patients?|participants?|subjects?)|consort\s+diagram|attrition)\b|'
            r'纳入标准|排除标准|纳排标准|剔除(?:了|标准)|排除(?:了|标准)|失访',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:excluded|removed\s+samples?|outliers?\s+removed)\b|剔除|筛选后', re.I),
        'remediation_missing': '明确写明样本纳入与排除标准（包括剔除原因、各阶段剔除样本数及最终分析样本流向）。',
        'remediation_partial': '已提及剔除部分样本，建议补齐明确的排除判定规则与各步剔除数量（必要时附样本筛选流程图）。',
    },
    {
        'facet': 'sample_provenance',
        'label': '样本与数据来源溯源',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:recruited\s+from|collected\s+(?:at|from)|enrolled\s+(?:at|from)|obtained\s+from|'
            r'downloaded\s+from|accession\s+(?:number|code|id)|GEO|TCGA|MIMIC|UK\s+Biobank|'
            r'public(?:ly)?\s+(?:available\s+)?(?:dataset|corpus|benchmark)|hospital|medical\s+center|'
            r'qasper|squad|imagenet|cifar|arxiv|pubmed)\b|'
            r'样本来源|数据来源|采集自|招募自|收集于|公开数据集|队列来源|医院|数据库',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:dataset|corpus|cohort|site|center)\b|数据集|队列|站点', re.I),
        'remediation_missing': '注明样本/数据来源机构、采集时间窗口、公开库名称及版本号/Accession 编号。',
        'remediation_partial': '已提及数据集或队列，但缺少来源机构、采集时间跨度或版本/获取标识，建议补充完整溯源信息。',
    },
    {
        'facet': 'statistical_methods',
        'label': '统计分析方法与检验口径',
        'missing_severity': 'high',
        'full_pattern': re.compile(
            r'\b(?:t[- ]?test|ANOVA|chi[- ]?square|fisher\'?s?\s+exact|mann[- ]?whitney|wilcoxon|'
            r'kruskal[- ]?wallis|cox\s+(?:proportional|regression)|kaplan[- ]?meier|log[- ]?rank|'
            r'logistic\s+regression|linear\s+regression|mixed[- ]?effects?|bonferroni|benjamini[- ]?hochberg|'
            r'two[- ]?sided|two[- ]?tailed|significance\s+(?:level|threshold)|alpha\s*=\s*0\.05|'
            r'confidence\s+interval|bootstrap)\b|'
            r't\s*检验|方差分析|卡方检验|秩和检验|逻辑回归|线性回归|Cox\s*回归|双侧检验|显著性水平|置信区间|多重比较校正',
            re.I,
        ),
        'partial_pattern': re.compile(r'\b(?:p\s*[<≤=]\s*0\.\d+|statistically\s+significant|statistical\s+analysis)\b|统计分析|显著性', re.I),
        'remediation_missing': '在 Methods 中专设统计分析小节，说明具体检验方法、双侧/单侧口径、显著性阈值、多重比较校正及不确定性估计方法。',
        'remediation_partial': '仅检出 p 值或泛称统计分析，未明确具体假设检验名称与单/双侧或校正口径，建议补全统计方法细节。',
    },
    {
        'facet': 'code_data_access',
        'label': '代码、模型与数据可获取性',
        'missing_severity': 'medium',
        'full_pattern': re.compile(
            r'https?://(?:www\.)?(?:github\.com|gitlab\.com|zenodo\.org|osf\.io|figshare\.com|'
            r'huggingface\.co|datadryad\.org|kaggle\.com|bitbucket\.org)/[^\s)\]}"\'，。；]+|'
            r'\b(?:doi:\s*10\.\d{4,9}/\S+|publicly\s+available\s+at|freely\s+available\s+at|'
            r'open[- ]?source\s+repository)\b|'
            r'代码(?:已)?开源(?:于|地址)|数据(?:已)?公开获取(?:于|地址)|开源仓库',
            re.I,
        ),
        'partial_pattern': re.compile(
            r'\b(?:available\s+(?:from\s+the\s+authors?\s+)?upon\s+reasonable\s+request|'
            r'will\s+be\s+(?:released|made\s+available)\s+(?:upon|after)\s+(?:acceptance|publication)|'
            r'data\s+availability|code\s+availability)\b|'
            r'合理请求下提供|录用后开源|发表后公开|数据可用性|代码可用性',
            re.I,
        ),
        'remediation_missing': '补充 Data Availability 与 Code Availability 声明，提供公开仓库 URL/DOI 或受控访问申请条件与审批路径。',
        'remediation_partial': '当前仅为“应请求提供”或“录用后公开”类延迟表述，建议在条件允许时补充持久仓库链接/DOI 或明确受控数据申请流程。',
    },
)


def audit_reproducibility_gaps(
    document: dict[str, Any],
    *,
    consistency_network: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit all 8 Section-5.3 reproducibility facets on top of V6's reproducibility_profile."""
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('audit_reproducibility_gaps 需要包含 manuscript 对象的有效文档。')

    _, cn = _ensure_consistency_and_review(document, None, consistency_network)
    paragraphs = _paragraphs(document)
    para_sections: dict[str, str] = cn.get('paragraph_sections', {})
    exp = _as_dict(document.get('experiment'))

    gaps: list[dict[str, Any]] = []
    for spec in _REPRO_53_SPECS:
        facet_key = spec['facet']
        full_pat: re.Pattern[str] = spec['full_pattern']
        part_pat: re.Pattern[str] = spec['partial_pattern']

        full_locs: list[dict[str, Any]] = []
        part_locs: list[dict[str, Any]] = []

        for p in paragraphs:
            pid = p['id']
            if p.get('kind') in ('heading', 'reference', 'code'):
                continue
            sec = para_sections.get(pid, 'body')
            if sec == 'references':
                continue
            text = str(p.get('text') or '')
            mf = full_pat.search(text)
            if mf:
                if len(full_locs) < 5:
                    lo = max(0, mf.start() - 40)
                    hi = min(len(text), mf.end() + 70)
                    full_locs.append({
                        'paragraph_id': pid,
                        'section': sec,
                        'section_label': SECTION_LABELS.get(sec, sec),
                        'matched_text': mf.group(0),
                        'excerpt': _excerpt(text[lo:hi], 160),
                        'label': f'§{pid} ({SECTION_LABELS.get(sec, sec)})',
                    })
            else:
                mp = part_pat.search(text)
                if mp and len(part_locs) < 5:
                    lo = max(0, mp.start() - 40)
                    hi = min(len(text), mp.end() + 70)
                    part_locs.append({
                        'paragraph_id': pid,
                        'section': sec,
                        'section_label': SECTION_LABELS.get(sec, sec),
                        'matched_text': mp.group(0),
                        'excerpt': _excerpt(text[lo:hi], 160),
                        'label': f'§{pid} ({SECTION_LABELS.get(sec, sec)})',
                    })

        # Structured fallback for sample_provenance when experiment.sites is provided
        if facet_key == 'sample_provenance' and not full_locs and not part_locs and _as_list(exp.get('sites')):
            part_locs.append({
                'paragraph_id': 'experiment.sites',
                'section': 'experiments',
                'section_label': SECTION_LABELS['experiments'],
                'matched_text': ', '.join(str(s) for s in exp['sites'][:3]),
                'excerpt': f"experiment.sites: {', '.join(str(s) for s in exp['sites'][:4])}",
                'label': 'experiment.sites',
            })

        if full_locs:
            detected_status = 'detected'
            status_label = '已检出完整描述'
            severity = 'info'
            locators = full_locs
            remediation = '已检出相关复现描述，投稿前请确认与代码、补充材料及附录版本保持一致。'
        elif part_locs:
            detected_status = 'partial'
            status_label = '部分检出（需补充关键细节）'
            severity = 'medium'
            locators = part_locs
            remediation = spec['remediation_partial']
        else:
            detected_status = 'not_detected'
            status_label = REPRODUCIBILITY_ABSENT_LABEL
            severity = spec['missing_severity']
            locators = []
            remediation = spec['remediation_missing']

        gaps.append({
            'facet': facet_key,
            'label': spec['label'],
            'severity': severity,
            'detected_status': detected_status,
            'status_label': status_label,
            'is_gap': detected_status != 'detected',
            'evidence_locators': locators,
            'matched_paragraph_ids': [loc['paragraph_id'] for loc in locators],
            'remediation_action': remediation,
        })

    detected_count = sum(1 for g in gaps if g['detected_status'] == 'detected')
    partial_count = sum(1 for g in gaps if g['detected_status'] == 'partial')
    missing_count = sum(1 for g in gaps if g['detected_status'] == 'not_detected')
    actionable_gaps = [g for g in gaps if g['is_gap']]

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'gaps': gaps,
        'actionable_gaps': actionable_gaps,
        'v6_reproducibility_profile': cn.get('reproducibility_profile', {}),
        'summary': {
            'total_facets': len(gaps),
            'detected_count': detected_count,
            'partial_count': partial_count,
            'missing_count': missing_count,
            'actionable_gap_count': len(actionable_gaps),
            'high_severity_gaps': sum(1 for g in actionable_gaps if g['severity'] == 'high'),
        },
        'honesty_notice': (
            '可复现性缺口清单基于双语确定性规则扫描当前载入正文；'
            '“未检出描述（不直接判定为错误）”仅表示正文未匹配常见表述，细节可能位于附录或外部仓库。'
        ),
    }


# ===========================================================================
# 4a. Venue Template Diff Alert
# ===========================================================================

_CONSTRAINT_READINESS_MAP: dict[str, list[str]] = {
    'max_words': ['manuscript_word_limit', 'venue_template'],
    'abstract_max_words': ['abstract_length', 'abstract_body', 'venue_template'],
    'abstract_structure': ['abstract_structure_check', 'abstract_body', 'venue_template'],
    'citation_style': ['citation_style_check', 'body_references', 'venue_template'],
    'supplementary_requirements': ['supplementary_checklist', 'supplementary_materials', 'venue_template'],
}

_STATEMENT_READINESS_MAP: dict[str, list[str]] = {
    'ethics_irb': ['ethics_irb', 'ethics_statements'],
    'data_code_availability': ['data_code_availability', 'ethics_statements', 'code_data_access'],
    'conflict_of_interest': ['conflict_of_interest', 'ethics_statements'],
    'author_contributions': ['author_contributions', 'author_info'],
    'limitations': ['limitations_discussion', 'body_conclusion'],
    'reproducibility': ['reproducibility_essentials', 'methods_results'],
}


def diff_venue_templates(
    old_template: dict[str, Any],
    new_template: dict[str, Any],
) -> dict[str, Any]:
    """Compare two venue templates and emit structured diff alerts & affected readiness items.

    Explicitly tags `is_official_requirement: False` for `reference_guide` and `user_custom`.
    """
    if not isinstance(old_template, dict) or not isinstance(new_template, dict):
        raise ValueError('diff_venue_templates 需要两个有效的模板字典。')

    old_auth = str(old_template.get('template_authority') or 'reference_guide').strip()
    new_auth = str(new_template.get('template_authority') or 'reference_guide').strip()
    is_official = False if (old_auth in ('reference_guide', 'user_custom') or new_auth in ('reference_guide', 'user_custom')) else False

    changes: list[dict[str, Any]] = []
    affected: set[str] = set()

    def record_change(
        field: str,
        change_type: str,
        old_val: Any,
        new_val: Any,
        severity: str,
        impacted: list[str],
        detail: str,
    ) -> None:
        affected.update(impacted)
        changes.append({
            'field': field,
            'change_type': change_type,
            'old_value': copy.deepcopy(old_val),
            'new_value': copy.deepcopy(new_val),
            'severity': severity,
            'affected_readiness_items': list(dict.fromkeys(impacted)),
            'detail': detail,
            'template_authority': new_auth,
            'is_official_requirement': is_official,
        })

    # Metadata version & updated_at
    old_ver = str(old_template.get('version') or '')
    new_ver = str(new_template.get('version') or '')
    if old_ver != new_ver:
        record_change(
            'version', 'modified', old_ver, new_ver, 'info', ['venue_template'],
            f'参考模板版本由 {old_ver or "(空)"} 变更为 {new_ver or "(空)"}。',
        )

    old_upd = str(old_template.get('updated_at') or '')
    new_upd = str(new_template.get('updated_at') or '')
    if old_upd != new_upd:
        record_change(
            'updated_at', 'modified', old_upd, new_upd, 'info', ['venue_template'],
            f'参考模板更新日期由 {old_upd or "(空)"} 变更为 {new_upd or "(空)"}。',
        )

    # Constraints diff
    old_c = _as_dict(old_template.get('constraints'))
    new_c = _as_dict(new_template.get('constraints'))
    for ck in sorted(set(old_c) | set(new_c)):
        ov = old_c.get(ck)
        nv = new_c.get(ck)
        if ov == nv:
            continue
        impacted = list(_CONSTRAINT_READINESS_MAP.get(ck, ['venue_template']))
        if ck not in old_c:
            ctype, sev = 'added', 'attention'
            msg = f'新增约束项 constraints.{ck} = {nv}。'
        elif ck not in new_c:
            ctype, sev = 'removed', 'info'
            msg = f'移除约束项 constraints.{ck}（原值 {ov}）。'
        else:
            ctype = 'modified'
            # Tighter word limits are breaking/attention
            if ck in ('max_words', 'abstract_max_words') and isinstance(ov, int) and isinstance(nv, int) and nv < ov:
                sev = 'breaking'
                msg = f'篇幅上限收紧：constraints.{ck} 从 {ov} 降至 {nv}。'
            else:
                sev = 'attention'
                msg = f'约束项变更：constraints.{ck} 由 {ov} 改为 {nv}。'
        record_change(f'constraints.{ck}', ctype, ov, nv, sev, impacted, msg)

    # Required statements diff
    old_stmts = {str(s).strip().lower(): str(s).strip() for s in _as_list(old_template.get('required_statements')) if str(s).strip()}
    new_stmts = {str(s).strip().lower(): str(s).strip() for s in _as_list(new_template.get('required_statements')) if str(s).strip()}
    for sk in sorted(set(new_stmts) - set(old_stmts)):
        impacted = list(_STATEMENT_READINESS_MAP.get(sk, [f'custom_stmt_{sk}', 'ethics_statements', 'venue_template']))
        record_change(
            f'required_statements.{sk}', 'added', None, new_stmts[sk], 'breaking', impacted,
            f'新增必查声明项「{new_stmts[sk]}」，需重新核查稿件是否包含对应声明。',
        )
    for sk in sorted(set(old_stmts) - set(new_stmts)):
        impacted = list(_STATEMENT_READINESS_MAP.get(sk, [f'custom_stmt_{sk}', 'venue_template']))
        record_change(
            f'required_statements.{sk}', 'removed', old_stmts[sk], None, 'info', impacted,
            f'移除原必查声明项「{old_stmts[sk]}」。',
        )

    # Requirements diff (by requirement_id)
    old_reqs = {
        str(r.get('requirement_id')): r
        for r in _as_list(old_template.get('requirements'))
        if isinstance(r, dict) and r.get('requirement_id')
    }
    new_reqs = {
        str(r.get('requirement_id')): r
        for r in _as_list(new_template.get('requirements'))
        if isinstance(r, dict) and r.get('requirement_id')
    }
    for rid in sorted(set(new_reqs) - set(old_reqs)):
        r = new_reqs[rid]
        sev = 'breaking' if r.get('severity') == 'blocking' else 'attention'
        record_change(
            f'requirements.{rid}', 'added', None, r.get('title', rid), sev, [rid, 'venue_template'],
            f'新增核查要求「{r.get("title", rid)}」（级别：{r.get("severity", "major")}）。',
        )
    for rid in sorted(set(old_reqs) - set(new_reqs)):
        r = old_reqs[rid]
        record_change(
            f'requirements.{rid}', 'removed', r.get('title', rid), None, 'info', [rid, 'venue_template'],
            f'移除核查要求「{r.get("title", rid)}」。',
        )
    for rid in sorted(set(old_reqs) & set(new_reqs)):
        ro, rn = old_reqs[rid], new_reqs[rid]
        if ro.get('severity') != rn.get('severity') or ro.get('params') != rn.get('params') or ro.get('required') != rn.get('required'):
            sev = 'breaking' if (rn.get('severity') == 'blocking' and ro.get('severity') != 'blocking') else 'attention'
            record_change(
                f'requirements.{rid}', 'modified',
                {'severity': ro.get('severity'), 'required': ro.get('required'), 'params': ro.get('params')},
                {'severity': rn.get('severity'), 'required': rn.get('required'), 'params': rn.get('params')},
                sev, [rid, 'venue_template'],
                f'核查要求「{rn.get("title", rid)}」的参数、必需性或严重度发生变更。',
            )

    if any(c['severity'] == 'breaking' for c in changes):
        alert_level = 'breaking'
    elif any(c['severity'] == 'attention' for c in changes):
        alert_level = 'attention'
    elif changes:
        alert_level = 'info'
    else:
        alert_level = 'none'

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'old_template_id': str(old_template.get('id') or ''),
        'new_template_id': str(new_template.get('id') or ''),
        'old_version': old_ver,
        'new_version': new_ver,
        'old_updated_at': old_upd,
        'new_updated_at': new_upd,
        'old_template_authority': old_auth,
        'new_template_authority': new_auth,
        'is_official_requirement': is_official,
        'has_changes': bool(changes),
        'alert_level': alert_level,
        'change_count': len(changes),
        'changes': changes,
        'affected_readiness_items': sorted(affected),
        'honesty_notice': (
            '模板差异告警仅反映本地参考模板（reference_guide）或用户自定义模板（user_custom）之间的配置变更，'
            'is_official_requirement=False，不代表期刊或会议官方投稿须知的权威更新；投稿前请以官网最新指南为准。'
        ),
    }


# ===========================================================================
# 4b. Submission Delivery Package Checklist (9 Submission Items)
# ===========================================================================

_BUNDLE_PATTERNS: dict[str, re.Pattern[str]] = {
    'main_manuscript': re.compile(r'(?:manuscript|main(?:_paper|_text)?|paper|article|draft|正文|主稿)', re.I),
    'figures': re.compile(r'(?:^fig(?:ure)?s?[_\-\s\d.]|图[_\-\s\d]|extended_data_fig)', re.I),
    'supplementary': re.compile(r'(?:supp(?:lement(?:ary|al)?)?|appendix|extended[_\s-]?data|reporting[_\s-]?summary|补充材料|附录)', re.I),
    'cover_letter': re.compile(r'(?:cover[_\s-]?letter|投稿信)', re.I),
    'author_statement': re.compile(r'(?:author[_\s-]?(?:statement|contrib(?:ution)?s?)|credit|authorship|作者贡献)', re.I),
    'ethics_statement': re.compile(r'(?:ethics|irb|iacuc|consent|approval|伦理)', re.I),
    'data_statement': re.compile(r'(?:data[_\s-]?(?:statement|availability)|code[_\s-]?availability|数据(?:可用性|声明)|代码可用性)', re.I),
    'coi_statement': re.compile(r'(?:coi|conflict[_\s-]?of[_\s-]?interest|competing[_\s-]?interest|icmje|disclosure|利益冲突)', re.I),
    'rebuttal_letter': re.compile(r'(?:rebuttal|response[_\s-]?to[_\s-]?reviewers?|point[_\s-]?by[_\s-]?point|回复信|返修说明)', re.I),
}

_DISALLOWED_EXTS = {'.exe', '.bat', '.cmd', '.sh', '.tmp', '.bak', '.ds_store'}


def _normalize_bundle_inputs(submission_files: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if submission_files is None:
        return records
    if isinstance(submission_files, dict):
        for key, val in submission_files.items():
            k_str = str(key).strip()
            if val is None or val is False:
                continue
            if val is True:
                records.append({'name': k_str, 'role': k_str if k_str in _BUNDLE_PATTERNS else '', 'size_bytes': None})
            elif isinstance(val, str):
                records.append({'name': val.strip(), 'role': k_str if k_str in _BUNDLE_PATTERNS else '', 'size_bytes': None})
            elif isinstance(val, dict):
                entry = dict(val)
                entry.setdefault('name', str(entry.get('path') or entry.get('filename') or k_str))
                if not entry.get('role') and k_str in _BUNDLE_PATTERNS:
                    entry['role'] = k_str
                records.append(entry)
            elif isinstance(val, list):
                for sub in val:
                    if isinstance(sub, str) and sub.strip():
                        records.append({'name': sub.strip(), 'role': k_str if k_str in _BUNDLE_PATTERNS else '', 'size_bytes': None})
                    elif isinstance(sub, dict):
                        entry = dict(sub)
                        entry.setdefault('name', str(entry.get('path') or entry.get('filename') or ''))
                        if not entry.get('role') and k_str in _BUNDLE_PATTERNS:
                            entry['role'] = k_str
                        records.append(entry)
    elif isinstance(submission_files, (list, tuple)):
        for item in submission_files:
            if isinstance(item, str) and item.strip():
                records.append({'name': item.strip(), 'role': '', 'size_bytes': None})
            elif isinstance(item, dict):
                entry = dict(item)
                entry.setdefault('name', str(entry.get('path') or entry.get('filename') or ''))
                records.append(entry)
    else:
        raise ValueError('submission_files 必须为文件名列表、文件描述符列表或角色映射字典。')
    return records


def _classify_bundle_file(rec: dict[str, Any]) -> str | None:
    role = str(rec.get('role') or '').strip().lower()
    if role in _BUNDLE_PATTERNS:
        return role
    name = Path(str(rec.get('name') or '')).name
    ext = Path(name).suffix.lower()
    # Check specific roles before generic manuscript/figures
    for item_key in (
        'rebuttal_letter', 'cover_letter', 'author_statement', 'ethics_statement',
        'data_statement', 'coi_statement', 'supplementary', 'figures', 'main_manuscript',
    ):
        if _BUNDLE_PATTERNS[item_key].search(name):
            return item_key
    if ext in ('.png', '.tif', '.tiff', '.eps', '.svg', '.jpg', '.jpeg'):
        return 'figures'
    if ext in ('.tex', '.docx', '.pdf'):
        return 'main_manuscript'
    return None


def check_submission_delivery_bundle(submission_files: Any) -> dict[str, Any]:
    """Inspect presence & structural format rules for 9 standard submission delivery items.

    ALWAYS sets `presence_does_not_imply_content_compliance: True`.
    """
    records = _normalize_bundle_inputs(submission_files)
    by_item: dict[str, list[dict[str, Any]]] = {key: [] for key, _, _, _ in SUBMISSION_BUNDLE_ITEMS}
    unmatched_files: list[str] = []
    structural_warnings: list[str] = []

    seen_names: dict[str, int] = {}
    for rec in records:
        name = str(rec.get('name') or '').strip()
        if not name:
            continue
        base = Path(name).name
        seen_names[base.lower()] = seen_names.get(base.lower(), 0) + 1
        ext = Path(base).suffix.lower()
        size_bytes = rec.get('size_bytes')
        if ext in _DISALLOWED_EXTS:
            structural_warnings.append(f'文件「{base}」包含不建议提交的可执行或临时扩展名 ({ext})。')
        if isinstance(size_bytes, int) and size_bytes == 0:
            structural_warnings.append(f'文件「{base}」字节数为 0（空文件）。')
        role = _classify_bundle_file(rec)
        if role and role in by_item:
            by_item[role].append({
                'name': base,
                'raw_name': name,
                'ext': ext,
                'size_bytes': size_bytes if isinstance(size_bytes, int) else None,
            })
        else:
            unmatched_files.append(base)

    for dup_name, cnt in seen_names.items():
        if cnt > 1:
            structural_warnings.append(f'交付包中存在 {cnt} 个同名文件「{dup_name}」，易导致投稿系统覆盖或混淆。')

    items_out: list[dict[str, Any]] = []
    for item_key, label, required_default, allowed_exts in SUBMISSION_BUNDLE_ITEMS:
        matched = by_item[item_key]
        item_issues: list[str] = []
        for f in matched:
            if f['ext'] and f['ext'] not in allowed_exts:
                item_issues.append(f'文件「{f["name"]}」扩展名 {f["ext"]} 不在推荐格式 {", ".join(allowed_exts)} 内。')
            if f['size_bytes'] == 0:
                item_issues.append(f'文件「{f["name"]}」为空文件（0 字节）。')

        if matched and not item_issues:
            status = 'present'
            detail = f'已检出 {len(matched)} 个匹配文件（{", ".join(f["name"] for f in matched[:3])}），文件存在性与扩展名格式通过基础检查；但文件存在绝不代表内容已符合期刊合规要求。'
        elif matched and item_issues:
            status = 'structural_warning'
            detail = '；'.join(item_issues)
        elif required_default:
            status = 'missing'
            detail = f'交付包中未检出「{label}」对应的文件。'
        else:
            status = 'not_provided'
            detail = f'未检出「{label}」（初投或无补充材料时可能为可选项，返修阶段请务必核验）。'

        items_out.append({
            'item_id': item_key,
            'label': label,
            'required_by_default': required_default,
            'present': bool(matched),
            'status': status,
            'matched_files': matched,
            'allowed_extensions': list(allowed_exts),
            'structural_issues': item_issues,
            'detail': detail,
            'presence_does_not_imply_content_compliance': True,
        })

    present_count = sum(1 for it in items_out if it['present'])
    missing_required = [it['item_id'] for it in items_out if it['status'] == 'missing']
    warning_items = [it['item_id'] for it in items_out if it['status'] == 'structural_warning']

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'presence_does_not_imply_content_compliance': True,
        'items': items_out,
        'unmatched_files': unmatched_files,
        'structural_warnings': structural_warnings,
        'summary': {
            'total_checklist_items': len(items_out),
            'present_count': present_count,
            'missing_required_count': len(missing_required),
            'missing_required_items': missing_required,
            'structural_warning_count': len(warning_items) + len(structural_warnings),
            'total_files_inspected': len(records),
        },
        'honesty_notice': (
            '投稿交付包核查仅验证 9 类常见投稿材料的文件存在性、命名匹配、扩展名与非空字节状态；'
            'presence_does_not_imply_content_compliance=True —— 文件存在绝不代表内容已通过伦理、利益冲突、数据合规或同行评议实质审查。'
        ),
    }


# ===========================================================================
# 4c. Pre-Submission 12-Area Unified Deep Quality Audit
# ===========================================================================

def _dedupe_locs(locs: list[str], limit: int = 8) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in locs:
        s = str(x or '').strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _anchor_pids_from_dim(dim: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for a in _as_list(dim.get('evidence_anchors')):
        if isinstance(a, dict):
            pid = a.get('paragraph_id') or a.get('ref')
            if isinstance(pid, str) and pid.strip():
                out.append(pid.strip())
    return out


def run_deep_quality_audit(
    document: dict[str, Any],
    *,
    review: dict[str, Any] | None = None,
    figures_report: dict[str, Any] | None = None,
    venue_template_id: str = 'generic_preprint_v1',
    custom_template: dict[str, Any] | None = None,
    old_template: dict[str, Any] | None = None,
    submission_files: Any = None,
    rebuttal_report: dict[str, Any] | None = None,
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run unified V7 Deep Research Quality & 12-Area Pre-Submission Consistency Audit."""
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('run_deep_quality_audit 需要包含 manuscript 对象的有效文档。')

    effective_review, cn = _ensure_consistency_and_review(document, review, None)
    readiness = evaluate_submission_readiness(document, review=effective_review)
    dims_by_id = {
        str(d.get('id')): d
        for d in _as_list(readiness.get('dimensions'))
        if isinstance(d, dict) and d.get('id')
    }

    claim_strength = analyze_claim_strength(document, review=effective_review, consistency_network=cn)
    stat_audit = audit_statistical_reporting(document, review=effective_review, figures_report=figures_report)
    repro_gaps = audit_reproducibility_gaps(document, consistency_network=cn)

    venue_gap = evaluate_venue_gap_analysis(
        document,
        review=effective_review,
        template_id=venue_template_id,
        custom_template=custom_template,
        project_id=project_id,
        db_path=db_path,
    )

    template_diff: dict[str, Any] | None = None
    if isinstance(old_template, dict):
        current_tpl = (
            custom_template
            if isinstance(custom_template, dict)
            else (get_template(venue_template_id, project_id=project_id, db_path=db_path) or BUILTIN_TEMPLATES['generic_preprint_v1'])
        )
        template_diff = diff_venue_templates(old_template, current_tpl)

    delivery_bundle: dict[str, Any] | None = (
        check_submission_delivery_bundle(submission_files)
        if submission_files is not None
        else None
    )

    para_sections: dict[str, str] = cn.get('paragraph_sections', {})
    sections_by_id = {s['id']: s for s in _as_list(cn.get('sections')) if isinstance(s, dict) and s.get('id')}
    ft_audit = _as_dict(cn.get('figure_table_audit'))
    claim_items = _as_list(claim_strength.get('items'))
    stat_checks = _as_list(stat_audit.get('checks'))
    repro_gap_items = _as_list(repro_gaps.get('actionable_gaps'))
    findings = _as_list((effective_review or {}).get('findings'))

    def make_area(
        area_id: str,
        title: str,
        status: str,
        issue_count: int,
        locators: list[str],
        summary_text: str,
        source_modules: list[str],
        action_hint: str,
    ) -> dict[str, Any]:
        return {
            'area_id': area_id,
            'title': title,
            'status': status,
            'issue_count': issue_count,
            'locators': _dedupe_locs(locators),
            'summary': summary_text,
            'source_modules': source_modules,
            'action_hint': action_hint,
        }

    areas: list[dict[str, Any]] = []

    # 1. abstract_body
    abs_sec = sections_by_id.get('abstract')
    abs_pids = set(_as_list(abs_sec.get('paragraph_ids'))) if abs_sec else set()
    abs_claims = [c for c in claim_items if c['locator'] in abs_pids]
    abs_findings = [
        f for f in findings
        if isinstance(f, dict) and f.get('status') == 'confirmed'
        and any(str(a.get('paragraph_id') or a.get('ref') or '') in abs_pids for a in _as_list(f.get('anchors')) if isinstance(a, dict))
    ]
    abs_issues = len(abs_claims) + len(abs_findings)
    if not abs_pids:
        areas.append(make_area(
            'abstract_body', '摘要与正文一致性', 'missing', 1, [],
            '未在结构化正文中独立识别出摘要章节，无法完成摘要-正文交叉比对。',
            ['consistency_network'], '确认稿件包含明确 Abstract/摘要 标题并重新导入核查。',
        ))
    elif abs_issues > 0:
        locs = [c['locator'] for c in abs_claims] + [f['id'] for f in abs_findings]
        areas.append(make_area(
            'abstract_body', '摘要与正文一致性', 'conflict', abs_issues, locs,
            f'摘要段落检出 {len(abs_claims)} 项主张强度风险与 {len(abs_findings)} 项已确认数值冲突。',
            ['deep_quality_engine:claim_strength', 'engine:review'],
            '核对摘要中的核心数值与结论措辞，确保与正文结果及证据边界完全一致。',
        ))
    else:
        areas.append(make_area(
            'abstract_body', '摘要与正文一致性', 'pass', 0, list(abs_pids)[:3],
            '摘要段落已定位，未检出摘要与正文之间的已确认冲突或过强断言风险。',
            ['consistency_network', 'deep_quality_engine:claim_strength'],
            '终稿前仍请逐字核对摘要与结果表核心数字。',
        ))

    # 2. body_conclusion
    concl_sec = sections_by_id.get('discussion')
    concl_pids = set(_as_list(concl_sec.get('paragraph_ids'))) if concl_sec else set()
    concl_risks = [
        c for c in claim_items
        if c['risk_type'] == 'limitation_conclusion_conflict' or c['locator'] in concl_pids
    ]
    obj_dim = _as_dict(dims_by_id.get('objective_conclusion_presence'))
    if concl_risks:
        locs = [c['locator'] for c in concl_risks]
        for c in concl_risks:
            locs.extend(_as_list(_as_dict(c.get('evidence_details')).get('related_locators')))
        areas.append(make_area(
            'body_conclusion', '正文与结论一致性', 'conflict', len(concl_risks), locs,
            f'结论/讨论部分检出 {len(concl_risks)} 项与正文证据或局限性相冲突的主张风险。',
            ['deep_quality_engine:claim_strength', 'submission_readiness'],
            '逐条核对结论断言与局限性章节，调降超出证据边界的措辞（绝不自动改写）。',
        ))
    elif obj_dim.get('status') != 'pass':
        areas.append(make_area(
            'body_conclusion', '正文与结论一致性', 'attention', 1, _anchor_pids_from_dim(obj_dim),
            str(obj_dim.get('detail') or '结论结构待完善。'),
            ['submission_readiness'], str(obj_dim.get('action_hint') or '补全结论章节并核对首尾一致。'),
        ))
    else:
        areas.append(make_area(
            'body_conclusion', '正文与结论一致性', 'pass', 0, _anchor_pids_from_dim(obj_dim) or list(concl_pids)[:2],
            '研究目标与结论结构闭环，未检出局限性-结论冲突或结论过度外推风险。',
            ['deep_quality_engine:claim_strength', 'submission_readiness'],
            '保持结论表述与方法局限一致。',
        ))

    # 3. body_tables
    tp_dim = _as_dict(dims_by_id.get('table_prose_consistency'))
    table_stat_conflicts = [c for c in stat_checks if c['status'] == 'conflict' and '#row' in str(c['locator'])]
    dangling_tabs = [d for d in _as_list(ft_audit.get('dangling_references')) if isinstance(d, dict) and d.get('kind') == 'table']
    unreferenced_tabs = [u for u in _as_list(ft_audit.get('unreferenced_items')) if isinstance(u, dict) and u.get('kind') == 'table']
    tab_issues = (1 if tp_dim.get('status') == 'attention' else 0) + len(table_stat_conflicts) + len(dangling_tabs) + len(unreferenced_tabs)
    if tp_dim.get('status') == 'not_applicable' and not table_stat_conflicts and not dangling_tabs:
        areas.append(make_area(
            'body_tables', '正文与表格一致性', 'not_applicable', 0, [],
            '当前稿件未提取到结构化表格。',
            ['submission_readiness', 'consistency_network'], '若原稿含表格请优先导入 LaTeX/DOCX。',
        ))
    elif tab_issues > 0:
        locs = (
            _anchor_pids_from_dim(tp_dim)
            + [c['locator'] for c in table_stat_conflicts]
            + [str(d.get('id')) for d in dangling_tabs]
            + [str(u.get('paragraph_id') or u.get('id')) for u in unreferenced_tabs]
        )
        areas.append(make_area(
            'body_tables', '正文与表格一致性',
            'conflict' if (tp_dim.get('status') == 'attention' or table_stat_conflicts) else 'attention',
            tab_issues, locs,
            f'正文-表格核查发现 {tab_issues} 项问题（含数值/统计冲突 {len(table_stat_conflicts)} 项、悬空/未引用表 {len(dangling_tabs) + len(unreferenced_tabs)} 项）。',
            ['submission_readiness', 'consistency_network', 'deep_quality_engine:statistical_reporting'],
            '同步修正正文、表格单元格及表格交叉引用编号。',
        ))
    else:
        areas.append(make_area(
            'body_tables', '正文与表格一致性', 'pass', 0, _anchor_pids_from_dim(tp_dim),
            '结构化表格与正文数值及交叉引用一致。',
            ['submission_readiness', 'consistency_network'], '修改表格后请重跑核查。',
        ))

    # 4. body_figures
    dangling_figs = [d for d in _as_list(ft_audit.get('dangling_references')) if isinstance(d, dict) and d.get('kind') == 'figure']
    unreferenced_figs = [u for u in _as_list(ft_audit.get('unreferenced_items')) if isinstance(u, dict) and u.get('kind') == 'figure']
    fig_stat_conflicts = [
        c for c in stat_checks
        if c['status'] == 'conflict' and any(m.get('source') == 'figure' for m in _as_list(_as_dict(c.get('evidence')).get('mentions')))
    ]
    def_figs = _as_list(ft_audit.get('defined_figures'))
    fig_issues = len(dangling_figs) + len(unreferenced_figs) + len(fig_stat_conflicts)
    if not def_figs and not dangling_figs and not figures_report:
        areas.append(make_area(
            'body_figures', '正文与插图一致性', 'not_applicable', 0, [],
            '未在正文中检出插图定义或外部图表分析报告。',
            ['consistency_network'], '如含插图，请确认采用标准 Figure N / 图 N 图注并可附带图表核查报告。',
        ))
    elif fig_issues > 0:
        locs = (
            [str(d.get('id')) for d in dangling_figs]
            + [str(u.get('paragraph_id') or u.get('id')) for u in unreferenced_figs]
            + [c['locator'] for c in fig_stat_conflicts]
        )
        areas.append(make_area(
            'body_figures', '正文与插图一致性',
            'conflict' if fig_stat_conflicts else 'attention',
            fig_issues, locs,
            f'插图核查检出 {fig_issues} 项不一致（悬空图引用 {len(dangling_figs)}、未引用图 {len(unreferenced_figs)}、图文数值冲突 {len(fig_stat_conflicts)}）。',
            ['consistency_network', 'deep_quality_engine:statistical_reporting'],
            '核对正文图编号引用与图注/图表数据值。',
        ))
    else:
        fig_locs = [str(f.get('paragraph_id') or f.get('id')) for f in def_figs[:4]]
        areas.append(make_area(
            'body_figures', '正文与插图一致性', 'pass', 0, fig_locs,
            f'已核对 {len(def_figs)} 幅插图引用与图文一致性，未发现冲突。',
            ['consistency_network', 'deep_quality_engine:statistical_reporting'],
            '投稿前确认插图分辨率、字体与色盲友好度。',
        ))

    # 5. body_references
    ref_dim = _as_dict(dims_by_id.get('reference_metadata'))
    ref_status = 'pass' if ref_dim.get('status') == 'pass' else ('missing' if ref_dim.get('status') == 'missing_declaration' else 'attention')
    areas.append(make_area(
        'body_references', '正文与参考文献一致性', ref_status,
        0 if ref_status == 'pass' else 1,
        _anchor_pids_from_dim(ref_dim),
        str(ref_dim.get('detail') or '参考文献核查完成。'),
        ['submission_readiness', 'engine:review'],
        str(ref_dim.get('action_hint') or '核对所有正文引用与参考文献元数据及全文支持关系。'),
    ))

    # 6. methods_results
    sample_dim = _as_dict(dims_by_id.get('sample_size_consistency'))
    method_claim_risks = [
        c for c in claim_items
        if c['risk_type'] in ('correlation_as_causation', 'observational_causal_language', 'exploratory_as_confirmatory', 'small_sample_overgeneralization')
    ]
    high_repro_gaps = [g for g in repro_gap_items if g['severity'] == 'high']
    mr_issues = (1 if sample_dim.get('status') == 'attention' else 0) + len(method_claim_risks) + len(high_repro_gaps)
    mr_locs = _anchor_pids_from_dim(sample_dim) + [c['locator'] for c in method_claim_risks]
    if sample_dim.get('status') == 'attention' or method_claim_risks:
        mr_status = 'conflict'
    elif high_repro_gaps or sample_dim.get('status') == 'missing_declaration':
        mr_status = 'attention'
    else:
        mr_status = 'pass'
    areas.append(make_area(
        'methods_results', '方法与结果一致性', mr_status, mr_issues, mr_locs,
        f'方法-结果核查：样本划分状态「{sample_dim.get("status_label", "未知")}」，方法-主张强度风险 {len(method_claim_risks)} 项，高优先级可复现缺口 {len(high_repro_gaps)} 项。',
        ['submission_readiness', 'deep_quality_engine:claim_strength', 'deep_quality_engine:reproducibility_gaps'],
        '确保方法设计、样本量划分与结果主张强度严格匹配，并补齐缺失的高优先级复现细节。',
    ))

    # 7. statistics_data
    stat_conflicts = [c for c in stat_checks if c['status'] == 'conflict']
    stat_reviews = [c for c in stat_checks if c['status'] in ('needs_review', 'not_recomputable')]
    stat_dim = _as_dict(dims_by_id.get('statistical_recomputation'))
    sd_locs = [c['locator'] for c in stat_conflicts] + [c['locator'] for c in stat_reviews[:3]] + _anchor_pids_from_dim(stat_dim)
    if stat_conflicts or stat_dim.get('status') == 'attention':
        sd_status = 'conflict'
    elif stat_reviews or stat_dim.get('status') == 'missing_declaration':
        sd_status = 'attention'
    else:
        sd_status = 'pass'
    areas.append(make_area(
        'statistics_data', '统计报告与实验数据一致性', sd_status,
        len(stat_conflicts) + len(stat_reviews), sd_locs,
        f'统计核查共 {len(stat_checks)} 项：冲突 {len(stat_conflicts)} 项、待审/缺原始数据 {len(stat_reviews)} 项（raw_data_provided={stat_audit["summary"]["raw_data_provided"]}）。',
        ['deep_quality_engine:statistical_reporting', 'submission_readiness'],
        '优先修复可直接复算的统计公式冲突（SE/SD/N、95% CI 与 p 值方向），无原始数据时请明示边界或补充数据。',
    ))

    # 8. ethics_statements
    eth_dims = [
        _as_dict(dims_by_id.get('ethics_irb_statement')),
        _as_dict(dims_by_id.get('conflict_of_interest')),
        _as_dict(dims_by_id.get('data_code_availability')),
    ]
    eth_missing = [d for d in eth_dims if d.get('status') == 'missing_declaration']
    eth_attn = [d for d in eth_dims if d.get('status') == 'attention']
    eth_locs = [pid for d in eth_dims for pid in _anchor_pids_from_dim(d)]
    if eth_missing:
        eth_status = 'missing'
    elif eth_attn:
        eth_status = 'attention'
    else:
        eth_status = 'pass'
    areas.append(make_area(
        'ethics_statements', '伦理、利益冲突与数据合规声明', eth_status,
        len(eth_missing) + len(eth_attn), eth_locs,
        f'伦理/COI/数据可用性 3 项合规声明中，未检出 {len(eth_missing)} 项、待完善 {len(eth_attn)} 项。',
        ['submission_readiness'],
        '补齐 IRB/伦理声明、利益冲突披露及数据/代码可用性声明，并确保正文与独立声明文件一致。',
    ))

    # 9. author_info
    auth_dim = _as_dict(dims_by_id.get('author_contributions'))
    auth_bundle_missing = bool(
        delivery_bundle
        and any(it['item_id'] == 'author_statement' and not it['present'] for it in delivery_bundle['items'])
    )
    if auth_dim.get('status') == 'pass' and not auth_bundle_missing:
        auth_status, auth_cnt = 'pass', 0
    elif auth_dim.get('status') == 'missing_declaration' or auth_bundle_missing:
        auth_status, auth_cnt = 'missing', 1
    else:
        auth_status, auth_cnt = 'attention', 1
    areas.append(make_area(
        'author_info', '作者署名、贡献与致谢信息', auth_status, auth_cnt, _anchor_pids_from_dim(auth_dim),
        str(auth_dim.get('detail') or '作者信息核查完成。') + ('（交付包未检出独立作者贡献声明文件）' if auth_bundle_missing else ''),
        ['submission_readiness'] + (['deep_quality_engine:delivery_bundle'] if delivery_bundle else []),
        str(auth_dim.get('action_hint') or '核对作者署名顺序与 CRediT 贡献声明。'),
    ))

    # 10. supplementary_materials
    supp_gap = next((g for g in _as_list(venue_gap.get('gaps')) if isinstance(g, dict) and g.get('requirement_id') == 'supplementary_checklist'), None)
    app_sec = sections_by_id.get('appendix')
    supp_bundle_present = bool(
        delivery_bundle
        and any(it['item_id'] == 'supplementary' and it['present'] for it in delivery_bundle['items'])
    )
    supp_locs = list(_as_list(app_sec.get('paragraph_ids'))[:3]) if app_sec else []
    if supp_gap:
        for loc in _as_list(_as_dict(supp_gap.get('basis')).get('locators')):
            if isinstance(loc, dict) and loc.get('paragraph_id'):
                supp_locs.append(str(loc['paragraph_id']))
    if supp_bundle_present or (supp_gap and supp_gap.get('status') == 'satisfied'):
        supp_status, supp_cnt = 'pass', 0
    elif supp_locs:
        supp_status, supp_cnt = 'attention', 1
    else:
        supp_status, supp_cnt = 'not_applicable', 0
    areas.append(make_area(
        'supplementary_materials', '补充材料与附录一致性', supp_status, supp_cnt, supp_locs,
        '已检出补充材料/附录引用或附件，仍需人工核对独立附件编号与匿名化。' if supp_locs or supp_bundle_present else '未检出补充材料或附录引用。',
        ['venue_templates', 'consistency_network'] + (['deep_quality_engine:delivery_bundle'] if delivery_bundle else []),
        '确认正文提及的每个 Supplementary Table/Figure 均在附件中存在且编号一致。',
    ))

    # 11. venue_template
    vg_sum = _as_dict(venue_gap.get('summary'))
    blocking_vg = int(vg_sum.get('blocking_gaps') or 0)
    actionable_vg = int(vg_sum.get('actionable_count') or 0)
    diff_breaking = bool(template_diff and template_diff.get('alert_level') == 'breaking')
    tpl_locs: list[str] = []
    for g in _as_list(venue_gap.get('gaps'))[:5]:
        if isinstance(g, dict) and g.get('status') != 'satisfied':
            for loc in _as_list(_as_dict(g.get('basis')).get('locators'))[:2]:
                if isinstance(loc, dict) and loc.get('paragraph_id'):
                    tpl_locs.append(str(loc['paragraph_id']))
    if blocking_vg > 0 or diff_breaking:
        vt_status = 'conflict'
    elif actionable_vg > 0 or (template_diff and template_diff.get('has_changes')):
        vt_status = 'attention'
    else:
        vt_status = 'pass'
    diff_note = f'；模板变更告警级别={template_diff["alert_level"]}（is_official_requirement=False）' if template_diff else ''
    areas.append(make_area(
        'venue_template', '目标期刊/会议参考模板适配', vt_status,
        actionable_vg + (template_diff['change_count'] if template_diff else 0), tpl_locs,
        f'参考模板「{venue_gap["template"]["name"]}」（is_official_requirement=False）检出阻断缺口 {blocking_vg} 项、待处理项 {actionable_vg} 项{diff_note}。',
        ['venue_templates'] + (['deep_quality_engine:template_diff'] if template_diff else []),
        '按参考模板缺口列表逐项补齐，并以期刊/会议官方最新作者指南为准。',
    ))

    # 12. rebuttal_completeness
    closure_dim = _as_dict(dims_by_id.get('open_findings_closure'))
    open_confirmed = sum(1 for f in findings if isinstance(f, dict) and f.get('status') == 'confirmed')
    open_unverified = sum(1 for f in findings if isinstance(f, dict) and f.get('status') in ('unverified', 'needs_verification'))
    reb_pending = 0
    reb_locs = _anchor_pids_from_dim(closure_dim)
    if isinstance(rebuttal_report, dict):
        reb_items = _as_list(rebuttal_report.get('items'))
        reb_pending = sum(
            1 for it in reb_items
            if isinstance(it, dict) and str(it.get('status') or '').lower() not in ('resolved', 'closed', 'addressed')
        )
        for it in reb_items[:4]:
            if isinstance(it, dict) and it.get('finding_id'):
                reb_locs.append(str(it['finding_id']))
    reb_bundle_present = bool(
        delivery_bundle
        and any(it['item_id'] == 'rebuttal_letter' and it['present'] for it in delivery_bundle['items'])
    )
    if open_confirmed > 0 or reb_pending > 0:
        reb_status = 'conflict'
        reb_cnt = open_confirmed + reb_pending
        reb_msg = f'尚有 {open_confirmed} 项已确认规则工单与 {reb_pending} 项未闭环审稿回复项未完成。'
    elif open_unverified > 0:
        reb_status = 'attention'
        reb_cnt = open_unverified
        reb_msg = f'已确认工单清零，另有 {open_unverified} 项待核实工单需作者留存人工核查说明。'
    elif rebuttal_report or reb_bundle_present or findings:
        reb_status = 'pass'
        reb_cnt = 0
        reb_msg = '已关联审稿回复与工单闭环检查通过。'
    else:
        reb_status = 'not_applicable'
        reb_cnt = 0
        reb_msg = '当前为初稿阶段且未载入审稿回复包，返修回复闭环暂不适用。'
    areas.append(make_area(
        'rebuttal_completeness', '审稿意见回复与修订闭环完整度', reb_status, reb_cnt, reb_locs,
        reb_msg,
        ['submission_readiness', 'engine:review'] + (['rebuttal_report'] if rebuttal_report else []),
        '返修提交前确保每条审稿意见均有明确修改锚点或诚实待补证标记，绝不虚报已解决。',
    ))

    area_status_counts: dict[str, int] = {'pass': 0, 'attention': 0, 'conflict': 0, 'missing': 0, 'not_applicable': 0}
    for a in areas:
        area_status_counts[a['status']] = area_status_counts.get(a['status'], 0) + 1

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'auto_rewrite_applied': False,
        'input_hash': digest(document),
        'manuscript_title': str(_as_dict(document.get('manuscript')).get('title') or '未命名稿件'),
        'claim_strength': claim_strength,
        'statistical_reporting': stat_audit,
        'reproducibility_gaps': repro_gaps,
        'consistency_12_areas': {
            'areas': areas,
            'areas_by_id': {a['area_id']: a for a in areas},
            'summary': {
                'total_areas': len(areas),
                **area_status_counts,
            },
        },
        'template_diff': template_diff,
        'delivery_bundle': delivery_bundle,
        'venue_gap_summary': venue_gap.get('summary', {}),
        'summary': {
            'claim_strength_risks': claim_strength['summary']['total_risks'],
            'statistical_conflicts': stat_audit['summary']['conflict_count'],
            'reproducibility_open_gaps': repro_gaps['summary']['actionable_gap_count'],
            'areas_total': len(areas),
            'areas_conflict': area_status_counts['conflict'],
            'areas_attention': area_status_counts['attention'],
            'areas_missing': area_status_counts['missing'],
            'areas_pass': area_status_counts['pass'],
        },
        'honesty_notice': HONESTY_NOTICE,
    }
