# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Scientific Reproducibility & Statistical Audit Expert for openJiuwen Agents.

Zero UI dependencies — pure Python standard library with optional native
`openjiuwen.core.foundation.tool.LocalFunction` export.

Capabilities:
1. Exact rational confusion-matrix & metric recomputation (`fractions.Fraction`)
   with declared or inferred half-ULP rounding-interval auditing.
2. Dataset split & total sample conservation verification (detecting missing
   samples, excess/overlap counts, and explicit overlap leakage).
3. Qualifier-aware scope disambiguation guard (detecting paired subset
   qualifiers such as `large test` / `small test`, `dev` / `test`,
   `train` / `validation`, `full` / `subset` to prevent naive false-positive
   sample-size conflict flags like CASIMIR).
4. Native openJiuwen Expert profile (`get_expert_profile`) and 1-line
   `LocalFunction` tool export (`build_openjiuwen_expert_tools`).
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import math
import re
from typing import Any

EXPERT_ID = 'scientific-reproducibility-expert'
EXPERT_VERSION = '2.0.0'

STATISTICAL_BOUNDARY_TIERS: tuple[str, ...] = (
    'directly_recomputable',
    'requires_raw_data',
    'consistency_check_only',
    'requires_biostatistician_review',
)

REPRODUCIBILITY_8_FACETS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        'dataset_and_source',
        '数据集来源、版本与纳入排除标准',
        re.compile(r'\b(?:dataset|corpus|cohort|benchmark|data\s+source|inclusion\s+criteria|sample\s+size)\b|数据集|队列|语料|纳入标准', re.I),
    ),
    (
        'split_and_leakage_control',
        '训练/验证/测试划分与防泄漏协议',
        re.compile(r'\b(?:train|validation|held[- ]out|cross[- ]validation|k[- ]fold|patient[- ]level\s+split|leakage)\b|训练集|验证集|测试集|交叉验证|防泄漏', re.I),
    ),
    (
        'metrics_and_formulas',
        '评估指标口径与精确复算依据',
        re.compile(r'\b(?:accuracy|precision|recall|f1[- ]?score|auroc|auc|sensitivity|specificity|confusion\s+matrix|mae|rmse)\b|准确率|精确率|召回率|特异度|混淆矩阵', re.I),
    ),
    (
        'hyperparameters_and_seeds',
        '超参数设置、随机种子与重复实验方差',
        re.compile(r'\b(?:hyperparameter|learning\s+rate|batch\s+size|epoch|random\s+seed|seed\s*=|std|standard\s+deviation)\b|超参数|学习率|随机种子|多次运行', re.I),
    ),
    (
        'statistical_tests_and_uncertainty',
        '统计检验方法、置信区间与多重比较校正',
        re.compile(r'\b(?:p\s*[<>=]|confidence\s+interval|95%\s*ci|t[- ]test|wilcoxon|mann[- ]whitney|chi[- ]square|bonferroni|fdr|bootstrap|anova|cox)\b|置信区间|显著性检验|多重比较|校正', re.I),
    ),
    (
        'software_and_hardware_env',
        '软件框架版本、依赖环境与算力硬件',
        re.compile(r'\b(?:pytorch|tensorflow|scikit[- ]learn|scipy|python\s*\d|r\s+version|gpu|a100|v100|h100|cuda|cpu\s+hours)\b|软件版本|硬件|算力|显卡', re.I),
    ),
    (
        'code_and_artifact_availability',
        '代码仓库、模型权重与复现脚本可用性',
        re.compile(r'\b(?:github\.com|gitlab\.com|zenodo|huggingface|code\s+availability|open[- ]source|reproduc\w*\s+code|repository)\b|代码可用性|开源代码|代码仓库|复现脚本', re.I),
    ),
    (
        'ethics_and_limitations_boundary',
        '伦理合规声明与研究局限性边界',
        re.compile(r'\b(?:irb|ethics\s+(?:approval|committee|statement)|informed\s+consent|limitations?|threats?\s+to\s+validity|competing\s+interests?)\b|伦理审查|知情同意|局限性|利益冲突', re.I),
    ),
)

_BIOSTAT_COMPLEX_RE = re.compile(
    r'\b(?:cox(?:\s+proportional\s+hazards?)?|kaplan[- ]meier|mixed[- ]effects?|linear\s+mixed|glmm|gee|'
    r'propensity\s+score|inverse\s+probability|survival\s+analysis|competing\s+risks?|'
    r'hierarchical\s+bayesian|cluster[- ]randomized|stratified\s+randomization|multiple\s+imputation|'
    r'benjamini[- ]hochberg|holm[- ]bonferroni|interaction\s+term)\b|'
    r'混合效应模型|生存分析|倾向性评分|多重插补|分层随机|交互项检验',
    re.I,
)
_RAW_DATA_REQUIRED_RE = re.compile(
    r'\b(?:auroc|roc\s+curve|pr[- ]auc|bootstrap|permutation\s+test|mann[- ]whitney|wilcoxon|'
    r'kruskal[- ]wallis|spearman|pearson\s+r|shapiro[- ]wilk|regression\s+residuals?|'
    r'individual[- ]level|patient[- ]level)\b|受试者工作特征|秩和检验|相关系数|残差检验',
    re.I,
)
_DIRECT_RECOMPUTABLE_RE = re.compile(
    r'\b(?:confusion\s+matrix|tp\s*=|fp\s*=|tn\s*=|fn\s*=|2x2\s+table|contingency\s+table|'
    r'proportion|percentage|split\s+sum|sample\s+total|\d+\s*/\s*\d+)\b|混淆矩阵|四格表|划分总数|比例复算',
    re.I,
)
_CONSISTENCY_ONLY_RE = re.compile(
    r'\b(?:p\s*[<>=]\s*0?\.\d+|95%\s*ci|confidence\s+interval|table\s+\d+|figure\s+\d+|mean\s*[±\+/-])\b|'
    r'置信区间|正文与表|一致性|均值',
    re.I,
)

