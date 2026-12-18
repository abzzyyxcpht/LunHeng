# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Round 2 Direction D — Deep Scientific Quality Engine V2.

100% deterministic, offline-first, read-only scientific quality audit engine
(0 LLM calls, 0 external network calls, 0 automatic manuscript rewrites,
0 misconduct accusations):

  1. Discipline & Study-Type Auto-Detection + Explicit Override:
     Supports all 5 built-in disciplines (`biomedical`, `clinical`,
     `engineering_cs`, `physical_chem_materials`, `social_psych`) plus
     registered custom disciplines, and 8 study types (`rct`, `observational`,
     `experimental_bench`, `ml_benchmark`, `materials_synthesis`, `survey_psych`,
     `meta_analysis`, `unknown`).
  2. Research Design Quality Audit (`audit_research_design`, 11 aspects):
     Strictly study-type aware (NEVER penalizes observational, ML benchmark,
     materials synthesis, or meta-analysis studies for lacking RCT randomization)
     and strictly honest (`not_reported` / `unverifiable` when info is absent).
  3. Statistical & Quantitative Method Audit (`audit_statistics_v2`, 12 items):
     Composes V7 `audit_statistical_reporting` without mutating it, extends with
     subgroup-sum & fraction consistency checks, and classifies EVERY check into
     3 mandatory epistemic classes:
       - `A_deterministic_math`
       - `B_context_supported_method_concern`
       - `C_specialist_judgment_required`
     Never claims raw statistical verification without raw data, and never
     judges study reliability solely by p-value.
  4. Claim Strength & Conclusion Boundary Analyzer (`analyze_claim_strength_v2`):
     Evaluates all 8 claim-evidence patterns and assigns every evaluated claim
     one of the exact 6 Claim Strength Levels:
       `Strongly Supported`, `Supported with Limitations`, `Partially Supported`,
       `Insufficient Evidence`, `Potentially Overstated`, `Not Verifiable`
     with `requires_human_confirmation=True`, `misconduct_claimed=False`, and
     `auto_rewrite_applied=False`.
  5. 10-Dimension Multi-Dimensional Quality Assessment (`evaluate_quality_dimensions_v2`):
     Evaluates all 10 quality dimensions independently (NO mechanical cross-discipline
     composite score hiding weaknesses).
  6. Targeted Incremental Recheck (`recheck_scientific_quality_v2`),
     Explainable Report Builder (`build_quality_report_v2`), and
     Zero-Hardcoding Benchmark Runner (`run_quality_benchmark_v2`).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time
from typing import Any

from .consistency_network import SECTION_LABELS, analyze_consistency_network
from .deep_quality_engine import (
    analyze_claim_strength,
    audit_reproducibility_gaps,
    audit_statistical_reporting,
)
from .engine import digest, review as run_engine_review, validate_input
from .quality_rules import (
    BUILTIN_DISCIPLINE_MODULES,
    VALID_STUDY_TYPES,
    QualityRuleStore,
    evaluate_rule_on_document,
)

SCHEMA_QUALITY_V2 = 'lunheng.scientific-quality.v8'
SCHEMA_QUALITY_BENCHMARK_V2 = 'lunheng.scientific-quality-benchmark.v8'

DEFAULT_BENCHMARK_CASES_PATH = (
    Path(__file__).resolve().parent.parent / 'evidence' / 'benchmark' / 'v8_quality_v2_cases.json'
)

HONESTY_NOTICE_V2 = (
    '《论衡》深度科研质量引擎 V2 完全在本机确定性运行（0 次大模型调用，0 次外部网络请求，'
    '绝不自动改写稿件原文，绝不凭强措辞指控学术不端）。'
    '所有缺失披露项均诚实标注为 not_reported（未报告，不代表作者未执行）或 unverifiable（无法验证）；'
    '不适用当前研究类型的规范（如观察性研究的 RCT 随机化条款）一律标记为 not_applicable 且绝不扣分；'
    '统计核查严格区分 A 类确定性数学事实、B 类语境支撑方法学风险与 C 类专家判断边界，'
    '无个体级原始数据时绝不宣称完成原始统计复算，且绝不唯 p 值判定研究可靠性。'
)

VALID_STAT_EPISTEMIC_CLASSES: tuple[str, ...] = (
    'A_deterministic_math',
    'B_context_supported_method_concern',
    'C_specialist_judgment_required',
)

STAT_EPISTEMIC_CLASS_LABELS: dict[str, str] = {
    'A_deterministic_math': 'A 类：确定性数学/结构化数据直接核验',
    'B_context_supported_method_concern': 'B 类：基于稿件逐字语境支撑的方法学关注点',
    'C_specialist_judgment_required': 'C 类：需领域/生物统计专家结合完整设计复核',
}

VALID_CLAIM_STRENGTH_LEVELS: tuple[str, ...] = (
    'Strongly Supported',
    'Supported with Limitations',
    'Partially Supported',
    'Insufficient Evidence',
    'Potentially Overstated',
    'Not Verifiable',
)

CLAIM_STRENGTH_LEVEL_LABELS: dict[str, str] = {
    'Strongly Supported': '强证据支撑',
    'Supported with Limitations': '在明确局限边界内受证据支撑',
    'Partially Supported': '部分受证据支撑（仍存在方法/统计缺口）',
    'Insufficient Evidence': '证据不足',
    'Potentially Overstated': '可能过度陈述（超出设计/证据边界）',
    'Not Verifiable': '当前提交材料无法核验',
}

CLAIM_8_PATTERNS: tuple[tuple[str, str], ...] = (
    ('results_support_claim', '结果对主张的直接支撑度'),
    ('correlation_to_causation', '相关结果推演为因果结论'),
    ('small_sample_overgeneralization', '小样本/单中心过度外推'),
    ('observational_causal_wording', '观察性研究使用强干预因果措辞'),
    ('limitation_conclusion_conflict', '局限性与结论强断言冲突'),
    ('subgroup_overgeneralization', '亚组/事后/探索性结果过度确证或外推'),
    ('stat_vs_practical_significance', '统计显著性与实际/临床意义混淆'),
    ('evidence_conclusion_strength_fit', '证据强度与结论强度整体适配度'),
)

RESEARCH_DESIGN_11_ASPECTS: tuple[tuple[str, str], ...] = (
    ('question_design_alignment', '研究问题与研究设计匹配度'),
    ('subjects_inclusion_exclusion', '研究对象与纳入/排除标准'),
    ('control_group_design', '对照组/基线设计合理性'),
    ('sample_selection_bias', '样本选择偏倚与代表性'),
    ('sample_size_power', '样本量与统计效能依据'),
    ('randomization_blinding', '随机化与盲法设计'),
    ('confounding_variables', '混杂变量识别与控制'),
    ('data_collection_method', '数据采集与测量方法透明度'),
    ('study_endpoints', '研究终点/评价指标定义'),
    ('design_conclusion_fit', '研究设计与结论推断强度适配性'),
    ('limitations_disclosure', '研究局限性披露充分性'),
)

STATISTICAL_12_ITEMS: tuple[tuple[str, str], ...] = (
    ('method_question_fit', '统计方法与研究问题适配性'),
    ('sample_size_reporting', '样本量与分组人数报告'),
    ('p_value_significance_wording', 'p 值有效性与显著性表述规范'),
    ('confidence_intervals', '置信区间报告与公式一致性'),
    ('effect_sizes', '效应量与实际幅度报告'),
    ('multiple_comparisons', '多重比较与假阳性控制'),
    ('missing_data_handling', '缺失值处理机制与披露'),
    ('outlier_handling', '异常值识别与剔除规则透明度'),
    ('model_assumptions', '统计模型前提假设检验'),
    ('test_preconditions', '检验前置条件与独立性前提'),
    ('data_figure_table_consistency', '正文、表格、图表与原始记录数值一致性'),
    ('result_conclusion_consistency', '统计结果与结论推断一致性'),
)

QUALITY_10_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ('research_design_quality', '研究设计质量'),
    ('method_transparency', '方法透明度'),
    ('statistical_reporting_completeness', '统计报告完整性'),
    ('evidence_consistency', '证据一致性'),
    ('result_interpretability', '结果可解释性'),
    ('conclusion_boundary_reasonableness', '结论边界合理性'),
    ('reproducibility_information', '可重复性信息'),
    ('data_figure_transparency', '数据与图表透明度'),
    ('limitations_disclosure', '局限性披露'),
    ('citation_source_traceability', '引用与来源可追溯性'),
)