EPISTEMIC_BOUNDARY_REPRO_8FACETS = (
    '8 维度可复现缺口核查与 4 级统计核验边界仅依据输入文本与已知计数给出客观分类；'
    '标记为 requires_raw_data 或 requires_biostatistician_review 的条目绝不臆断统计显著性正确或错误。'
)

METRIC_ALIASES: dict[str, str] = {
    'accuracy': 'accuracy',
    'acc': 'accuracy',
    'precision': 'precision',
    'ppv': 'precision',
    'recall': 'recall',
    'sensitivity': 'recall',
    'tpr': 'recall',
    'f1': 'f1',
    'f1_score': 'f1',
    'f1-score': 'f1',
    'specificity': 'specificity',
    'tnr': 'specificity',
}

EPISTEMIC_BOUNDARY_METRICS = (
    '仅依据提供的混淆矩阵四项计数进行精确有理数复算与舍入区间核对；'
    '不验证原始样本标签真实性，亦不构成学术不端定性或录用裁决。'
)
EPISTEMIC_BOUNDARY_SPLITS = (
    '仅依据提供的数据划分计数与声明总数核验守恒关系；'
    '计数守恒不等于无重复样本或无信息泄漏，仍需结合样本 ID 交集核查。'
)
EPISTEMIC_BOUNDARY_QUALIFIERS = (
    '仅提示文本中存在并列子集限定词，建议区分口径核对以减少误报；'
    '不能自动关闭确定性规则工单，仍需作者复核各子集定义与总和关系。'
)

# Ordered from most specific (scale-qualified splits) to general partitions/coverage/regimes.
_QUALIFIER_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    # Scale / size qualifiers (CASIMIR-style large test vs small test)
    (
        'scale',
        'large',
        re.compile(
            r'(?:\b(?:large|larger|big|major)\s+(?:test|eval(?:uation)?|split|set|subset|benchmark|corpus|sample)(?:\s+(?:set|split|subset))?\b|大测试集|大规模测试集|大样本集|大子集)',
            re.I,
        ),
    ),
    (
        'scale',
        'small',
        re.compile(
            r'(?:\b(?:small|smaller|mini|tiny|compact)\s+(?:test|eval(?:uation)?|split|set|subset|benchmark|corpus|sample)(?:\s+(?:set|split|subset))?\b|小测试集|小规模测试集|小样本集|小子集)',
            re.I,
        ),
    ),
    # Coverage / scope qualifiers (full vs subset)
    (
        'coverage',
        'full',
        re.compile(
            r'(?:\b(?:full|entire|complete|overall|whole)\s+(?:dataset|corpus|set|split|benchmark|test|data|cohort|sample)\b|\bfull\b(?=\s*(?:\(|:|of\b|split|set|corpus|dataset))|全量(?:数据集|测试集|样本|语料)?|完整(?:数据集|测试集|语料))',
            re.I,
        ),
    ),
    (
        'coverage',
        'subset',
        re.compile(
            r'(?:\b(?:(?:annotated|filtered|clean|sampled|curated|partial|selected)\s+)?(?:subset|subsample|sub-sample)\b|\b(?:filtered|annotated|clean)\s+(?:set|split|corpus)\b|子集|抽样子集|精选子集|标注子集)',
            re.I,
        ),
    ),
    # Regime / domain qualifiers
    (
        'regime',
        'in_domain',
        re.compile(r'(?:\bin[- ]domain(?:\s+(?:test|set|split|data))?\b|域内(?:测试集|样本)?)', re.I),
    ),
    (
        'regime',
        'out_of_domain',
        re.compile(r'(?:\bout[- ]of[- ]domain(?:\s+(?:test|set|split|data))?\b|\bood(?:\s+(?:test|set|split))?\b|域外(?:测试集|样本)?)', re.I),
    ),
    (
        'regime',
        'internal',
        re.compile(r'(?:\binternal\s+(?:test|validation|cohort|set|split|dataset)\b|内部(?:验证集|测试集|队列))', re.I),
    ),
    (
        'regime',
        'external',
        re.compile(r'(?:\bexternal\s+(?:test|validation|cohort|set|split|dataset)\b|外部(?:验证集|测试集|队列))', re.I),
    ),
    # Standard ML split partitions (matched after scale phrases to avoid shadowing `large test` / `small test`)
    (
        'partition',
        'train',
        re.compile(r'(?:\b(?:train|training)(?:\s+(?:set|split|corpus|data|examples|samples|subset))?\b|训练集)', re.I),
    ),
    (
        'partition',
        'dev',
        re.compile(r'(?:\b(?:dev|development)(?:\s+(?:set|split|corpus|data|examples|samples|subset))?\b|开发集)', re.I),
    ),
    (
        'partition',
        'validation',
        re.compile(r'(?:\b(?:val|validation)(?:\s+(?:set|split|corpus|data|examples|samples|subset))?\b|验证集)', re.I),
    ),
    (
        'partition',
        'test',
        re.compile(r'(?:\b(?:test|testing|holdout|held[- ]out)(?:\s+(?:set|split|corpus|data|examples|samples|subset))?\b|测试集|留出集)', re.I),
    ),
)