VALID_DIMENSION_ASSESSMENTS: tuple[str, ...] = (
    'adequate',
    'needs_attention',
    'high_risk',
    'insufficient_info',
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean_text(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _excerpt(text: Any, max_len: int = 220) -> str:
    cleaned = _clean_text(text)
    return cleaned if len(cleaned) <= max_len else cleaned[: max_len - 1].rstrip() + '…'


def _paragraphs(document: dict[str, Any]) -> list[dict[str, Any]]:
    manuscript = _as_dict(document.get('manuscript'))
    return [
        p for p in _as_list(manuscript.get('paragraphs'))
        if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'].strip()
    ]


def _prose_paragraphs(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        p for p in _paragraphs(document)
        if p.get('kind') not in ('heading', 'reference', 'code', 'table') and not p.get('table')
    ]


def _full_prose_text(document: dict[str, Any]) -> str:
    title = _clean_text(_as_dict(document.get('manuscript')).get('title', ''))
    body = ' '.join(_clean_text(p.get('text', '')) for p in _prose_paragraphs(document))
    return f'{title} {body}'.strip()


def _find_matching_paragraphs(
    paragraphs: list[dict[str, Any]],
    pattern: re.Pattern[str],
    *,
    max_hits: int = 4,
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for p in paragraphs:
        txt = _clean_text(p.get('text', ''))
        m = pattern.search(txt)
        if m:
            hits.append({
                'paragraph_id': p['id'],
                'matched': m.group(0),
                'quote': _excerpt(txt, 200),
            })
            if len(hits) >= max_hits:
                break
    return hits


def _safe_ratio(num: int | float, den: int | float) -> float | None:
    if den == 0:
        return None
    return round(float(num) / float(den), 4)


def _compute_paragraph_hashes(document: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in _paragraphs(document):
        out[p['id']] = digest({
            'kind': p.get('kind', 'paragraph'),
            'text': str(p.get('text') or ''),
            'table': p.get('table'),
        })
    return out


# ===========================================================================
# 1. Discipline & Study-Type Auto-Detection
# ===========================================================================

_DISCIPLINE_CUE_PATTERNS: dict[str, list[tuple[re.Pattern[str], float]]] = {
    'biomedical': [
        (re.compile(r'\b(?:mice|mouse|murine|rats?|xenograft|in\s+vivo|in\s+vitro|IACUC|ARRIVE)\b|小鼠|大鼠|裸鼠|动物模型|体内实验|体外实验', re.I), 3.0),
        (re.compile(r'\b(?:HeLa|HEK293T?|MCF-?7|A549|cell\s+lines?|STR\s+profiling|mycoplasma|western\s+blot|immunoblot|RT-?qPCR|qPCR|MIQE|ELISA|flow\s+cytometry|knockout|CRISPR|antibody|RRID|biological\s+replicates?)\b|细胞系|蛋白免疫印迹|荧光定量\s*PCR|抗体|生物学重复|伪重复', re.I), 3.0),
        (re.compile(r'\b(?:biomarker|histology|assay|cytokine|gene\s+expression|tumor\s+volume|protein)\b|基因表达|蛋白表达|组织切片', re.I), 1.5),
    ],
    'clinical': [
        (re.compile(r'\b(?:CONSORT|STROBE|PRISMA|PROSPERO|NCT\d{8}|ChiCTR|ClinicalTrials\.gov|intention[- ]?to[- ]?treat|\bITT\b|allocation\s+concealment|randomized\s+controlled\s+trial|\bRCT\b)\b|随机对照试验|意向性分析|临床试验注册|荟萃分析', re.I), 3.5),
        (re.compile(r'\b(?:patients?|hospital|ICU|mortality|clinical\s+trial|electronic\s+health\s+records?|\bEHR\b|propensity\s+score|Cox\s+proportional\s+hazards?|hazard\s+ratio|odds\s+ratio|primary\s+endpoint|placebo|readmission|statin|hypertensive|hypertension|dementia|cardiovascular|stroke|diabetes|oncology|cohort|multivariable\s+logistic\s+regression)\b|(?<![A-Za-z])(?:a?OR|a?HR)\s*=|患者|临床|死亡率|电子病历|倾向性评分|主要终点|随访|安慰剂|队列|比值比|风险比|痴呆|高血压', re.I), 2.5),
        (re.compile(r'\b(?:IRB|informed\s+consent|retrospective\s+cohort|prospective\s+cohort|case[- ]?control|inclusion\s*(?:and\s+exclusion\s*)?criteria|exclusion\s*(?:criteria)?\s*:|older\s+adults?)\b|伦理委员会|知情同意|回顾性队列|前瞻性队列|纳入(?:与|/)?排除标准', re.I), 1.8),
    ],
    'engineering_cs': [
        (re.compile(r'\b(?:PyTorch|TensorFlow|JAX|CUDA|GPU|A100|H100|RTX|hyperparameters?|ablation\s+study|transformer|neural\s+network|LLM|large\s+language\s+model|fine-?tun(?:ed|ing)|checkpoint|epoch|batch\s+size|learning\s+rate)\b|神经网络|大模型|消融实验|超参数|学习率|批大小|微调|显卡', re.I), 3.5),
        (re.compile(r'\b(?:train/val/test|train(?:ing)?\s+set|test\s+set|validation\s+set|data\s+leakage|random\s+seeds?|paired\s+bootstrap|macro[- ]?F1|micro[- ]?F1|AUROC|AUPRC|benchmark|baselines?\s+(?:models?|methods?|benchmarks?|systems?|architectures?|classifiers?|approaches?|algorithms?|scores?|performance)|(?:strong|competitive|all|state[- ]of[- ]the[- ]art|SOTA|outperforms?)\s+(?:all\s+)?baselines?|baseline\s+comparison|classifier|inference\s+latency|FLOPs|MMLU|GSM8K|ImageNet)\b|训练集|测试集|验证集|数据泄漏|随机种子|基线模型|分类器|推理延迟', re.I), 3.0),
        (re.compile(r'\b(?:algorithm|architecture|framework|pipeline|github\.com|code\s+is\s+available|accuracy)\b|算法|架构|开源代码|准确率', re.I), 1.0),
    ],
    'physical_chem_materials': [
        (re.compile(r'(?-i:\b(?:XRD|SEM|TEM|HRTEM|XPS|NMR|FTIR|BET|TGA)\b)|\b(?:X-?ray\s+diffraction|Raman|perovskite|electrocatalyst|catalyst|overpotential|Tafel\s+slope|chronopotentiometry|calcined|annealed|hydrothermal|precursor|stoichiometr)\b|X射线衍射|电镜|钙钛矿|电催化剂|催化剂|过电位|退火|煅烧|水热|前驱体', re.I), 3.5),
        (re.compile(r'\b(?:potentiostat|diffractometer|spectrometer|conductivity|bandgap|mA/cm2|mA\s*cm-?2|S/cm|kJ/mol|wt%|NIST\s+standard|crystal\s+phase|synthesis\s+batches?|bare\s+substrate|Pt/C|error\s+propagation|SI\s+units?)\b|电导率|带隙|晶相|合成批次|空白基底|测量不确定度|误差传递', re.I), 3.0),
        (re.compile(r'\b(?:synthesized|molar\s+ratio|Ar\s+flow|solar\s+cell|dark\s+storage|cycling\s+stability|durability|spectroscopy)\b|合成|摩尔比|光谱|循环稳定性', re.I), 2.0),
    ],
    'social_psych': [
        (re.compile(r'\b(?:Likert|Cronbach\'?s?\s*(?:alpha|α)|McDonald\'?s?\s*(?:omega|ω)|confirmatory\s+factor|\bCFA\b|EFA|psychometric|G\*?Power|preregister(?:ed|ing)|pre-?registration|OSF|AsPredicted|WEIRD|demand\s+characteristics?|social\s+desirability|attention\s+checks?)\b|李克特|量表|克朗巴赫|信度|效度|验证性因子分析|预注册|注意力检测|社会期许', re.I), 3.5),
        (re.compile(r'\b(?:questionnaire|online\s+survey|participants?\s+completed|undergraduate\s+sample|convenience\s+sample|MTurk|Prolific|psychological|behavioral|anxiety|workplace\s+stress|education\s+survey|textbook\s+reform|policy\s+intervention|school\s+students?)\b|问卷|调查|心理学|社会科学|大学生样本|便利样本|中学生|教材改革|行为实验', re.I), 2.5),
        (re.compile(r'\b(?:Cohen\'?s?\s*d|Benjamini[- ]?Hochberg|multiple[- ]?comparison|self[- ]?report|debriefing|subscale)\b|多重比较|自评|效应量', re.I), 1.5),
    ],
}

_RE_FUTURE_RCT_STRIP = re.compile(
    r'(?:\b(?:future|prospective|pending|requires?|needs?|warrants?)\s+(?:large[- ]?scale\s+)?'
    r'(?:randomized\s+controlled\s+trials?|randomised\s+controlled\s+trials?|RCTs?)\b|'
    r'尚需(?:前瞻性)?随机对照试验|需要(?:开展)?随机对照试验)',
    re.I,
)

# Distinct strong meta-analysis cues for EA-01 multi-cue guard when engineering_cs dominates
_META_STRONG_CUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('meta_analysis', re.compile(r'\bmeta[- ]?analysis\b|荟萃分析', re.I)),
    ('systematic_review', re.compile(r'\bsystematic\s+review\b|系统综述', re.I)),
    ('prisma', re.compile(r'\bPRISMA\b', re.I)),
    ('prospero', re.compile(r'\bPROSPERO\b', re.I)),
    ('forest_plot', re.compile(r'\bforest\s+plot\b|森林图', re.I)),
    ('funnel_plot', re.compile(r'\bfunnel\s+plot\b', re.I)),
    ('pooled_effect', re.compile(r'\bpooled\s+(?:odds\s+ratio|hazard\s+ratio|risk\s+ratio|effect|estimate)\b|合并效应量', re.I)),
    ('heterogeneity_i2', re.compile(r'\bheterogeneity\s*\(?I\^?2|\bI\^?2\s*=\s*\d+', re.I)),
)

_STUDY_TYPE_CUE_PATTERNS: dict[str, list[tuple[re.Pattern[str], float]]] = {
    'meta_analysis': [
        (re.compile(r'\b(?:meta[- ]?analysis|systematic\s+review|PRISMA|PROSPERO|pooled\s+(?:odds\s+ratio|hazard\s+ratio|effect)|forest\s+plot|funnel\s+plot|heterogeneity\s*\(?I\^?2)\b|荟萃分析|系统综述|合并效应量|森林图', re.I), 5.0),
    ],
    'rct': [
        (re.compile(r'\b(?:randomized\s+controlled\s+trial|randomised\s+controlled\s+trial|\bRCT\b|double[- ]?blind\s+randomized|placebo[- ]?controlled\s+trial|randomly\s+(?:assigned|allocated)\s+1:1|allocation\s+concealment|ClinicalTrials\.gov|NCT\d{8}|intention[- ]?to[- ]?treat)\b|随机对照试验|双盲随机|分配隐藏|意向性分析', re.I), 4.5),
    ],
    'observational': [
        (re.compile(r'\b(?:observational\s+(?:study|cohort|analysis|design)|retrospective\s+(?:study|cohort|EHR|analysis)|prospective\s+cohort|cross[- ]?sectional\s+(?:study|analysis)|case[- ]?control\s+study|electronic\s+health\s+records?|\bEHR\b|STROBE|non[- ]?randomized|longitudinal\s+(?:cohort|survey|study|panel))\b|观察性研究|回顾性(?:研究|队列|分析)|横断面研究|病例对照|纵向(?:队列|问卷|追踪)|非随机', re.I), 4.0),
    ],
    'ml_benchmark': [
        (re.compile(r'\b(?:train/val/test|train(?:ing)?\s+and\s+test\s+sets?|machine\s+learning|deep\s+learning|neural\s+network|transformer|LLM|classifier|ablation\s+study|hyperparameters?|random\s+seeds?|PyTorch|TensorFlow|benchmark|baselines?\s+(?:models?|methods?|benchmarks?|systems?|architectures?|classifiers?|approaches?|algorithms?)|(?:all|strong|competitive)\s+baselines?|dataset\s+of\s+\d|scientific\s+claim\s+verification|retrieval|micro[- ]?F1|macro[- ]?F1)\b|训练集|测试集|机器学习|深度学习|消融实验|超参数|基线模型', re.I), 4.0),
    ],
    'materials_synthesis': [
        (re.compile(r'(?-i:\b(?:XRD|SEM|TEM|HRTEM|XPS)\b)|\b(?:synthesized|synthesis\s+batches?|calcined|annealed|hydrothermal|precursor|electrocatalyst|catalyst|perovskite|solar\s+cell|overpotential|Tafel\s+slope|bare\s+substrate)\b|材料合成|合成工艺|催化剂|钙钛矿|退火|煅烧|水热', re.I), 4.5),
    ],
    'survey_psych': [
        (re.compile(r'\b(?:questionnaire|Likert|online\s+survey|psychometric|Cronbach\'?s?\s*(?:alpha|α)|confirmatory\s+factor|\bCFA\b|attention\s+checks?|undergraduate\s+sample|participants?\s+completed\s+a\s+\d+[- ]?item|behavioral\s+survey)\b|问卷调查|李克特|量表|心理测量|信效度|注意力检测', re.I), 4.0),
    ],
    'experimental_bench': [
        (re.compile(r'\b(?:in\s+vivo|in\s+vitro|mice|mouse|murine|rats?|HeLa|HEK293T?|cell\s+lines?|western\s+blot|RT-?qPCR|qPCR|ELISA|assay|spectroscopy|spectrometer|laboratory\s+experiment|bench\s+experiment)\b|动物实验|小鼠|大鼠|细胞系|体外实验|体内实验|光谱测量|实验室测定', re.I), 3.8),
    ],
}


def _extract_primary_and_body_texts(document: dict[str, Any]) -> tuple[str, str]:
    """Split manuscript text into high-priority Title/Abstract/Methods cues vs general body text (excluding References)."""
    title = _clean_text(_as_dict(document.get('manuscript')).get('title', ''))
    all_paras = _paragraphs(document)
    primary_parts: list[str] = [title] if title else []
    body_parts: list[str] = []
    cur_sec = 'front'
    in_references = False

    for idx, p in enumerate(all_paras):
        kind = str(p.get('kind') or 'paragraph')
        txt = _clean_text(p.get('text', ''))
        if not txt or kind in ('reference', 'code', 'table') or p.get('table'):
            continue
        if kind == 'heading':
            low_h = txt.lower().strip()
            if re.match(r'^(?:\d+[\.\s]*)?(?:references|bibliography|参考文献)\b', low_h):
                in_references = True
                cur_sec = 'references'
            elif re.match(r'^(?:\d+[\.\s]*)?(?:abstract|摘要)\b', low_h):
                in_references = False
                cur_sec = 'abstract'
            elif re.match(r'^(?:\d+[\.\s]*)?(?:materials?\s+and\s+)?(?:methods?|methodology|experimental\s+(?:setup|design|protocol)|study\s+design|方法|实验方法)\b', low_h):
                in_references = False
                cur_sec = 'methods'
            else:
                in_references = False
                cur_sec = 'other'
            continue

        # Detect inline "References" section inside page-merged pypdf pages
        if re.search(r'(?:^|\s)References\s+[A-Z][a-z]+', txt):
            cut = re.search(r'(?:^|\s)References\s+[A-Z][a-z]+', txt)
            if cut:
                before_ref = txt[: cut.start()].strip()
                in_references = True
                if before_ref:
                    body_parts.append(before_ref)
                continue
        if in_references:
            continue

        if cur_sec in ('abstract', 'methods') or idx == 0:
            # For huge page-merged first pages (pypdf), prioritize the first 1,600 chars (Title + Abstract + Intro)
            if idx == 0 and len(txt) > 1800 and cur_sec == 'front':
                primary_parts.append(txt[:1600])
                body_parts.append(txt[1600:])
            else:
                primary_parts.append(txt)
        else:
            body_parts.append(txt)

    return ' '.join(primary_parts).strip(), ' '.join(body_parts).strip()


def detect_discipline_and_study_type(
    document: dict[str, Any],
    *,
    discipline: str | None = None,
    study_type: str | None = None,
    available_disciplines: list[str] | None = None,
) -> dict[str, Any]:
    """Detect or validate explicit discipline and study_type with Title/Abstract/Methods weighting (EA-01, EA-06)."""
    primary_text, body_text = _extract_primary_and_body_texts(document)
    raw_text = f'{primary_text} {body_text}'.strip() if (primary_text or body_text) else _full_prose_text(document)
    stripped_primary = _RE_FUTURE_RCT_STRIP.sub(' ', primary_text)
    stripped_body = _RE_FUTURE_RCT_STRIP.sub(' ', body_text)
    stripped_for_st = f'{stripped_primary} {stripped_body}'.strip()
    exp = _as_dict(document.get('experiment'))

    disc_scores: dict[str, float] = {d: 0.0 for d in BUILTIN_DISCIPLINE_MODULES}
    disc_cues: dict[str, list[str]] = {d: [] for d in BUILTIN_DISCIPLINE_MODULES}
    for d, patterns in _DISCIPLINE_CUE_PATTERNS.items():
        for pat, weight in patterns:
            prim_hits = pat.findall(primary_text)
            body_hits = pat.findall(body_text)
            if prim_hits:
                disc_scores[d] += weight * 2.5 * min(3, len(prim_hits))
                disc_cues[d].append(str(prim_hits[0]))
            if body_hits:
                disc_scores[d] += weight * min(3, len(body_hits))
                if not prim_hits:
                    disc_cues[d].append(str(body_hits[0]))

    if _as_list(exp.get('train_ids')) or _as_list(exp.get('test_rows')):
        disc_scores['engineering_cs'] += 4.0
        disc_cues['engineering_cs'].append('structured_experiment_train_test')

    best_disc = max(disc_scores.items(), key=lambda kv: kv[1])
    detected_disc = best_disc[0] if best_disc[1] > 0 else 'biomedical'

    st_scores: dict[str, float] = {st: 0.0 for st in VALID_STUDY_TYPES if st != 'unknown'}
    st_cues: dict[str, list[str]] = {st: [] for st in VALID_STUDY_TYPES if st != 'unknown'}
    for st, patterns in _STUDY_TYPE_CUE_PATTERNS.items():
        for pat, weight in patterns:
            prim_hits = pat.findall(stripped_primary)
            body_hits = pat.findall(stripped_body)
            if prim_hits:
                st_scores[st] += weight * 2.5 * min(3, len(prim_hits))
                st_cues[st].append(str(prim_hits[0]))
            if body_hits:
                st_scores[st] += weight * min(3, len(body_hits))
                if not prim_hits:
                    st_cues[st].append(str(body_hits[0]))

    if _as_list(exp.get('train_ids')) or _as_list(exp.get('test_rows')):
        st_scores['ml_benchmark'] += 4.5
        st_cues['ml_benchmark'].append('structured_train_test_rows')

    # EA-01 guard: when engineering_cs dominates, require >= 2 distinct strong meta-analysis cues
    # (PRISMA / forest plot / pooled effect / meta-analysis / systematic review) before classifying as meta_analysis.
    if detected_disc == 'engineering_cs' and st_scores.get('meta_analysis', 0.0) > 0:
        distinct_meta_cues = [
            cname for cname, cpat in _META_STRONG_CUE_PATTERNS
            if cpat.search(stripped_for_st)
        ]
        if len(distinct_meta_cues) < 2:
            st_scores['meta_analysis'] = 0.0
            st_cues['meta_analysis'] = []

    # Explicit non-randomized / observational phrasing overrides weak RCT echoes
    if re.search(r'\b(?:non[- ]?randomized|retrospective\s+observational|observational\s+(?:retrospective\s+)?cohort|cross[- ]?sectional)\b|回顾性观察|观察性队列|非随机', stripped_for_st, re.I):
        st_scores['observational'] += 4.0
        st_scores['rct'] = max(0.0, st_scores['rct'] - 4.0)

    best_st = max(st_scores.items(), key=lambda kv: kv[1])
    detected_st = best_st[0] if best_st[1] > 0 else 'unknown'

    # Validate explicit overrides
    resolved_disc = detected_disc
    disc_source = 'auto_detected'
    if discipline is not None and str(discipline).strip():
        cand_d = str(discipline).strip().lower()
        allowed = set(available_disciplines or BUILTIN_DISCIPLINE_MODULES)
        if cand_d not in allowed:
            raise ValueError(f'Unknown discipline {discipline!r}; registered disciplines: {sorted(allowed)}')
        resolved_disc = cand_d
        disc_source = 'explicit'

    resolved_st = detected_st
    st_source = 'auto_detected'
    if study_type is not None and str(study_type).strip():
        cand_st = str(study_type).strip().lower()
        if cand_st not in VALID_STUDY_TYPES:
            raise ValueError(f'Unknown study_type {study_type!r}; valid types: {VALID_STUDY_TYPES}')
        resolved_st = cand_st
        st_source = 'explicit'

    total_d = sum(disc_scores.values())
    total_s = sum(st_scores.values())
    d_conf = 1.0 if disc_source == 'explicit' else (round(min(0.98, best_disc[1] / max(total_d, 1.0)), 3) if total_d > 0 else 0.25)
    s_conf = 1.0 if st_source == 'explicit' else (round(min(0.98, best_st[1] / max(total_s, 1.0)), 3) if total_s > 0 else 0.25)

    return {
        'discipline': resolved_disc,
        'study_type': resolved_st,
        'detected_discipline': detected_disc,
        'detected_study_type': detected_st,
        'discipline_source': disc_source,
        'study_type_source': st_source,
        'discipline_confidence': d_conf,
        'study_type_confidence': s_conf,
        'discipline_scores': {k: round(v, 2) for k, v in disc_scores.items()},
        'study_type_scores': {k: round(v, 2) for k, v in st_scores.items()},
        'matched_discipline_cues': disc_cues.get(resolved_disc, [])[:5],
        'matched_study_type_cues': st_cues.get(resolved_st, [])[:5],
    }


# ===========================================================================
# 2. Research Design Quality Audit (11 Aspects, Study-Type Aware)
# ===========================================================================

_RE_RESEARCH_Q = re.compile(
    r'\b(?:aim(?:ed|s)?\s+to|objective|hypothesi[sz]ed?|investigat(?:e|ed|ing)|evaluat(?:e|ed|ing)|'
    r'we\s+(?:propose|studied|examined|tested|developed|synthesized|surveyed|conducted))\b|'
    r'旨在|研究目的|本文(?:提出|探讨|评估|研究|合成|调查)',
    re.I,
)
_RE_INCLUSION_EXCL = re.compile(
    r'\b(?:inclusion\s+criteria|exclusion\s+criteria|eligib(?:le|ility)|excluded\s+\d+|screened|'
    r'recruited\s+from|sampling\s+frame|adult\s+patients?|male\s+(?:C57BL|BALB)|strain|aged\s+\d+|'
    r'filtered\s+out|deduplicat(?:ed|ion)|precursor\s+(?:purity|from)|99\.\d+%|enrolled)\b|'
    r'纳入标准|排除标准|筛选|剔除.{0,12}(?:样本|病例|问卷)|抽样框|前驱体纯度|招募',
    re.I,
)
_RE_CONTROL_GROUP = re.compile(
    r'\b(?:control\s+(?:group|arm|sample)|placebo|vehicle\s+control|negative\s+control|positive\s+control|'
    r'sham\s+control|blank\s+control|bare\s+substrate|commercial\s+(?:Pt/C|RuO2|benchmark)|'
    r'baselines?|compared\s+(?:with|against)|ablation\s+study|unexposed\s+group|comparator)\b|'
    r'对照组|安慰剂|阴性对照|阳性对照|溶剂对照|空白对照|商业基准|基线模型|消融实验|未暴露组',
    re.I,
)
_RE_MISSING_CONTROL = re.compile(
    r'\b(?:no\s+control\s+(?:group|arm|sample)|without\s+(?:a\s+)?(?:blank\s+|vehicle\s+)?control|'
    r'single[- ]?arm\s+without\s+comparator|lacked\s+a?\s*control)\b|缺少对照组|无对照组|无空白对照',
    re.I,
)
_RE_SELECTION_BIAS_RISK = re.compile(
    r'\b(?:convenience\s+sample|undergraduate\s+sample|single[- ]?center|single[- ]?site|'
    r'cherry[- ]?picked|only\s+2\s+lab\s+cells|pilot\s+cohort|small\s+sample)\b|'
    r'便利样本|大学生样本|单中心|单站点|先导队列|小样本',
    re.I,
)
_RE_SELECTION_BIAS_MITIGATED = re.compile(
    r'\b(?:multi[- ]?center|multicenter|stratified\s+(?:random\s+)?sampling|consecutive\s+patients?|'
    r'population[- ]?based|patient[- ]?level\s+split|WEIRD.{0,60}limit|generaliz(?:ability|ation)\s+(?:is\s+)?limited|'
    r'selection\s+bias\s+(?:was\s+)?(?:addressed|mitigated|acknowledged)|sampling\s+frame\s+limits)\b|'
    r'多中心|分层抽样|连续纳入|外推性受限|代表性局限',
    re.I,
)
_RE_POWER_JUSTIFICATION = re.compile(
    r'\b(?:power\s+(?:analysis|calculation)|a\s+priori\s+power|G\*?Power|statistical\s+power\s+of\s+0?\.\d+|'
    r'sample\s+size\s+(?:calculation|estimation|justification|was\s+determined)|'
    r'5\s+random\s+seeds?|3\s+independent\s+(?:synthesis\s+)?batches?|biological\s+replicates?)\b|'
    r'效能分析|样本量计算|样本量估算|先验效能|独立合成批次|生物学重复',
    re.I,
)
_RE_SAMPLE_SIZE_NUM = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*\d+(?:,\d{3})*|\b\d+(?:,\d{3})*\s+(?:patients?|participants?|subjects?|mice|rats?|samples?|cells?|batches?|studies)\b|\d+\s*(?:例|名|只|批次|项研究))',
    re.I,
)
_RE_RAND_BLIND_FULL = re.compile(
    r'(?:\b(?:random(?:ly|ized|ised|ization|isation)|allocation\s+concealment|IWRS)\b.{0,200}\b(?:blind(?:ed|ing)|masked|double[- ]?blind)\b|'
    r'\b(?:blind(?:ed|ing)|masked|double[- ]?blind)\b.{0,200}\b(?:random(?:ly|ized|ised|ization|isation)|allocation\s+concealment)\b|'
    r'随机分组.{0,80}(?:盲法|设盲|双盲))',
    re.I | re.S,
)
_RE_RAND_OR_BLIND_PARTIAL = re.compile(
    r'\b(?:random(?:ly|ized|ised)|blind(?:ed|ing)|open[- ]?label|double[- ]?blind)\b|随机分组|双盲|单盲|设盲',
    re.I,
)
_RE_CONFOUND_CONTROL = re.compile(
    r'\b(?:multivariable|multivariate|adjusted\s+for|propensity\s+score|IPTW|stratified\s+analysis|'
    r'confound(?:er|ers|ing)\s+(?:adjusted|controlled|mitigated|accounted)|matched\s+(?:compute|hyperparameter)\s+budget|'
    r'zero\s+overlap|patient[- ]?level\s+split|attention\s+checks?|social\s+desirability|ambient\s+operating\s+conditions?|'
    r'controlled\s+temperature|Ar\s+flow|blank\s+control|vehicle\s+control)\b|'
    r'多因素(?:回归|校正)|倾向性评分|混杂(?:因素|变量)?控制|相同(?:算力|超参数)预算|零重叠|注意力检测|空白对照|溶剂对照',
    re.I,
)
_RE_CONFOUND_UNADDRESSED = re.compile(
    r'\b(?:no\s+confounder\s+adjustment|unadjusted\s+comparison\s+only|normalized\s+on\s+the\s+entire\s+dataset\s+before\s+splitting|'
    r'tuned\s+on\s+the\s+test\s+set|uncontrolled\s+confounding)\b|未校正任何混杂|在测试集上调参|划分前对全部数据',
    re.I,
)
_RE_DATA_COLLECTION = re.compile(
    r'\b(?:collected\s+(?:from|via|on)|measured\s+(?:using|with|by)|recorded\s+(?:using|on)|'
    r'calibrated\s+against|Bruker|potentiostat|PyTorch\s*\d|questionnaire|Likert|EHR|MIMIC|UK\s+Biobank|'
    r'RT-?qPCR|Western\s+blot|XRD|SEM|TEM|XPS|flow\s+cytometry|PubMed|Embase|database)\b|'
    r'采集|测量|仪器|校准|问卷|电子病历|数据库|检索|测序|衍射',
    re.I,
)
_RE_ENDPOINTS = re.compile(
    r'\b(?:primary\s+(?:outcome|endpoint)|secondary\s+(?:outcomes?|endpoints?)|evaluation\s+metrics?|'
    r'macro[- ]?F1|AUROC|AUPRC|accuracy|overpotential|Tafel\s+slope|cycling\s+stability|conductivity|'
    r'mortality|readmission|tumor\s+volume|viability|anxiety\s+score|outcome\s+measure|dependent\s+variable)\b|'
    r'主要终点|次要终点|结局指标|评价指标|准确率|过电位|电导率|死亡率|因变量',
    re.I,
)
_RE_LIMITATIONS = re.compile(
    r'\b(?:limitations?|caveats?|drawbacks?|weaknesses?|residual\s+confounding|limits?\s+generalizability|'
    r'remains?\s+to\s+be\s+tested|requires?\s+(?:external|prospective|further)\s+(?:validation|replication))\b|'
    r'局限性?|不足之处|残余混杂|外推性受限|尚需.{0,12}(?:外部验证|前瞻性验证|进一步验证)',
    re.I,
)


def audit_research_design(
    document: dict[str, Any],
    *,
    discipline: str,
    study_type: str,
    para_sections: dict[str, str],
    v7_claims: dict[str, Any] | None = None,
    rule_evaluations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit all 11 research design aspects with strict study-type fairness & not_reported honesty."""
    prose = _prose_paragraphs(document)
    full_text = _full_prose_text(document)
    exp = _as_dict(document.get('experiment'))
    claim_risks = _as_list(_as_dict(v7_claims).get('items'))
    rule_by_id = {r['rule_id']: r for r in _as_list(rule_evaluations) if isinstance(r, dict) and r.get('rule_id')}

    aspects: list[dict[str, Any]] = []

    def add_aspect(
        aspect_id: str,
        label_zh: str,
        status: str,
        applicable: bool,
        risk_level: str,
        hits: list[dict[str, Any]],
        detail: str,
        honesty_note: str,
        requires_human_confirmation: bool = True,
    ) -> None:
        aspects.append({
            'aspect_id': aspect_id,
            'label_zh': label_zh,
            'status': status,
            'applicable': applicable,
            'risk_level': risk_level,
            'evidence_locators': list(dict.fromkeys(h['paragraph_id'] for h in hits if h.get('paragraph_id'))),
            'verbatim_quotes': hits[:3],
            'detail': detail,
            'honesty_note': honesty_note,
            'requires_human_confirmation': requires_human_confirmation,
        })

    # 1. question_design_alignment
    q_hits = _find_matching_paragraphs(prose, _RE_RESEARCH_Q)
    obs_causal_conflict = any(it.get('risk_type') in ('observational_causal_language', 'correlation_as_causation') for it in claim_risks)
    if obs_causal_conflict:
        add_aspect(
            'question_design_alignment',
            '研究问题与研究设计匹配度',
            'high_risk',
            True,
            'high',
            q_hits or [{'paragraph_id': claim_risks[0]['locator'], 'quote': claim_risks[0]['original_text']}],
            f'当前研究类型为 {study_type}，但结论或研究问题使用了超出该设计因果识别能力的强因果断言。',
            '提示设计与因果主张不匹配，不代表研究无效，需作者调整研究问题表述或补充因果识别设计。',
        )
    elif q_hits and study_type != 'unknown':
        add_aspect(
            'question_design_alignment',
            '研究问题与研究设计匹配度',
            'adequate',
            True,
            'info',
            q_hits,
            f'稿件明确陈述了研究目标/问题，并与识别到的研究设计（{study_type}）基本匹配。',
            '结构性匹配检查通过；深层方法学适配仍建议领域专家审阅。',
        )
    else:
        add_aspect(
            'question_design_alignment',
            '研究问题与研究设计匹配度',
            'not_reported',
            True,
            'medium',
            q_hits,
            '未在稿件中清晰识别研究问题与研究设计类型的对应描述（未报告）。',
            '未报告（not_reported）仅说明文本信息不足，不代表作者未明确研究设计。',
        )

    # 2. subjects_inclusion_exclusion
    inc_hits = _find_matching_paragraphs(prose, _RE_INCLUSION_EXCL)
    if inc_hits:
        add_aspect(
            'subjects_inclusion_exclusion',
            '研究对象与纳入/排除标准',
            'adequate',
            True,
            'info',
            inc_hits,
            '稿件报告了研究对象/样本来源及纳入或排除筛选信息。',
            '已定位文本描述；纳入/排除执行一致性仍需核对原始筛选记录。',
        )
    else:
        add_aspect(
            'subjects_inclusion_exclusion',
            '研究对象与纳入/排除标准',
            'not_reported',
            True,
            'low' if discipline in ('engineering_cs', 'physical_chem_materials') else 'medium',
            [],
            '稿件未明确报告研究对象或样本的纳入/排除标准（未报告）。',
            '未报告（not_reported）不代表作者未设筛选标准，建议在方法节补充。',
        )

    # 3. control_group_design
    miss_ctrl_hits = _find_matching_paragraphs(prose, _RE_MISSING_CONTROL)
    miss_ctrl_pids = {h['paragraph_id'] for h in miss_ctrl_hits}
    ctrl_hits = [
        h for h in _find_matching_paragraphs(prose, _RE_CONTROL_GROUP)
        if h['paragraph_id'] not in miss_ctrl_pids
    ]
    if study_type == 'meta_analysis':
        add_aspect(
            'control_group_design',
            '对照组/基线设计合理性',
            'not_applicable',
            False,
            'info',
            [],
            '荟萃分析汇总已有独立研究，本身不直接设立新的实验对照组（not_applicable）。',
            '按研究类型豁免，不计为设计缺陷。',
            False,
        )
    elif miss_ctrl_hits and not ctrl_hits:
        add_aspect(
            'control_group_design',
            '对照组/基线设计合理性',
            'high_risk',
            True,
            'high',
            miss_ctrl_hits,
            '稿件明确披露缺少对照组/空白对照，限制了效应归因与基线比较能力。',
            '基于稿件自述线索检出，需结合研究目的判断单臂/探索性设计是否可接受。',
        )
    elif ctrl_hits:
        # Check unfair baseline rule if ML
        if rule_by_id.get('ECS-BASE-003', {}).get('status') == 'risk_detected':
            add_aspect(
                'control_group_design',
                '对照组/基线设计合理性',
                'high_risk',
                True,
                'high',
                ctrl_hits,
                '虽设有基线对比，但检出基线与所提方法在超参数或算力预算上不对等的公平性风险。',
                '需核对所有基线是否在统一切分与对等预算下评测。',
            )
        else:
            add_aspect(
                'control_group_design',
                '对照组/基线设计合理性',
                'adequate',
                True,
                'info',
                ctrl_hits,
                '稿件报告了对照组/空白对照/商业或算法基线设置。',
                '仅核查文本披露存在性，基线强度是否充分需由同行专家评估。',
            )
    elif study_type in ('observational', 'survey_psych'):
        add_aspect(
            'control_group_design',
            '对照组/基线设计合理性',
            'not_applicable',
            False,
            'info',
            [],
            f'描述性/相关性{study_type}研究不强制要求设立干预对照组（not_applicable）。',
            '按研究类型豁免，避免机械套用实验对照组要求。',
            False,
        )
    else:
        add_aspect(
            'control_group_design',
            '对照组/基线设计合理性',
            'not_reported',
            True,
            'medium',
            [],
            '稿件未报告对照组、空白对照或对比基线设置（未报告）。',
            '未报告（not_reported）不代表作者未做对照实验，建议补充说明。',
        )

    # 4. sample_selection_bias
    sb_risk = _find_matching_paragraphs(prose, _RE_SELECTION_BIAS_RISK)
    sb_mit = _find_matching_paragraphs(prose, _RE_SELECTION_BIAS_MITIGATED)
    has_small_overgen = any(it.get('risk_type') == 'small_sample_overgeneralization' for it in claim_risks)
    if has_small_overgen or rule_by_id.get('SOC-POW-002', {}).get('status') == 'risk_detected':
        add_aspect(
            'sample_selection_bias',
            '样本选择偏倚与代表性',
            'high_risk',
            True,
            'high',
            sb_risk or [{'paragraph_id': claim_risks[0]['locator'], 'quote': claim_risks[0]['original_text']}],
            '研究依赖小样本/单中心/便利样本（如大学生样本），但结论进行了超出抽样框代表性的普遍外推。',
            '基于文本抽样特征与外推措辞检出，需限定适用人群与推广边界。',
        )
    elif sb_mit:
        add_aspect(
            'sample_selection_bias',
            '样本选择偏倚与代表性',
            'adequate',
            True,
            'info',
            sb_mit,
            '稿件报告了多中心/分层抽样/受试者级切分或诚实界定了样本代表性局限（如 WEIRD 边界）。',
            '已检出代表性控制或边界披露，仍建议结合目标应用人群复核。',
        )
    elif sb_risk:
        add_aspect(
            'sample_selection_bias',
            '样本选择偏倚与代表性',
            'needs_attention',
            True,
            'medium',
            sb_risk,
            '检出单中心、小样本或便利样本特征，存在潜在选择偏倚风险，需注意外推边界。',
            '仅作代表性边界提示，不否定探索性或先导研究价值。',
        )
    else:
        add_aspect(
            'sample_selection_bias',
            '样本选择偏倚与代表性',
            'not_reported',
            True,
            'low',
            [],
            '稿件未明确说明抽样代表性或选择偏倚评估情况（未报告）。',
            '未报告（not_reported）不代表存在严重偏倚，建议补充样本来源与代表性说明。',
        )

    # 5. sample_size_power
    pow_hits = _find_matching_paragraphs(prose, _RE_POWER_JUSTIFICATION)
    n_hits = _find_matching_paragraphs(prose, _RE_SAMPLE_SIZE_NUM)
    if pow_hits:
        add_aspect(
            'sample_size_power',
            '样本量与统计效能依据',
            'adequate',
            True,
            'info',
            pow_hits,
            '稿件报告了样本量依据、先验统计效能分析或独立重复/多批次/多种子设计。',
            '已定位样本量与重复依据；具体效能参数是否充足需统计专家复核。',
        )
    elif n_hits:
        add_aspect(
            'sample_size_power',
            '样本量与统计效能依据',
            'not_reported',
            True,
            'low',
            n_hits,
            '稿件报告了样本量数值，但未报告先验统计效能计算或样本量确定依据（未报告）。',
            '未报告（not_reported）仅说明文中未给出效能计算，不代表作者未评估样本量。',
        )
    else:
        add_aspect(
            'sample_size_power',
            '样本量与统计效能依据',
            'not_reported',
            True,
            'medium',
            [],
            '稿件未报告样本量及统计效能依据（未报告）。',
            '未报告（not_reported）不代表作者未记录样本数，请补充完整样本量与效能依据。',
        )

    # 6. randomization_blinding (STRICT STUDY-TYPE FAIRNESS!)
    has_animal_model = bool(re.search(r'\b(?:mice|mouse|murine|rats?|rodents?|animal\s+model|in\s+vivo)\b|小鼠|大鼠|动物模型|体内实验', full_text, re.I))
    if study_type in ('observational', 'ml_benchmark', 'materials_synthesis', 'meta_analysis') or (
        study_type == 'survey_psych' and not re.search(r'\brandomly\s+assigned\s+to\s+(?:condition|intervention)\b', full_text, re.I)
    ):
        add_aspect(
            'randomization_blinding',
            '随机化与盲法设计',
            'not_applicable',
            False,
            'info',
            [],
            f'当前研究类型为 {study_type}（非随机干预试验），不强制要求 RCT 随机化与设盲（not_applicable，绝不误罚）。',
            '严格遵循研究类型公平性原则：仅对 RCT 与活体动物分组实验核查随机化与盲法。',
            False,
        )
    elif study_type == 'experimental_bench' and not has_animal_model:
        add_aspect(
            'randomization_blinding',
            '随机化与盲法设计',
            'not_applicable',
            False,
            'info',
            [],
            '当前体外/仪器实验未涉及活体动物干预分组，随机化与临床盲法条款不适用（not_applicable）。',
            '按实验类型豁免，不计为设计缺陷。',
            False,
        )
    else:
        # RCT or animal experimental_bench
        rb_full = _find_matching_paragraphs(prose, _RE_RAND_BLIND_FULL)
        if not rb_full and _RE_RAND_BLIND_FULL.search(full_text):
            rb_full = _find_matching_paragraphs(prose, _RE_RAND_OR_BLIND_PARTIAL)
        rb_partial = _find_matching_paragraphs(prose, _RE_RAND_OR_BLIND_PARTIAL)
        clin_rand_status = rule_by_id.get('CLIN-RAND-003', {}).get('status')
        bio_ani_status = rule_by_id.get('BIO-ANI-002', {}).get('status')
        if clin_rand_status == 'risk_detected' or bio_ani_status == 'risk_detected':
            add_aspect(
                'randomization_blinding',
                '随机化与盲法设计',
                'high_risk',
                True,
                'high',
                rb_partial,
                '检出随机化或盲法实施缺陷（如准随机分组冒充随机或明确未设盲主观评分）。',
                '需核实分组机制及结局评估防偏倚措施。',
            )
        elif rb_full or clin_rand_status == 'satisfied' or bio_ani_status == 'satisfied':
            add_aspect(
                'randomization_blinding',
                '随机化与盲法设计',
                'adequate',
                True,
                'info',
                rb_full or rb_partial,
                '稿件同时披露了分组随机化与盲法/分配隐藏信息。',
                '已定位文本描述，具体实施依从性需核对方案文件。',
            )
        elif rb_partial:
            add_aspect(
                'randomization_blinding',
                '随机化与盲法设计',
                'not_reported',
                True,
                'medium',
                rb_partial,
                '稿件仅部分提及随机或盲法字样，但未完整报告分配隐藏或结局评估设盲细节（部分未报告）。',
                '未报告（not_reported）不代表作者未执行分配隐藏或设盲，建议按 CONSORT/ARRIVE 补全。',
            )
        else:
            add_aspect(
                'randomization_blinding',
                '随机化与盲法设计',
                'not_reported',
                True,
                'medium',
                [],
                f'作为 {study_type} 干预/动物实验，稿件未报告随机分组与盲法评估情况（未报告）。',
                '未报告（not_reported）仅说明当前文稿未披露，绝不指控作者未实施随机化或盲法。',
            )

    # 7. confounding_variables
    conf_bad = _find_matching_paragraphs(prose, _RE_CONFOUND_UNADDRESSED)
    conf_ok = _find_matching_paragraphs(prose, _RE_CONFOUND_CONTROL)
    leak_risk = rule_by_id.get('ECS-LEAK-001', {}).get('status') == 'risk_detected'
    if conf_bad or leak_risk:
        add_aspect(
            'confounding_variables',
            '混杂变量识别与控制',
            'high_risk',
            True,
            'high',
            conf_bad or ([{'paragraph_id': 'experiment.train_ids', 'quote': 'Train/test sample overlap detected'}] if leak_risk else []),
            '检出未控制混杂变量或训练/测试数据泄漏等系统性偏倚风险。',
            '建议补充混杂校正、隔离数据切分或敏感性分析。',
        )
    elif conf_ok:
        add_aspect(
            'confounding_variables',
            '混杂变量识别与控制',
            'adequate',
            True,
            'info',
            conf_ok,
            '稿件报告了混杂变量校正（如多因素回归/倾向性评分/对照控制/切分隔离/质控检查）。',
            '已检出混杂控制措施；残余未测量混杂仍需领域专家评估。',
        )
    else:
        add_aspect(
            'confounding_variables',
            '混杂变量识别与控制',
            'not_reported',
            True,
            'medium' if study_type in ('observational', 'survey_psych') else 'low',
            [],
            '稿件未明确报告潜在混杂变量的识别与控制策略（未报告）。',
            '未报告（not_reported）不代表作者未控制协变量或实验干扰，建议补充说明。',
        )

    # 8. data_collection_method
    dc_hits = _find_matching_paragraphs(prose, _RE_DATA_COLLECTION)
    if dc_hits:
        add_aspect(
            'data_collection_method',
            '数据采集与测量方法透明度',
            'adequate',
            True,
            'info',
            dc_hits,
            '稿件报告了数据来源、测试仪器、问卷量表或实验测量协议。',
            '已定位数据采集描述；具体仪器精度或量表效度结合学科规则细查。',
        )
    else:
        add_aspect(
            'data_collection_method',
            '数据采集与测量方法透明度',
            'not_reported',
            True,
            'medium',
            [],
            '稿件未清晰披露数据采集途径、测量工具或实验协议细节（未报告）。',
            '未报告（not_reported）仅说明当前文稿缺少采集细节，不推定数据来源不当。',
        )

    # 9. study_endpoints
    ep_hits = _find_matching_paragraphs(prose, _RE_ENDPOINTS)
    if rule_by_id.get('CLIN-ENDP-005', {}).get('status') == 'risk_detected':
        add_aspect(
            'study_endpoints',
            '研究终点/评价指标定义',
            'high_risk',
            True,
            'high',
            ep_hits,
            '检出主要终点未达显著却在结论中宣称确证临床获益的终点错配风险。',
            '请确保结论严格对齐预先定义的主要终点结果。',
        )
    elif ep_hits:
        add_aspect(
            'study_endpoints',
            '研究终点/评价指标定义',
            'adequate',
            True,
            'info',
            ep_hits,
            '稿件明确界定了主要结局指标或定量评价指标。',
            '已定位终点/指标定义；是否发生事后切换需对照注册方案人工核验。',
        )
    else:
        add_aspect(
            'study_endpoints',
            '研究终点/评价指标定义',
            'not_reported',
            True,
            'medium',
            [],
            '稿件未明确定义主要研究终点或定量评价指标（未报告）。',
            '未报告（not_reported）不代表研究缺乏指标，请补充指标定义与口径。',
        )

    # 10. design_conclusion_fit
    fit_risks = [
        it for it in claim_risks
        if it.get('risk_type') in (
            'correlation_as_causation',
            'observational_causal_language',
            'small_sample_overgeneralization',
            'exploratory_as_confirmatory',
            'limitation_conclusion_conflict',
        )
    ]
    if fit_risks or rule_by_id.get('CLIN-CAUS-007', {}).get('status') == 'risk_detected' or rule_by_id.get('PCM-SAFE-007', {}).get('status') == 'risk_detected':
        fit_hits = [{'paragraph_id': it['locator'], 'quote': it['original_text']} for it in fit_risks[:3]]
        add_aspect(
            'design_conclusion_fit',
            '研究设计与结论推断强度适配性',
            'high_risk',
            True,
            'high',
            fit_hits,
            '检出结论推断强度超出研究设计边界（如观察性/相关性/小样本/探索性设计得出强因果或普遍适用结论）。',
            '仅针对语言推断边界提示降调，绝不指控学术不端，也不自动改写原文。',
        )
    elif len(prose) >= 2 and study_type != 'unknown':
        add_aspect(
            'design_conclusion_fit',
            '研究设计与结论推断强度适配性',
            'adequate',
            True,
            'info',
            [{'paragraph_id': prose[-1]['id'], 'quote': _excerpt(prose[-1].get('text', ''), 180)}],
            '当前文本结论强度与研究设计类型未检出明显越界冲突。',
            '仍建议作者结合局限性与领域标准复核结论措辞边界。',
        )
    else:
        add_aspect(
            'design_conclusion_fit',
            '研究设计与结论推断强度适配性',
            'unverifiable',
            True,
            'low',
            [],
            '稿件上下文过于简短或研究设计未明，无法可靠验证设计与结论的适配程度（无法验证）。',
            '无法验证（unverifiable）表示提交材料信息不足，需补充完整方法与结果。',
        )

    # 11. limitations_disclosure
    lim_hits = _find_matching_paragraphs(prose, _RE_LIMITATIONS)
    lim_para_hits = [
        {'paragraph_id': p['id'], 'quote': _excerpt(p.get('text', ''), 180)}
        for p in prose if para_sections.get(p['id']) == 'limitations'
    ]
    all_lim = lim_para_hits or lim_hits
    has_lim_conflict = any(it.get('risk_type') == 'limitation_conclusion_conflict' for it in claim_risks)
    if has_lim_conflict:
        add_aspect(
            'limitations_disclosure',
            '研究局限性披露充分性',
            'needs_attention',
            True,
            'high',
            all_lim,
            '稿件虽披露了局限性，但结论/摘要中存在与已披露局限性相矛盾的强断言。',
            '请确保结论与局限性章节保持逻辑一致。',
        )
    elif all_lim:
        add_aspect(
            'limitations_disclosure',
            '研究局限性披露充分性',
            'adequate',
            True,
            'info',
            all_lim,
            '稿件明确披露了研究局限性、适用边界或进一步验证需求。',
            '已定位局限性披露段落；是否遗漏关键隐性局限需同行专家审阅。',
        )
    else:
        add_aspect(
            'limitations_disclosure',
            '研究局限性披露充分性',
            'not_reported',
            True,
            'medium',
            [],
            '稿件未检出独立局限性披露或适用边界讨论（未报告）。',
            '未报告（not_reported）仅说明当前文稿缺少局限性表述，建议补充研究边界说明。',
        )

    counts = {
        'adequate': sum(1 for a in aspects if a['status'] == 'adequate'),
        'needs_attention': sum(1 for a in aspects if a['status'] == 'needs_attention'),
        'high_risk': sum(1 for a in aspects if a['status'] == 'high_risk'),
        'not_reported': sum(1 for a in aspects if a['status'] == 'not_reported'),
        'unverifiable': sum(1 for a in aspects if a['status'] == 'unverifiable'),
        'not_applicable': sum(1 for a in aspects if a['status'] == 'not_applicable'),
    }

    return {
        'aspect_count': len(aspects),
        'discipline': discipline,
        'study_type': study_type,
        'aspects': aspects,
        'summary': counts,
        'honesty_notice': (
            '研究设计审查严格按研究类型豁免不适用条款（如观察性研究不强加 RCT 随机化要求），'
            '所有缺失信息均诚实记为 not_reported 或 unverifiable，绝不断言作者未执行对应步骤。'
        ),
    }


# ===========================================================================
# 3. Statistical & Quantitative Method Audit V2 (12 Items + A/B/C Epistemic Classes)
# ===========================================================================

_RE_GROUP_N_SUM = re.compile(
    r'(?:total\s*(?:of\s*)?[Nn]\s*=\s*(?P<total>\d{2,6})|(?<![A-Za-z])N\s*=\s*(?P<total2>\d{2,6}))'
    r'.{0,140}?(?:n\s*=\s*(?P<g1>\d{1,5})\s*(?:in\s+[^,;.;]+?)?(?:,|and|vs\.?|与|和)\s*n\s*=\s*(?P<g2>\d{1,5}))',
    re.I,
)
# EA-08: Natural-language parenthetical mutually-exclusive subgroup count sums, e.g.
# "n = 100 patients (58 males and 52 females)" or "共纳入 100 例患者（男性 58 例，女性 52 例）"
_RE_PAREN_TOTAL_SUBGROUP = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(?P<total>\d{2,6})|(?P<total_zh>\d{2,6})\s*(?:例|名|位)\s*(?:患者|受试者|参与者))'
    r'(?:\s+[A-Za-z][A-Za-z-]{1,24}){0,3}\s*[\(（](?P<inner>[^()（）]{4,140})[\)）]',
    re.I,
)
_RE_PAREN_NON_PARTITION_GUARD = re.compile(
    r'\b(?:including|of\s+whom|among\s+whom|with|mean|median|SD|SE|IQR|CI|range|aged?|years?|months?|days?|%)\b|其中|平均|岁|%',
    re.I,
)
_RE_PAREN_EXCLUSIVE_PART_EN = re.compile(
    r'^\s*(?P<cnt>\d{1,5})\s+(?P<cat>(?:males?|females?|men|women|boys?|girls?|'
    r'controls?|treatments?|interventions?|placebos?|cases?|exposed|unexposed|'
    r'experimental|active|sham|low[- ]?dose|high[- ]?dose|arm\s*[A-Z0-9]|group\s*[A-Z0-9])'
    r'(?:\s+(?:patients?|subjects?|participants?|arm|group))?)\s*$',
    re.I,
)
_RE_PAREN_EXCLUSIVE_PART_ZH = re.compile(
    r'^\s*(?:(?P<cat_pre>男性?|女性?|对照组|治疗组|干预组|实验组|安慰剂组|病例组)\s*(?P<cnt1>\d{1,5})\s*(?:例|名|人)?|'
    r'(?P<cnt2>\d{1,5})\s*(?:例|名|人)?\s*(?P<cat_post>男性?|女性?|对照组|治疗组|干预组|实验组|安慰剂组|病例组))\s*$'
)


def _extract_parenthetical_subgroup_mismatches(text: str) -> list[tuple[int, list[int], list[str]]]:
    """Detect mutually-exclusive parenthetical subgroup count sums that disagree with total N (EA-08)."""
    out: list[tuple[int, list[int], list[str]]] = []
    for m in _RE_PAREN_TOTAL_SUBGROUP.finditer(text):
        tot_raw = m.group('total') or m.group('total_zh')
        inner = (m.group('inner') or '').strip()
        if not tot_raw or not inner or _RE_PAREN_NON_PARTITION_GUARD.search(inner):
            continue
        tot = int(tot_raw)
        if tot < 2:
            continue
        # Split inner partition clauses by comma / semicolon / and / Chinese connectors
        parts = [
            seg.strip()
            for seg in re.split(r'\s*(?:,|;|，|、|；|\band\b|和|与)\s*', inner)
            if seg.strip()
        ]
        if len(parts) < 2 or len(parts) > 6:
            continue
        counts: list[int] = []
        labels: list[str] = []
        valid_all = True
        for seg in parts:
            me = _RE_PAREN_EXCLUSIVE_PART_EN.match(seg)
            if me:
                counts.append(int(me.group('cnt')))
                labels.append(me.group('cat').strip())
                continue
            mz = _RE_PAREN_EXCLUSIVE_PART_ZH.match(seg)
            if mz:
                counts.append(int(mz.group('cnt1') or mz.group('cnt2')))
                labels.append((mz.group('cat_pre') or mz.group('cat_post') or '').strip())
                continue
            valid_all = False
            break
        if valid_all and len(counts) >= 2 and sum(counts) != tot and max(counts) < tot * 2:
            out.append((tot, counts, labels))
    return out
_RE_FRAC_PCT = re.compile(
    r'\b(?P<num>\d{1,4})\s*/\s*(?P<den>\d{1,4})\s*\(\s*(?P<pct>\d{1,3}(?:\.\d+)?)\s*%\s*\)',
)
_RE_MULT_TESTS_CUE = re.compile(
    r'\b(?:multiple[- ]?(?:comparisons?|tests?|testing|outcomes?|hypotheses|regressions?)|\d{2,}\s+(?:[a-z-]+\s+)?(?:outcomes?|tests?|comparisons?|variables?)|subgroup\s+analysis|post[- ]?hoc)\b|'
    r'多重比较|多重检验|\d{2,}\s*(?:项|个)(?:指标|检验|结局|测验)|亚组分析|事后分析',
    re.I,
)
_RE_MULT_CORRECTION = re.compile(
    r'\b(?:Bonferroni|Benjamini[- ]?Hochberg|\bFDR\b|false\s+discovery\s+rate|Holm|Tukey|Sidak|Šidák|family[- ]?wise)\b|'
    r'Bonferroni|FDR\s*校正|Benjamini[- ]?Hochberg|Holm\s*校正|多重检验校正',
    re.I,
)
_RE_MISSING_DATA_MENTION = re.compile(
    r'\b(?:missing\s+(?:data|values?)|imput(?:ed|ation)|multiple\s+imputation|MICE|complete[- ]?case|LOCF|attrition|lost\s+to\s+follow[- ]?up|dropped\s+out|dropout)\b|'
    r'缺失值|缺失数据|多重插补|失访|脱落',
    re.I,
)
_RE_MISSING_DATA_HANDLED = re.compile(
    r'\b(?:imput(?:ed|ation)|multiple\s+imputation|MICE|complete[- ]?case\s+analysis|sensitivity\s+analysis\s+for\s+missing|intention[- ]?to[- ]?treat|missing\s+at\s+random|\bMAR\b|excluded\s+\d+\s+incomplete)\b|'
    r'多重插补|插补|完整病例分析|意向性分析|剔除.{0,8}不完整',
    re.I,
)
_RE_OUTLIER_MENTION = re.compile(
    r'\b(?:outliers?|extreme\s+values?|winsoriz(?:ed|ing)|Grubbs|IQR\s+rule|3\s*SD)\b|异常值|离群值|极端值',
    re.I,
)
_RE_OUTLIER_ADHOC = re.compile(
    r'\b(?:removed\s+(?:several|some|\d+)\s+outliers?\s+(?:after\s+inspecting|post[- ]?hoc|without\s+prespecified)|dropped\s+outliers?\s+to\s+achieve)\b|'
    r'事后剔除异常值|无预设标准剔除异常值',
    re.I,
)
_RE_P_WORDING_BAD = re.compile(
    r'\b(?:borderline\s+significant|marginally\s+significant\s+(?:confirming|proving)|approaching\s+significance\s+proves?|'
    r'p\s*>\s*0\.05\s+(?:proves?\s+no\s+effect|proves?\s+equivalence)|solely\s+because\s+p\s*<\s*0\.05)\b|'
    r'边缘显著证明|p\s*>\s*0\.05\s*证明无差异',
    re.I,
)
_RE_MODEL_ASSUMPTIONS_MENTION = re.compile(
    r'\b(?:Shapiro[- ]?Wilk|Kolmogorov[- ]?Smirnov|Levene\'?s?|normality\s+(?:was\s+)?(?:checked|tested|assessed)|'
    r'proportional\s+hazards?\s+assumption|Schoenfeld|homoscedasticity|multicollinearity|\bVIF\b|linearity\s+assumption|mixed[- ]?effects?)\b|'
    r'正态性检验|方差齐性|比例风险假设|多重共线性|混合效应模型',
    re.I,
)
_RE_TEST_PRECOND_BAD = re.compile(
    r'\b(?:one[- ]?sided\s+(?:t-?test|test)\s+without\s+justification|unpaired\s+t-?test\s+assuming\s+independent\s+observations|'
    r'technical\s+replicates?\s+were\s+(?:pooled|treated\s+as\s+independent))\b|'
    r'未经说明的单侧检验|将技术重复(?:作为|视为)独立样本',
    re.I,
)


def _map_v7_boundary_to_v8_epistemic_class(check: dict[str, Any]) -> str:
    boundary = str(check.get('verification_boundary') or '')
    check_type = str(check.get('check_type') or '')
    if boundary == 'directly_recomputable':
        return 'A_deterministic_math'
    if boundary == 'consistency_check_only':
        if check_type.startswith('cross_source_') and check.get('status') in ('conflict', 'consistent'):
            return 'A_deterministic_math'
        return 'B_context_supported_method_concern'
    if boundary in ('requires_biostatistician_review', 'requires_raw_data'):
        return 'C_specialist_judgment_required'
    return 'B_context_supported_method_concern'


def audit_statistics_v2(
    document: dict[str, Any],
    *,
    discipline: str,
    study_type: str,
    review: dict[str, Any] | None = None,
    figures_report: dict[str, Any] | None = None,
    v7_claims: dict[str, Any] | None = None,
    rule_evaluations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit all 12 statistical items and classify EVERY check into A / B / C epistemic classes."""
    v7_stat = audit_statistical_reporting(document, review=review, figures_report=figures_report)
    prose = _prose_paragraphs(document)
    full_text = _full_prose_text(document)
    exp = _as_dict(document.get('experiment'))
    test_rows = _as_list(exp.get('test_rows'))
    claim_risks = _as_list(_as_dict(v7_claims).get('items'))
    rule_by_id = {r['rule_id']: r for r in _as_list(rule_evaluations) if isinstance(r, dict) and r.get('rule_id')}

    # Wrap all V7 checks with mandatory 3-class V8 epistemic class + V2 multi-metric CI proximity resolution
    para_text_map = {p['id']: _clean_text(p.get('text', '')) for p in _paragraphs(document)}
    detailed_checks: list[dict[str, Any]] = []
    for chk in _as_list(v7_stat.get('checks')):
        wrapped = copy.deepcopy(chk)
        # V2 precision fix: in multi-metric sentences like "macro-F1 = 84.6% and AUPRC = 0.88 (95% CI [0.86, 0.90])",
        # pair the 95% CI with the immediately preceding local metric value if it falls within [lo, hi].
        if wrapped.get('check_type') == 'ci_point_estimate_ordering' and wrapped.get('status') == 'conflict':
            ev_obj = _as_dict(wrapped.get('evidence'))
            ci_pair = _as_list(ev_obj.get('ci_95'))
            ptxt = para_text_map.get(str(wrapped.get('locator') or ''), '')
            if len(ci_pair) == 2 and ptxt:
                lo_v, hi_v = float(ci_pair[0]), float(ci_pair[1])
                m_ci = re.search(r'95\s*[%％]\s*(?:CI|confidence\s+interval|置信区间)', ptxt, re.I)
                if m_ci:
                    prefix = ptxt[max(0, m_ci.start() - 55):m_ci.start()]
                    local_nums = re.findall(r'([A-Za-z0-9_-]{1,12})\s*=\s*(-?\d+(?:\.\d+)?)', prefix)
                    if local_nums:
                        near_name, near_raw = local_nums[-1]
                        near_val = float(near_raw)
                        if lo_v - 1e-6 < near_val < hi_v + 1e-6:
                            wrapped['status'] = 'consistent'
                            wrapped['severity'] = 'info'
                            wrapped['detail'] = f'邻近点估计值 {near_name}={near_val} 位于 95% CI [{lo_v}, {hi_v}] 内部（V2 多指标句就近配对核验一致）。'
                            wrapped['evidence'] = {
                                'point_estimate_name': near_name,
                                'point_estimate': near_val,
                                'ci_95': [lo_v, hi_v],
                                'v2_proximity_resolved': True,
                            }
        ec = _map_v7_boundary_to_v8_epistemic_class(wrapped)
        wrapped['epistemic_class'] = ec
        wrapped['epistemic_class_label'] = STAT_EPISTEMIC_CLASS_LABELS[ec]
        detailed_checks.append(wrapped)

    # Additional V2 deterministic math checks (A_deterministic_math):
    # (1) Subgroup N sum vs Total N consistency
    extra_seq = 0
    for p in prose:
        pid = p['id']
        txt = _clean_text(p.get('text', ''))
        for m in _RE_GROUP_N_SUM.finditer(txt):
            tot = int(m.group('total') or m.group('total2'))
            g1 = int(m.group('g1'))
            g2 = int(m.group('g2'))
            if g1 + g2 != tot and abs((g1 + g2) - tot) > 0 and max(g1, g2) < tot * 2:
                extra_seq += 1
                detailed_checks.append({
                    'check_id': f'stat_v2_group_n_sum_{extra_seq:02d}',
                    'check_type': 'subgroup_n_sum_consistency',
                    'status': 'conflict',
                    'severity': 'high',
                    'verification_boundary': 'directly_recomputable',
                    'epistemic_class': 'A_deterministic_math',
                    'epistemic_class_label': STAT_EPISTEMIC_CLASS_LABELS['A_deterministic_math'],
                    'locator': pid,
                    'detail': f'分组人数加和 n1+n2={g1}+{g2}={g1 + g2} 与总样本量 N={tot} 不一致。',
                    'evidence': {'total_n': tot, 'group_ns': [g1, g2], 'sum': g1 + g2, 'quote': _excerpt(txt, 180)},
                    'action_hint': '核对各分组人数是否遗漏脱落/第三方组别或存在抄录错误。',
                })
        # (1b) Natural-language parenthetical mutually-exclusive subgroup sum (EA-08)
        for tot, grp_counts, grp_labels in _extract_parenthetical_subgroup_mismatches(txt):
            extra_seq += 1
            expr = '+'.join(str(c) for c in grp_counts)
            detailed_checks.append({
                'check_id': f'stat_v2_paren_subgroup_sum_{extra_seq:02d}',
                'check_type': 'subgroup_n_sum_consistency',
                'status': 'conflict',
                'severity': 'high',
                'verification_boundary': 'directly_recomputable',
                'epistemic_class': 'A_deterministic_math',
                'epistemic_class_label': STAT_EPISTEMIC_CLASS_LABELS['A_deterministic_math'],
                'locator': pid,
                'detail': f'括号内互斥分组人数加和 {expr}={sum(grp_counts)}（{", ".join(grp_labels)}）与总样本量 N={tot} 不一致。',
                'evidence': {
                    'total_n': tot,
                    'group_ns': grp_counts,
                    'group_labels': grp_labels,
                    'sum': sum(grp_counts),
                    'quote': _excerpt(txt, 180),
                },
                'action_hint': '核对各互斥分组人数（如性别/分组人数）之和是否等于声明的总样本量 N。',
            })
        # (2) Fraction vs percentage consistency (e.g. 6/8 (95%))
        for mf in _RE_FRAC_PCT.finditer(txt):
            num = int(mf.group('num'))
            den = int(mf.group('den'))
            rep_pct = float(mf.group('pct'))
            if 0 < den and 0 <= num <= den:
                actual_pct = 100.0 * num / den
                if abs(actual_pct - rep_pct) > 1.0:
                    extra_seq += 1
                    detailed_checks.append({
                        'check_id': f'stat_v2_frac_pct_{extra_seq:02d}',
                        'check_type': 'fraction_percentage_consistency',
                        'status': 'conflict',
                        'severity': 'high',
                        'verification_boundary': 'directly_recomputable',
                        'epistemic_class': 'A_deterministic_math',
                        'epistemic_class_label': STAT_EPISTEMIC_CLASS_LABELS['A_deterministic_math'],
                        'locator': pid,
                        'detail': f'分数 {num}/{den} 对应百分比为 {actual_pct:.1f}%，与括号内报告的 {rep_pct:.1f}% 不一致。',
                        'evidence': {'numerator': num, 'denominator': den, 'actual_pct': round(actual_pct, 2), 'reported_pct': rep_pct},
                        'action_hint': '核对分子分母计数与百分比换算是否正确。',
                    })

    extracted = _as_dict(v7_stat.get('extracted_statistics') or v7_stat.get('extracted'))
    p_values = _as_list(extracted.get('p_values'))
    ci_95s = _as_list(extracted.get('ci_95s'))
    effect_sizes = _as_list(extracted.get('effect_sizes'))
    sample_sizes = _as_list(extracted.get('sample_sizes'))
    stat_methods = _as_list(extracted.get('statistical_methods'))

    def _conflicts_of(types: tuple[str, ...]) -> list[dict[str, Any]]:
        return [c for c in detailed_checks if c.get('check_type') in types and c.get('status') == 'conflict']

    def _consistent_of(types: tuple[str, ...]) -> list[dict[str, Any]]:
        return [c for c in detailed_checks if c.get('check_type') in types and c.get('status') == 'consistent']

    items_12: list[dict[str, Any]] = []

    def add_item(
        item_id: str,
        label_zh: str,
        status: str,
        epistemic_class: str,
        risk_level: str,
        locators: list[str],
        detail: str,
        action_hint: str,
        requires_human_confirmation: bool = True,
        verbatim_quotes: list[dict[str, Any]] | None = None,
    ) -> None:
        assert epistemic_class in VALID_STAT_EPISTEMIC_CLASSES
        items_12.append({
            'item_id': item_id,
            'label_zh': label_zh,
            'status': status,
            'epistemic_class': epistemic_class,
            'epistemic_class_label': STAT_EPISTEMIC_CLASS_LABELS[epistemic_class],
            'risk_level': risk_level,
            'evidence_locators': list(dict.fromkeys(x for x in locators if x)),
            'verbatim_quotes': verbatim_quotes or [],
            'detail': detail,
            'action_hint': action_hint,
            'requires_human_confirmation': requires_human_confirmation,
        })

    # 1. method_question_fit
    if rule_by_id.get('BIO-STAT-008', {}).get('status') == 'risk_detected':
        r8 = rule_by_id['BIO-STAT-008']
        add_item(
            'method_question_fit', '统计方法与研究问题适配性', 'high_risk',
            'B_context_supported_method_concern', 'high', r8['evidence_locators'],
            '检出多层嵌套测量使用普通独立样本检验的伪重复方法错配风险。',
            r8['remediation_hint'], True, r8['verbatim_quotes'],
        )
    elif stat_methods:
        complex_m = [m for m in stat_methods if m.get('is_complex_biostat')]
        add_item(
            'method_question_fit', '统计方法与研究问题适配性',
            'needs_specialist_review' if complex_m else 'adequate',
            'C_specialist_judgment_required', 'info',
            [m['locator'] for m in stat_methods[:3]],
            f'稿件声明统计方法（{", ".join(sorted({m["method"] for m in stat_methods}))}）；方法与研究问题的深层适配需生物统计/领域专家结合设计复核。',
            '在方法节说明选择该统计模型的理由及替代敏感性分析。', True,
        )
    else:
        add_item(
            'method_question_fit', '统计方法与研究问题适配性',
            'not_reported' if (p_values or effect_sizes) else 'adequate',
            'B_context_supported_method_concern' if p_values else 'C_specialist_judgment_required',
            'medium' if p_values else 'info',
            [p['locator'] for p in p_values[:2]],
            '稿件报告了 p 值或指标但未明确说明具体统计检验方法（未报告）。' if p_values else '未涉及复杂假设检验或无需额外检验方法声明。',
            '在统计分析小节明确列出每个定量比较对应的统计检验方法与双侧/单侧设定。', True,
        )

    # 2. sample_size_reporting
    n_conflicts = _conflicts_of(('subgroup_n_sum_consistency', 'se_sd_sqrt_n_consistency'))
    if n_conflicts:
        add_item(
            'sample_size_reporting', '样本量与分组人数报告', 'conflict',
            'A_deterministic_math', 'high', [c['locator'] for c in n_conflicts],
            n_conflicts[0]['detail'], n_conflicts[0]['action_hint'], False,
        )
    elif sample_sizes or _RE_SAMPLE_SIZE_NUM.search(full_text):
        n_locs = [s['locator'] for s in sample_sizes[:3]] or [h['paragraph_id'] for h in _find_matching_paragraphs(prose, _RE_SAMPLE_SIZE_NUM, max_hits=2)]
        add_item(
            'sample_size_reporting', '样本量与分组人数报告', 'adequate',
            'A_deterministic_math' if _consistent_of(('se_sd_sqrt_n_consistency',)) else 'B_context_supported_method_concern',
            'info', n_locs,
            '稿件报告了样本量信息，且未检出分组加和或 SE=SD/√N 数学矛盾。',
            '保持各图表、摘要与正文的样本量口径同步。', False,
        )
    else:
        add_item(
            'sample_size_reporting', '样本量与分组人数报告', 'not_reported',
            'B_context_supported_method_concern', 'medium' if (p_values or effect_sizes) else 'low', [],
            '稿件未明确报告样本量 N 或各分组人数（未报告）。',
            '补充总样本量、各组人数及独立重复单元定义。', True,
        )

    # 3. p_value_significance_wording
    p_conflicts = _conflicts_of(('p_value_bounds', 'p_value_ci_null_consistency'))
    p_bad_wording = _find_matching_paragraphs(prose, _RE_P_WORDING_BAD)
    if p_conflicts:
        add_item(
            'p_value_significance_wording', 'p 值有效性与显著性表述规范', 'conflict',
            'A_deterministic_math', 'high', [c['locator'] for c in p_conflicts],
            p_conflicts[0]['detail'], p_conflicts[0]['action_hint'], False,
        )
    elif p_bad_wording:
        add_item(
            'p_value_significance_wording', 'p 值有效性与显著性表述规范', 'needs_attention',
            'B_context_supported_method_concern', 'medium', [h['paragraph_id'] for h in p_bad_wording],
            '检出过度依赖 p 值阈值或误将 p>0.05 解释为“证明无效应”的表述风险（绝不唯 p 值判定研究可靠性）。',
            '报告精确 p 值，结合效应量与 95% CI 综合解读，避免二元化阈值断言。', True, p_bad_wording,
        )
    elif p_values:
        add_item(
            'p_value_significance_wording', 'p 值有效性与显著性表述规范', 'adequate',
            'A_deterministic_math', 'info', [p['locator'] for p in p_values[:3]],
            f'共检出 {len(p_values)} 处 p 值报告，均在数学有效区间 [0, 1] 内且未检出与 95% CI 方向冲突（不以 p 值单独评判研究可靠性）。',
            '继续保持精确 p 值与效应量/置信区间联合报告。', False,
        )
    else:
        add_item(
            'p_value_significance_wording', 'p 值有效性与显著性表述规范', 'not_reported',
            'B_context_supported_method_concern', 'info', [],
            '当前稿件未报告假设检验 p 值（未报告；若为纯描述或物理表征研究可属正常）。',
            '若涉及组间统计推断，建议报告精确 p 值并联合效应量与区间估计。', True,
        )

    # 4. confidence_intervals
    ci_conflicts = _conflicts_of(('ci_bounds_ordering', 'ci_point_estimate_ordering', 'ci_mean_se_formula'))
    ci_consistent = _consistent_of(('ci_point_estimate_ordering', 'ci_mean_se_formula'))
    if ci_conflicts:
        add_item(
            'confidence_intervals', '置信区间报告与公式一致性', 'conflict',
            'A_deterministic_math', 'high', [c['locator'] for c in ci_conflicts],
            ci_conflicts[0]['detail'], ci_conflicts[0]['action_hint'], False,
        )
    elif ci_95s:
        add_item(
            'confidence_intervals', '置信区间报告与公式一致性', 'adequate',
            'A_deterministic_math', 'info', [c['locator'] for c in ci_95s[:3]],
            f'共检出 {len(ci_95s)} 处 95% CI 报告，上下界顺序与点估计位置/公式复算一致（通过 {len(ci_consistent)} 项确定性验算）。',
            '维持效应量与 95% CI 成对报告。', False,
        )
    elif p_values and discipline in ('clinical', 'social_psych'):
        add_item(
            'confidence_intervals', '置信区间报告与公式一致性', 'needs_attention',
            'B_context_supported_method_concern', 'medium', [p['locator'] for p in p_values[:2]],
            '稿件报告了假设检验 p 值，但未报告 95% 置信区间以刻画估计精度（未报告）。',
            '按 CONSORT/STROBE/APA 规范为主要效应估计补充 95% CI。', True,
        )
    else:
        add_item(
            'confidence_intervals', '置信区间报告与公式一致性', 'not_reported',
            'B_context_supported_method_concern', 'info', [],
            '当前稿件未报告置信区间（未报告；若已通过均值 ± SD 或误差棒报告分散度可结合学科规范判断）。',
            '在关键定量估计中优先补充置信区间或明确的误差范围定义。', True,
        )

    # 5. effect_sizes
    has_stat_vs_prac = any(it.get('risk_type') == 'stat_vs_practical_significance' for it in claim_risks)
    if has_stat_vs_prac:
        sp_item = next(it for it in claim_risks if it.get('risk_type') == 'stat_vs_practical_significance')
        add_item(
            'effect_sizes', '效应量与实际幅度报告', 'high_risk',
            'B_context_supported_method_concern', 'high', [sp_item['locator']],
            '检出将微小效应量仅凭统计显著性夸大为重大临床/实际突破的风险。',
            sp_item['cautious_suggestion'], True, [{'paragraph_id': sp_item['locator'], 'quote': sp_item['original_text']}],
        )
    elif effect_sizes or re.search(r'\b(?:mean\s*(?:±|\+/-)|overpotential|accuracy|F1|AUROC|odds\s+ratio|hazard\s+ratio)\b', full_text, re.I):
        ef_locs = [e['locator'] for e in effect_sizes[:3]]
        add_item(
            'effect_sizes', '效应量与实际幅度报告', 'adequate',
            'B_context_supported_method_concern', 'info', ef_locs,
            '稿件报告了定量效应量或性能指标幅度，未检出微小效应量夸大为重大突破的修辞冲突。',
            '建议在讨论中结合最小临床重要差异（MCID）或工程实际收益解读幅度。', True,
        )
    elif p_values:
        add_item(
            'effect_sizes', '效应量与实际幅度报告', 'needs_attention',
            'B_context_supported_method_concern', 'medium', [p['locator'] for p in p_values[:2]],
            '稿件报告了 p 值但未报告标准化效应量（如 Cohen\'s d / r / OR / HR / 绝对差值）。',
            '补充效应量指标，避免仅以 p 值表达研究发现大小。', True,
        )
    else:
        add_item(
            'effect_sizes', '效应量与实际幅度报告', 'not_reported',
            'B_context_supported_method_concern', 'low', [],
            '稿件未检出标准化效应量或定量比较幅度（未报告）。',
            '在结果节补充核心定量效应大小与分散度。', True,
        )

    # 6. multiple_comparisons
    mc_trigger = _find_matching_paragraphs(prose, _RE_MULT_TESTS_CUE)
    mc_corr = _find_matching_paragraphs(prose, _RE_MULT_CORRECTION)
    soc_mult_status = rule_by_id.get('SOC-MULT-004', {}).get('status')
    if soc_mult_status == 'risk_detected' or (mc_trigger and not mc_corr):
        add_item(
            'multiple_comparisons', '多重比较与假阳性控制', 'needs_attention' if soc_mult_status != 'risk_detected' else 'high_risk',
            'B_context_supported_method_concern', 'high' if soc_mult_status == 'risk_detected' else 'medium',
            [h['paragraph_id'] for h in mc_trigger],
            '稿件涉及多项假设检验、多结局或亚组比较，但未报告多重比较校正方法（如 Bonferroni / BH-FDR / Holm）。',
            '报告校正后 p 值或明确将未校正的多项/亚组检验界定为探索性分析。', True, mc_trigger,
        )
    elif mc_corr:
        add_item(
            'multiple_comparisons', '多重比较与假阳性控制', 'adequate',
            'C_specialist_judgment_required', 'info', [h['paragraph_id'] for h in mc_corr],
            '稿件报告了多重检验校正策略（如 Bonferroni / FDR / Holm）；具体检验族界定是否恰当需统计专家复核。',
            '确保校正检验族（family of tests）与预设分析计划一致。', True, mc_corr,
        )
    else:
        add_item(
            'multiple_comparisons', '多重比较与假阳性控制', 'not_reported',
            'C_specialist_judgment_required', 'info', [],
            '当前文本未触发显式多重比较线索，也未披露多重检验校正策略（未报告）。',
            '若实际运行了多项次要检验，建议透明报告检验总数与校正策略。', True,
        )

    # 7. missing_data_handling
    md_mention = _find_matching_paragraphs(prose, _RE_MISSING_DATA_MENTION)
    md_handled = _find_matching_paragraphs(prose, _RE_MISSING_DATA_HANDLED)
    if md_handled:
        add_item(
            'missing_data_handling', '缺失值处理机制与披露', 'adequate',
            'C_specialist_judgment_required', 'info', [h['paragraph_id'] for h in md_handled],
            '稿件披露了缺失值或脱落处理方式；MAR/MNAR 假设合理性需统计专家复核。',
            '如缺失比例较高，建议补充多重插补敏感性分析。', True, md_handled,
        )
    elif md_mention:
        add_item(
            'missing_data_handling', '缺失值处理机制与披露', 'needs_attention',
            'B_context_supported_method_concern', 'medium', [h['paragraph_id'] for h in md_mention],
            '稿件提及存在数据缺失、失访或脱落，但未明确交代缺失数据处理方法（未报告处理策略）。',
            '补充各组缺失/失访比例及缺失插补或敏感性分析方案。', True, md_mention,
        )
    else:
        add_item(
            'missing_data_handling', '缺失值处理机制与披露', 'not_reported',
            'C_specialist_judgment_required', 'info', [],
            '稿件未提及缺失数据及其处理机制（未报告，不代表存在未处理的缺失数据）。',
            '建议在方法节简要声明是否存在缺失数据及处理口径。', True,
        )

    # 8. outlier_handling
    out_bad = _find_matching_paragraphs(prose, _RE_OUTLIER_ADHOC)
    out_m = _find_matching_paragraphs(prose, _RE_OUTLIER_MENTION)
    if out_bad:
        add_item(
            'outlier_handling', '异常值识别与剔除规则透明度', 'high_risk',
            'B_context_supported_method_concern', 'high', [h['paragraph_id'] for h in out_bad],
            '检出无预设标准或事后按显著性剔除异常值的风险表述。',
            '报告含异常值与剔除异常值两套敏感性分析结果，并说明预先设定的异常值判定准则。', True, out_bad,
        )
    elif out_m:
        add_item(
            'outlier_handling', '异常值识别与剔除规则透明度', 'adequate',
            'C_specialist_judgment_required', 'info', [h['paragraph_id'] for h in out_m],
            '稿件提及异常值识别或处理规则；是否影响稳健性建议结合原始数据复核。',
            '注明被剔除样本数量及敏感性分析对比。', True, out_m,
        )
    else:
        add_item(
            'outlier_handling', '异常值识别与剔除规则透明度', 'not_reported',
            'C_specialist_judgment_required', 'info', [],
            '稿件未提及异常值剔除规则（未报告，不代表隐瞒剔除数据）。',
            '若未剔除任何异常观测，可在方法中简要注明“所有有效观测均纳入分析”。', True,
        )

    # 9. model_assumptions (ALWAYS C_specialist_judgment_required — cannot verify without raw data!)
    ma_hits = _find_matching_paragraphs(prose, _RE_MODEL_ASSUMPTIONS_MENTION)
    add_item(
        'model_assumptions', '统计模型前提假设检验',
        'adequate' if ma_hits else ('unverifiable' if (stat_methods or p_values) else 'not_reported'),
        'C_specialist_judgment_required',
        'info',
        [h['paragraph_id'] for h in ma_hits],
        (
            '稿件披露了部分统计前提假设检查（如正态性/方差齐性/比例风险），但无个体级原始数据时仍无法独立验算分布假设，需生物统计专家复核。'
            if ma_hits
            else '无个体级原始数据，无法独立验证正态性、方差齐性、比例风险或残差独立性等模型前提假设（需领域/统计专家结合原始数据复核）。'
        ),
        '在方法节说明所检验的模型假设与非参数/稳健替代检验，并按需提供去标识化数据与分析脚本。',
        True,
        ma_hits,
    )

    # 10. test_preconditions
    tp_bad = _find_matching_paragraphs(prose, _RE_TEST_PRECOND_BAD)
    if tp_bad or rule_by_id.get('BIO-STAT-008', {}).get('status') == 'risk_detected':
        add_item(
            'test_preconditions', '检验前置条件与独立性前提', 'high_risk',
            'B_context_supported_method_concern', 'high',
            [h['paragraph_id'] for h in tp_bad] or rule_by_id.get('BIO-STAT-008', {}).get('evidence_locators', []),
            '检出样本独立性假设违背（如伪重复）或未经说明的单侧检验前置条件风险。',
            '核对观测独立性、配对关系及双侧检验设定，嵌套数据应改用混合效应模型。', True, tp_bad,
        )
    else:
        add_item(
            'test_preconditions', '检验前置条件与独立性前提',
            'unverifiable' if (stat_methods or p_values) else 'not_reported',
            'C_specialist_judgment_required', 'info',
            [m['locator'] for m in stat_methods[:2]],
            '未检出明显前置条件违规表述；但观测独立性、配对设计与方差结构无原始数据时无法确定性验证，需人工/统计专家复核。',
            '明确说明双侧检验、观测独立单元及配对/重复测量结构。', True,
        )

    # 11. data_figure_table_consistency
    cross_conflicts = [
        c for c in detailed_checks
        if (c.get('check_type') in ('raw_test_rows_accuracy_recomputation', 'fraction_percentage_consistency')
            or str(c.get('check_type') or '').startswith('cross_source_'))
        and c.get('status') == 'conflict'
    ]
    cross_ok = [
        c for c in detailed_checks
        if (c.get('check_type') in ('raw_test_rows_accuracy_recomputation',)
            or str(c.get('check_type') or '').startswith('cross_source_'))
        and c.get('status') == 'consistent'
    ]
    # Also inspect figures_report for explicit V8 Direction B conflicts if supplied
    fig_rep = _as_dict(figures_report)
    fig_conflicts = [
        f for f in _as_list(fig_rep.get('conflicts')) + _as_list(fig_rep.get('findings'))
        if isinstance(f, dict) and str(f.get('conflict_class') or f.get('status') or '').lower() in ('numeric_conflict', 'trend_direction_conflict', 'conflict', 'mismatch')
    ]
    if cross_conflicts or fig_conflicts:
        locs = [c['locator'] for c in cross_conflicts] + [str(f.get('figure_id') or f.get('locator') or 'figures_report') for f in fig_conflicts]
        detail_msg = cross_conflicts[0]['detail'] if cross_conflicts else f'多模态图表核验报告检出 {len(fig_conflicts)} 处正文与图表数值/趋势冲突。'
        add_item(
            'data_figure_table_consistency', '正文、表格、图表与原始记录数值一致性', 'conflict',
            'A_deterministic_math', 'high', locs, detail_msg,
            '逐项核对正文、表格、图表标注及原始预测/实验记录数值，消除抄录与版本漂移。', False,
        )
    elif cross_ok:
        add_item(
            'data_figure_table_consistency', '正文、表格、图表与原始记录数值一致性', 'consistent',
            'A_deterministic_math', 'info', [c['locator'] for c in cross_ok],
            f'通过 {len(cross_ok)} 项跨来源/原始记录数值一致性确定性核验。',
            '保持稿件修改时的图表与正文数值同步。', False,
        )
    else:
        add_item(
            'data_figure_table_consistency', '正文、表格、图表与原始记录数值一致性', 'not_reported',
            'B_context_supported_method_concern', 'info', [],
            '当前未提供可交叉比对的多源表格/图表指标或逐行原始预测记录，未执行跨源数值一致性核对。',
            '可接入结构化表格、图表分析报告或原始实验 CSV 以启用确定性跨源复算。', True,
        )

    # 12. result_conclusion_consistency
    rc_risks = [
        it for it in claim_risks
        if it.get('risk_type') in ('stat_vs_practical_significance', 'exploratory_as_confirmatory', 'limitation_conclusion_conflict')
    ]
    if rc_risks or rule_by_id.get('CLIN-ENDP-005', {}).get('status') == 'risk_detected':
        locs = [it['locator'] for it in rc_risks[:3]]
        add_item(
            'result_conclusion_consistency', '统计结果与结论推断一致性', 'high_risk',
            'B_context_supported_method_concern', 'high', locs,
            '检出统计结果强度与结论断言不一致（如微小效应量夸大、探索性/亚组结果确证化或主要终点阴性仍宣称确证获益）。',
            '请严格依据主要终点、效应量及置信区间重新校准摘要与结论表述。', True,
        )
    elif p_conflicts or ci_conflicts or n_conflicts or cross_conflicts:
        add_item(
            'result_conclusion_consistency', '统计结果与结论推断一致性', 'needs_attention',
            'A_deterministic_math', 'high', [c['locator'] for c in (p_conflicts + ci_conflicts + n_conflicts + cross_conflicts)[:3]],
            '上游统计数值存在确定性数学矛盾或跨源冲突，在数值澄清前下游结论可靠性受影响。',
            '优先修正上游统计数值冲突后再复核结论。', True,
        )
    else:
        add_item(
            'result_conclusion_consistency', '统计结果与结论推断一致性', 'adequate',
            'B_context_supported_method_concern', 'info', [],
            '未检出统计结果与结论之间的明显数值或显著性方向冲突。',
            '仍建议结合实际意义与局限性复核结论强度。', True,
        )

    by_epistemic_class = {cls: 0 for cls in VALID_STAT_EPISTEMIC_CLASSES}
    for it in items_12:
        by_epistemic_class[it['epistemic_class']] += 1
    detailed_by_class = {cls: 0 for cls in VALID_STAT_EPISTEMIC_CLASSES}
    for chk in detailed_checks:
        detailed_by_class[chk['epistemic_class']] += 1

    a_conflicts = [
        c for c in detailed_checks
        if c.get('epistemic_class') == 'A_deterministic_math' and c.get('status') == 'conflict'
    ]
    b_concerns = [
        it for it in items_12
        if it.get('epistemic_class') == 'B_context_supported_method_concern'
        and it.get('status') in ('high_risk', 'needs_attention', 'conflict')
    ]
    c_reviews = [
        it for it in items_12
        if it.get('epistemic_class') == 'C_specialist_judgment_required'
    ]

    return {
        'item_count': len(items_12),
        'items': items_12,
        'detailed_checks': detailed_checks,
        'extracted': extracted,
        'raw_data_provided': bool(test_rows),
        'raw_data_verified': False,  # Strict honesty: raw statistical distributions are NEVER claimed verified!
        'raw_accuracy_recomputed': bool(test_rows and exp.get('reported_accuracy') is not None),
        'p_value_sole_reliability_policy': 'never_judge_by_p_value_alone',
        'summary': {
            'items_by_epistemic_class': by_epistemic_class,
            'detailed_checks_by_epistemic_class': detailed_by_class,
            'deterministic_math_conflict_count': len(a_conflicts),
            'context_method_concern_count': len(b_concerns),
            'specialist_judgment_item_count': len(c_reviews),
            'total_conflicts': len(a_conflicts) + len([it for it in items_12 if it['status'] == 'conflict']),
        },
        'honesty_notice': (
            '无个体级原始数据时绝不宣称原始统计结果已验证（raw_data_verified=False）；'
            '即便提交了 experiment.test_rows，确定性复算亦严格限于提交记录的准确率校验。'
            '绝不以 p 值单独评判研究可靠性。'
        ),
    }


# ===========================================================================
# 4. Claim Strength & Conclusion Boundary Analyzer V2 (8 Patterns & 6 Levels)
# ===========================================================================

_RE_CLAIM_CUE = re.compile(
    r'\b(?:conclude|in\s+conclusion|demonstrat(?:e|ed|es)|show(?:s|ed|n)?|prov(?:e|ed|es|en)|confirm(?:s|ed)?|'
    r'establish(?:es|ed)?|indicat(?:e|ed|es)|suggest(?:s|ed)?|outperform(?:s|ed)?|improv(?:e|ed|es)|'
    r'reduc(?:e|ed|es)|prevent(?:s|ed)?|associated\s+with|correlat(?:ed|es)|effective|superior|'
    r'generaliz(?:e|es|able)|universal(?:ly)?|breakthrough|durability|phase\s+purity|significant(?:ly)?|'
    r'achieved|delivered|yielded)\b|'
    r'综上所述|结论|表明|显示|证明|确证|证实|提示|优于|显著提高|显著降低|有效|普遍适用|相关|导致|引起|实现|达到',
    re.I,
)
_RE_QUANT_EVIDENCE = re.compile(
    r'(?:\bp\s*[<≤=>]\s*(?:0?\.\d+|10\s*\^\s*\{?-?\d+\}?|\d+(?:\.\d+)?\s*(?:[×xX*]|\\times)\s*10\s*\^\s*\{?-?\d+\}?|\d+(?:\.\d+)?[eE]-?\d+)|'
    r'95\s*[%％]\s*CI|\b(?:OR|HR|RR|AUC|AUROC|AUPRC|F1|d|r|SD|SE|I2|I²|CFI|RMSEA|alpha|α)\s*[=:]\s*-?\d|'
    r'(?:±|\+/-)\s*\d|\d+(?:\.\d+)?\s*[%％]|\b\d+(?:\.\d+)?\s*(?:mV|V|mA|S/cm|nm|eV|K|°C|h)\b|(?<![A-Za-z])[Nn]\s*=\s*\d+)',
    re.I,
)
_RE_COMPOUND_CAUSE_NOUN = re.compile(
    r'\b(?:all[- ]?cause|cause[- ]?specific|cause\s+of\s+(?:death|mortality)|root\s+cause|underlying\s+cause)\b',
    re.I,
)


def _filter_v7_claim_false_positives(v7_res: dict[str, Any], document: dict[str, Any]) -> dict[str, Any]:
    """Filter V7 lexical false positives (e.g., medical noun 'all-cause mortality') without mutating V7."""
    para_map = {p['id']: _clean_text(p.get('text', '')) for p in _paragraphs(document)}
    kept: list[dict[str, Any]] = []
    for it in _as_list(v7_res.get('items')):
        if it.get('risk_type') == 'correlation_as_causation':
            cues = [str(c).strip().lower() for c in _as_list(_as_dict(it.get('evidence_details')).get('matched_claim_cues'))]
            if cues and all(c in ('cause', 'causes') for c in cues):
                ptxt = para_map.get(str(it.get('locator') or ''), '')
                cleaned = _RE_COMPOUND_CAUSE_NOUN.sub(' ', ptxt)
                if not re.search(r'\b(?:causes?|caused|causally|proves?\s+causation|leads?\s+directly\s+to|results?\s+in)\b', cleaned, re.I):
                    continue
        kept.append(it)
    out = copy.deepcopy(v7_res)
    out['items'] = kept
    if isinstance(out.get('summary'), dict):
        out['summary']['total_risks'] = len(kept)
    return out
_RE_STRONG_ASSERTION = re.compile(
    r'\b(?:outperforms?\s+all|every\s+benchmark|all\s+baselines?|proves?|definitively|conclusively|'
    r'universally|effective|superior|cures?|prevents?|confirms?\s+(?:purity|efficacy|benefit)|'
    r'demonstrates?\s+(?:universal|long[- ]?term|complete))\b|'
    r'优于所有|全面超越|证明|确证|有效|普遍适用|显著改善|彻底解决',
    re.I,
)
_RE_UNVERIFIABLE_CUE = re.compile(
    r'\b(?:data\s+not\s+shown|unpublished\s+(?:data|results?)|raw\s+(?:spectra|data)\s+(?:are\s+)?(?:not\s+provided|unavailable|omitted)|'
    r'without\s+providing\s+(?:raw|XRD|TEM|NMR|benchmark|dataset)|proprietary\s+unreleased\s+benchmark|'
    r'crystal\s+phase\s+purity\s+without|on\s+every\s+benchmark)\b|'
    r'数据未展示|未提供原始(?:数据|光谱)|未公开基准|尚无数据支撑',
    re.I,
)
_RE_CAVEAT_CUE = re.compile(
    r'\b(?:associated\s+with|suggests?|may\s+(?:indicate|reflect|support)|preliminary|cautiously|'
    r'limitations?|residual\s+confounding|precludes?\s+causal|cannot\s+establish\s+causality|'
    r'limits?\s+generalizability|WEIRD|pending\s+(?:external|prospective)|remains?\s+to\s+be\s+(?:tested|validated)|'
    r'within\s+this\s+cohort|limited\s+to)\b|'
    r'提示|可能|初步|局限|残余混杂|无法确立因果|外推性受限|尚需(?:外部|前瞻性|进一步)验证|限于本研究',
    re.I,
)
_RE_SUBGROUP_OVERGEN = re.compile(
    r'\b(?:(?:post[- ]?hoc|exploratory|subgroup)\s+(?:analysis|finding|result).{0,140}(?:definitively|proves?|confirms?|policy\s+intervention|all\s+patients?|generalizes?))\b|'
    r'(?:亚组|事后|探索性).{0,60}(?:确证|证明|决定性|适用于所有)',
    re.I,
)
# EA-07: Prescriptive clinical imperatives on observational/survey designs & single-campus N<50 worldwide extrapolation
_RE_PRESCRIPTIVE_IMPERATIVE = re.compile(
    r'(?:\b(?:clinicians?\s+should\s+(?:prescribe|administer|recommend|treat)|'
    r'should\s+(?:routinely\s+)?(?:prescribe|administer)|'
    r'recommend(?:s|ed)?\s+routine\s+(?:administration|prescription|supplementation|clinical\s+use)|'
    r'should\s+be\s+(?:routinely\s+)?prescribed\s+to\s+all)\b|'
    r'临床医生应当(?:开具|处方|常规使用)|应当常规(?:处方|给药|推荐给所有))',
    re.I,
)
_RE_WORLDWIDE_UNIVERSAL_EXTRAP = re.compile(
    r'(?:\bacross\s+(?:[a-z]+\s+){0,3}populations?\s+worldwide\b|'
    r'\bto\s+all\s+(?:working\s+|adult\s+|general\s+)?(?:adults?|patients?|populations?|workers?|students?|individuals?)\b|'
    r'\bfor\s+all\s+(?:working\s+)?(?:adults?|populations?)\s+worldwide\b|'
    r'全球(?:成年|所有)?人群|适用于所有职场成人)',
    re.I,
)
_RE_SINGLE_SITE_N50 = re.compile(
    r'\b(?:single[- ]?campus|single[- ]?center(?:ed)?|single[- ]?site|single[- ]?school|single[- ]?university|convenience\s+sample|university\s+students?)\b|'
    r'单校园|单中心|单站点|便利样本',
    re.I,
)
_RE_SMALL_N_UNDER_50 = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(\d{1,3})\b|\b(\d{1,3})\s+(?:university\s+)?(?:students?|patients?|participants?|subjects?|volunteers?)\b)',
    re.I,
)
_RE_NEGATION_PRE_V2 = re.compile(
    r'(?:\b(?:(?:do|does|did|can|could|may|might|will|would|should)\s+not|cannot|never|fails?\s+to|unable\s+to)\b|'
    r'并不|不能|无法|并未|并非|不可|不应)',
    re.I,
)


def _has_pre_negation_v2(text: str, pos: int) -> bool:
    prefix = text[max(0, pos - 45): pos]
    bnd = re.search(r'[.!?。！？；;][^.!?。！？；;]*$', prefix)
    if bnd:
        prefix = prefix[bnd.start() + 1:]
    return bool(_RE_NEGATION_PRE_V2.search(prefix))


def analyze_claim_strength_v2(
    document: dict[str, Any],
    *,
    discipline: str,
    study_type: str,
    para_sections: dict[str, str],
    v7_claims: dict[str, Any] | None = None,
    statistics_v2: dict[str, Any] | None = None,
    rule_evaluations: list[dict[str, Any]] | None = None,
    cross_paper_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze all 8 claim-evidence patterns and assign exact 6 Claim Strength Levels."""
    v7_res = v7_claims if isinstance(v7_claims, dict) else analyze_claim_strength(document)
    v7_items = _as_list(v7_res.get('items'))
    v7_by_pid: dict[str, list[dict[str, Any]]] = {}
    for it in v7_items:
        v7_by_pid.setdefault(str(it.get('locator') or ''), []).append(it)

    prose = _prose_paragraphs(document)
    full_text = _full_prose_text(document)
    stat_summary = _as_dict(_as_dict(statistics_v2).get('summary'))
    stat_conflicts = [
        c for c in _as_list(_as_dict(statistics_v2).get('detailed_checks'))
        if c.get('status') == 'conflict'
    ]
    rule_list = _as_list(rule_evaluations)
    rule_risks = [r for r in rule_list if r.get('status') == 'risk_detected']
    rule_not_reported_high = [r for r in rule_list if r.get('status') == 'not_reported' and r.get('risk_level') == 'high']
    rule_by_id = {r['rule_id']: r for r in rule_list if isinstance(r, dict) and r.get('rule_id')}

    doc_has_quant = bool(_RE_QUANT_EVIDENCE.search(full_text))
    doc_has_caveats = bool(_RE_CAVEAT_CUE.search(full_text))
    doc_has_references = bool(_as_list(document.get('references')))
    doc_missing_control = bool(_RE_MISSING_CONTROL.search(full_text)) and not bool(_RE_CONTROL_GROUP.search(full_text))
    doc_has_char = bool(re.search(r'\b(?:XRD|SEM|TEM|HRTEM|XPS|NMR|FTIR|Raman|SAED)\b|衍射|电镜|核磁|光谱', full_text, re.I))

    # Optional cross-paper unverifiable/restricted provenance flag
    cp_rep = _as_dict(cross_paper_report)
    cp_unverifiable = bool(
        cp_rep.get('has_unverifiable_citations')
        or any(
            str(x.get('status') or x.get('verdict') or '').lower() in ('unverifiable', 'degraded_unverifiable', 'independence_unconfirmed')
            for x in _as_list(cp_rep.get('items')) + _as_list(cp_rep.get('claims'))
            if isinstance(x, dict)
        )
    )

    # Select claim-bearing paragraphs cleanly (never empty when prose exists)
    claim_paras: list[dict[str, Any]] = []
    for p in prose:
        pid = p['id']
        txt = _clean_text(p.get('text', ''))
        sec = para_sections.get(pid, 'body')
        if not txt:
            continue
        if (
            pid in v7_by_pid
            or sec in ('abstract', 'results', 'discussion')
            or _RE_CLAIM_CUE.search(txt)
            or _RE_UNVERIFIABLE_CUE.search(txt)
        ):
            # Avoid turning a pure limitations-only caveat paragraph into a false claim unless it has a V7 risk
            if sec == 'limitations' and pid not in v7_by_pid:
                continue
            claim_paras.append(p)
    if not claim_paras and prose:
        claim_paras = [prose[-1]]

    # Document-wide supporting quantitative snippets
    doc_support_snips: list[dict[str, Any]] = []
    for p in prose:
        pt = _clean_text(p.get('text', ''))
        if _RE_QUANT_EVIDENCE.search(pt):
            doc_support_snips.append({'paragraph_id': p['id'], 'quote': _excerpt(pt, 160)})
        if len(doc_support_snips) >= 3:
            break

    pattern_counts: dict[str, int] = {k: 0 for k, _ in CLAIM_8_PATTERNS}
    level_counts: dict[str, int] = {lv: 0 for lv in VALID_CLAIM_STRENGTH_LEVELS}
    claims: list[dict[str, Any]] = []

    v7_type_to_v8_pattern = {
        'correlation_as_causation': 'correlation_to_causation',
        'small_sample_overgeneralization': 'small_sample_overgeneralization',
        'observational_causal_language': 'observational_causal_wording',
        'stat_vs_practical_significance': 'stat_vs_practical_significance',
        'exploratory_as_confirmatory': 'subgroup_overgeneralization',
        'limitation_conclusion_conflict': 'limitation_conclusion_conflict',
    }

    for idx, p in enumerate(claim_paras, start=1):
        pid = p['id']
        txt = _clean_text(p.get('text', ''))
        sec = para_sections.get(pid, 'body')
        local_v7 = v7_by_pid.get(pid, [])
        local_quant = bool(_RE_QUANT_EVIDENCE.search(txt))
        local_caveat = bool(_RE_CAVEAT_CUE.search(txt))
        local_strong = bool(_RE_STRONG_ASSERTION.search(txt))
        local_unverifiable = bool(_RE_UNVERIFIABLE_CUE.search(txt))

        patterns_triggered: list[str] = []
        counter_evidence: list[dict[str, Any]] = []
        supporting_evidence: list[dict[str, Any]] = []
        suggestions: list[str] = []

        if local_quant:
            supporting_evidence.append({'paragraph_id': pid, 'quote': _excerpt(txt, 180), 'kind': 'local_quantitative_evidence'})
        elif doc_support_snips:
            for snip in doc_support_snips[:2]:
                if snip['paragraph_id'] != pid:
                    supporting_evidence.append({'paragraph_id': snip['paragraph_id'], 'quote': snip['quote'], 'kind': 'upstream_quantitative_evidence'})

        # Map V7 epistemic risks on this paragraph
        for r in local_v7:
            pat_key = v7_type_to_v8_pattern.get(r['risk_type'])
            if pat_key and pat_key not in patterns_triggered:
                patterns_triggered.append(pat_key)
            counter_evidence.append({
                'source': r['risk_id'],
                'paragraph_id': r['locator'],
                'detail': r['risk_reason'],
                'evidence_basis': r['evidence_basis'],
            })
            if r.get('cautious_suggestion'):
                suggestions.append(r['cautious_suggestion'])

        # Additional V2 overstatement triggers grounded on paragraph `pid`
        if _RE_SUBGROUP_OVERGEN.search(txt) and not re.search(r'\b(?:exploratory\s+only|hypothesis[- ]?generating|requires?\s+confirmation)\b|仅作探索性', txt, re.I):
            if 'subgroup_overgeneralization' not in patterns_triggered:
                patterns_triggered.append('subgroup_overgeneralization')
                counter_evidence.append({
                    'source': 'v2_subgroup_guard',
                    'paragraph_id': pid,
                    'detail': '将事后/探索性亚组分析表述为确证性或广泛政策结论。',
                })

        # EA-07: Prescriptive clinical imperatives on observational/survey designs (non-RCT, non-negated)
        is_obs_or_survey = (
            study_type in ('observational', 'survey_psych')
            or bool(re.search(r'\b(?:cross[- ]?sectional|observational|online\s+survey|questionnaire|retrospective\s+cohort)\b|横断面|问卷调查|观察性', full_text, re.I))
        ) and study_type != 'rct'
        if is_obs_or_survey and sec in ('abstract', 'discussion', 'conclusion', 'body'):
            m_presc = _RE_PRESCRIPTIVE_IMPERATIVE.search(txt)
            if m_presc and not _has_pre_negation_v2(txt, m_presc.start()):
                if 'observational_causal_wording' not in patterns_triggered:
                    patterns_triggered.append('observational_causal_wording')
                    counter_evidence.append({
                        'source': 'v2_prescriptive_imperative_guard',
                        'paragraph_id': pid,
                        'detail': f'观察性/问卷研究（{study_type}）不具备干预因果确证力，却使用了临床处方/常规干预祈使措辞「{m_presc.group(0)}」。',
                    })
                    suggestions.append('观察性或横断面问卷结果仅能提示统计关联，建议删去“应开具处方/常规给药”等干预性建议，改为待随机对照试验验证。')

        # EA-07: Single-campus / single-center small sample (N < 50) paired with worldwide / universal extrapolation
        if sec in ('abstract', 'discussion', 'conclusion', 'body'):
            m_ww = _RE_WORLDWIDE_UNIVERSAL_EXTRAP.search(txt)
            if m_ww and not _has_pre_negation_v2(txt, m_ww.start()):
                has_single_site = bool(_RE_SINGLE_SITE_N50.search(full_text))
                small_n50_vals = [
                    int(m_n.group(1) or m_n.group(2))
                    for m_n in _RE_SMALL_N_UNDER_50.finditer(full_text)
                    if 1 <= int(m_n.group(1) or m_n.group(2)) < 50
                ]
                if has_single_site and small_n50_vals:
                    if 'small_sample_overgeneralization' not in patterns_triggered:
                        patterns_triggered.append('small_sample_overgeneralization')
                        counter_evidence.append({
                            'source': 'v2_single_site_n50_overgen_guard',
                            'paragraph_id': pid,
                            'detail': f'单校园/单中心小样本（N={min(small_n50_vals)} < 50）研究却外推至全球/全人群「{m_ww.group(0)}」。',
                        })
                        suggestions.append('请将结论范围严格限定于当前单校园/单中心调查人群，避免外推至全球或所有成年群体。')

        # Check rule-level overstatement violations anchored on this paragraph
        for rr in rule_risks:
            if pid in _as_list(rr.get('evidence_locators')):
                rid = rr['rule_id']
                if rid in ('CLIN-CAUS-007', 'CLIN-ENDP-005', 'SOC-PREREG-001', 'SOC-POW-002', 'PCM-SAFE-007'):
                    mapped = {
                        'CLIN-CAUS-007': 'observational_causal_wording',
                        'CLIN-ENDP-005': 'results_support_claim',
                        'SOC-PREREG-001': 'subgroup_overgeneralization',
                        'SOC-POW-002': 'small_sample_overgeneralization',
                        'PCM-SAFE-007': 'limitation_conclusion_conflict',
                    }[rid]
                    if mapped not in patterns_triggered:
                        patterns_triggered.append(mapped)
                    counter_evidence.append({
                        'source': rid,
                        'paragraph_id': pid,
                        'detail': rr['rationale'],
                    })
                    if rr.get('remediation_hint'):
                        suggestions.append(rr['remediation_hint'])
                else:
                    counter_evidence.append({
                        'source': rid,
                        'paragraph_id': pid,
                        'detail': rr['rationale'],
                    })

        # Check if statistical conflict sits on this paragraph
        local_stat_conflicts = [c for c in stat_conflicts if str(c.get('locator') or '').split('#')[0] == pid]
        for sc in local_stat_conflicts:
            counter_evidence.append({
                'source': sc['check_id'],
                'paragraph_id': pid,
                'detail': sc['detail'],
            })

        # Check unverifiable material-specific claims (e.g., claiming crystal phase purity with zero XRD/TEM/NMR)
        phase_purity_without_char = (
            discipline == 'physical_chem_materials'
            and bool(re.search(r'\b(?:phase\s+purity|single\s+crystalline|crystal\s+structure\s+confirmed)\b|晶相纯度|单晶结构', txt, re.I))
            and not doc_has_char
        )
        bare_universal_benchmark_unverifiable = (
            discipline == 'engineering_cs'
            and bool(re.search(r'\b(?:outperforms?\s+all\s+baselines?\s+on\s+every\s+benchmark|beats?\s+every\s+method\s+on\s+all\s+datasets?)\b|在所有基准上超越全部基线', txt, re.I))
            and not doc_has_quant
            and not doc_has_references
        )

        # Assign exact 6-level Claim Strength Level
        overstatement_keys = {
            'correlation_to_causation',
            'small_sample_overgeneralization',
            'observational_causal_wording',
            'limitation_conclusion_conflict',
            'subgroup_overgeneralization',
            'stat_vs_practical_significance',
        }
        has_overstatement = bool(set(patterns_triggered) & overstatement_keys) or (
            rule_by_id.get('CLIN-ENDP-005', {}).get('status') == 'risk_detected'
            and pid in _as_list(rule_by_id.get('CLIN-ENDP-005', {}).get('evidence_locators'))
        )

        # Meta-analysis claiming definitive proof from observational studies without PRISMA
        if (
            study_type == 'meta_analysis'
            and bool(re.search(r'\b(?:definitively\s+proves?|proves?\s+causality|definitive\s+clinical\s+proof)\b|确证因果|决定性临床证明', txt, re.I))
            and not re.search(r'\b(?:does\s+not\s+prove|cannot\s+prove)\b', txt, re.I)
        ):
            has_overstatement = True
            if 'observational_causal_wording' not in patterns_triggered:
                patterns_triggered.append('observational_causal_wording')
            counter_evidence.append({
                'source': 'meta_analysis_overclaim_guard',
                'paragraph_id': pid,
                'detail': '荟萃分析未提供随机试验偏倚风险评估与异质性控制却宣称决定性因果证明。',
            })

        # Determine final strength level
        if has_overstatement:
            level = 'Potentially Overstated'
            if 'evidence_conclusion_strength_fit' not in patterns_triggered:
                patterns_triggered.append('evidence_conclusion_strength_fit')
            rationale = (
                f'段 §{pid} 存在主张强度超出研究设计或实证边界的风险（命中：{", ".join(patterns_triggered)}）。'
                '提示结论措辞需降调与限定，绝不据此指控学术不端。'
            )
        elif local_unverifiable or phase_purity_without_char or bare_universal_benchmark_unverifiable or (cp_unverifiable and not local_quant):
            level = 'Not Verifiable'
            if 'results_support_claim' not in patterns_triggered:
                patterns_triggered.append('results_support_claim')
            counter_evidence.append({
                'source': 'verifiability_boundary',
                'paragraph_id': pid,
                'detail': '该主张依赖未提交的原始表征光谱、未披露基准/指标或不可核验外部材料，无法从当前稿件验证。',
            })
            rationale = f'段 §{pid} 的主张缺少可定位的实证数据或依赖未提供原始材料，当前无法核验（Not Verifiable）。'
            suggestions.append('补充对应的原始表征/基准评测数据、实验参数与可追溯来源，或将该表述限定为待验证假设。')
        elif (not doc_has_quant and (local_strong or sec in ('abstract', 'discussion', 'results'))) or (
            doc_missing_control and local_strong and not local_caveat
        ):
            level = 'Insufficient Evidence'
            if 'results_support_claim' not in patterns_triggered:
                patterns_triggered.append('results_support_claim')
            if 'evidence_conclusion_strength_fit' not in patterns_triggered:
                patterns_triggered.append('evidence_conclusion_strength_fit')
            counter_evidence.append({
                'source': 'insufficient_empirical_support',
                'paragraph_id': pid,
                'detail': '稿件缺少支撑该强主张所需的定量实验指标、对照比较或统计不确定度。',
            })
            rationale = f'段 §{pid} 提出了明确结论或优势断言，但稿件缺乏足够定量指标或对照证据支撑（Insufficient Evidence）。'
            suggestions.append('补充完整定量结果、对照组比较与不确定度信息，或弱化断言强度。')
        elif (
            local_stat_conflicts
            or stat_summary.get('deterministic_math_conflict_count', 0) > 0
            or stat_summary.get('context_method_concern_count', 0) > 0
            or len(rule_risks) > 0
            or len(rule_not_reported_high) >= 2
        ):
            level = 'Partially Supported'
            if 'results_support_claim' not in patterns_triggered:
                patterns_triggered.append('results_support_claim')
            if 'evidence_conclusion_strength_fit' not in patterns_triggered:
                patterns_triggered.append('evidence_conclusion_strength_fit')
            if not counter_evidence:
                if stat_conflicts:
                    counter_evidence.append({'source': stat_conflicts[0]['check_id'], 'paragraph_id': stat_conflicts[0]['locator'], 'detail': stat_conflicts[0]['detail']})
                elif rule_risks:
                    counter_evidence.append({'source': rule_risks[0]['rule_id'], 'paragraph_id': pid, 'detail': rule_risks[0]['rationale']})
                elif rule_not_reported_high:
                    counter_evidence.append({
                        'source': rule_not_reported_high[0]['rule_id'],
                        'paragraph_id': pid,
                        'detail': f'存在关键方法学信息未报告（如 {", ".join(r["rule_id"] for r in rule_not_reported_high[:3])}）。',
                    })
            rationale = (
                f'段 §{pid} 具有一定定量证据基础，但稿件存在尚未澄清的统计冲突、关键方法学缺口或高风险规则未披露项，'
                '因此评定为部分受支持（Partially Supported）。'
            )
            suggestions.append('优先补齐缺失的关键方法学与统计报告要素（如效应量、置信区间、校正方法或实验重复细节）以增强证据闭环。')
        elif (
            study_type in ('observational', 'survey_psych')
            or local_caveat
            or len(rule_not_reported_high) == 1
            or (not local_quant and doc_has_caveats)
        ):
            level = 'Supported with Limitations'
            if 'results_support_claim' not in patterns_triggered:
                patterns_triggered.append('results_support_claim')
            if 'evidence_conclusion_strength_fit' not in patterns_triggered:
                patterns_triggered.append('evidence_conclusion_strength_fit')
            rationale = (
                f'段 §{pid} 具备定量证据支持且措辞克制，同时结合研究设计（{study_type}）或文稿明确披露的适用局限，'
                '在限定边界内受证据支撑（Supported with Limitations）。'
            )
        else:
            level = 'Strongly Supported'
            if 'results_support_claim' not in patterns_triggered:
                patterns_triggered.append('results_support_claim')
            if 'evidence_conclusion_strength_fit' not in patterns_triggered:
                patterns_triggered.append('evidence_conclusion_strength_fit')
            rationale = (
                f'段 §{pid} 具有充分定量结果、匹配的研究设计控制与一致的统计披露，未检出明显越界或矛盾（Strongly Supported；仍需领域专家最终确认）。'
            )

        for pk in patterns_triggered:
            if pk in pattern_counts:
                pattern_counts[pk] += 1
        level_counts[level] += 1

        claims.append({
            'claim_id': f'clm_v2_{idx:02d}',
            'paragraph_id': pid,
            'section': sec,
            'section_label': SECTION_LABELS.get(sec, sec),
            'verbatim_quote': _excerpt(txt, 260),
            'strength_level': level,
            'strength_level_label': CLAIM_STRENGTH_LEVEL_LABELS[level],
            'patterns_triggered': patterns_triggered,
            'supporting_evidence': supporting_evidence,
            'counter_evidence': counter_evidence,
            'rationale': rationale,
            'cautious_suggestion': '；'.join(dict.fromkeys(suggestions)) if suggestions else '当前表述与证据边界基本一致，可保持克制学术措辞。',
            'requires_human_confirmation': True,
            'misconduct_claimed': False,
            'auto_rewrite_applied': False,
        })

    return {
        'claim_count': len(claims),
        'claims': claims,
        'v7_claim_risks': v7_items,
        'summary': {
            'by_strength_level': level_counts,
            'by_pattern': pattern_counts,
            'overstated_count': level_counts['Potentially Overstated'],
            'insufficient_or_unverifiable_count': level_counts['Insufficient Evidence'] + level_counts['Not Verifiable'],
            'partially_supported_count': level_counts['Partially Supported'],
            'supported_count': level_counts['Strongly Supported'] + level_counts['Supported with Limitations'],
        },
        'requires_human_confirmation': True,
        'misconduct_claimed': False,
        'auto_rewrite_applied': False,
        'honesty_notice': (
            '主张强度评级严格限于文本证据边界分析，所有条目恒置 requires_human_confirmation=True、'
            'misconduct_claimed=False、auto_rewrite_applied=False；绝不以措辞偏强指控学术不端。'
        ),
    }


# ===========================================================================
# 5. 10-Dimension Multi-Dimensional Quality Assessment (NO Single Composite Score!)
# ===========================================================================

def evaluate_quality_dimensions_v2(
    document: dict[str, Any],
    *,
    discipline: str,
    study_type: str,
    research_design: dict[str, Any],
    statistics_v2: dict[str, Any],
    claims_v2: dict[str, Any],
    reproducibility: dict[str, Any],
    rule_evaluations: list[dict[str, Any]],
    figures_report: dict[str, Any] | None = None,
    cross_paper_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate all 10 scientific quality dimensions independently without hiding weaknesses."""
    aspects_by_id = {a['aspect_id']: a for a in _as_list(research_design.get('aspects'))}
    stat_by_id = {s['item_id']: s for s in _as_list(statistics_v2.get('items'))}
    repro_gaps = _as_list(reproducibility.get('gaps'))
    claims = _as_list(claims_v2.get('claims'))
    refs = _as_list(document.get('references'))
    paragraphs = _paragraphs(document)
    tables_or_figs = [
        p for p in paragraphs
        if p.get('kind') in ('table', 'caption', 'figure')
        or isinstance(p.get('table'), dict)
        or re.search(r'\b(?:Table|Fig(?:ure)?\.?)\s*\d+|表\s*\d+|图\s*\d+', str(p.get('text') or ''), re.I)
    ]

    # Map rules to each of the 10 dimensions
    rules_by_dim: dict[str, list[dict[str, Any]]] = {dim_id: [] for dim_id, _ in QUALITY_10_DIMENSIONS}
    for r in rule_evaluations:
        if not isinstance(r, dict):
            continue
        for d in _as_list(r.get('quality_dimensions')):
            if d in rules_by_dim:
                rules_by_dim[d].append(r)

    def _finalize_dimension(
        dim_id: str,
        label_zh: str,
        *,
        evidence_count: int,
        risks: list[str],
        high_risk_flags: int,
        unknowns: list[str],
        applicable_rule_ids: list[str],
        force_insufficient: bool = False,
        requires_human_review: bool = False,
        rationale: str = '',
    ) -> dict[str, Any]:
        if high_risk_flags > 0:
            assessment = 'high_risk'
        elif risks:
            assessment = 'needs_attention'
        elif force_insufficient or (evidence_count == 0 and unknowns):
            assessment = 'insufficient_info'
        elif len(unknowns) >= 3 and evidence_count <= 1:
            assessment = 'insufficient_info'
        else:
            assessment = 'adequate'

        # Calibrated honest confidence: penalize unknowns, reward grounded evidence
        base_conf = 0.85 if evidence_count >= 2 else (0.72 if evidence_count == 1 else 0.45)
        conf = max(0.25, min(0.95, base_conf - 0.08 * min(4, len(unknowns))))
        if assessment == 'insufficient_info':
            conf = min(conf, 0.45)

        hr = requires_human_review or assessment in ('high_risk', 'needs_attention', 'insufficient_info')
        return {
            'dimension_id': dim_id,
            'label_zh': label_zh,
            'assessment': assessment,
            'evidence_count': evidence_count,
            'unknowns': list(dict.fromkeys(u for u in unknowns if u)),
            'risks': list(dict.fromkeys(r for r in risks if r)),
            'confidence': round(conf, 3),
            'applicable_rules': list(dict.fromkeys(applicable_rule_ids)),
            'requires_human_review': bool(hr),
            'rationale': rationale or (
                f'本维度基于 {evidence_count} 项证据线索评定为 {assessment}'
                + (f'（含 {len(risks)} 项风险提示、{len(unknowns)} 项未披露/不确定项）。' if (risks or unknowns) else '。')
            ),
        }

    def _collect_rule_signals(dim_id: str) -> tuple[int, list[str], int, list[str], list[str]]:
        ev_cnt = 0
        risks: list[str] = []
        high_cnt = 0
        unknowns: list[str] = []
        app_ids: list[str] = []
        for r in rules_by_dim[dim_id]:
            if r.get('applicable'):
                app_ids.append(r['rule_id'])
            st = r.get('status')
            if st == 'satisfied':
                ev_cnt += max(1, len(_as_list(r.get('evidence_locators'))))
            elif st == 'risk_detected':
                ev_cnt += max(1, len(_as_list(r.get('evidence_locators'))))
                risks.append(f'{r["rule_id"]}: {r["rationale"]}')
                if r.get('risk_level') == 'high':
                    high_cnt += 1
            elif st == 'partial':
                ev_cnt += 1
                risks.append(f'{r["rule_id"]} (部分披露): {r["rationale"]}')
            elif st in ('not_reported', 'unverifiable') and r.get('triggered'):
                unknowns.append(f'{r["rule_id"]} ({st}): {r["title_zh"]}')
                if r.get('risk_level') == 'high':
                    risks.append(f'{r["rule_id"]} 高重要性要素未报告: {r["title_zh"]}')
        return ev_cnt, risks, high_cnt, unknowns, app_ids

    dimensions: list[dict[str, Any]] = []

    # 1. research_design_quality
    ev, rsk, hi, unk, app = _collect_rule_signals('research_design_quality')
    for aid in ('question_design_alignment', 'subjects_inclusion_exclusion', 'control_group_design', 'sample_selection_bias', 'sample_size_power', 'randomization_blinding', 'confounding_variables', 'study_endpoints'):
        a = aspects_by_id.get(aid, {})
        if not a.get('applicable'):
            continue
        st = a.get('status')
        if st == 'adequate':
            ev += 1
        elif st == 'high_risk':
            ev += 1
            hi += 1
            rsk.append(f'{a["label_zh"]}: {a["detail"]}')
        elif st == 'needs_attention':
            ev += 1
            rsk.append(f'{a["label_zh"]}: {a["detail"]}')
        elif st in ('not_reported', 'unverifiable'):
            unk.append(f'{a["label_zh"]} ({st})')
    dimensions.append(_finalize_dimension('research_design_quality', '研究设计质量', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 2. method_transparency
    ev, rsk, hi, unk, app = _collect_rule_signals('method_transparency')
    for aid in ('subjects_inclusion_exclusion', 'data_collection_method', 'randomization_blinding'):
        a = aspects_by_id.get(aid, {})
        if not a.get('applicable'):
            continue
        if a.get('status') == 'adequate':
            ev += 1
        elif a.get('status') in ('not_reported', 'unverifiable'):
            unk.append(f'{a["label_zh"]} ({a["status"]})')
        elif a.get('status') in ('high_risk', 'needs_attention'):
            rsk.append(f'{a["label_zh"]}: {a["detail"]}')
            if a.get('status') == 'high_risk':
                hi += 1
    dimensions.append(_finalize_dimension('method_transparency', '方法透明度', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 3. statistical_reporting_completeness
    ev, rsk, hi, unk, app = _collect_rule_signals('statistical_reporting_completeness')
    for sid in ('method_question_fit', 'sample_size_reporting', 'p_value_significance_wording', 'confidence_intervals', 'effect_sizes', 'multiple_comparisons', 'missing_data_handling', 'outlier_handling'):
        s = stat_by_id.get(sid, {})
        st = s.get('status')
        if st in ('adequate', 'consistent'):
            ev += 1
        elif st in ('conflict', 'high_risk'):
            ev += 1
            hi += 1
            rsk.append(f'{s["label_zh"]}: {s["detail"]}')
        elif st == 'needs_attention':
            ev += 1
            rsk.append(f'{s["label_zh"]}: {s["detail"]}')
        elif st in ('not_reported', 'unverifiable') and s.get('risk_level') in ('high', 'medium'):
            unk.append(f'{s["label_zh"]} ({st})')
            rsk.append(f'{s["label_zh"]} 未完整报告')
        elif st in ('not_reported', 'unverifiable'):
            unk.append(f'{s["label_zh"]} ({st})')
    dimensions.append(_finalize_dimension('statistical_reporting_completeness', '统计报告完整性', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 4. evidence_consistency
    ev, rsk, hi, unk, app = _collect_rule_signals('evidence_consistency')
    for sid in ('data_figure_table_consistency', 'result_conclusion_consistency', 'p_value_significance_wording', 'confidence_intervals'):
        s = stat_by_id.get(sid, {})
        if s.get('status') in ('conflict', 'high_risk'):
            ev += 1
            hi += 1
            rsk.append(f'{s["label_zh"]}: {s["detail"]}')
        elif s.get('status') in ('consistent', 'adequate'):
            ev += 1
    cp_rep = _as_dict(cross_paper_report)
    cp_true_conflicts = [
        c for c in _as_list(cp_rep.get('conflicts'))
        if isinstance(c, dict) and c.get('conflict_class') == 'true_evidence_conflict'
    ]
    if cp_true_conflicts:
        ev += len(cp_true_conflicts)
        hi += len(cp_true_conflicts)
        rsk.append(f'跨论文证据网络检出 {len(cp_true_conflicts)} 处真实证据冲突。')
    dimensions.append(_finalize_dimension('evidence_consistency', '证据一致性', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 5. result_interpretability
    ev, rsk, hi, unk, app = _collect_rule_signals('result_interpretability')
    for sid in ('effect_sizes', 'model_assumptions', 'test_preconditions'):
        s = stat_by_id.get(sid, {})
        if s.get('status') == 'adequate':
            ev += 1
        elif s.get('status') in ('high_risk', 'conflict'):
            hi += 1
            rsk.append(f'{s["label_zh"]}: {s["detail"]}')
        elif s.get('status') == 'needs_attention':
            rsk.append(f'{s["label_zh"]}: {s["detail"]}')
        elif s.get('status') in ('unverifiable', 'not_reported'):
            unk.append(f'{s["label_zh"]} ({s["status"]})')
    dimensions.append(_finalize_dimension('result_interpretability', '结果可解释性', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 6. conclusion_boundary_reasonableness
    ev, rsk, hi, unk, app = _collect_rule_signals('conclusion_boundary_reasonableness')
    for c in claims:
        lv = c['strength_level']
        if lv in ('Strongly Supported', 'Supported with Limitations'):
            ev += 1
        elif lv == 'Potentially Overstated':
            ev += 1
            hi += 1
            rsk.append(f'§{c["paragraph_id"]} 主张可能过度陈述 ({", ".join(c["patterns_triggered"])})')
        elif lv in ('Insufficient Evidence', 'Not Verifiable'):
            rsk.append(f'§{c["paragraph_id"]} 主张评级为 {lv}')
            unk.append(f'§{c["paragraph_id"]} ({lv})')
        elif lv == 'Partially Supported':
            ev += 1
            rsk.append(f'§{c["paragraph_id"]} 仅部分受证据支持')
    dimensions.append(_finalize_dimension('conclusion_boundary_reasonableness', '结论边界合理性', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app, requires_human_review=True))

    # 7. reproducibility_information
    ev, rsk, hi, unk, app = _collect_rule_signals('reproducibility_information')
    detected_repro = sum(1 for g in repro_gaps if g.get('detected_status') == 'detected')
    partial_repro = sum(1 for g in repro_gaps if g.get('detected_status') == 'partial')
    missing_repro = [g for g in repro_gaps if g.get('detected_status') == 'not_detected']
    ev += detected_repro + partial_repro
    if detected_repro == 0 and partial_repro == 0:
        unk.append('未检出可复现性关键要素（实验条件/参数/软件版本/代码数据获取）')
    elif len(missing_repro) >= 5 and ev <= 2:
        unk.append(f'可复现性清单 {len(missing_repro)}/8 项未检出描述')
    dimensions.append(_finalize_dimension('reproducibility_information', '可重复性信息', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 8. data_figure_transparency
    ev, rsk, hi, unk, app = _collect_rule_signals('data_figure_transparency')
    fig_rep = _as_dict(figures_report)
    if tables_or_figs:
        ev += len(tables_or_figs)
    if fig_rep:
        ev += max(1, len(_as_list(fig_rep.get('figures'))))
    if stat_by_id.get('data_figure_table_consistency', {}).get('status') == 'conflict':
        hi += 1
        rsk.append(stat_by_id['data_figure_table_consistency']['detail'])
    if not _as_list(_as_dict(document.get('experiment')).get('test_rows')):
        unk.append('未提交逐行原始实验数据（raw_data_verified=False）')
    code_data_gap = next((g for g in repro_gaps if g.get('facet') == 'code_data_access'), None)
    if code_data_gap and code_data_gap.get('detected_status') == 'detected':
        ev += 1
    elif code_data_gap and code_data_gap.get('detected_status') == 'not_detected':
        unk.append('未检出公开数据/代码可用性声明')
    dimensions.append(_finalize_dimension('data_figure_transparency', '数据与图表透明度', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 9. limitations_disclosure
    ev, rsk, hi, unk, app = _collect_rule_signals('limitations_disclosure')
    lim_a = aspects_by_id.get('limitations_disclosure', {})
    if lim_a.get('status') == 'adequate':
        ev += max(1, len(_as_list(lim_a.get('evidence_locators'))))
    elif lim_a.get('status') == 'needs_attention':
        ev += 1
        hi += 1
        rsk.append(lim_a.get('detail', '局限性与结论存在冲突'))
    else:
        unk.append('稿件未检出独立局限性披露（not_reported）')
    dimensions.append(_finalize_dimension('limitations_disclosure', '局限性披露', evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app))

    # 10. citation_source_traceability
    ev, rsk, hi, unk, app = _collect_rule_signals('citation_source_traceability')
    if refs:
        ev += len(refs)
        with_doi_or_excerpt = sum(1 for ref in refs if isinstance(ref, dict) and (ref.get('doi') or ref.get('excerpt') or ref.get('url')))
        if with_doi_or_excerpt == 0:
            unk.append('参考文献列表缺少 DOI/URL 或原文摘录锚点')
    else:
        # Check inline citations
        inline_cites = re.findall(r'\[\d+(?:\s*[-,]\s*\d+)*\]|\([A-Z][a-z]+(?:\s+et\s+al\.)?,\s*(?:19|20)\d{2}\)', _full_prose_text(document))
        if inline_cites:
            ev += 1
            unk.append('正文存在引文标记，但未附带结构化 references 元数据供溯源核验')
        else:
            unk.append('未提供结构化参考文献列表（references 为空），无法核验外部来源可追溯性')
    if cp_rep:
        ev += 1
        if cp_rep.get('has_unverifiable_citations'):
            unk.append('跨论文证据报告标注存在不可核验/受限引文来源')
    dimensions.append(_finalize_dimension(
        'citation_source_traceability', '引用与来源可追溯性',
        evidence_count=ev, risks=rsk, high_risk_flags=hi, unknowns=unk, applicable_rule_ids=app,
        force_insufficient=(ev == 0),
    ))

    profile_counts = {k: 0 for k in VALID_DIMENSION_ASSESSMENTS}
    for d in dimensions:
        profile_counts[d['assessment']] += 1
    weakest = [d['dimension_id'] for d in dimensions if d['assessment'] in ('high_risk', 'needs_attention')]

    return {
        'dimension_count': len(dimensions),
        'dimensions': dimensions,
        'single_composite_score_suppressed': True,
        'cross_discipline_comparable': False,
        'summary_profile': {
            'discipline': discipline,
            'study_type': study_type,
            'counts_by_assessment': profile_counts,
            'weakest_dimensions': weakest,
            'requires_human_review_count': sum(1 for d in dimensions if d['requires_human_review']),
            'scope_notice': (
                '10 项科研质量维度彼此独立呈现，严禁折叠为单一综合分或用于跨学科机械横向排序；'
                '每个维度均单独列出风险、未知项与适用规则。'
            ),
        },
    }


# ===========================================================================
# 6. Main Public Entrypoints: Analyze, Targeted Recheck, Report & Benchmark
# ===========================================================================

def _get_rule_store(rule_store: QualityRuleStore | None) -> QualityRuleStore:
    if isinstance(rule_store, QualityRuleStore):
        return rule_store
    return QualityRuleStore()


def _extract_normalized_findings(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build deterministic keyed finding map for targeted recheck diffing."""
    findings: dict[str, dict[str, Any]] = {}

    for r in _as_list(report.get('rule_evaluations')):
        st = r.get('status')
        if st in ('risk_detected', 'partial', 'not_reported', 'unverifiable') and r.get('triggered'):
            if st == 'not_reported' and r.get('risk_level') == 'low':
                continue
            key = f'rule:{r["rule_id"]}'
            findings[key] = {
                'finding_key': key,
                'category': 'discipline_rule',
                'id': r['rule_id'],
                'status': st,
                'risk_level': r.get('risk_level', 'medium'),
                'locators': _as_list(r.get('evidence_locators')),
                'detail': r.get('rationale', ''),
            }

    for a in _as_list(_as_dict(report.get('research_design')).get('aspects')):
        if a.get('status') in ('high_risk', 'needs_attention'):
            key = f'design:{a["aspect_id"]}'
            findings[key] = {
                'finding_key': key,
                'category': 'research_design',
                'id': a['aspect_id'],
                'status': a['status'],
                'risk_level': a.get('risk_level', 'medium'),
                'locators': _as_list(a.get('evidence_locators')),
                'detail': a.get('detail', ''),
            }

    for c in _as_list(_as_dict(report.get('statistics')).get('detailed_checks')):
        if c.get('status') == 'conflict':
            key = f'stat:{c["check_type"]}:{c.get("locator", "")}'
            findings[key] = {
                'finding_key': key,
                'category': 'statistics_math',
                'id': c['check_type'],
                'status': 'conflict',
                'risk_level': c.get('severity', 'high'),
                'locators': [c.get('locator', '')],
                'detail': c.get('detail', ''),
            }

    for it in _as_list(_as_dict(report.get('statistics')).get('items')):
        if it.get('status') in ('high_risk', 'needs_attention', 'conflict'):
            key = f'stat_item:{it["item_id"]}'
            findings[key] = {
                'finding_key': key,
                'category': 'statistics_method',
                'id': it['item_id'],
                'status': it['status'],
                'risk_level': it.get('risk_level', 'medium'),
                'locators': _as_list(it.get('evidence_locators')),
                'detail': it.get('detail', ''),
            }

    for cl in _as_list(_as_dict(report.get('claims')).get('claims')):
        if cl.get('strength_level') in ('Potentially Overstated', 'Insufficient Evidence', 'Not Verifiable'):
            key = f'claim:{cl["paragraph_id"]}:{cl["strength_level"]}'
            findings[key] = {
                'finding_key': key,
                'category': 'claim_boundary',
                'id': cl['claim_id'],
                'status': cl['strength_level'],
                'risk_level': 'high' if cl['strength_level'] == 'Potentially Overstated' else 'medium',
                'locators': [cl['paragraph_id']],
                'detail': cl.get('rationale', ''),
            }

    return findings


def analyze_scientific_quality_v2(
    document: dict[str, Any],
    *,
    discipline: str | None = None,
    study_type: str | None = None,
    figures_report: dict[str, Any] | None = None,
    cross_paper_report: dict[str, Any] | None = None,
    rule_store: QualityRuleStore | None = None,
    rule_version_filter: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Single source of truth for Deep Scientific Quality Engine V2 analysis."""
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('analyze_scientific_quality_v2 需要包含 manuscript 对象的有效文档。')

    t0 = time.perf_counter()
    # Read-only defensive snapshot so caller document is NEVER mutated
    doc_view = copy.deepcopy(document)
    store = _get_rule_store(rule_store)
    registered_discs = [d['discipline_id'] for d in store.list_disciplines()]

    detection = detect_discipline_and_study_type(
        doc_view,
        discipline=discipline,
        study_type=study_type,
        available_disciplines=registered_discs,
    )
    resolved_discipline = detection['discipline']
    resolved_study_type = detection['study_type']

    # Compose existing engine.review safely when structured experiment is valid
    engine_review: dict[str, Any] | None = None
    if isinstance(doc_view.get('experiment'), dict):
        try:
            validate_input(doc_view)
            engine_review = run_engine_review(copy.deepcopy(doc_view))
        except (ValueError, KeyError, TypeError):
            engine_review = None

    cn = analyze_consistency_network(doc_view, review=engine_review)
    para_sections: dict[str, str] = cn.get('paragraph_sections', {})
    doc_hash = digest(doc_view)
    para_hashes = _compute_paragraph_hashes(doc_view)
    exp_hash = digest(_as_dict(doc_view.get('experiment')))

    # Evaluate active enabled rules for the resolved discipline
    active_rules = store.list_rules(
        discipline=resolved_discipline,
        enabled_only=True,
        version_filter=rule_version_filter,
    )
    rule_evaluations: list[dict[str, Any]] = []
    for rule in active_rules:
        ev = evaluate_rule_on_document(
            rule,
            doc_view,
            study_type=resolved_study_type,
            para_sections=para_sections,
        )
        ev['recheck_mode'] = 'full_eval'
        rule_evaluations.append(ev)
        store.record_rule_execution(
            rule['rule_id'],
            rule_version=rule['version'],
            discipline=resolved_discipline,
            study_type=resolved_study_type,
            outcome_status=ev['status'],
            risk_level=ev['risk_level'],
            evidence_count=len(ev['evidence_locators']),
            requires_human_confirmation=ev['requires_human_confirmation'],
            document_hash=doc_hash,
            project_id=str(project_id or ''),
            details={'locators': ev['evidence_locators'], 'epistemic_class': ev['epistemic_class']},
        )

    # Compose V7 analyzers (zero mutation) + V2 lexical precision refinement
    v7_claims = _filter_v7_claim_false_positives(
        analyze_claim_strength(doc_view, review=engine_review, consistency_network=cn),
        doc_view,
    )
    reproducibility = audit_reproducibility_gaps(doc_view, consistency_network=cn)

    # Run all 4 V2 core audits
    research_design = audit_research_design(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        para_sections=para_sections,
        v7_claims=v7_claims,
        rule_evaluations=rule_evaluations,
    )
    statistics_v2 = audit_statistics_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        review=engine_review,
        figures_report=figures_report,
        v7_claims=v7_claims,
        rule_evaluations=rule_evaluations,
    )
    claims_v2 = analyze_claim_strength_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        para_sections=para_sections,
        v7_claims=v7_claims,
        statistics_v2=statistics_v2,
        rule_evaluations=rule_evaluations,
        cross_paper_report=cross_paper_report,
    )
    quality_dimensions = evaluate_quality_dimensions_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        research_design=research_design,
        statistics_v2=statistics_v2,
        claims_v2=claims_v2,
        reproducibility=reproducibility,
        rule_evaluations=rule_evaluations,
        figures_report=figures_report,
        cross_paper_report=cross_paper_report,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    rule_status_counts: dict[str, int] = {}
    for ev in rule_evaluations:
        st = ev['status']
        rule_status_counts[st] = rule_status_counts.get(st, 0) + 1

    # Compute honest uncertainty tier for calibration & UI transparency based on material audit unknowns
    has_unverifiable_claim = (
        claims_v2['summary']['by_strength_level']['Not Verifiable'] > 0
        or claims_v2['summary']['by_strength_level']['Insufficient Evidence'] > 0
    )
    not_reported_rules = sum(
        1 for ev in rule_evaluations
        if ev.get('triggered') and ev.get('status') in ('not_reported', 'unverifiable')
    )
    partial_rules = sum(1 for ev in rule_evaluations if ev.get('status') == 'partial')
    # EA-01: When 100% of active discipline rules are not_applicable, force high uncertainty!
    all_rules_not_applicable = (
        len(rule_evaluations) > 0
        and all(ev.get('status') == 'not_applicable' for ev in rule_evaluations)
    )
    material_design_unknowns = sum(
        1 for a in research_design['aspects']
        if a.get('applicable') and a.get('status') in ('not_reported', 'unverifiable') and a.get('risk_level') in ('high', 'medium')
    )
    # Avoid double-counting overlapping rule unknowns and design unknowns:
    # use the stronger signal (`max`) rather than summing correlated counts.
    unknown_ratio = max(not_reported_rules, material_design_unknowns) / max(1, len(rule_evaluations))
    if all_rules_not_applicable:
        unknown_ratio = max(unknown_ratio, 1.0)
    if all_rules_not_applicable or has_unverifiable_claim or not_reported_rules >= 3 or material_design_unknowns >= 6:
        uncertainty_tier = 'high'
    elif not_reported_rules >= 1 or partial_rules >= 1 or material_design_unknowns >= 2:
        uncertainty_tier = 'medium'
    else:
        uncertainty_tier = 'low'

    # Substantive quality risk flag (distinct from benign low-severity unknowns)
    has_substantive_quality_risk = (
        rule_status_counts.get('risk_detected', 0) > 0
        or statistics_v2['summary']['deterministic_math_conflict_count'] > 0
        or statistics_v2['summary']['context_method_concern_count'] > 0
        or claims_v2['summary']['overstated_count'] > 0
        or claims_v2['summary']['insufficient_or_unverifiable_count'] > 0
        or research_design['summary']['high_risk'] > 0
        or any(r['status'] == 'not_reported' and r['risk_level'] == 'high' for r in rule_evaluations)
    )

    return {
        'schema': SCHEMA_QUALITY_V2,
        'generated_at_utc': _utc_now(),
        'elapsed_ms': elapsed_ms,
        'llm_called': False,
        'network_called': False,
        'auto_rewrite_applied': False,
        'misconduct_claimed': False,
        'project_id': str(project_id or ''),
        'document_hash': doc_hash,
        'experiment_hash': exp_hash,
        'paragraph_hashes': para_hashes,
        'paragraph_sections': para_sections,
        'discipline': resolved_discipline,
        'study_type': resolved_study_type,
        'detection': detection,
        'rule_evaluations': rule_evaluations,
        'rule_summary': {
            'total_active_rules': len(rule_evaluations),
            'by_status': rule_status_counts,
            'risk_detected_count': rule_status_counts.get('risk_detected', 0),
            'not_applicable_count': rule_status_counts.get('not_applicable', 0),
            'not_reported_count': rule_status_counts.get('not_reported', 0),
        },
        'research_design': research_design,
        'statistics': statistics_v2,
        'claims': claims_v2,
        'reproducibility': reproducibility,
        'quality_dimensions': quality_dimensions,
        'uncertainty_profile': {
            'uncertainty_tier': uncertainty_tier,
            'unknown_density': round(unknown_ratio, 4),
            'not_reported_rule_count': not_reported_rules,
            'has_unverifiable_claim': has_unverifiable_claim,
            'raw_data_verified': False,
        },
        'has_substantive_quality_risk': has_substantive_quality_risk,
        'honesty_notice': HONESTY_NOTICE_V2,
    }


def recheck_scientific_quality_v2(
    previous_report: dict[str, Any],
    revised_document: dict[str, Any],
    *,
    changed_paragraph_ids: list[str] | None = None,
    discipline: str | None = None,
    study_type: str | None = None,
    figures_report: dict[str, Any] | None = None,
    cross_paper_report: dict[str, Any] | None = None,
    rule_store: QualityRuleStore | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Targeted incremental recheck: re-evaluates only impacted rules/sections and diffs findings."""
    if not isinstance(previous_report, dict) or previous_report.get('schema') != SCHEMA_QUALITY_V2:
        raise ValueError('previous_report 必须是由 analyze_scientific_quality_v2 生成的有效 V2 报告。')
    if not isinstance(revised_document, dict) or not isinstance(revised_document.get('manuscript'), dict):
        raise ValueError('revised_document 必须包含有效的 manuscript 对象。')

    t0 = time.perf_counter()
    doc_view = copy.deepcopy(revised_document)
    store = _get_rule_store(rule_store)

    prev_hashes: dict[str, str] = _as_dict(previous_report.get('paragraph_hashes'))
    new_hashes = _compute_paragraph_hashes(doc_view)
    detected_changed: set[str] = set()
    for pid in set(prev_hashes.keys()) | set(new_hashes.keys()):
        if prev_hashes.get(pid) != new_hashes.get(pid):
            detected_changed.add(pid)
    if changed_paragraph_ids:
        detected_changed.update(str(p).strip() for p in changed_paragraph_ids if str(p).strip())
    changed_list = sorted(detected_changed)

    prev_exp_hash = str(previous_report.get('experiment_hash') or '')
    new_exp_hash = digest(_as_dict(doc_view.get('experiment')))
    experiment_changed = prev_exp_hash != new_exp_hash

    resolved_discipline = str(discipline or previous_report.get('discipline') or '').strip().lower()
    resolved_study_type = str(study_type or previous_report.get('study_type') or '').strip().lower()
    study_type_changed = resolved_study_type != str(previous_report.get('study_type') or '')

    engine_review: dict[str, Any] | None = None
    if isinstance(doc_view.get('experiment'), dict):
        try:
            validate_input(doc_view)
            engine_review = run_engine_review(copy.deepcopy(doc_view))
        except (ValueError, KeyError, TypeError):
            engine_review = None

    cn = analyze_consistency_network(doc_view, review=engine_review)
    new_para_sections: dict[str, str] = cn.get('paragraph_sections', {})
    prev_para_sections: dict[str, str] = _as_dict(previous_report.get('paragraph_sections'))
    impacted_sections = sorted({
        new_para_sections.get(pid, prev_para_sections.get(pid, 'body'))
        for pid in changed_list
    })

    # Targeted selective rule re-evaluation
    prev_rule_map = {
        r['rule_id']: r for r in _as_list(previous_report.get('rule_evaluations'))
        if isinstance(r, dict) and r.get('rule_id')
    }
    active_rules = store.list_rules(discipline=resolved_discipline, enabled_only=True)
    doc_hash = digest(doc_view)

    rule_evaluations: list[dict[str, Any]] = []
    reevaluated_rule_ids: list[str] = []
    carried_forward_rule_ids: list[str] = []

    for rule in active_rules:
        rid = rule['rule_id']
        prev_ev = prev_rule_map.get(rid)
        logic = _as_dict(rule.get('evaluation_logic'))
        mode = str(logic.get('mode') or 'presence_audit')
        has_violation_pats = bool(_as_list(logic.get('violation_patterns')))

        can_carry_forward = False
        if prev_ev is not None and not study_type_changed and prev_ev.get('version') == rule['version']:
            prev_status = prev_ev.get('status')
            prev_locs = set(_as_list(prev_ev.get('evidence_locators')))
            if prev_status == 'not_applicable':
                can_carry_forward = True
            elif (
                prev_status == 'satisfied'
                and prev_locs
                and prev_locs.isdisjoint(detected_changed)
                and mode == 'presence_audit'
                and not has_violation_pats
                and not (mode == 'leakage_check' and experiment_changed)
            ):
                can_carry_forward = True
            elif not changed_list and not experiment_changed:
                can_carry_forward = True

        if can_carry_forward and prev_ev is not None:
            carried = copy.deepcopy(prev_ev)
            carried['recheck_mode'] = 'carried_forward'
            rule_evaluations.append(carried)
            carried_forward_rule_ids.append(rid)
        else:
            ev = evaluate_rule_on_document(
                rule,
                doc_view,
                study_type=resolved_study_type,
                para_sections=new_para_sections,
            )
            ev['recheck_mode'] = 'targeted_reeval'
            rule_evaluations.append(ev)
            reevaluated_rule_ids.append(rid)
            store.record_rule_execution(
                rule['rule_id'],
                rule_version=rule['version'],
                discipline=resolved_discipline,
                study_type=resolved_study_type,
                outcome_status=ev['status'],
                risk_level=ev['risk_level'],
                evidence_count=len(ev['evidence_locators']),
                requires_human_confirmation=ev['requires_human_confirmation'],
                document_hash=doc_hash,
                project_id=str(project_id or previous_report.get('project_id') or ''),
                details={'recheck_mode': 'targeted_reeval', 'changed_paragraph_ids': changed_list},
            )

    v7_claims = _filter_v7_claim_false_positives(
        analyze_claim_strength(doc_view, review=engine_review, consistency_network=cn),
        doc_view,
    )
    reproducibility = audit_reproducibility_gaps(doc_view, consistency_network=cn)

    research_design = audit_research_design(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        para_sections=new_para_sections,
        v7_claims=v7_claims,
        rule_evaluations=rule_evaluations,
    )
    statistics_v2 = audit_statistics_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        review=engine_review,
        figures_report=figures_report,
        v7_claims=v7_claims,
        rule_evaluations=rule_evaluations,
    )
    claims_v2 = analyze_claim_strength_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        para_sections=new_para_sections,
        v7_claims=v7_claims,
        statistics_v2=statistics_v2,
        rule_evaluations=rule_evaluations,
        cross_paper_report=cross_paper_report,
    )
    quality_dimensions = evaluate_quality_dimensions_v2(
        doc_view,
        discipline=resolved_discipline,
        study_type=resolved_study_type,
        research_design=research_design,
        statistics_v2=statistics_v2,
        claims_v2=claims_v2,
        reproducibility=reproducibility,
        rule_evaluations=rule_evaluations,
        figures_report=figures_report,
        cross_paper_report=cross_paper_report,
    )

    rule_status_counts: dict[str, int] = {}
    for ev in rule_evaluations:
        rule_status_counts[ev['status']] = rule_status_counts.get(ev['status'], 0) + 1

    has_substantive_quality_risk = (
        rule_status_counts.get('risk_detected', 0) > 0
        or statistics_v2['summary']['deterministic_math_conflict_count'] > 0
        or statistics_v2['summary']['context_method_concern_count'] > 0
        or claims_v2['summary']['overstated_count'] > 0
        or claims_v2['summary']['insufficient_or_unverifiable_count'] > 0
        or research_design['summary']['high_risk'] > 0
        or any(r['status'] == 'not_reported' and r['risk_level'] == 'high' for r in rule_evaluations)
    )

    revised_report = {
        'schema': SCHEMA_QUALITY_V2,
        'generated_at_utc': _utc_now(),
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'llm_called': False,
        'network_called': False,
        'auto_rewrite_applied': False,
        'misconduct_claimed': False,
        'project_id': str(project_id or previous_report.get('project_id') or ''),
        'document_hash': doc_hash,
        'experiment_hash': new_exp_hash,
        'paragraph_hashes': new_hashes,
        'paragraph_sections': new_para_sections,
        'discipline': resolved_discipline,
        'study_type': resolved_study_type,
        'detection': previous_report.get('detection', {}),
        'rule_evaluations': rule_evaluations,
        'rule_summary': {
            'total_active_rules': len(rule_evaluations),
            'by_status': rule_status_counts,
            'risk_detected_count': rule_status_counts.get('risk_detected', 0),
            'not_applicable_count': rule_status_counts.get('not_applicable', 0),
            'not_reported_count': rule_status_counts.get('not_reported', 0),
        },
        'research_design': research_design,
        'statistics': statistics_v2,
        'claims': claims_v2,
        'reproducibility': reproducibility,
        'quality_dimensions': quality_dimensions,
        'has_substantive_quality_risk': has_substantive_quality_risk,
        'honesty_notice': HONESTY_NOTICE_V2,
    }

    prev_findings = _extract_normalized_findings(previous_report)
    new_findings_map = _extract_normalized_findings(revised_report)

    resolved_findings = [prev_findings[k] for k in sorted(set(prev_findings) - set(new_findings_map))]
    persistent_findings = [new_findings_map[k] for k in sorted(set(prev_findings) & set(new_findings_map))]
    new_findings = [new_findings_map[k] for k in sorted(set(new_findings_map) - set(prev_findings))]

    prev_dims = {d['dimension_id']: d['assessment'] for d in _as_list(_as_dict(previous_report.get('quality_dimensions')).get('dimensions'))}
    dim_changes = []
    for d in quality_dimensions['dimensions']:
        before = prev_dims.get(d['dimension_id'], 'unknown')
        after = d['assessment']
        dim_changes.append({
            'dimension_id': d['dimension_id'],
            'label_zh': d['label_zh'],
            'before': before,
            'after': after,
            'changed': before != after,
        })

    revised_report['recheck_scope'] = {
        'targeted_recheck': True,
        'previous_document_hash': previous_report.get('document_hash', ''),
        'revised_document_hash': doc_hash,
        'changed_paragraph_ids': changed_list,
        'experiment_changed': experiment_changed,
        'impacted_sections': impacted_sections,
        'reevaluated_rule_ids': reevaluated_rule_ids,
        'carried_forward_rule_ids': carried_forward_rule_ids,
    }
    revised_report['recheck_diff'] = {
        'resolved_findings': resolved_findings,
        'persistent_findings': persistent_findings,
        'new_findings': new_findings,
        'resolved_count': len(resolved_findings),
        'persistent_count': len(persistent_findings),
        'new_count': len(new_findings),
        'dimension_changes': dim_changes,
    }
    return revised_report


def build_quality_report_v2(analysis_result: dict[str, Any]) -> dict[str, Any]:
    """Build structured summary, explainable evidence table, and readable Markdown report."""
    if not isinstance(analysis_result, dict) or analysis_result.get('schema') != SCHEMA_QUALITY_V2:
        raise ValueError('build_quality_report_v2 需要有效的 lunheng.scientific-quality.v8 分析结果。')

    evidence_table: list[dict[str, Any]] = []
    row_seq = 0

    for r in _as_list(analysis_result.get('rule_evaluations')):
        if not r.get('applicable') and r.get('status') == 'not_applicable':
            continue
        row_seq += 1
        quotes = _as_list(r.get('verbatim_quotes'))
        evidence_table.append({
            'row_id': f'ev_{row_seq:03d}',
            'category': 'discipline_rule',
            'discipline': r['discipline'],
            'rule_id': r['rule_id'],
            'title': r['title_zh'],
            'status': r['status'],
            'risk_level': r['risk_level'],
            'epistemic_class': r.get('epistemic_class', 'B_context_supported_method_concern'),
            'locators': _as_list(r.get('evidence_locators')),
            'verbatim_quote': quotes[0]['quote'] if quotes else '',
            'source_basis': r.get('source_basis', ''),
            'requires_human_confirmation': bool(r.get('requires_human_confirmation', True)),
            'action_hint': r.get('remediation_hint', ''),
        })

    for c in _as_list(_as_dict(analysis_result.get('statistics')).get('detailed_checks')):
        if c.get('status') in ('conflict', 'needs_review', 'not_recomputable'):
            row_seq += 1
            evidence_table.append({
                'row_id': f'ev_{row_seq:03d}',
                'category': 'statistics_check',
                'discipline': analysis_result['discipline'],
                'rule_id': c['check_id'],
                'title': c['check_type'],
                'status': c['status'],
                'risk_level': c.get('severity', 'medium'),
                'epistemic_class': c['epistemic_class'],
                'locators': [c.get('locator', '')],
                'verbatim_quote': c.get('detail', ''),
                'source_basis': 'Deterministic Statistical Verification / ASA / CONSORT / STROBE',
                'requires_human_confirmation': c['epistemic_class'] != 'A_deterministic_math',
                'action_hint': c.get('action_hint', ''),
            })

    for cl in _as_list(_as_dict(analysis_result.get('claims')).get('claims')):
        row_seq += 1
        evidence_table.append({
            'row_id': f'ev_{row_seq:03d}',
            'category': 'claim_strength',
            'discipline': analysis_result['discipline'],
            'rule_id': cl['claim_id'],
            'title': f'主张边界 ({cl["strength_level"]})',
            'status': cl['strength_level'],
            'risk_level': 'high' if cl['strength_level'] == 'Potentially Overstated' else ('medium' if cl['strength_level'] in ('Insufficient Evidence', 'Not Verifiable', 'Partially Supported') else 'low'),
            'epistemic_class': 'B_context_supported_method_concern',
            'locators': [cl['paragraph_id']],
            'verbatim_quote': cl['verbatim_quote'],
            'source_basis': 'LunHeng V8 6-Level Claim Strength Taxonomy',
            'requires_human_confirmation': True,
            'action_hint': cl['cautious_suggestion'],
        })

    qdims = _as_dict(analysis_result.get('quality_dimensions'))
    stats = _as_dict(analysis_result.get('statistics'))
    claims = _as_dict(analysis_result.get('claims'))
    design = _as_dict(analysis_result.get('research_design'))

    structured_summary = {
        'discipline': analysis_result['discipline'],
        'study_type': analysis_result['study_type'],
        'has_substantive_quality_risk': bool(analysis_result.get('has_substantive_quality_risk')),
        'rule_summary': analysis_result.get('rule_summary', {}),
        'research_design_summary': design.get('summary', {}),
        'statistics_summary': stats.get('summary', {}),
        'claims_summary': claims.get('summary', {}),
        'quality_dimensions_profile': qdims.get('summary_profile', {}),
        'uncertainty_profile': analysis_result.get('uncertainty_profile', {}),
        'evidence_row_count': len(evidence_table),
        'single_composite_score_suppressed': True,
        'misconduct_claimed': False,
        'auto_rewrite_applied': False,
    }

    md_lines = [
        f'# 《论衡 LunHeng》深度科研质量审查报告 V2',
        '',
        f'- **识别学科**: `{analysis_result["discipline"]}` | **研究类型**: `{analysis_result["study_type"]}`',
        f'- **确定性运行**: 0 次大模型调用 · 0 次联网请求 · 绝不自动改写原文 · 绝不指控学术不端',
        f'- **文档指纹**: `{analysis_result["document_hash"][:16]}`',
        '',
        '## 1. 十维科研质量独立评估（不折叠为单一跨学科总分）',
        '',
        '| 维度 | 评估等级 | 证据数 | 风险数 | 未知/未报告项 | 置信度 | 需人工复核 |',
        '|---|---|---:|---:|---:|---:|---|',
    ]
    for d in _as_list(qdims.get('dimensions')):
        md_lines.append(
            f'| {d["label_zh"]} (`{d["dimension_id"]}`) | `{d["assessment"]}` | {d["evidence_count"]} | '
            f'{len(d["risks"])} | {len(d["unknowns"])} | {d["confidence"]:.2f} | '
            f'{"是" if d["requires_human_review"] else "否"} |'
        )

    md_lines.extend([
        '',
        '## 2. 研究设计质量审查（11 项，严格按研究类型豁免不适用项）',
        '',
    ])
    for a in _as_list(design.get('aspects')):
        md_lines.append(f'- **{a["label_zh"]}** (`{a["status"]}`): {a["detail"]}')

    md_lines.extend([
        '',
        '## 3. 统计与定量方法审查（12 项 + A/B/C 三级认识论边界）',
        '',
    ])
    for s in _as_list(stats.get('items')):
        md_lines.append(f'- **{s["label_zh"]}** (`{s["status"]}`, `{s["epistemic_class"]}`): {s["detail"]}')

    md_lines.extend([
        '',
        '## 4. 主张强度与结论边界（6 级评级）',
        '',
    ])
    for cl in _as_list(claims.get('claims')):
        md_lines.append(
            f'- **§{cl["paragraph_id"]}** → `{cl["strength_level"]}` ({cl["strength_level_label"]}): {cl["rationale"]}'
        )

    md_lines.extend([
        '',
        '## 5. 认识论诚实声明',
        '',
        f'> {analysis_result.get("honesty_notice", HONESTY_NOTICE_V2)}',
    ])

    return {
        'schema': SCHEMA_QUALITY_V2,
        'structured_summary': structured_summary,
        'evidence_table': evidence_table,
        'markdown': '\n'.join(md_lines),
    }


# ===========================================================================
# 7. Independent 20-Case Quality Benchmark Runner (ZERO Case-ID Hardcoding!)
# ===========================================================================

def _compute_group_metrics(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    tp = sum(1 for r in case_results if r['confusion_label'] == 'tp')
    fp = sum(1 for r in case_results if r['confusion_label'] == 'fp')
    tn = sum(1 for r in case_results if r['confusion_label'] == 'tn')
    fn = sum(1 for r in case_results if r['confusion_label'] == 'fn')

    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    f1 = (
        round(2.0 * precision * recall / (precision + recall), 4)
        if (precision is not None and recall is not None and (precision + recall) > 0)
        else None
    )
    fpr = _safe_ratio(fp, fp + tn)
    fnr = _safe_ratio(fn, tp + fn)

    ev_covered = sum(r['evidence_covered_findings'] for r in case_results)
    ev_total = sum(r['evidence_total_findings'] for r in case_results)
    evidence_coverage = _safe_ratio(ev_covered, ev_total)

    hr_cases = sum(1 for r in case_results if r['human_review_required'])
    human_review_rate = _safe_ratio(hr_cases, len(case_results))

    # Honest uncertainty calibration: compute ONLY when >= 2 distinct labeled uncertainty bins exist
    labeled_u = [r for r in case_results if r.get('expected_uncertainty_tier') in ('low', 'medium', 'high')]
    distinct_bins = {r['expected_uncertainty_tier'] for r in labeled_u}
    if len(distinct_bins) >= 2 and len(labeled_u) >= 2:
        tier_hits = sum(1 for r in labeled_u if r['actual_uncertainty_tier'] == r['expected_uncertainty_tier'])
        uncertainty_calibration: float | None = round(tier_hits / len(labeled_u), 4)
        calibration_note = f'基于 {len(labeled_u)} 条标注样本跨越 {len(distinct_bins)} 个不确定度分层计算。'
    else:
        uncertainty_calibration = None
        calibration_note = '当前分组有效不确定度分层不足 2 个，如实记为 null（不伪造校准分）。'

    passed_cases = sum(1 for r in case_results if r['passed'])
    notes: list[str] = []
    if precision is None:
        notes.append('TP+FP=0，precision 如实记为 null。')
    if recall is None:
        notes.append('TP+FN=0，recall 与 fnr 如实记为 null。')
    if fpr is None:
        notes.append('FP+TN=0，fpr 如实记为 null。')

    return {
        'total_cases': len(case_results),
        'passed_cases': passed_cases,
        'pass_rate': _safe_ratio(passed_cases, len(case_results)),
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn},
        'precision': precision,
        'recall': recall,
        'f1': f1,
        'fpr': fpr,
        'fnr': fnr,
        'evidence_coverage': evidence_coverage,
        'human_review_rate': human_review_rate,
        'uncertainty_calibration': uncertainty_calibration,
        'uncertainty_calibration_note': calibration_note,
        'metric_notes': notes,
    }


def run_quality_benchmark_v2(
    cases_path: Path | str | None = None,
    write_receipt_path: Path | str | None = None,
    *,
    rule_store: QualityRuleStore | None = None,
) -> dict[str, Any]:
    """Execute the 20-case V8 Quality V2 benchmark purely from engine logic (ZERO case-ID hardcoding)."""
    src_path = Path(cases_path) if cases_path is not None else DEFAULT_BENCHMARK_CASES_PATH
    payload = json.loads(src_path.read_text(encoding='utf-8'))
    cases = _as_list(payload.get('cases'))
    if not cases:
        raise ValueError(f'No benchmark cases found in {src_path}')

    store = _get_rule_store(rule_store)
    t_total = time.perf_counter()
    case_results: list[dict[str, Any]] = []

    for case in cases:
        c_t0 = time.perf_counter()
        document = case['document']
        expected = _as_dict(case.get('expected'))

        # Pure engine execution — ZERO reference to case_id inside analysis!
        result = analyze_scientific_quality_v2(
            document,
            discipline=case.get('discipline'),
            study_type=case.get('study_type'),
            figures_report=case.get('figures_report'),
            cross_paper_report=case.get('cross_paper_report'),
            rule_store=store,
            project_id='v8_quality_benchmark_v2',
        )

        actual_has_risk = bool(result['has_substantive_quality_risk'])
        expected_has_risk = bool(expected.get('has_quality_risk', False))
        if expected_has_risk and actual_has_risk:
            cm_label = 'tp'
        elif (not expected_has_risk) and actual_has_risk:
            cm_label = 'fp'
        elif (not expected_has_risk) and (not actual_has_risk):
            cm_label = 'tn'
        else:
            cm_label = 'fn'

        checks_detail: dict[str, Any] = {
            'has_quality_risk': {
                'expected': expected_has_risk,
                'actual': actual_has_risk,
                'passed': actual_has_risk == expected_has_risk,
            }
        }
        all_checks_ok = actual_has_risk == expected_has_risk

        # Check expected discipline/study_type auto-detection if requested
        if expected.get('discipline'):
            ok = result['discipline'] == expected['discipline']
            checks_detail['discipline'] = {'expected': expected['discipline'], 'actual': result['discipline'], 'passed': ok}
            all_checks_ok = all_checks_ok and ok
        if expected.get('study_type'):
            ok = result['study_type'] == expected['study_type']
            checks_detail['study_type'] = {'expected': expected['study_type'], 'actual': result['study_type'], 'passed': ok}
            all_checks_ok = all_checks_ok and ok

        # Check rule outcomes
        rule_map = {r['rule_id']: r['status'] for r in result['rule_evaluations']}
        exp_rules = _as_dict(expected.get('rule_outcomes'))
        if exp_rules:
            r_checks = {}
            for rid, exp_st in exp_rules.items():
                allowed = exp_st if isinstance(exp_st, list) else [exp_st]
                act_st = rule_map.get(rid)
                ok = act_st in allowed
                r_checks[rid] = {'expected': exp_st, 'actual': act_st, 'passed': ok}
                all_checks_ok = all_checks_ok and ok
            checks_detail['rule_outcomes'] = r_checks

        # Check research design aspect statuses
        design_map = {a['aspect_id']: a['status'] for a in result['research_design']['aspects']}
        exp_design = _as_dict(expected.get('design_statuses'))
        if exp_design:
            d_checks = {}
            for aid, exp_st in exp_design.items():
                allowed = exp_st if isinstance(exp_st, list) else [exp_st]
                act_st = design_map.get(aid)
                ok = act_st in allowed
                d_checks[aid] = {'expected': exp_st, 'actual': act_st, 'passed': ok}
                all_checks_ok = all_checks_ok and ok
            checks_detail['design_statuses'] = d_checks

        # Check statistical epistemic classes / deterministic conflicts
        if 'expect_deterministic_math_conflict' in expected:
            exp_mc = bool(expected['expect_deterministic_math_conflict'])
            act_mc = result['statistics']['summary']['deterministic_math_conflict_count'] > 0
            ok = act_mc == exp_mc
            checks_detail['deterministic_math_conflict'] = {'expected': exp_mc, 'actual': act_mc, 'passed': ok}
            all_checks_ok = all_checks_ok and ok

        exp_stat_classes = _as_list(expected.get('required_stat_epistemic_classes'))
        if exp_stat_classes:
            seen_classes = {
                it['epistemic_class'] for it in result['statistics']['items']
            } | {
                c['epistemic_class'] for c in result['statistics']['detailed_checks']
            }
            missing_cls = [c for c in exp_stat_classes if c not in seen_classes]
            ok = len(missing_cls) == 0
            checks_detail['stat_epistemic_classes'] = {'expected': exp_stat_classes, 'missing': missing_cls, 'passed': ok}
            all_checks_ok = all_checks_ok and ok

        # Check claim strength levels
        exp_claim_levels = _as_list(expected.get('required_claim_levels'))
        seen_claim_levels = sorted({c['strength_level'] for c in result['claims']['claims']})
        if exp_claim_levels:
            ok = all(lv in seen_claim_levels for lv in exp_claim_levels)
            checks_detail['claim_levels'] = {'expected_any_present': exp_claim_levels, 'actual': seen_claim_levels, 'passed': ok}
            all_checks_ok = all_checks_ok and ok

        # Check dimension assessments
        dim_map = {d['dimension_id']: d['assessment'] for d in result['quality_dimensions']['dimensions']}
        exp_dims = _as_dict(expected.get('dimension_assessments'))
        if exp_dims:
            dm_checks = {}
            for did, exp_a in exp_dims.items():
                allowed = exp_a if isinstance(exp_a, list) else [exp_a]
                act_a = dim_map.get(did)
                ok = act_a in allowed
                dm_checks[did] = {'expected': exp_a, 'actual': act_a, 'passed': ok}
                all_checks_ok = all_checks_ok and ok
            checks_detail['dimension_assessments'] = dm_checks

        # Evidence coverage calculation on active findings (risks, conflicts, non-adequate claims)
        ev_total = 0
        ev_covered = 0
        for r in result['rule_evaluations']:
            if r['status'] in ('risk_detected', 'partial'):
                ev_total += 1
                if r['evidence_locators'] and r['verbatim_quotes']:
                    ev_covered += 1
        for c in result['statistics']['detailed_checks']:
            if c['status'] == 'conflict':
                ev_total += 1
                if c.get('locator') and c.get('detail'):
                    ev_covered += 1
        for cl in result['claims']['claims']:
            if cl['strength_level'] in ('Potentially Overstated', 'Insufficient Evidence', 'Not Verifiable'):
                ev_total += 1
                if cl.get('paragraph_id') and cl.get('verbatim_quote'):
                    ev_covered += 1

        human_review_required = any(
            d['requires_human_review'] for d in result['quality_dimensions']['dimensions']
        ) and (actual_has_risk or result['uncertainty_profile']['uncertainty_tier'] in ('medium', 'high'))

        case_results.append({
            'case_id': case['case_id'],
            'discipline': result['discipline'],
            'study_type': result['study_type'],
            'source_type': case.get('source_type', 'synthetic_controlled'),
            'title': case.get('title', ''),
            'passed': all_checks_ok,
            'confusion_label': cm_label,
            'elapsed_ms': round((time.perf_counter() - c_t0) * 1000.0, 2),
            'evidence_covered_findings': ev_covered,
            'evidence_total_findings': ev_total,
            'human_review_required': human_review_required,
            'expected_uncertainty_tier': expected.get('uncertainty_tier'),
            'actual_uncertainty_tier': result['uncertainty_profile']['uncertainty_tier'],
            'claim_levels_seen': seen_claim_levels,
            'checks': checks_detail,
        })

    # Per-discipline metrics + per-source_type metrics + overall metrics
    by_discipline: dict[str, list[dict[str, Any]]] = {}
    by_source_type: dict[str, list[dict[str, Any]]] = {}
    for cr in case_results:
        by_discipline.setdefault(cr['discipline'], []).append(cr)
        by_source_type.setdefault(cr['source_type'], []).append(cr)

    per_discipline_metrics = {
        disc: _compute_group_metrics(group)
        for disc, group in sorted(by_discipline.items())
    }
    per_source_type_metrics = {
        st: _compute_group_metrics(group)
        for st, group in sorted(by_source_type.items())
    }
    overall_metrics = _compute_group_metrics(case_results)

    receipt = {
        'schema': SCHEMA_QUALITY_BENCHMARK_V2,
        'dataset_version': str(payload.get('dataset_version') or 'lunheng.quality-v2-bench.v8.0'),
        'generated_at_utc': _utc_now(),
        'total_elapsed_ms': round((time.perf_counter() - t_total) * 1000.0, 2),
        'llm_called': False,
        'network_called': False,
        'zero_case_id_hardcoding': True,
        'total_cases': len(case_results),
        'passed_cases': overall_metrics['passed_cases'],
        'all_passed': overall_metrics['passed_cases'] == len(case_results),
        'overall_metrics': overall_metrics,
        'per_discipline_metrics': per_discipline_metrics,
        'per_source_type_metrics': per_source_type_metrics,
        'metric_definitions': {
            'precision': 'TP / (TP + FP); null when TP + FP == 0',
            'recall': 'TP / (TP + FN); null when TP + FN == 0',
            'f1': '2 * precision * recall / (precision + recall); null when undefined',
            'fpr': 'FP / (FP + TN); null when FP + TN == 0',
            'fnr': 'FN / (TP + FN); null when TP + FN == 0',
            'evidence_coverage': 'grounded_findings_with_locator_and_quote / total_detected_findings; null when denominator == 0',
            'human_review_rate': 'cases_requiring_human_review / total_cases',
            'uncertainty_calibration': 'exact_uncertainty_tier_matches / labeled_cases when >= 2 distinct tiers present; else null',
        },
        'independence_statement': (
            '严格独立于 V6/V7 的 39 条冻结用例（BENCH-01..15、V7-CP-01..12、MM-01..12）'
            '及 V8 第一轮 44 条用例（V8-OR-01..16、V8-MM-01..14、V8-CPN-01..14），'
            '全部采用 V8-QUAL-01..20 独立编号，显式区分 synthetic_controlled 与 open_corpus_adapted。'
        ),
        'failure_cases': [r for r in case_results if not r['passed']],
        'case_results': case_results,
    }

    if write_receipt_path is not None:
        out_p = Path(write_receipt_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    return receipt


__all__ = [
    'CLAIM_8_PATTERNS',
    'CLAIM_STRENGTH_LEVEL_LABELS',
    'DEFAULT_BENCHMARK_CASES_PATH',
    'HONESTY_NOTICE_V2',
    'QUALITY_10_DIMENSIONS',
    'RESEARCH_DESIGN_11_ASPECTS',
    'SCHEMA_QUALITY_BENCHMARK_V2',
    'SCHEMA_QUALITY_V2',
    'STATISTICAL_12_ITEMS',
    'STAT_EPISTEMIC_CLASS_LABELS',
    'VALID_CLAIM_STRENGTH_LEVELS',
    'VALID_DIMENSION_ASSESSMENTS',
    'VALID_STAT_EPISTEMIC_CLASSES',
    'analyze_claim_strength_v2',
    'analyze_scientific_quality_v2',
    'audit_research_design',
    'audit_statistics_v2',
    'build_quality_report_v2',
    'detect_discipline_and_study_type',
    'evaluate_quality_dimensions_v2',
    'recheck_scientific_quality_v2',
    'run_quality_benchmark_v2',
]