_CONTRAST_PAIRS: tuple[tuple[str, tuple[str, str]], ...] = (
    ('scale', ('large', 'small')),
    ('coverage', ('full', 'subset')),
    ('partition', ('dev', 'test')),
    ('partition', ('train', 'validation')),
    ('partition', ('train', 'test')),
    ('partition', ('train', 'dev')),
    ('partition', ('validation', 'test')),
    ('regime', ('in_domain', 'out_of_domain')),
    ('regime', ('internal', 'external')),
)

_COUNT_RE = re.compile(r'(?<![\d.%-])(\d{1,3}(?:,\d{3})+|\d+)(?![\d.%])')
_CLAUSE_BREAK_RE = re.compile(r'(?:\band\b|\bvs\.?\b|\bversus\b|;|。|；|以及|与|对比)', re.I)


def _canonical_digest(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _require_non_negative_int(name: str, value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f'{name} 必须为非负整数（不接受布尔值、负数或浮点数）。')
    return value


def _format_fraction_metric(numerator: int, denominator: int) -> dict[str, Any]:
    if denominator == 0:
        return {
            'defined': False,
            'numerator': numerator,
            'denominator': 0,
            'exact_fraction': None,
            'raw_fraction': f'{numerator}/0',
            'ratio': None,
            'percent': None,
        }
    frac = Fraction(numerator, denominator)
    return {
        'defined': True,
        'numerator': numerator,
        'denominator': denominator,
        'exact_fraction': f'{frac.numerator}/{frac.denominator}',
        'raw_fraction': f'{numerator}/{denominator}',
        'ratio': round(float(frac), 12),
        'percent': round(float(frac * 100), 10),
    }


def _decimal_places_from_text(num_text: str) -> int | None:
    cleaned = num_text.strip()
    if '.' in cleaned:
        return len(cleaned.split('.', 1)[1])
    return None


def _parse_numeric_string(raw_val: Any) -> tuple[Fraction, str, bool]:
    """Parse an int, float, or numeric string into (Fraction, clean_decimal_str, had_percent_sign)."""
    had_percent = False
    if isinstance(raw_val, bool):
        raise ValueError('报告指标值不能为布尔值。')
    if isinstance(raw_val, str):
        text = raw_val.strip()
        if not text:
            raise ValueError('报告指标字符串不能为空。')
        if text.endswith('%'):
            had_percent = True
            text = text[:-1].strip()
        if not re.fullmatch(r'\d+(?:\.\d+)?', text):
            raise ValueError(f'无法解析报告指标数值：{raw_val!r}')
        return Fraction(text), text, had_percent
    if isinstance(raw_val, int):
        if raw_val < 0:
            raise ValueError('报告指标不能为负数。')
        return Fraction(raw_val), str(raw_val), False
    if isinstance(raw_val, float):
        if not math.isfinite(raw_val) or raw_val < 0:
            raise ValueError('报告指标必须为非负有限数值。')
        text = str(raw_val)
        if 'e' in text.lower():
            text = f'{raw_val:.12f}'.rstrip('0').rstrip('.')
        return Fraction(text), text, False
    raise ValueError(f'不支持的报告指标类型：{type(raw_val).__name__}')


def _parse_reported_spec(raw: Any) -> dict[str, Any]:
    """Normalize a reported metric value into exact rational ratio + half-ULP tolerance."""
    unit: str | None = None
    decimals: int | None = None
    if isinstance(raw, dict):
        if 'value' not in raw:
            raise ValueError('报告指标字典必须包含 value 字段。')
        val_frac, text, had_percent = _parse_numeric_string(raw['value'])
        if raw.get('unit') is not None:
            unit_raw = str(raw['unit']).strip().lower()
            if unit_raw not in ('ratio', 'percent'):
                raise ValueError('unit 仅支持 ratio 或 percent。')
            unit = unit_raw
        elif had_percent:
            unit = 'percent'
        if raw.get('decimals') is not None:
            dec = raw['decimals']
            if type(dec) is not int or not 0 <= dec <= 12:
                raise ValueError('decimals 必须为 0 到 12 的整数。')
            decimals = dec
    else:
        val_frac, text, had_percent = _parse_numeric_string(raw)
        if had_percent:
            unit = 'percent'

    if unit is None:
        unit = 'percent' if val_frac > 1 else 'ratio'

    inferred_decimals = _decimal_places_from_text(text)

    if unit == 'percent':
        if val_frac > 100:
            raise ValueError(f'百分数指标超出 [0, 100] 范围：{text}%')
        reported_ratio = val_frac / 100
        effective_decimals = decimals if decimals is not None else (inferred_decimals if inferred_decimals is not None else 0)
        tolerance_ratio = Fraction(1, 200 * (10 ** effective_decimals))
        tolerance_percent = Fraction(1, 2 * (10 ** effective_decimals))
        display = f'{text}%'
    else:
        if val_frac > 1:
            raise ValueError(f'比例指标超出 [0, 1] 范围：{text}')
        reported_ratio = val_frac
        if decimals is not None:
            effective_decimals = decimals
            tolerance_ratio = Fraction(1, 2 * (10 ** effective_decimals))
        elif inferred_decimals is not None:
            effective_decimals = inferred_decimals
            tolerance_ratio = Fraction(1, 2 * (10 ** effective_decimals))
        else:
            effective_decimals = None
            tolerance_ratio = Fraction(0)
        tolerance_percent = tolerance_ratio * 100
        display = text

    return {
        'reported_ratio': reported_ratio,
        'reported_percent': reported_ratio * 100,
        'tolerance_ratio': tolerance_ratio,
        'tolerance_percent': tolerance_percent,
        'unit': unit,
        'decimals': effective_decimals,
        'display': display,
    }


def recompute_confusion_metrics(
    tp: int,
    fp: int,
    tn: int,
    fn: int,
    reported: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recompute binary confusion-matrix metrics with exact `fractions.Fraction` arithmetic.

    Compares optional `reported` values using exact half-last-unit rounding intervals
    so genuine rounding (e.g. 17/19 = 89.4737% -> "89.5%") passes honestly while
    out-of-interval numbers (e.g. "89.4%" or "92.4%" vs 91.4%) are caught deterministically.
    """
    tp = _require_non_negative_int('tp', tp)
    fp = _require_non_negative_int('fp', fp)
    tn = _require_non_negative_int('tn', tn)
    fn = _require_non_negative_int('fn', fn)

    total = tp + fp + tn + fn
    if total <= 0:
        raise ValueError('混淆矩阵四项总数（tp + fp + tn + fn）必须大于 0。')

    exact_pairs: dict[str, tuple[int, int]] = {
        'accuracy': (tp + tn, total),
        'precision': (tp, tp + fp),
        'recall': (tp, tp + fn),
        'f1': (2 * tp, 2 * tp + fp + fn),
        'specificity': (tn, tn + fp),
    }

    metrics = {name: _format_fraction_metric(num, den) for name, (num, den) in exact_pairs.items()}
    exact_fracs = {name: (Fraction(num, den) if den > 0 else None) for name, (num, den) in exact_pairs.items()}

    comparisons: dict[str, dict[str, Any]] = {}
    mismatched_metrics: list[str] = []
    unsupported_metrics: list[str] = []

    if reported is not None:
        if not isinstance(reported, dict):
            raise ValueError('reported 必须为字典对象（或 None）。')
        for raw_key, raw_val in reported.items():
            if raw_val is None:
                continue
            key_norm = METRIC_ALIASES.get(str(raw_key).strip().lower())
            if key_norm is None:
                unsupported_metrics.append(str(raw_key))
                comparisons[str(raw_key)] = {
                    'compatible': None,
                    'status': 'unsupported_metric',
                    'message': f'不支持的指标名称：{raw_key}；支持 accuracy/precision/recall/f1/specificity。',
                }
                continue

            spec = _parse_reported_spec(raw_val)
            actual_frac = exact_fracs[key_norm]
            if actual_frac is None:
                mismatched_metrics.append(key_norm)
                comparisons[key_norm] = {
                    'compatible': False,
                    'status': 'undefined_denominator',
                    'reported': spec['display'],
                    'unit': spec['unit'],
                    'decimals': spec['decimals'],
                    'actual_exact_fraction': None,
                    'message': f'{key_norm} 分母为 0（未定义），无法与报告值 {spec["display"]} 兼容。',
                }
                continue

            abs_diff = abs(actual_frac - spec['reported_ratio'])
            tol = spec['tolerance_ratio']
            compatible = abs_diff <= tol
            lower = max(Fraction(0), spec['reported_ratio'] - tol)
            upper = min(Fraction(1), spec['reported_ratio'] + tol)

            if not compatible:
                mismatched_metrics.append(key_norm)

            comparisons[key_norm] = {
                'compatible': compatible,
                'status': 'match' if compatible else 'mismatch',
                'reported': spec['display'],
                'unit': spec['unit'],
                'decimals': spec['decimals'],
                'reported_ratio_exact': f'{spec["reported_ratio"].numerator}/{spec["reported_ratio"].denominator}',
                'actual_exact_fraction': f'{actual_frac.numerator}/{actual_frac.denominator}',
                'actual_ratio': round(float(actual_frac), 12),
                'actual_percent': round(float(actual_frac * 100), 10),
                'abs_diff_ratio': round(float(abs_diff), 12),
                'abs_diff_percent': round(float(abs_diff * 100), 10),
                'tolerance_ratio_exact': f'{tol.numerator}/{tol.denominator}',
                'tolerance_percent': round(float(spec['tolerance_percent']), 10),
                'rounding_interval_ratio': [round(float(lower), 12), round(float(upper), 12)],
                'rounding_interval_percent': [round(float(lower * 100), 10), round(float(upper * 100), 10)],
                'message': (
                    f'{key_norm} 复算值 {float(actual_frac * 100):.4f}% 落在报告值 {spec["display"]} 的舍入区间内。'
                    if compatible
                    else f'{key_norm} 复算值 {float(actual_frac * 100):.4f}% 超出报告值 {spec["display"]} 的舍入区间（偏差 {float(abs_diff * 100):.4f}% > 容差 {float(spec["tolerance_percent"]):.4f}%）。'
                ),
            }

    if not comparisons or all(c.get('status') == 'unsupported_metric' for c in comparisons.values()):
        status = 'computed_only'
    elif mismatched_metrics:
        status = 'mismatch'
    else:
        status = 'match'

    core = {
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn, 'total': total},
        'metrics': metrics,
        'comparisons': comparisons,
        'mismatched_metrics': mismatched_metrics,
        'unsupported_metrics': unsupported_metrics,
        'status': status,
    }
    return {
        **core,
        'ok': status != 'mismatch',
        'digest': _canonical_digest(core),
        'epistemic_notice': EPISTEMIC_BOUNDARY_METRICS,
    }


def verify_split_conservation(
    splits: dict[str, int],
    reported_total: int | None = None,
    *,
    overlap_count: int = 0,
) -> dict[str, Any]:
    """Verify sample split conservation against a reported dataset total.

    Detects:
    - Missing / unaccounted samples (`sum(splits) < reported_total`)
    - Excess / overlapping double-counted samples (`sum(splits) > reported_total`)
    - Explicit cross-split overlap leakage (`overlap_count > 0`)
    """
    if not isinstance(splits, dict) or not splits:
        raise ValueError('splits 必须为非空字典，例如 {"train": 800, "val": 100, "test": 100}。')

    clean_splits: dict[str, int] = {}
    warnings: list[str] = []
    for raw_name, raw_count in splits.items():
        name = str(raw_name or '').strip()
        if not name:
            raise ValueError('划分名称不能为空字符串。')
        count = _require_non_negative_int(f'splits[{name!r}]', raw_count)
        clean_splits[name] = count
        if count == 0:
            warnings.append(f'划分 {name} 样本数为 0，请核实是否为空子集或记录遗漏。')

    if reported_total is not None:
        reported_total = _require_non_negative_int('reported_total', reported_total)
    overlap_count = _require_non_negative_int('overlap_count', overlap_count)

    sum_of_splits = sum(clean_splits.values())
    effective_unique = sum_of_splits - overlap_count
    if effective_unique < 0:
        warnings.append('声明的 overlap_count 大于各划分样本总和，请检查计数口径。')

    denom = reported_total if (reported_total is not None and reported_total > 0) else sum_of_splits
    split_proportions: dict[str, dict[str, Any]] = {}
    for name, count in clean_splits.items():
        split_proportions[name] = _format_fraction_metric(count, denom)

    if reported_total is None:
        delta = None
        missing_count = 0
        excess_count = 0
        if overlap_count > 0:
            conserved = False
            status = 'overlap_detected'
            anomaly = 'explicit_overlap'
            message = f'各划分总计 {sum_of_splits} 条，但存在 {overlap_count} 条跨划分重叠样本（潜在数据泄漏）。'
        else:
            conserved = True
            status = 'sum_only'
            anomaly = 'none'
            message = f'已汇总 {len(clean_splits)} 个划分共 {sum_of_splits} 条样本（未提供 reported_total）。'
    else:
        delta = sum_of_splits - reported_total
        missing_count = max(0, -delta)
        excess_count = max(0, delta)
        if overlap_count > 0:
            conserved = False
            if delta != 0:
                status = 'mismatch'
                anomaly = 'explicit_overlap_and_total_mismatch'
                message = (
                    f'划分之和 {sum_of_splits} 与声明总数 {reported_total} 不一致（差值 {delta:+d}），'
                    f'且存在 {overlap_count} 条跨划分重叠样本。'
                )
            else:
                status = 'overlap_detected'
                anomaly = 'explicit_overlap'
                message = (
                    f'虽然划分之和等于声明总数 {reported_total}，但检测到 {overlap_count} 条跨划分重叠样本，'
                    f'实际唯一样本数最多为 {max(0, effective_unique)} 条。'
                )
        elif delta == 0:
            conserved = True
            status = 'conserved'
            anomaly = 'none'
            message = f'样本划分守恒：各划分之和 {sum_of_splits} 严格等于声明总数 {reported_total}。'
        elif delta > 0:
            conserved = False
            status = 'mismatch'
            anomaly = 'excess_or_overlap'
            message = (
                f'样本划分超额/重叠：各划分之和 {sum_of_splits} 超出声明总数 {reported_total} 共 {excess_count} 条，'
                '提示可能存在跨划分重复计数或声明总数过时。'
            )
        else:
            conserved = False
            status = 'mismatch'
            anomaly = 'missing_samples'
            message = (
                f'样本划分缺口：各划分之和 {sum_of_splits} 少于声明总数 {reported_total} 共 {missing_count} 条，'
                '提示存在未说明的过滤、丢弃或遗漏样本。'
            )

    core = {
        'splits': clean_splits,
        'split_proportions': split_proportions,
        'sum_of_splits': sum_of_splits,
        'reported_total': reported_total,
        'delta': delta,
        'missing_count': missing_count,
        'excess_count': excess_count,
        'overlap_count': overlap_count,
        'effective_unique_estimate': max(0, effective_unique) if overlap_count > 0 else sum_of_splits,
        'conserved': conserved,
        'status': status,
        'anomaly': anomaly,
    }
    return {
        **core,
        'ok': conserved,
        'warnings': warnings,
        'message': message,
        'digest': _canonical_digest(core),
        'epistemic_notice': EPISTEMIC_BOUNDARY_SPLITS,
    }


def _extract_local_numbers(text: str, start: int, end: int, prev_end: int, next_start: int) -> list[int]:
    """Extract nearby sample-count integers without bleeding across adjacent qualifier mentions."""
    after_limit = min(next_start, end + 42)
    after_slice = text[end:after_limit]
    after_break = _CLAUSE_BREAK_RE.search(after_slice)
    if after_break:
        after_slice = after_slice[:after_break.start()]

    after_nums = [int(m.group(1).replace(',', '')) for m in _COUNT_RE.finditer(after_slice)]
    if after_nums:
        return after_nums

    before_limit = max(prev_end, start - 32)
    before_slice = text[before_limit:start]
    # Trim anything before the last clause break so we stay in the same phrase
    breaks = list(_CLAUSE_BREAK_RE.finditer(before_slice))
    if breaks:
        before_slice = before_slice[breaks[-1].end():]
    before_nums = [int(m.group(1).replace(',', '')) for m in _COUNT_RE.finditer(before_slice)]
    return before_nums[-1:] if before_nums else []


def detect_subset_qualifiers(text: str) -> dict[str, Any]:
    """Detect paired subset qualifiers in scientific text to guard against false count conflicts.

    Recognizes contrasting subset scopes such as:
    - Scale: `large test` vs `small test` (e.g. CASIMIR 3,733 vs 1,062)
    - Partition: `dev` vs `test`, `train` vs `validation`
    - Coverage: `full` vs `subset`
    - Regime: `in-domain` vs `out-of-domain`, `internal` vs `external`
    """
    if not isinstance(text, str):
        raise ValueError('text 必须为字符串。')

    raw_hits: list[dict[str, Any]] = []
    occupied_spans: list[tuple[int, int]] = []

    for group, qualifier, pattern in _QUALIFIER_PATTERNS:
        for match in pattern.finditer(text):
            s, e = match.span()
            # Skip spans already covered by a higher-precedence (more specific) qualifier
            if any(not (e <= os or s >= oe) for os, oe in occupied_spans):
                continue
            occupied_spans.append((s, e))
            raw_hits.append({
                'group': group,
                'qualifier': qualifier,
                'matched_phrase': match.group(0),
                'span': [s, e],
            })

    raw_hits.sort(key=lambda item: item['span'][0])

    mentions: list[dict[str, Any]] = []
    for idx, hit in enumerate(raw_hits):
        prev_end = raw_hits[idx - 1]['span'][1] if idx > 0 else 0
        next_start = raw_hits[idx + 1]['span'][0] if idx + 1 < len(raw_hits) else len(text)
        nums = _extract_local_numbers(text, hit['span'][0], hit['span'][1], prev_end, next_start)
        mentions.append({
            **hit,
            'associated_numbers': nums,
        })

    by_group_qual: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for m in mentions:
        by_group_qual.setdefault((m['group'], m['qualifier']), []).append(m)

    paired_qualifiers: list[dict[str, Any]] = []
    for group, (q1, q2) in _CONTRAST_PAIRS:
        m1 = by_group_qual.get((group, q1))
        m2 = by_group_qual.get((group, q2))
        if m1 and m2:
            nums1 = [n for item in m1 for n in item['associated_numbers']]
            nums2 = [n for item in m2 for n in item['associated_numbers']]
            paired_qualifiers.append({
                'group': group,
                'pair': [q1, q2],
                'phrases': [m1[0]['matched_phrase'], m2[0]['matched_phrase']],
                'associated_numbers': {q1: nums1, q2: nums2},
                'distinct_counts_detected': bool(nums1 and nums2 and set(nums1) != set(nums2)),
            })

    has_paired = bool(paired_qualifiers)
    if has_paired:
        pair_desc = '；'.join(
            f"{p['phrases'][0]} vs {p['phrases'][1]}" for p in paired_qualifiers
        )
        guidance = (
            f'检测到成对子集限定词（{pair_desc}）。同一段落或相邻表格中出现的不同样本量可能对应不同限定子集，'
            '不应直接合并判定为样本量自相矛盾，请分别核对各子集定义与实验对象。'
        )
    else:
        guidance = '未检测到成对子集限定词；若同一指标在同口径下出现多个样本数，仍应按常规口径核查冲突。'

    return {
        'ok': True,
        'has_paired_qualifiers': has_paired,
        'suppress_naive_count_conflict': has_paired,
        'paired_qualifiers': paired_qualifiers,
        'mentions': mentions,
        'qualifier_groups_found': sorted({m['group'] for m in mentions}),
        'disambiguation_guidance': guidance,
        'epistemic_notice': EPISTEMIC_BOUNDARY_QUALIFIERS,
    }


def classify_statistical_boundary(
    claim_text: str,
    *,
    has_raw_counts: bool = False,
    has_raw_dataset: bool = False,
) -> dict[str, Any]:
    """Classify a statistical claim into one of the 4 V7 statistical verification boundaries.

    Exact 4 boundary tiers:
      - `directly_recomputable`
      - `requires_raw_data`
      - `consistency_check_only`
      - `requires_biostatistician_review`
    """
    text = str(claim_text or '').strip()
    if not text:
        raise ValueError('claim_text 不能为空。')

    if _BIOSTAT_COMPLEX_RE.search(text):
        tier = 'requires_biostatistician_review'
        rationale = '涉及复杂生物统计/实验设计建模（如生存分析、混合效应、倾向性评分或复杂校正），须由生物统计专家复核前提假设。'
    elif has_raw_counts or _DIRECT_RECOMPUTABLE_RE.search(text):
        tier = 'directly_recomputable'
        rationale = '存在明确计数、混淆矩阵或四格表分母，可直接通过精确有理数复算验证。'
    elif _RAW_DATA_REQUIRED_RE.search(text) and not has_raw_dataset:
        tier = 'requires_raw_data'
        rationale = '涉及曲线下面积、非参数秩检验或个体级分布估计，缺少原始逐样本数据时无法独立复算。'
    elif _CONSISTENCY_ONLY_RE.search(text):
        tier = 'consistency_check_only'
        rationale = '仅提供了汇总统计量（如均值±标准差、p 值或 95% CI），仅可执行正文/表格/区间包含一致性核对。'
    else:
        tier = 'consistency_check_only'
        rationale = '未发现可直接复算的原始计数表，默认限制为表述与数值一致性核对边界。'

    return {
        'claim_excerpt': text[:200],
        'boundary_tier': tier,
        'can_recompute_locally': tier == 'directly_recomputable',
        'rationale': rationale,
        'epistemic_notice': EPISTEMIC_BOUNDARY_REPRO_8FACETS,
    }


def audit_reproducibility_8_facets(
    text: str,
    *,
    statistical_claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run V7 8-facet reproducibility gap checklist and 4-tier statistical boundary mapping."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError('text 必须为非空字符串。')

    facets: list[dict[str, Any]] = []
    present_facets: list[str] = []
    missing_facets: list[str] = []

    for facet_id, label, pattern in REPRODUCIBILITY_8_FACETS:
        m = pattern.search(text)
        if m:
            s = max(0, m.start() - 35)
            e = min(len(text), m.end() + 45)
            present_facets.append(facet_id)
            facets.append({
                'facet_id': facet_id,
                'label': label,
                'status': 'present',
                'matched_phrase': m.group(0),
                'evidence_snippet': text[s:e].strip(),
            })
        else:
            missing_facets.append(facet_id)
            facets.append({
                'facet_id': facet_id,
                'label': label,
                'status': 'missing',
                'matched_phrase': None,
                'evidence_snippet': '',
            })

    stat_items: list[dict[str, Any]] = []
    if statistical_claims:
        for item in statistical_claims:
            if isinstance(item, str):
                stat_items.append(classify_statistical_boundary(item))
            elif isinstance(item, dict) and str(item.get('text') or '').strip():
                stat_items.append(
                    classify_statistical_boundary(
                        str(item['text']),
                        has_raw_counts=bool(item.get('has_raw_counts', False)),
                        has_raw_dataset=bool(item.get('has_raw_dataset', False)),
                    )
                )
    else:
        stat_items.append(classify_statistical_boundary(text))

    core = {
        'facet_count': len(REPRODUCIBILITY_8_FACETS),
        'present_count': len(present_facets),
        'missing_count': len(missing_facets),
        'present_facets': present_facets,
        'missing_facets': missing_facets,
        'facets': facets,
        'statistical_boundaries': stat_items,
        'boundary_tiers_supported': list(STATISTICAL_BOUNDARY_TIERS),
    }
    return {
        **core,
        'ok': True,
        'schema': 'openjiuwen.reproducibility-8facets.v2',
        'digest': _canonical_digest(core),
        'epistemic_notice': EPISTEMIC_BOUNDARY_REPRO_8FACETS,
    }


def get_expert_profile() -> dict[str, Any]:
    """Return the openJiuwen Expert persona, system prompt, rubric, and epistemic boundaries."""
    return {
        'id': EXPERT_ID,
        'kind': 'expert',
        'version': EXPERT_VERSION,
        'name': '科研统计与可复现性审查专家 (Scientific Reproducibility Expert)',
        'license': 'Apache-2.0',
        'repository': 'https://github.com/abzzyyxcpht/LunHeng',
        'sdk_dependency': 'openjiuwen>=0.1.19',
        'persona': (
            '专注实证科研与机器学习论文的统计复算与可复现性专家，'
            '坚持“禁止口算、有理数精算、子集口径消歧、保守诚实边界”四项准则。'
        ),
        'system_prompt': (
            '你是运行在 openJiuwen 框架中的「科研统计与可复现性审查专家 (Scientific Reproducibility Expert)」。\n'
            '【核心工作准则】\n'
            '1. 禁止口算任何指标：凡涉及混淆矩阵准确率、精确率、召回率、F1、特异度，必须调用 `recompute_confusion_metrics` 执行精确有理数与舍入区间复算。\n'
            '2. 强制核验划分守恒：凡涉及 train/dev/val/test 样本划分与总样本量，必须调用 `verify_split_conservation` 检查缺失或重叠计数。\n'
            '3. 先消歧再报警：遇到同段落/同页出现多个测试样本量（如 `large test (3,733)` 与 `small test (1,062)`）时，必须先调用 `detect_subset_qualifiers` 判别是否存在成对子集限定词，避免误报。\n'
            '4. 严守诚实边界：你只能就提供的数字与文本给出可复核的计算结果与核对建议，绝不编造未出现的数据，绝不自动关闭确定性规则工单，绝不对作者作出学术不端定性或录用/拒稿裁决。'
        ),
        'rubric': [
            {
                'dimension': 'confusion_matrix_exactness',
                'title': '混淆矩阵有理数精算与舍入区间核验',
                'tool': 'recompute_confusion_metrics',
                'pass_criterion': '所有报告指标均落在基于精确有理数与声明/推断精度的半末位（half-ULP）舍入区间内。',
            },
            {
                'dimension': 'split_conservation',
                'title': '数据划分守恒与重叠核验',
                'tool': 'verify_split_conservation',
                'pass_criterion': '各划分样本数之和严格等于声明总数，且无跨划分重叠或未解释丢弃样本。',
            },
            {
                'dimension': 'subset_qualifier_disambiguation',
                'title': '子集限定词口径消歧',
                'tool': 'detect_subset_qualifiers',
                'pass_criterion': '正确识别 large/small、dev/test、train/validation、full/subset 等并列子集，区分真实冲突与不同口径。',
            },
            {
                'dimension': 'reproducibility_8_facets_and_stat_boundary',
                'title': 'V7 8 维度可复现缺口与 4 级统计核验边界',
                'tool': 'audit_reproducibility_8_facets',
                'pass_criterion': '完整核查数据来源、划分、指标、超参种子、统计检验、软硬件、代码可用性与伦理局限 8 项要素，并按 4 级统计边界诚实标注可复算性。',
            },
            {
                'dimension': 'epistemic_honesty',
                'title': '认知与权限边界披露',
                'tool': None,
                'pass_criterion': '显式声明计算结论仅覆盖已提交数字，不验证原始数据真伪、不越权结案。',
            },
        ],
        'epistemic_boundaries': [
            '所有指标复算仅基于调用方提供的计数，不证明原始实验记录或标签本身的真实性。',
            '子集限定词消歧仅作为减少误报的上下文提示，绝不自动关闭轨道 A 确定性规则工单。',
            '4 级统计边界严格区分 directly_recomputable / requires_raw_data / consistency_check_only / requires_biostatistician_review，绝不越界替代统计专家裁决。',
            '禁止输出录用/拒稿结论，禁止对作者作出“造假”“抄袭”“学术不端”等定性指控。',
            '完全离线零外部联网运行，确保未发表科研稿件与实验数据不外泄。',
        ],
        'exported_tools': [
            'recompute_confusion_metrics',
            'verify_split_conservation',
            'detect_subset_qualifiers',
            'audit_reproducibility_8_facets',
        ],
    }


def _maybe_parse_json_dict(value: Any, field_name: str) -> dict[str, Any] | None:
    if value is None or value == '':
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = json.loads(value)
        if not isinstance(parsed, dict):
            raise ValueError(f'{field_name} JSON 必须解析为对象。')
        return parsed
    raise ValueError(f'{field_name} 必须为字典或 JSON 对象字符串。')


def build_openjiuwen_expert_tools() -> list[Any]:
    """Export 3 native `openjiuwen.core.foundation.tool.LocalFunction` tools for ReActAgent."""
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    def _tool_recompute_confusion_metrics(
        tp: int,
        fp: int,
        tn: int,
        fn: int,
        reported: dict[str, Any] | str | None = None,
    ) -> dict[str, Any]:
        rep_dict = _maybe_parse_json_dict(reported, 'reported')
        return recompute_confusion_metrics(int(tp), int(fp), int(tn), int(fn), reported=rep_dict)

    def _tool_verify_split_conservation(
        splits: dict[str, int] | str,
        reported_total: int | None = None,
        overlap_count: int = 0,
    ) -> dict[str, Any]:
        splits_dict = _maybe_parse_json_dict(splits, 'splits') or {}
        total_arg = int(reported_total) if reported_total is not None else None
        return verify_split_conservation(splits_dict, total_arg, overlap_count=int(overlap_count or 0))

    def _tool_detect_subset_qualifiers(text: str) -> dict[str, Any]:
        return detect_subset_qualifiers(text)

    def _tool_audit_reproducibility_8_facets(
        text: str,
        statistical_claims: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return audit_reproducibility_8_facets(text, statistical_claims=statistical_claims)

    specs = (
        (
            'recompute_confusion_metrics',
            '基于二分类混淆矩阵 (tp, fp, tn, fn) 执行精确有理数复算（准确率/精确率/召回率/F1/特异度），并按半末位舍入区间严格比对论文报告值。',
            {
                'type': 'object',
                'properties': {
                    'tp': {'type': 'integer', 'description': '真正例数 (True Positives, >= 0)'},
                    'fp': {'type': 'integer', 'description': '假正例数 (False Positives, >= 0)'},
                    'tn': {'type': 'integer', 'description': '真负例数 (True Negatives, >= 0)'},
                    'fn': {'type': 'integer', 'description': '假负例数 (False Negatives, >= 0)'},
                    'reported': {
                        'type': 'object',
                        'description': '可选：论文报告的指标字典，如 {"accuracy": "91.4%", "f1": 0.895}',
                    },
                },
                'required': ['tp', 'fp', 'tn', 'fn'],
            },
            _tool_recompute_confusion_metrics,
        ),
        (
            'verify_split_conservation',
            '核验训练集/验证集/测试集等数据划分样本数之和与论文声明总数是否守恒，识别缺失样本、超额计数或跨划分重叠泄漏。',
            {
                'type': 'object',
                'properties': {
                    'splits': {
                        'type': 'object',
                        'description': '各数据划分及样本数映射，如 {"train": 800, "val": 100, "test": 100}',
                    },
                    'reported_total': {
                        'type': 'integer',
                        'description': '可选：论文声明的样本总数',
                    },
                    'overlap_count': {
                        'type': 'integer',
                        'description': '可选：已检出的跨划分重叠样本数（默认 0）',
                        'default': 0,
                    },
                },
                'required': ['splits'],
            },
            _tool_verify_split_conservation,
        ),
        (
            'detect_subset_qualifiers',
            '检测科研文本中成对出现的子集限定词（如 large test / small test、dev / test、train / validation、full / subset）及其邻近样本数，避免不同口径被误报为样本量冲突。',
            {
                'type': 'object',
                'properties': {
                    'text': {'type': 'string', 'description': '待分析的英文或中文科研段落文本'},
                },
                'required': ['text'],
            },
            _tool_detect_subset_qualifiers,
        ),
        (
            'audit_reproducibility_8_facets',
            '执行 V7 8 维度科研可复现缺口核查与 4 级统计核验边界分类（directly_recomputable / requires_raw_data / consistency_check_only / requires_biostatistician_review）。',
            {
                'type': 'object',
                'properties': {
                    'text': {'type': 'string', 'description': '待核查的科研方法与实验段落文本'},
                    'statistical_claims': {
                        'type': 'array',
                        'description': '可选：待分类统计主张列表（字符串或包含 text/has_raw_counts/has_raw_dataset 的对象）',
                    },
                },
                'required': ['text'],
            },
            _tool_audit_reproducibility_8_facets,
        ),
    )

    tools = []
    for name, desc, schema, fn in specs:
        card = ToolCard(id=name, name=name, description=desc, input_params=schema)
        tools.append(LocalFunction(card=card, func=fn))
    return tools
