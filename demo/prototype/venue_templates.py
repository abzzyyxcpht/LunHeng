# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Configurable Venue Submission Reference Templates, 5-State Gap Analysis & Action Plan.

Provides:
  1. Three built-in reference submission templates (`generic_preprint_v1`,
     `nature_portfolio_ref_v1`, `acl_arr_nlp_ref_v1`), every single one carrying
     explicit `source`, `version`, `updated_at`, and `template_authority='reference_guide'`.
  2. Persistent SQLite WAL CRUD for project-isolated `user_custom` templates
     (max words, abstract structure, required statements, citation style,
     supplementary requirements).
  3. Deterministic 5-state gap analyzer (`evaluate_venue_gap_analysis`) built on
     top of `submission_readiness.evaluate_submission_readiness`,
     `consistency_network.analyze_consistency_network`, and manuscript metrics.
  4. Dependency-ordered executable 4-phase action plan generator
     (`generate_submission_action_plan`) with explicit effort-estimate notices
     (`预估工作量（仅供参考，非实际耗时）`) and ready-to-launch V6 Agent goals.

Epistemic invariants:
  - 100% local deterministic analysis (0 LLM calls, 0 external network calls).
  - Reference templates NEVER claim to be officially endorsed publisher validators.
  - Never predicts journal/conference acceptance or fabricates paper scores.
  - Strict project isolation: custom templates created for Project A never leak
    into Project B.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from prototype.consistency_network import analyze_consistency_network
from prototype.submission_readiness import evaluate_submission_readiness

SCHEMA = 'lunheng.venue-templates.v6'
ACTION_PLAN_SCHEMA = 'lunheng.submission-action-plan.v6'
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'projects.sqlite3'

VALID_AUTHORITIES = ('reference_guide', 'user_custom')
AUTHORITY_LABELS = {
    'reference_guide': '公开规范参考模板（非出版方官方认证校验器）',
    'user_custom': '用户自定义投稿模板',
}

VALID_GAP_STATUSES = (
    'satisfied',
    'unsatisfied',
    'partially_satisfied',
    'needs_verification',
    'not_applicable',
)
GAP_STATUS_LABELS = {
    'satisfied': '已满足',
    'unsatisfied': '未满足',
    'partially_satisfied': '部分满足',
    'needs_verification': '待核实',
    'not_applicable': '不适用',
}

VALID_SEVERITIES = ('blocking', 'major', 'minor', 'info')
SEVERITY_LABELS = {
    'blocking': '阻断',
    'major': '重要',
    'minor': '次要',
    'info': '提示',
}
SEVERITY_RANK = {'blocking': 0, 'major': 1, 'minor': 2, 'info': 3}
STATUS_RANK = {
    'unsatisfied': 0,
    'partially_satisfied': 1,
    'needs_verification': 2,
    'satisfied': 3,
    'not_applicable': 4,
}

CATEGORY_LABELS = {
    'structure': '结构与章节',
    'consistency': '数值与统计一致性',
    'reproducibility': '可复现性与开源',
    'compliance': '伦理与合规声明',
    'citations': '引文与参考文献',
    'formatting': '篇幅与格式约束',
    'closure': '确定性工单闭环',
}

CHECKLIST_CATEGORY_MAP = {
    'structure': 'formatting',
    'formatting': 'formatting',
    'consistency': 'reproducibility',
    'reproducibility': 'reproducibility',
    'compliance': 'compliance',
    'citations': 'formatting',
    'closure': 'rebuttal',
}

ESTIMATE_NOTICE = '预估工作量（仅供参考，非实际耗时）'
HONESTY_NOTICE = (
    '内置模板为基于公开投稿指南与 Reporting Summary 常见要素整理的参考核查清单（reference_guide），'
    '并非任何期刊或会议的官方认证校验器；缺口提示不等于研究存在错误，亦不预测录用结果。'
)

# --- Deterministic text detectors ---

_RE_CJK_CHAR = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
_RE_LATIN_WORD = re.compile(r'[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*')
_RE_ABSTRACT_HEAD = re.compile(r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:abstract|summary|摘要)\b', re.I)
_RE_ABSTRACT_INLINE = re.compile(r'^(?:abstract|summary|摘要)\s*[:：]\s*', re.I)
_RE_NEXT_SECTION_HEAD = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:keywords?|index\s+terms|introduction|background|related\s+work|'
    r'methods?|methodology|materials?\s+and\s+methods?|experiments?|results?|discussion|'
    r'关键词|引言|绪论|研究背景|方法|实验|结果)\b',
    re.I,
)
_RE_LIMITATIONS_HEAD = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:limitations?(?:\s+and\s+(?:future\s+work|ethical\s+considerations|outlook))?|'
    r'局限性?|研究局限|不足与展望)\b',
    re.I,
)
_RE_LIMITATIONS_PROSE = re.compile(
    r'(?:\b(?:limitations?|main\s+limitations?|key\s+limitations?|our\s+(?:work|study|method|approach)\s+'
    r'(?:has|suffers?\s+from|faces?)\s+(?:several\s+|some\s+)?(?:limitations?|drawbacks?|weaknesses?)|'
    r'caveats?|threats?\s+to\s+validity)\b|局限性|研究局限|存在(?:一定)?不足|方法的局限)',
    re.I,
)
_RE_SUPP_CUE = re.compile(
    r'(?:\b(?:supplementary(?:\s+(?:information|material|materials|tables?|figures?|data))?|'
    r'appendix|extended\s+data|reporting\s+summary|source\s+data|reproducibility\s+checklist|'
    r'anonymous\s+(?:repository|github|link))\b|补充材料|附录|扩展数据|报告摘要|匿名仓库)',
    re.I,
)
_RE_NUMERIC_CITE = re.compile(r'\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|\\cite[pt]?\{[^}]+\}')
_RE_AUTHOR_YEAR_CITE = re.compile(
    r'\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\-]+))?,?\s*(?:19|20)\d{2}[a-z]?\)|'
    r'\\cite(?:t|p|alp|alt|year)\{[^}]+\}',
)
_RE_STRUCTURED_ABSTRACT_CUES = (
    ('background', re.compile(r'\b(?:background|objective|purpose|motivation|aim)\b|背景|目的|研究目标', re.I)),
    ('methods', re.compile(r'\b(?:methods?|approach|design|materials?)\b|方法|模型|设计', re.I)),
    ('results', re.compile(r'\b(?:results?|findings?)\b|结果|实验表明', re.I)),
    ('conclusion', re.compile(r'\b(?:conclusions?|significance|implications?)\b|结论|总结', re.I)),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _normalize_text(value: Any, *, field: str, max_len: int, required: bool = False) -> str:
    text = str(value if value is not None else '').strip()
    if required and not text:
        raise ValueError(f'{field}不能为空。')
    if len(text) > max_len:
        raise ValueError(f'{field}长度不能超过 {max_len} 个字符。')
    return text


def _normalize_str_list(value: Any, *, field: str, max_items: int = 24, max_item_len: int = 160) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = [part.strip() for part in value.replace('；', ',').replace('，', ',').replace('\n', ',').split(',')]
    elif isinstance(value, (list, tuple)):
        raw = [str(item or '').strip() for item in value]
    else:
        raise ValueError(f'{field}必须为字符串列表或逗号分隔字符串。')
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        if not item:
            continue
        if len(item) > max_item_len:
            raise ValueError(f'{field}单项长度不能超过 {max_item_len} 个字符。')
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(item)
        if len(cleaned) >= max_items:
            break
    return cleaned


def _normalize_optional_int(value: Any, *, field: str, min_val: int = 10, max_val: int = 200000) -> int | None:
    if value is None or value == '':
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{field}必须为整数。') from exc
    if parsed < min_val or parsed > max_val:
        raise ValueError(f'{field}需在 {min_val} 至 {max_val} 之间。')
    return parsed


def _count_words(text: str) -> int:
    """Deterministic bilingual word count: CJK characters + Latin/numeric tokens."""
    if not text:
        return 0
    cjk = len(_RE_CJK_CHAR.findall(text))
    no_cjk = _RE_CJK_CHAR.sub(' ', text)
    latin = len(_RE_LATIN_WORD.findall(no_cjk))
    return cjk + latin


def _snippet(text: str, max_len: int = 140) -> str:
    clean = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + '…'


def _make_para_locator(para: dict[str, Any], *, label: str = '', quote: str = '') -> dict[str, Any]:
    pid = str(para.get('id') or '')
    source_path = str(para.get('source_path') or '')
    line_start = None
    ranges = para.get('source_ranges')
    if isinstance(ranges, list) and ranges and isinstance(ranges[0], dict):
        source_path = source_path or str(ranges[0].get('source_path') or '')
        line_start = ranges[0].get('line_start')
    loc: dict[str, Any] = {
        'kind': 'table' if (para.get('table') or para.get('kind') == 'table') else 'paragraph',
        'ref': pid,
        'paragraph_id': pid,
        'label': label or f'§{pid}',
        'quote': _snippet(quote or str(para.get('text') or '')),
    }
    if source_path:
        loc['source_path'] = source_path
    if isinstance(line_start, int):
        loc['line_start'] = line_start
    if isinstance(para.get('page'), int):
        loc['page'] = para['page']
    return loc


# =============================================================================
# 1. Built-In Reference Venue Templates
# =============================================================================

def _req(
    requirement_id: str,
    category: str,
    title: str,
    severity: str,
    evaluator: str,
    *,
    required: bool = True,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        'requirement_id': requirement_id,
        'category': category,
        'category_label': CATEGORY_LABELS.get(category, category),
        'title': title,
        'severity': severity,
        'severity_label': SEVERITY_LABELS.get(severity, severity),
        'evaluator': evaluator,
        'required': required,
        'params': dict(params or {}),
    }


BUILTIN_TEMPLATES: dict[str, dict[str, Any]] = {
    'generic_preprint_v1': {
        'id': 'generic_preprint_v1',
        'name': '通用学术预印本投稿基线',
        'venue_family': 'Preprint / General',
        'description': '适用于 arXiv / bioRxiv / medRxiv 与通用学术稿件的投稿前基线自查参考模板。',
        'source': 'LunHeng 公开学术预印本投稿规范整理（arXiv / bioRxiv / 通用学术写作基线，仅供参考）',
        'version': '1.0',
        'updated_at': '2026-12-01',
        'template_authority': 'reference_guide',
        'authority_label': AUTHORITY_LABELS['reference_guide'],
        'project_id': '',
        'constraints': {
            'max_words': 12000,
            'abstract_max_words': 350,
            'abstract_structure': 'unstructured_or_structured',
            'citation_style': 'any_consistent',
            'supplementary_requirements': ['如含外部数据集或代码仓库，建议注明获取路径或版本号'],
        },
        'required_statements': ['data_code_availability', 'conflict_of_interest'],
        'requirements': [
            _req('open_findings_closure', 'closure', '轨道 A 确定性已确认冲突工单闭环', 'blocking', 'open_findings_closure'),
            _req('table_prose_numeric_consistency', 'consistency', '表格与正文数值一致性', 'blocking', 'table_prose_consistency'),
            _req('sample_size_split_consistency', 'consistency', '样本量与数据划分一致性', 'blocking', 'sample_size_consistency'),
            _req('statistical_recomputation', 'consistency', '统计指标复算与显著性方向核对', 'major', 'statistical_recomputation'),
            _req('objective_conclusion', 'structure', '摘要/引言研究目标与结论结构完整', 'major', 'objective_conclusion'),
            _req('figure_table_crossrefs', 'structure', '图表编号与正文交叉引用完整', 'major', 'figure_table_crossrefs'),
            _req('reference_metadata', 'citations', '参考文献列表与 DOI/arXiv 元数据核对', 'major', 'reference_metadata'),
            _req('reproducibility_essentials', 'reproducibility', '核心方法与实验可复现要素说明', 'major', 'reproducibility_essentials', params={'min_facets': 3}),
            _req('data_code_availability', 'compliance', '数据与代码可用性说明', 'minor', 'data_code_availability', required=False),
            _req('conflict_of_interest', 'compliance', '利益冲突与资助信息披露', 'minor', 'conflict_of_interest', required=False),
            _req('abstract_length', 'formatting', '摘要参考篇幅范围检查（≤ 350 词）', 'minor', 'abstract_length', params={'max_words': 350}),
            _req('manuscript_word_limit', 'formatting', '正文参考篇幅范围检查（≤ 12,000 词）', 'info', 'manuscript_word_limit', params={'max_words': 12000}),
        ],
    },
    'nature_portfolio_ref_v1': {
        'id': 'nature_portfolio_ref_v1',
        'name': 'Nature 系列投稿前核查参考模板',
        'venue_family': 'Nature Portfolio (Reference)',
        'description': '基于公开 Nature Portfolio Reporting Summary 常见要素整理的投稿前参考自查模板（非官方认证校验器）。',
        'source': 'Nature Portfolio 公开 Reporting Summary 与作者指南常见要素整理（仅供参考，非官方校验器）',
        'version': '1.0',
        'updated_at': '2026-12-01',
        'template_authority': 'reference_guide',
        'authority_label': AUTHORITY_LABELS['reference_guide'],
        'project_id': '',
        'constraints': {
            'max_words': 5000,
            'abstract_max_words': 200,
            'abstract_structure': 'concise_unreferenced_summary',
            'citation_style': 'numeric',
            'supplementary_requirements': [
                'Reporting Summary 常见要素（统计检验、样本量、软件版本）',
                'Extended Data / Supplementary Information 图表编号一致性',
            ],
        },
        'required_statements': [
            'ethics_irb',
            'data_code_availability',
            'conflict_of_interest',
            'author_contributions',
            'limitations',
        ],
        'requirements': [
            _req('open_findings_closure', 'closure', '轨道 A 确定性冲突工单闭环', 'blocking', 'open_findings_closure'),
            _req('table_prose_numeric_consistency', 'consistency', '表格与正文数值严格一致', 'blocking', 'table_prose_consistency'),
            _req('sample_size_split_consistency', 'consistency', '样本量、分组与数据划分一致', 'blocking', 'sample_size_consistency'),
            _req('statistical_recomputation', 'consistency', '统计指标复算、检验口径与显著性一致', 'blocking', 'statistical_recomputation'),
            _req('ethics_irb', 'compliance', '伦理审查 / IRB / 受试者知情同意声明', 'blocking', 'ethics_irb', required=True),
            _req('data_code_availability', 'compliance', 'Data Availability 与 Code Availability 声明', 'blocking', 'data_code_availability', required=True),
            _req('conflict_of_interest', 'compliance', '利益冲突（Competing Interests）与资助声明', 'major', 'conflict_of_interest', required=True),
            _req('author_contributions', 'compliance', '作者贡献声明（Author Contributions / CRediT）', 'major', 'author_contributions', required=True),
            _req('figure_table_crossrefs', 'structure', '主图/附表及 Extended Data 编号交叉引用完整', 'major', 'figure_table_crossrefs'),
            _req('limitations_discussion', 'structure', '研究局限性（Limitations）与适用边界讨论', 'major', 'limitations_discussion', required=True),
            _req('objective_conclusion', 'structure', '研究问题、核心发现与结论首尾一致', 'major', 'objective_conclusion'),
            _req('reproducibility_essentials', 'reproducibility', 'Reporting Summary 可复现要素（数据、划分、指标、软硬件）', 'major', 'reproducibility_essentials', params={'min_facets': 4}),
            _req('reference_metadata', 'citations', '参考文献元数据与 DOI 标识符完整', 'major', 'reference_metadata'),
            _req('citation_style_check', 'citations', '数字编号引文风格一致性参考检查', 'minor', 'citation_style_check', params={'style': 'numeric'}),
            _req('abstract_length', 'formatting', '摘要参考字数上限检查（参考 ≤ 200 词）', 'minor', 'abstract_length', params={'max_words': 200}),
            _req('manuscript_word_limit', 'formatting', '主正文参考词数检查（参考 ≤ 5,000 词）', 'minor', 'manuscript_word_limit', params={'max_words': 5000}),
            _req('supplementary_checklist', 'reproducibility', '补充材料与 Reporting Summary 外部附件核验', 'minor', 'supplementary_checklist'),
        ],
    },
    'acl_arr_nlp_ref_v1': {
        'id': 'acl_arr_nlp_ref_v1',
        'name': 'ACL / ARR 负责任 NLP 投稿参考模板',
        'venue_family': 'ACL / ARR (Reference)',
        'description': '基于公开 ACL Rolling Review (ARR) Responsible NLP Checklist 常见要素整理的投稿前参考模板（非官方校验器）。',
        'source': 'ACL / ARR 公开 Responsible NLP Research Checklist 与作者指南常见要素整理（仅供参考，非官方校验器）',
        'version': '1.0',
        'updated_at': '2026-12-01',
        'template_authority': 'reference_guide',
        'authority_label': AUTHORITY_LABELS['reference_guide'],
        'project_id': '',
        'constraints': {
            'max_words': 8000,
            'abstract_max_words': 250,
            'abstract_structure': 'problem_method_findings',
            'citation_style': 'author_year',
            'supplementary_requirements': [
                '匿名代码/数据复现包或开源说明',
                '计算预算、模型规模与超参数说明',
            ],
        },
        'required_statements': [
            'limitations',
            'ethics_irb',
            'data_code_availability',
            'reproducibility',
        ],
        'requirements': [
            _req('open_findings_closure', 'closure', '轨道 A 确定性冲突工单清零', 'blocking', 'open_findings_closure'),
            _req('limitations_discussion', 'structure', '独立 Limitations 局限性章节（ARR 必查参考项）', 'blocking', 'limitations_discussion', required=True),
            _req('sample_size_split_consistency', 'consistency', '统计/样本量与训练验证测试划分一致', 'blocking', 'sample_size_consistency'),
            _req('table_prose_numeric_consistency', 'consistency', '正文论述与实验主表数值一致', 'blocking', 'table_prose_consistency'),
            _req('reproducibility_essentials', 'reproducibility', '可复现要素（数据集、划分、指标、超参/种子、算力硬件）', 'blocking', 'reproducibility_essentials', params={'min_facets': 4}),
            _req('ethics_irb', 'compliance', '伦理考量（Ethics Considerations / 标注员报酬 / 偏见风险）', 'major', 'ethics_irb', required=True),
            _req('data_code_availability', 'compliance', '数据集来源、许可与代码开源说明', 'major', 'data_code_availability', required=True),
            _req('statistical_recomputation', 'consistency', '统计复算与显著性表述一致', 'major', 'statistical_recomputation'),
            _req('figure_table_crossrefs', 'structure', '图表编号与正文引用一致', 'major', 'figure_table_crossrefs'),
            _req('objective_conclusion', 'structure', '研究动机、方法贡献与结论完整闭环', 'major', 'objective_conclusion'),
            _req('reference_metadata', 'citations', '参考文献元数据与标识符完整', 'major', 'reference_metadata'),
            _req('citation_style_check', 'citations', 'ACL Author-Year / Natbib 引文风格参考检查', 'minor', 'citation_style_check', params={'style': 'author_year'}),
            _req('abstract_length', 'formatting', '摘要字数参考上限检查（参考 ≤ 250 词）', 'minor', 'abstract_length', params={'max_words': 250}),
            _req('manuscript_word_limit', 'formatting', '长文参考正文篇幅检查（参考 ≤ 8,000 词）', 'minor', 'manuscript_word_limit', params={'max_words': 8000}),
            _req('supplementary_checklist', 'reproducibility', '附录与匿名补充复现材料自查', 'minor', 'supplementary_checklist'),
        ],
    },
}


def _build_custom_requirements(
    *,
    max_words: int | None,
    abstract_max_words: int | None,
    abstract_structure: str,
    required_statements: list[str],
    citation_style: str,
    supplementary_requirements: list[str],
) -> list[dict[str, Any]]:
    """Construct deterministic requirement definitions for a user_custom template."""
    reqs: list[dict[str, Any]] = [
        _req('open_findings_closure', 'closure', '轨道 A 确定性已确认冲突工单闭环', 'blocking', 'open_findings_closure'),
        _req('table_prose_numeric_consistency', 'consistency', '表格与正文数值一致性', 'blocking', 'table_prose_consistency'),
        _req('sample_size_split_consistency', 'consistency', '样本量与数据划分一致性', 'blocking', 'sample_size_consistency'),
        _req('statistical_recomputation', 'consistency', '统计指标复算与显著性方向核对', 'major', 'statistical_recomputation'),
        _req('objective_conclusion', 'structure', '研究目标与结论结构完整', 'major', 'objective_conclusion'),
        _req('figure_table_crossrefs', 'structure', '图表编号与正文交叉引用完整', 'major', 'figure_table_crossrefs'),
        _req('reference_metadata', 'citations', '参考文献元数据与 DOI/arXiv 标识符', 'major', 'reference_metadata'),
    ]

    stmt_keys = {s.strip().lower() for s in required_statements if str(s).strip()}
    known_map: tuple[tuple[str, dict[str, Any]], ...] = (
        ('ethics_irb', _req('ethics_irb', 'compliance', '伦理审查 / IRB 声明（自定义必查）', 'blocking', 'ethics_irb', required=True)),
        ('data_code_availability', _req('data_code_availability', 'compliance', '数据与代码可用性声明（自定义必查）', 'blocking', 'data_code_availability', required=True)),
        ('conflict_of_interest', _req('conflict_of_interest', 'compliance', '利益冲突与资助声明（自定义必查）', 'major', 'conflict_of_interest', required=True)),
        ('author_contributions', _req('author_contributions', 'compliance', '作者贡献声明（自定义必查）', 'major', 'author_contributions', required=True)),
        ('limitations', _req('limitations_discussion', 'structure', '研究局限性章节（自定义必查）', 'major', 'limitations_discussion', required=True)),
        ('reproducibility', _req('reproducibility_essentials', 'reproducibility', '方法可复现要素说明（自定义必查）', 'major', 'reproducibility_essentials', params={'min_facets': 4})),
    )
    handled: set[str] = set()
    for key, req_def in known_map:
        if key in stmt_keys:
            reqs.append(req_def)
            handled.add(key)
    if 'reproducibility' not in handled:
        reqs.append(_req('reproducibility_essentials', 'reproducibility', '核心方法可复现要素说明', 'minor', 'reproducibility_essentials', required=False, params={'min_facets': 3}))

    # Any custom author-entered statement keywords become deterministic keyword checks!
    for raw_stmt in required_statements:
        clean = str(raw_stmt or '').strip()
        if not clean or clean.lower() in handled:
            continue
        slug = re.sub(r'[^a-zA-Z0-9]+', '_', clean.lower()).strip('_')[:24] or f'kw_{len(reqs)}'
        reqs.append(
            _req(
                f'custom_stmt_{slug}',
                'compliance',
                f'自定义必含声明：{clean}',
                'major',
                'custom_keyword_statement',
                required=True,
                params={'keyword': clean},
            )
        )

    if abstract_max_words is not None:
        reqs.append(
            _req(
                'abstract_length',
                'formatting',
                f'摘要参考字数上限检查（≤ {abstract_max_words} 词）',
                'minor',
                'abstract_length',
                params={'max_words': abstract_max_words},
            )
        )

    if abstract_structure and abstract_structure.lower() in ('structured', 'background_methods_results_conclusion'):
        reqs.append(
            _req(
                'abstract_structure_check',
                'formatting',
                '结构化摘要要素检查（背景/方法/结果/结论）',
                'minor',
                'abstract_structure_check',
                params={'structure': abstract_structure},
            )
        )

    if max_words is not None:
        reqs.append(
            _req(
                'manuscript_word_limit',
                'formatting',
                f'正文参考篇幅上限检查（≤ {max_words:,} 词）',
                'minor',
                'manuscript_word_limit',
                params={'max_words': max_words},
            )
        )

    if citation_style and citation_style.lower() not in ('', 'any', 'any_consistent'):
        reqs.append(
            _req(
                'citation_style_check',
                'citations',
                f'引文格式风格参考检查（{citation_style}）',
                'minor',
                'citation_style_check',
                params={'style': citation_style},
            )
        )

    if supplementary_requirements:
        reqs.append(
            _req(
                'supplementary_checklist',
                'reproducibility',
                '自定义补充材料要求核验',
                'minor',
                'supplementary_checklist',
                params={'items': list(supplementary_requirements)},
            )
        )

    return reqs


# =============================================================================
# 2. Persistent SQLite WAL Custom Template Store (Strict Project Isolation)
# =============================================================================

class VenueTemplateStore:
    """SQLite WAL store for project-isolated `user_custom` venue submission templates."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_DB_PATH).resolve()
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
            mode_row = conn.execute('PRAGMA journal_mode').fetchone()
            if not mode_row or str(mode_row[0]).lower() != 'wal':
                conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS venue_custom_templates (
                    template_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    venue_family TEXT NOT NULL DEFAULT 'Custom Venue',
                    description TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '用户自定义投稿模板',
                    version TEXT NOT NULL DEFAULT '1.0',
                    constraints_json TEXT NOT NULL DEFAULT '{}',
                    required_statements_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_venue_custom_project ON venue_custom_templates(project_id, updated_at DESC)'
            )

    @staticmethod
    def _hydrate_custom_row(row: sqlite3.Row) -> dict[str, Any]:
        try:
            constraints = json.loads(row['constraints_json'] or '{}')
            if not isinstance(constraints, dict):
                constraints = {}
        except ValueError:
            constraints = {}
        try:
            required_statements = json.loads(row['required_statements_json'] or '[]')
            if not isinstance(required_statements, list):
                required_statements = []
        except ValueError:
            required_statements = []

        max_words = constraints.get('max_words')
        abstract_max_words = constraints.get('abstract_max_words')
        abstract_structure = str(constraints.get('abstract_structure') or 'unstructured_or_structured')
        citation_style = str(constraints.get('citation_style') or 'any_consistent')
        supp_reqs = _as_list(constraints.get('supplementary_requirements'))

        return {
            'id': row['template_id'],
            'name': row['name'],
            'venue_family': row['venue_family'],
            'description': row['description'],
            'source': row['source'],
            'version': row['version'],
            'updated_at': row['updated_at'],
            'created_at': row['created_at'],
            'template_authority': 'user_custom',
            'authority_label': AUTHORITY_LABELS['user_custom'],
            'project_id': row['project_id'],
            'constraints': {
                'max_words': max_words,
                'abstract_max_words': abstract_max_words,
                'abstract_structure': abstract_structure,
                'citation_style': citation_style,
                'supplementary_requirements': supp_reqs,
            },
            'required_statements': required_statements,
            'requirements': _build_custom_requirements(
                max_words=max_words if isinstance(max_words, int) else None,
                abstract_max_words=abstract_max_words if isinstance(abstract_max_words, int) else None,
                abstract_structure=abstract_structure,
                required_statements=[str(s) for s in required_statements],
                citation_style=citation_style,
                supplementary_requirements=[str(s) for s in supp_reqs],
            ),
        }

    def list_templates(self, *, project_id: str | None = None, include_builtins: bool = True) -> list[dict[str, Any]]:
        """List built-in reference templates plus ONLY custom templates for `project_id`."""
        items: list[dict[str, Any]] = []
        if include_builtins:
            items.extend(copy.deepcopy(tpl) for tpl in BUILTIN_TEMPLATES.values())

        pid = str(project_id or '').strip()
        with self._connect() as conn:
            if pid:
                rows = conn.execute(
                    """SELECT * FROM venue_custom_templates
                       WHERE project_id = ?
                       ORDER BY updated_at DESC, created_at DESC""",
                    (pid,),
                ).fetchall()
            else:
                # Never leak project-scoped custom templates into unscoped queries.
                rows = conn.execute(
                    """SELECT * FROM venue_custom_templates
                       WHERE project_id = ''
                       ORDER BY updated_at DESC, created_at DESC"""
                ).fetchall()
        items.extend(self._hydrate_custom_row(r) for r in rows)
        return items

    def get_template(self, template_id: str, *, project_id: str | None = None) -> dict[str, Any] | None:
        tid = str(template_id or '').strip()
        if not tid:
            return None
        if tid in BUILTIN_TEMPLATES:
            return copy.deepcopy(BUILTIN_TEMPLATES[tid])

        pid = str(project_id or '').strip()
        with self._connect() as conn:
            if pid:
                row = conn.execute(
                    'SELECT * FROM venue_custom_templates WHERE template_id = ? AND project_id = ?',
                    (tid, pid),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM venue_custom_templates WHERE template_id = ? AND project_id = ''",
                    (tid,),
                ).fetchone()
        return self._hydrate_custom_row(row) if row is not None else None

    def create_custom_template(
        self,
        *,
        name: str,
        project_id: str = '',
        venue_family: str = 'Custom Venue',
        description: str = '',
        source: str = '用户自定义投稿模板',
        version: str = '1.0',
        max_words: int | None = None,
        abstract_max_words: int | None = None,
        abstract_structure: str = 'unstructured_or_structured',
        required_statements: list[str] | str | None = None,
        citation_style: str = 'any_consistent',
        supplementary_requirements: list[str] | str | None = None,
    ) -> dict[str, Any]:
        clean_name = _normalize_text(name, field='模板名称', max_len=120, required=True)
        clean_pid = _normalize_text(project_id, field='项目编号', max_len=128)
        clean_family = _normalize_text(venue_family or 'Custom Venue', field='期刊/会议类别', max_len=80, required=True)
        clean_desc = _normalize_text(description, field='模板说明', max_len=600)
        clean_source = _normalize_text(source or '用户自定义投稿模板', field='模板来源', max_len=200, required=True)
        clean_ver = _normalize_text(version or '1.0', field='模板版本', max_len=32, required=True)
        clean_max_words = _normalize_optional_int(max_words, field='正文上限词数', min_val=100, max_val=200000)
        clean_abs_words = _normalize_optional_int(abstract_max_words, field='摘要上限词数', min_val=30, max_val=5000)
        clean_abs_struct = _normalize_text(abstract_structure or 'unstructured_or_structured', field='摘要结构', max_len=64)
        clean_cite = _normalize_text(citation_style or 'any_consistent', field='引文格式', max_len=64)
        clean_stmts = _normalize_str_list(required_statements, field='必含声明列表', max_items=20)
        clean_supp = _normalize_str_list(supplementary_requirements, field='补充材料要求', max_items=20)

        tid = 'tpl_custom_' + uuid4().hex[:12]
        now = _utc_now()
        constraints = {
            'max_words': clean_max_words,
            'abstract_max_words': clean_abs_words,
            'abstract_structure': clean_abs_struct,
            'citation_style': clean_cite,
            'supplementary_requirements': clean_supp,
        }
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO venue_custom_templates (
                    template_id, project_id, name, venue_family, description, source, version,
                    constraints_json, required_statements_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tid,
                    clean_pid,
                    clean_name,
                    clean_family,
                    clean_desc,
                    clean_source,
                    clean_ver,
                    json.dumps(constraints, ensure_ascii=False),
                    json.dumps(clean_stmts, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                'SELECT * FROM venue_custom_templates WHERE template_id = ?',
                (tid,),
            ).fetchone()
        assert row is not None
        return self._hydrate_custom_row(row)

    def update_custom_template(
        self,
        template_id: str,
        *,
        project_id: str = '',
        **fields: Any,
    ) -> dict[str, Any]:
        tid = _normalize_text(template_id, field='模板编号', max_len=128, required=True)
        if tid in BUILTIN_TEMPLATES:
            raise ValueError('内置参考模板为只读，请新建自定义模板。')
        clean_pid = _normalize_text(project_id, field='项目编号', max_len=128)
        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM venue_custom_templates WHERE template_id = ? AND project_id = ?',
                (tid, clean_pid),
            ).fetchone()
            if row is None:
                raise ValueError('找不到指定项目的自定义模板。')
            current = self._hydrate_custom_row(row)

            name = _normalize_text(fields.get('name', current['name']), field='模板名称', max_len=120, required=True)
            venue_family = _normalize_text(fields.get('venue_family', current['venue_family']), field='期刊/会议类别', max_len=80, required=True)
            description = _normalize_text(fields.get('description', current['description']), field='模板说明', max_len=600)
            source = _normalize_text(fields.get('source', current['source']), field='模板来源', max_len=200, required=True)
            version = _normalize_text(fields.get('version', current['version']), field='模板版本', max_len=32, required=True)

            cur_c = current['constraints']
            max_words = _normalize_optional_int(
                fields['max_words'] if 'max_words' in fields else cur_c.get('max_words'),
                field='正文上限词数',
                min_val=100,
                max_val=200000,
            )
            abstract_max_words = _normalize_optional_int(
                fields['abstract_max_words'] if 'abstract_max_words' in fields else cur_c.get('abstract_max_words'),
                field='摘要上限词数',
                min_val=30,
                max_val=5000,
            )
            abstract_structure = _normalize_text(
                fields.get('abstract_structure', cur_c.get('abstract_structure', 'unstructured_or_structured')),
                field='摘要结构',
                max_len=64,
            )
            citation_style = _normalize_text(
                fields.get('citation_style', cur_c.get('citation_style', 'any_consistent')),
                field='引文格式',
                max_len=64,
            )
            required_statements = _normalize_str_list(
                fields['required_statements'] if 'required_statements' in fields else current['required_statements'],
                field='必含声明列表',
                max_items=20,
            )
            supp_reqs = _normalize_str_list(
                fields['supplementary_requirements']
                if 'supplementary_requirements' in fields
                else cur_c.get('supplementary_requirements'),
                field='补充材料要求',
                max_items=20,
            )

            now = _utc_now()
            constraints = {
                'max_words': max_words,
                'abstract_max_words': abstract_max_words,
                'abstract_structure': abstract_structure,
                'citation_style': citation_style,
                'supplementary_requirements': supp_reqs,
            }
            conn.execute(
                """UPDATE venue_custom_templates
                   SET name = ?, venue_family = ?, description = ?, source = ?, version = ?,
                       constraints_json = ?, required_statements_json = ?, updated_at = ?
                   WHERE template_id = ? AND project_id = ?""",
                (
                    name,
                    venue_family,
                    description,
                    source,
                    version,
                    json.dumps(constraints, ensure_ascii=False),
                    json.dumps(required_statements, ensure_ascii=False),
                    now,
                    tid,
                    clean_pid,
                ),
            )
            updated = conn.execute(
                'SELECT * FROM venue_custom_templates WHERE template_id = ? AND project_id = ?',
                (tid, clean_pid),
            ).fetchone()
        assert updated is not None
        return self._hydrate_custom_row(updated)

    def delete_custom_template(self, template_id: str, *, project_id: str = '') -> bool:
        tid = str(template_id or '').strip()
        if not tid or tid in BUILTIN_TEMPLATES:
            return False
        clean_pid = str(project_id or '').strip()
        with self._connect() as conn:
            cur = conn.execute(
                'DELETE FROM venue_custom_templates WHERE template_id = ? AND project_id = ?',
                (tid, clean_pid),
            )
            return cur.rowcount > 0


# Convenience module-level CRUD helpers
def list_templates(*, project_id: str | None = None, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    return VenueTemplateStore(db_path).list_templates(project_id=project_id)


def get_template(
    template_id: str,
    *,
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    if template_id in BUILTIN_TEMPLATES:
        return copy.deepcopy(BUILTIN_TEMPLATES[template_id])
    return VenueTemplateStore(db_path).get_template(template_id, project_id=project_id)


def create_custom_template(*, db_path: Path | str | None = None, **kwargs: Any) -> dict[str, Any]:
    return VenueTemplateStore(db_path).create_custom_template(**kwargs)


def update_custom_template(
    template_id: str,
    *,
    project_id: str = '',
    db_path: Path | str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    return VenueTemplateStore(db_path).update_custom_template(template_id, project_id=project_id, **fields)


def delete_custom_template(
    template_id: str,
    *,
    project_id: str = '',
    db_path: Path | str | None = None,
) -> bool:
    return VenueTemplateStore(db_path).delete_custom_template(template_id, project_id=project_id)


def _normalize_adhoc_custom_template(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize an inline/ad-hoc custom template payload while enforcing `user_custom` authority."""
    name = _normalize_text(raw.get('name') or '临时自定义模板', field='模板名称', max_len=120, required=True)
    constraints = _as_dict(raw.get('constraints'))
    max_words = _normalize_optional_int(
        raw.get('max_words', constraints.get('max_words')),
        field='正文上限词数',
        min_val=100,
        max_val=200000,
    )
    abstract_max_words = _normalize_optional_int(
        raw.get('abstract_max_words', constraints.get('abstract_max_words')),
        field='摘要上限词数',
        min_val=30,
        max_val=5000,
    )
    abstract_structure = _normalize_text(
        raw.get('abstract_structure', constraints.get('abstract_structure', 'unstructured_or_structured')),
        field='摘要结构',
        max_len=64,
    )
    citation_style = _normalize_text(
        raw.get('citation_style', constraints.get('citation_style', 'any_consistent')),
        field='引文格式',
        max_len=64,
    )
    required_statements = _normalize_str_list(raw.get('required_statements'), field='必含声明列表', max_items=20)
    supp_reqs = _normalize_str_list(
        raw.get('supplementary_requirements', constraints.get('supplementary_requirements')),
        field='补充材料要求',
        max_items=20,
    )
    return {
        'id': str(raw.get('id') or 'tpl_custom_adhoc'),
        'name': name,
        'venue_family': _normalize_text(raw.get('venue_family') or 'Custom Venue', field='期刊/会议类别', max_len=80),
        'description': _normalize_text(raw.get('description') or '', field='模板说明', max_len=600),
        'source': _normalize_text(raw.get('source') or '用户自定义投稿模板', field='模板来源', max_len=200),
        'version': _normalize_text(raw.get('version') or '1.0', field='模板版本', max_len=32),
        'updated_at': str(raw.get('updated_at') or _utc_now()),
        'template_authority': 'user_custom',
        'authority_label': AUTHORITY_LABELS['user_custom'],
        'project_id': str(raw.get('project_id') or ''),
        'constraints': {
            'max_words': max_words,
            'abstract_max_words': abstract_max_words,
            'abstract_structure': abstract_structure,
            'citation_style': citation_style,
            'supplementary_requirements': supp_reqs,
        },
        'required_statements': required_statements,
        'requirements': _build_custom_requirements(
            max_words=max_words,
            abstract_max_words=abstract_max_words,
            abstract_structure=abstract_structure,
            required_statements=required_statements,
            citation_style=citation_style,
            supplementary_requirements=supp_reqs,
        ),
    }


# =============================================================================
# 3. Deterministic 5-State Venue Gap Analysis
# =============================================================================

def _extract_manuscript_metrics(
    document: dict[str, Any],
    paragraphs: list[dict[str, Any]],
    consistency: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Compute word counts, abstract paragraphs, and structural metrics deterministically."""
    para_sections = _as_dict(consistency.get('paragraph_sections'))
    abstract_paras: list[dict[str, Any]] = []

    # 1. Use consistency_network section tags when available
    for p in paragraphs:
        pid = str(p.get('id') or '')
        if para_sections.get(pid) == 'abstract' and not (p.get('table') or p.get('kind') == 'table'):
            text = str(p.get('text') or '').strip()
            if _RE_ABSTRACT_HEAD.fullmatch(text):
                continue
            abstract_paras.append(p)

    # 2. Fallback scan if consistency_network did not classify an abstract section
    if not abstract_paras:
        in_abstract = False
        for p in paragraphs[:12]:
            if p.get('table') or p.get('kind') == 'table':
                continue
            text = str(p.get('text') or '').strip()
            if not text:
                continue
            if _RE_ABSTRACT_INLINE.search(text):
                abstract_paras.append(p)
                break
            if len(text) <= 40 and _RE_ABSTRACT_HEAD.search(text):
                in_abstract = True
                continue
            if in_abstract:
                if len(text) <= 60 and _RE_NEXT_SECTION_HEAD.search(text):
                    break
                abstract_paras.append(p)
                if len(abstract_paras) >= 3:
                    break

    total_words = 0
    prose_words = 0
    for p in paragraphs:
        w = _count_words(str(p.get('text') or ''))
        total_words += w
        pid = str(p.get('id') or '')
        sec = para_sections.get(pid, '')
        is_ref_or_tbl = p.get('kind') in ('reference', 'table') or bool(p.get('table')) or sec == 'references'
        if not is_ref_or_tbl:
            prose_words += w

    abstract_words = sum(
        _count_words(_RE_ABSTRACT_INLINE.sub('', str(p.get('text') or '')))
        for p in abstract_paras
    )
    sections = _as_list(consistency.get('sections'))
    has_limitations_sec = any(
        isinstance(s, dict) and s.get('key') == 'limitations'
        for s in sections
    ) or any(
        len(str(p.get('text') or '').strip()) <= 80 and _RE_LIMITATIONS_HEAD.search(str(p.get('text') or '').strip())
        for p in paragraphs
    )

    metrics = {
        'paragraph_count': len(paragraphs),
        'section_count': len(sections),
        'table_count': int(_as_dict(consistency.get('summary')).get('table_count') or 0),
        'figure_count': int(_as_dict(consistency.get('summary')).get('figure_count') or 0),
        'reference_count': len([r for r in _as_list(document.get('references')) if isinstance(r, dict)]),
        'total_words': total_words,
        'prose_words': prose_words,
        'abstract_words': abstract_words,
        'has_abstract': bool(abstract_paras),
        'has_limitations_section': has_limitations_sec,
    }
    return metrics, abstract_paras


def _build_gap_item(
    template: dict[str, Any],
    req: dict[str, Any],
    *,
    status: str,
    summary: str,
    source_checks: list[str],
    locators: list[dict[str, Any]],
    action_hint: str,
    metrics: dict[str, Any] | None = None,
    severity_override: str | None = None,
) -> dict[str, Any]:
    assert status in VALID_GAP_STATUSES
    severity = severity_override or req['severity']
    assert severity in VALID_SEVERITIES
    cat = req['category']
    clean_locators = locators[:6]
    return {
        'requirement_id': req['requirement_id'],
        'category': cat,
        'category_label': CATEGORY_LABELS.get(cat, cat),
        'title': req['title'],
        'status': status,
        'status_label': GAP_STATUS_LABELS[status],
        'severity': severity,
        'severity_label': SEVERITY_LABELS[severity],
        'action_hint': action_hint,
        'basis': {
            'summary': summary,
            'source_checks': source_checks,
            'locators': clean_locators,
            'metrics': dict(metrics or {}),
        },
        'suggested_ticket_payload': {
            'title': f'[{template["name"]}] {req["title"]}',
            'category': CHECKLIST_CATEGORY_MAP.get(cat, 'general'),
            'severity': severity,
            'requirement_id': req['requirement_id'],
            'template_id': template['id'],
            'status': status,
            'description': f'{summary} 建议：{action_hint}',
            'locators': clean_locators,
        },
    }


def _evaluate_single_requirement(
    template: dict[str, Any],
    req: dict[str, Any],
    *,
    document: dict[str, Any],
    paragraphs: list[dict[str, Any]],
    readiness: dict[str, Any],
    dims_by_id: dict[str, dict[str, Any]],
    consistency: dict[str, Any],
    metrics: dict[str, Any],
    abstract_paras: list[dict[str, Any]],
) -> dict[str, Any]:
    ev = req['evaluator']
    params = _as_dict(req.get('params'))
    required = bool(req.get('required', True))

    if ev == 'open_findings_closure':
        dim = dims_by_id.get('open_findings_closure', {})
        fc = _as_dict(readiness.get('finding_counts'))
        confirmed = int(fc.get('confirmed') or 0)
        needs_ver = int(fc.get('needs_verification') or 0)
        resolved = int(fc.get('resolved') or 0)
        anchors = _as_list(dim.get('evidence_anchors'))
        if dim.get('status') == 'missing_declaration':
            return _build_gap_item(
                template, req,
                status='needs_verification',
                summary='尚未运行 Track A 确定性规则核查，无法确认是否存在阻断性数值或逻辑冲突。',
                source_checks=['submission_readiness:open_findings_closure'],
                locators=anchors,
                action_hint='先运行本机 Track A 证据预审并逐条核对工单。',
                metrics=fc,
            )
        if confirmed > 0:
            return _build_gap_item(
                template, req,
                status='unsatisfied',
                summary=f'尚有 {confirmed} 条已确认冲突未关闭（另有 {needs_ver} 条待核实、{resolved} 条已解决）。',
                source_checks=['submission_readiness:open_findings_closure'],
                locators=anchors,
                action_hint=str(dim.get('action_hint') or '修复已确认冲突并提交定向复审。'),
                metrics=fc,
            )
        if needs_ver > 0:
            return _build_gap_item(
                template, req,
                status='needs_verification',
                summary=f'已确认冲突已清零（0 条）；尚有 {needs_ver} 条待核实事项需作者结合原始记录确认（待核实不等于错误）。',
                source_checks=['submission_readiness:open_findings_closure'],
                locators=anchors,
                action_hint=str(dim.get('action_hint') or '结合原始实验记录或引文逐条核实。'),
                metrics=fc,
                severity_override='major',
            )
        return _build_gap_item(
            template, req,
            status='satisfied',
            summary=f'Track A 确定性工单已全部闭环（已确认 0 · 待核实 0 · 已解决 {resolved}）。',
            source_checks=['submission_readiness:open_findings_closure'],
            locators=anchors,
            action_hint='投稿前仍需人工通读终稿与补充材料。',
            metrics=fc,
        )

    if ev == 'table_prose_consistency':
        dim = dims_by_id.get('table_prose_consistency', {})
        st = dim.get('status')
        anchors = _as_list(dim.get('evidence_anchors'))
        detail = str(dim.get('detail') or '')
        if st == 'not_applicable':
            return _build_gap_item(
                template, req, status='not_applicable',
                summary=detail or '当前稿件未检出结构化表格，表格与正文一致核对不适用。',
                source_checks=['submission_readiness:table_prose_consistency'],
                locators=anchors, action_hint=str(dim.get('action_hint') or ''),
                metrics={'table_count': metrics['table_count']},
            )
        if st == 'attention':
            return _build_gap_item(
                template, req, status='unsatisfied',
                summary=detail,
                source_checks=['submission_readiness:table_prose_consistency', 'consistency_network:claim_matrix'],
                locators=anchors, action_hint=str(dim.get('action_hint') or '统一表格与正文数值后复审。'),
                metrics={'table_count': metrics['table_count']},
            )
        if st == 'missing_declaration':
            return _build_gap_item(
                template, req, status='needs_verification',
                summary=detail,
                source_checks=['submission_readiness:table_prose_consistency'],
                locators=anchors, action_hint=str(dim.get('action_hint') or '执行 Track A 数值核查。'),
                metrics={'table_count': metrics['table_count']},
            )
        return _build_gap_item(
            template, req, status='satisfied',
            summary=detail,
            source_checks=['submission_readiness:table_prose_consistency'],
            locators=anchors, action_hint=str(dim.get('action_hint') or ''),
            metrics={'table_count': metrics['table_count']},
        )

    if ev == 'sample_size_consistency':
        dim = dims_by_id.get('sample_size_consistency', {})
        st = dim.get('status')
        detail = str(dim.get('detail') or '')
        anchors = _as_list(dim.get('evidence_anchors'))
        if st == 'attention':
            is_confirmed = '已确认' in detail
            return _build_gap_item(
                template, req,
                status='unsatisfied' if is_confirmed else 'needs_verification',
                summary=detail,
                source_checks=['submission_readiness:sample_size_consistency'],
                locators=anchors, action_hint=str(dim.get('action_hint') or ''),
                severity_override=req['severity'] if is_confirmed else 'major',
            )
        if st == 'missing_declaration':
            return _build_gap_item(
                template, req, status='needs_verification',
                summary=detail,
                source_checks=['submission_readiness:sample_size_consistency'],
                locators=anchors, action_hint=str(dim.get('action_hint') or ''),
                severity_override='major',
            )
        return _build_gap_item(
            template, req, status='satisfied',
            summary=detail,
            source_checks=['submission_readiness:sample_size_consistency'],
            locators=anchors, action_hint=str(dim.get('action_hint') or ''),
        )

    if ev == 'statistical_recomputation':
        dim = dims_by_id.get('statistical_recomputation', {})
        st = dim.get('status')
        detail = str(dim.get('detail') or '')
        anchors = _as_list(dim.get('evidence_anchors'))
        if st == 'attention':
            is_confirmed = '统计复算或显著性方向冲突' in detail
            return _build_gap_item(
                template, req,
                status='unsatisfied' if is_confirmed else 'needs_verification',
                summary=detail,
                source_checks=['submission_readiness:statistical_recomputation'],
                locators=anchors, action_hint=str(dim.get('action_hint') or ''),
            )
        if st == 'missing_declaration':
            return _build_gap_item(
                template, req, status='needs_verification',
                summary=detail,
                source_checks=['submission_readiness:statistical_recomputation'],
                locators=anchors, action_hint=str(dim.get('action_hint') or ''),
                severity_override='minor' if req['severity'] == 'blocking' else req['severity'],
            )
        return _build_gap_item(
            template, req, status='satisfied',
            summary=detail,
            source_checks=['submission_readiness:statistical_recomputation'],
            locators=anchors, action_hint=str(dim.get('action_hint') or ''),
        )

    if ev == 'figure_table_crossrefs':
        dim = dims_by_id.get('figure_table_references', {})
        ft = _as_dict(consistency.get('figure_table_audit'))
        ft_sum = _as_dict(ft.get('summary'))
        dangling = int(ft_sum.get('dangling_count') or 0)
        unreferenced = int(ft_sum.get('unreferenced_count') or 0)
        ft_status = str(ft.get('status') or '')
        anchors = _as_list(dim.get('evidence_anchors'))
        if dim.get('status') == 'not_applicable' and ft_status == 'empty':
            return _build_gap_item(
                template, req, status='not_applicable',
                summary='稿件中未检出图表定义或编号引用，图表交叉引用核查不适用。',
                source_checks=['submission_readiness:figure_table_references', 'consistency_network:figure_table_audit'],
                locators=[], action_hint=str(dim.get('action_hint') or ''),
                metrics=ft_sum,
            )
        if dangling > 0 or ft_status == 'dangling_reference':
            return _build_gap_item(
                template, req, status='unsatisfied',
                summary=f'检出 {dangling} 处悬空图表编号引用（另有 {unreferenced} 项图表未被正文引用）。{dim.get("detail") or ""}',
                source_checks=['submission_readiness:figure_table_references', 'consistency_network:figure_table_audit'],
                locators=anchors, action_hint=str(dim.get('action_hint') or '核对悬空图表编号或补齐缺失图件。'),
                metrics=ft_sum,
            )
        if unreferenced > 0 or dim.get('status') == 'attention':
            return _build_gap_item(
                template, req, status='partially_satisfied',
                summary=f'已检出图表编号，但存在 {unreferenced} 项图表未被正文交叉引用。{dim.get("detail") or ""}',
                source_checks=['submission_readiness:figure_table_references', 'consistency_network:figure_table_audit'],
                locators=anchors, action_hint=str(dim.get('action_hint') or '为所有图表补充正文引用。'),
                metrics=ft_sum,
            )
        return _build_gap_item(
            template, req, status='satisfied',
            summary=str(dim.get('detail') or '全部图表定义均已在正文中被正确交叉引用。'),
            source_checks=['submission_readiness:figure_table_references', 'consistency_network:figure_table_audit'],
            locators=anchors, action_hint=str(dim.get('action_hint') or ''),
            metrics=ft_sum,
        )

    if ev == 'objective_conclusion':
        dim = dims_by_id.get('objective_conclusion_presence', {})
        st = dim.get('status')
        mapped = {'pass': 'satisfied', 'attention': 'partially_satisfied', 'missing_declaration': 'unsatisfied'}.get(st, 'needs_verification')
        return _build_gap_item(
            template, req, status=mapped,
            summary=str(dim.get('detail') or ''),
            source_checks=['submission_readiness:objective_conclusion_presence'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or ''),
        )

    if ev == 'reference_metadata':
        dim = dims_by_id.get('reference_metadata_completeness', {})
        st = dim.get('status')
        detail = str(dim.get('detail') or '')
        if st == 'pass':
            mapped = 'satisfied'
        elif st == 'attention':
            mapped = 'partially_satisfied'
        elif '检出引文标记' in detail or '参考文献章节' in detail:
            mapped = 'needs_verification'
        else:
            mapped = 'unsatisfied'
        return _build_gap_item(
            template, req, status=mapped,
            summary=detail,
            source_checks=['submission_readiness:reference_metadata_completeness'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or ''),
            metrics={'reference_count': metrics['reference_count']},
        )

    if ev == 'reproducibility_essentials':
        dim = dims_by_id.get('reproducibility_details', {})
        repro = _as_dict(consistency.get('reproducibility_profile'))
        detected = int(repro.get('detected_count') or 0)
        total = int(repro.get('total_facets') or 5)
        min_facets = int(params.get('min_facets') or 4)
        anchors = _as_list(dim.get('evidence_anchors'))
        if detected >= min_facets:
            mapped = 'satisfied'
        elif detected > 0:
            mapped = 'partially_satisfied'
        else:
            mapped = 'unsatisfied' if required else 'needs_verification'
        return _build_gap_item(
            template, req, status=mapped,
            summary=f'在当前稿件中检出 {detected}/{total} 项可复现核心要素（模板参考阈值 ≥ {min_facets} 项）。{dim.get("detail") or ""}',
            source_checks=['submission_readiness:reproducibility_details', 'consistency_network:reproducibility_profile'],
            locators=anchors,
            action_hint=str(dim.get('action_hint') or '补全数据集划分、评估指标、超参数/随机种子及算力硬件说明。'),
            metrics={'detected_facets': detected, 'total_facets': total, 'min_facets': min_facets},
        )

    if ev == 'data_code_availability':
        dim = dims_by_id.get('data_code_availability', {})
        st = dim.get('status')
        if st == 'pass':
            mapped = 'satisfied'
        elif st == 'attention':
            mapped = 'partially_satisfied'
        else:
            mapped = 'unsatisfied' if required else 'needs_verification'
        return _build_gap_item(
            template, req, status=mapped,
            summary=str(dim.get('detail') or ''),
            source_checks=['submission_readiness:data_code_availability'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or '补充 Data Availability 与 Code Availability 声明或仓库链接。'),
        )

    if ev == 'ethics_irb':
        dim = dims_by_id.get('ethics_irb_statement', {})
        st = dim.get('status')
        if st == 'pass':
            mapped = 'satisfied'
        elif st == 'attention':
            mapped = 'partially_satisfied'
        else:
            mapped = 'unsatisfied' if required else 'needs_verification'
        return _build_gap_item(
            template, req, status=mapped,
            summary=str(dim.get('detail') or '未在正文中检出伦理审查、IRB 或受试者/标注员合规声明（如研究不涉及人类/动物受试者可加注豁免说明）。'),
            source_checks=['submission_readiness:ethics_irb_statement'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or '补充 Ethics Statement / IRB 审批号或明确说明不适用理由。'),
        )

    if ev == 'conflict_of_interest':
        dim = dims_by_id.get('conflict_of_interest', {})
        st = dim.get('status')
        if st == 'pass':
            mapped = 'satisfied'
        elif st == 'attention':
            mapped = 'partially_satisfied'
        else:
            mapped = 'unsatisfied' if required else 'needs_verification'
        return _build_gap_item(
            template, req, status=mapped,
            summary=str(dim.get('detail') or ''),
            source_checks=['submission_readiness:conflict_of_interest'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or '补充 Competing Interests 与基金资助披露声明。'),
        )

    if ev == 'author_contributions':
        dim = dims_by_id.get('author_contributions', {})
        st = dim.get('status')
        if st == 'pass':
            mapped = 'satisfied'
        elif st == 'attention':
            mapped = 'partially_satisfied'
        else:
            mapped = 'unsatisfied' if required else 'needs_verification'
        return _build_gap_item(
            template, req, status=mapped,
            summary=str(dim.get('detail') or ''),
            source_checks=['submission_readiness:author_contributions'],
            locators=_as_list(dim.get('evidence_anchors')),
            action_hint=str(dim.get('action_hint') or '补充 Author Contributions / CRediT 贡献声明（双盲阶段可在 Cover Letter 提供）。'),
        )

    if ev == 'limitations_discussion':
        head_locs: list[dict[str, Any]] = []
        prose_locs: list[dict[str, Any]] = []
        for p in paragraphs:
            text = str(p.get('text') or '').strip()
            if not text or p.get('table') or p.get('kind') == 'table':
                continue
            if len(text) <= 90 and _RE_LIMITATIONS_HEAD.search(text):
                head_locs.append(_make_para_locator(p, label=f'局限性章节 §{p["id"]}'))
            elif _RE_LIMITATIONS_PROSE.search(text) and len(prose_locs) < 3:
                prose_locs.append(_make_para_locator(p, label=f'局限性表述 §{p["id"]}'))
        if head_locs or metrics['has_limitations_section']:
            return _build_gap_item(
                template, req, status='satisfied',
                summary='已检出独立的 Limitations / 局限性讨论章节。',
                source_checks=['consistency_network:sections', 'venue_templates:limitations_scan'],
                locators=head_locs or prose_locs,
                action_hint='投稿前确认局限性章节已覆盖主要方法边界、数据偏差与失败场景。',
            )
        if prose_locs:
            return _build_gap_item(
                template, req, status='partially_satisfied',
                summary=f'正文中有 {len(prose_locs)} 处提及局限性或不足，但未检出独立的 Limitations 章节标题。',
                source_checks=['consistency_network:sections', 'venue_templates:limitations_scan'],
                locators=prose_locs,
                action_hint='建议单列独立 Limitations 小节（尤其 ACL/ARR 通常要求明确标出 Limitations 章节）。',
            )
        return _build_gap_item(
            template, req, status='unsatisfied' if required else 'needs_verification',
            summary='未在当前稿件正文中检出明确的局限性（Limitations）讨论或独立章节。',
            source_checks=['consistency_network:sections', 'venue_templates:limitations_scan'],
            locators=[],
            action_hint='新增 Limitations 小节，客观说明方法假设、泛化范围、计算成本与潜在风险。',
        )

    if ev == 'abstract_length':
        limit = params.get('max_words')
        if not isinstance(limit, int) or limit <= 0:
            return _build_gap_item(
                template, req, status='not_applicable',
                summary='当前模板未设定摘要字数参考上限。',
                source_checks=['venue_templates:abstract_length'],
                locators=[], action_hint='',
            )
        if not abstract_paras:
            return _build_gap_item(
                template, req, status='needs_verification',
                summary=f'未自动分离出摘要段落，无法自动核算是否满足 ≤ {limit} 词参考上限。',
                source_checks=['venue_templates:abstract_length'],
                locators=[],
                action_hint=f'请人工确认摘要篇幅符合目标期刊参考要求（≤ {limit} 词）。',
                metrics={'abstract_words': 0, 'limit': limit},
            )
        wc = metrics['abstract_words']
        locs = [_make_para_locator(p, label=f'摘要 §{p["id"]}') for p in abstract_paras[:2]]
        if wc <= limit:
            return _build_gap_item(
                template, req, status='satisfied',
                summary=f'摘要估算篇幅约 {wc} 词/字，在参考上限（≤ {limit}）以内。',
                source_checks=['venue_templates:abstract_length'],
                locators=locs, action_hint='终稿定稿前再使用官方字数统计复核。',
                metrics={'abstract_words': wc, 'limit': limit},
            )
        if wc <= int(limit * 1.15):
            return _build_gap_item(
                template, req, status='partially_satisfied',
                summary=f'摘要估算篇幅约 {wc} 词/字，略高于参考上限 {limit}（超出 {wc - limit}）。',
                source_checks=['venue_templates:abstract_length'],
                locators=locs, action_hint=f'建议精简摘要约 {wc - limit} 词以留出投稿系统安全余量。',
                metrics={'abstract_words': wc, 'limit': limit},
            )
        return _build_gap_item(
            template, req, status='unsatisfied',
            summary=f'摘要估算篇幅约 {wc} 词/字，明显超过参考上限 {limit}（超出 {wc - limit}）。',
            source_checks=['venue_templates:abstract_length'],
            locators=locs, action_hint=f'请压缩摘要篇幅至 {limit} 词以内，保留核心研究问题、方法与量化结论。',
            metrics={'abstract_words': wc, 'limit': limit},
        )

    if ev == 'abstract_structure_check':
        if not abstract_paras:
            return _build_gap_item(
                template, req, status='needs_verification',
                summary='未自动定位到摘要段落，无法核对结构化摘要要素。',
                source_checks=['venue_templates:abstract_structure_check'],
                locators=[], action_hint='核对摘要是否按模板要求包含背景、方法、结果与结论要素。',
            )
        abs_text = ' '.join(str(p.get('text') or '') for p in abstract_paras)
        matched = [name for name, pat in _RE_STRUCTURED_ABSTRACT_CUES if pat.search(abs_text)]
        locs = [_make_para_locator(p, label=f'摘要 §{p["id"]}') for p in abstract_paras[:2]]
        if len(matched) >= 3:
            st = 'satisfied'
            msg = f'摘要已检出 {len(matched)}/4 项结构化要素线索（{", ".join(matched)}）。'
        elif matched:
            st = 'partially_satisfied'
            msg = f'摘要仅检出 {len(matched)}/4 项结构化要素线索（{", ".join(matched)}）。'
        else:
            st = 'unsatisfied'
            msg = '未在摘要中检出明确的结构化分段标签（Background/Methods/Results/Conclusion）。'
        return _build_gap_item(
            template, req, status=st,
            summary=msg,
            source_checks=['venue_templates:abstract_structure_check'],
            locators=locs,
            action_hint='按自定义模板的结构化摘要格式补充缺失要素标题。',
            metrics={'matched_elements': matched},
        )

    if ev == 'manuscript_word_limit':
        limit = params.get('max_words')
        if not isinstance(limit, int) or limit <= 0:
            return _build_gap_item(
                template, req, status='not_applicable',
                summary='当前模板未设定正文篇幅参考上限。',
                source_checks=['venue_templates:manuscript_word_limit'],
                locators=[], action_hint='',
            )
        pw = metrics['prose_words']
        tw = metrics['total_words']
        if pw <= limit:
            return _build_gap_item(
                template, req, status='satisfied',
                summary=f'正文估算约 {pw:,} 词/字（含表格与引文共约 {tw:,}），处于参考上限（≤ {limit:,}）以内。',
                source_checks=['venue_templates:manuscript_word_limit'],
                locators=[], action_hint='请结合期刊对图表等效字数或页数的具体细则做最终排版确认。',
                metrics={'prose_words': pw, 'total_words': tw, 'limit': limit},
            )
        if pw <= int(limit * 1.1):
            return _build_gap_item(
                template, req, status='partially_satisfied',
                summary=f'正文估算约 {pw:,} 词/字，略高于参考上限 {limit:,}（超出 {pw - limit:,}）。',
                source_checks=['venue_templates:manuscript_word_limit'],
                locators=[], action_hint='可将次要实现细节或消融表移至附录/补充材料，确保主文篇幅达标。',
                metrics={'prose_words': pw, 'total_words': tw, 'limit': limit},
            )
        return _build_gap_item(
            template, req, status='unsatisfied',
            summary=f'正文估算约 {pw:,} 词/字，超出参考上限 {limit:,}（超出 {pw - limit:,}）。',
            source_checks=['venue_templates:manuscript_word_limit'],
            locators=[], action_hint='请精简主文或拆分补充材料，并使用官方模板实测排版页数/词数。',
            metrics={'prose_words': pw, 'total_words': tw, 'limit': limit},
        )

    if ev == 'citation_style_check':
        style = str(params.get('style') or '').lower()
        num_hits: list[dict[str, Any]] = []
        ay_hits: list[dict[str, Any]] = []
        for p in paragraphs:
            if p.get('kind') in ('reference', 'table') or p.get('table'):
                continue
            text = str(p.get('text') or '')
            if _RE_NUMERIC_CITE.search(text) and len(num_hits) < 3:
                num_hits.append(_make_para_locator(p, label=f'数字引文 §{p["id"]}'))
            if _RE_AUTHOR_YEAR_CITE.search(text) and len(ay_hits) < 3:
                ay_hits.append(_make_para_locator(p, label=f'著者-年份引文 §{p["id"]}'))
        if not num_hits and not ay_hits:
            return _build_gap_item(
                template, req, status='needs_verification',
                summary='正文未检出典型正文内联引文标记（如 [1] 或 (Author, 2024)），请人工核对参考文献排版样式。',
                source_checks=['venue_templates:citation_style_check'],
                locators=[], action_hint=f'确认引文格式符合模板参考风格（{style}）。',
            )
        wants_numeric = any(tok in style for tok in ('numeric', 'ieee', 'vancouver', 'nature'))
        wants_ay = any(tok in style for tok in ('author', 'acl', 'apa', 'natbib', 'harvard'))
        if wants_numeric:
            if num_hits and not ay_hits:
                st, msg = 'satisfied', f'正文内联引文符合数字编号风格参考（已抽样 {len(num_hits)} 处）。'
            elif num_hits and ay_hits:
                st, msg = 'partially_satisfied', '正文同时出现数字编号与著者-年份两种引文风格，建议统一格式。'
            else:
                st, msg = 'partially_satisfied', '正文主要使用著者-年份引文，与数字编号参考风格存在差异（LaTeX 切换 bibstyle 后可统一）。'
        elif wants_ay:
            if ay_hits and not num_hits:
                st, msg = 'satisfied', f'正文内联引文符合著者-年份风格参考（已抽样 {len(ay_hits)} 处）。'
            elif ay_hits and num_hits:
                st, msg = 'partially_satisfied', '正文同时出现著者-年份与数字编号引文，建议统一为模板要求风格。'
            else:
                st, msg = 'partially_satisfied', '正文主要使用数字编号引文，与 Author-Year 参考风格存在差异。'
        else:
            st, msg = 'needs_verification', f'已检出正文引文，请人工核对是否符合自定义引文格式（{style}）。'
        return _build_gap_item(
            template, req, status=st,
            summary=msg,
            source_checks=['venue_templates:citation_style_check'],
            locators=(num_hits + ay_hits)[:4],
            action_hint=f'在最终编译/排版时使用目标期刊推荐的参考文献样式（{style}）。',
        )

    if ev == 'supplementary_checklist':
        supp_locs: list[dict[str, Any]] = []
        for p in paragraphs:
            text = str(p.get('text') or '')
            if _RE_SUPP_CUE.search(text) and len(supp_locs) < 3:
                supp_locs.append(_make_para_locator(p, label=f'补充材料线索 §{p["id"]}'))
        supp_items = _as_list(params.get('items')) or _as_list(_as_dict(template.get('constraints')).get('supplementary_requirements'))
        items_note = '；'.join(str(x) for x in supp_items[:3]) if supp_items else '补充材料与外部附件核验'
        if supp_locs:
            return _build_gap_item(
                template, req, status='partially_satisfied',
                summary=f'正文提及补充材料/附录线索（{len(supp_locs)} 处），仍需人工核验独立附件文件完整度（{items_note}）。',
                source_checks=['venue_templates:supplementary_checklist'],
                locators=supp_locs,
                action_hint='逐项核对随稿上传的附录、代码压缩包或 Reporting Summary PDF，确保匿名化与编号一致。',
            )
        return _build_gap_item(
            template, req, status='needs_verification',
            summary=f'未在主稿中检出补充材料或附录引用线索；请人工确认是否需要随稿提交附件（{items_note}）。',
            source_checks=['venue_templates:supplementary_checklist'],
            locators=[],
            action_hint='根据目标期刊/会议投稿系统要求准备并校验独立补充材料文件。',
        )

    if ev == 'custom_keyword_statement':
        kw = str(params.get('keyword') or '').strip()
        locs: list[dict[str, Any]] = []
        if kw:
            pat = re.compile(re.escape(kw), re.I)
            for p in paragraphs:
                if pat.search(str(p.get('text') or '')):
                    locs.append(_make_para_locator(p, label=f'命中「{kw}」§{p["id"]}'))
                    if len(locs) >= 3:
                        break
        if locs:
            return _build_gap_item(
                template, req, status='satisfied',
                summary=f'已在稿件中检出自定义必含声明关键词「{kw}」（共命中 {len(locs)} 处以上）。',
                source_checks=['venue_templates:custom_keyword_statement'],
                locators=locs,
                action_hint='核对该声明内容是否完整、准确。',
            )
        return _build_gap_item(
            template, req, status='unsatisfied',
            summary=f'未在当前稿件中检出自定义必含声明关键词「{kw}」。',
            source_checks=['venue_templates:custom_keyword_statement'],
            locators=[],
            action_hint=f'在稿件相应章节补充「{kw}」声明内容。',
        )

    return _build_gap_item(
        template, req, status='needs_verification',
        summary='该要求需由作者人工核验。',
        source_checks=['venue_templates:fallback'],
        locators=[], action_hint='请结合投稿指南人工逐项确认。',
    )


def evaluate_venue_gap_analysis(
    document: dict[str, Any],
    review: dict[str, Any] | None = None,
    *,
    template_id: str = 'generic_preprint_v1',
    custom_template: dict[str, Any] | None = None,
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate every template requirement into 5 explicit states.

    Zero LLM calls, zero external network calls, zero acceptance predictions.
    """
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('输入必须包含 manuscript 对象。')

    if custom_template is not None:
        if not isinstance(custom_template, dict):
            raise ValueError('custom_template 必须为字典对象。')
        template = _normalize_adhoc_custom_template(custom_template)
    else:
        resolved = get_template(template_id, project_id=project_id, db_path=db_path)
        if resolved is None:
            raise ValueError(f'找不到指定的投稿参考模板：{template_id}')
        template = resolved

    readiness = evaluate_submission_readiness(document, review=review)
    consistency = analyze_consistency_network(document, review=review)

    manuscript = _as_dict(document.get('manuscript'))
    paragraphs = [p for p in _as_list(manuscript.get('paragraphs')) if isinstance(p, dict) and p.get('id')]
    title = str(manuscript.get('title') or '').strip() or '未命名稿件'

    metrics, abstract_paras = _extract_manuscript_metrics(document, paragraphs, consistency)
    dims_by_id = {
        str(d.get('id')): d
        for d in _as_list(readiness.get('dimensions'))
        if isinstance(d, dict) and d.get('id')
    }

    gaps: list[dict[str, Any]] = []
    for req in _as_list(template.get('requirements')):
        if not isinstance(req, dict):
            continue
        gaps.append(
            _evaluate_single_requirement(
                template,
                req,
                document=document,
                paragraphs=paragraphs,
                readiness=readiness,
                dims_by_id=dims_by_id,
                consistency=consistency,
                metrics=metrics,
                abstract_paras=abstract_paras,
            )
        )

    # Sort deterministically: non-satisfied blocking gaps first, then major/minor/info
    gaps.sort(
        key=lambda g: (
            0 if g['status'] in ('unsatisfied', 'partially_satisfied', 'needs_verification') else 1,
            SEVERITY_RANK.get(g['severity'], 9),
            STATUS_RANK.get(g['status'], 9),
            g['requirement_id'],
        )
    )

    counts = {st: 0 for st in VALID_GAP_STATUSES}
    for g in gaps:
        counts[g['status']] = counts.get(g['status'], 0) + 1

    actionable = [g for g in gaps if g['status'] in ('unsatisfied', 'partially_satisfied', 'needs_verification')]
    summary = {
        'total_requirements': len(gaps),
        'satisfied_count': counts['satisfied'],
        'unsatisfied_count': counts['unsatisfied'],
        'partially_satisfied_count': counts['partially_satisfied'],
        'needs_verification_count': counts['needs_verification'],
        'not_applicable_count': counts['not_applicable'],
        'actionable_count': len(actionable),
        'blocking_gaps': sum(1 for g in actionable if g['severity'] == 'blocking'),
        'major_gaps': sum(1 for g in actionable if g['severity'] == 'major'),
        'minor_gaps': sum(1 for g in actionable if g['severity'] == 'minor'),
        'info_gaps': sum(1 for g in actionable if g['severity'] == 'info'),
    }

    template_meta = {
        'id': template['id'],
        'name': template['name'],
        'venue_family': template['venue_family'],
        'description': template.get('description', ''),
        'source': template['source'],
        'version': template['version'],
        'updated_at': template['updated_at'],
        'template_authority': template['template_authority'],
        'authority_label': template.get('authority_label', AUTHORITY_LABELS.get(template['template_authority'], '')),
        'project_id': template.get('project_id', ''),
        'constraints': copy.deepcopy(template.get('constraints', {})),
        'required_statements': list(template.get('required_statements', [])),
    }

    result: dict[str, Any] = {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'manuscript_title': title,
        'manuscript_metrics': metrics,
        'template': template_meta,
        'summary': summary,
        'gaps': gaps,
        'readiness_summary': readiness.get('summary', {}),
        'consistency_summary': consistency.get('summary', {}),
        'honesty_notice': HONESTY_NOTICE,
    }
    result['action_plan'] = generate_submission_action_plan(result)
    return result


# =============================================================================
# 4. Dependency-Ordered 4-Phase Executable Action Plan Generator
# =============================================================================

_PHASE_SPECS: tuple[tuple[str, int, str, str], ...] = (
    (
        'phase_1_blocking_facts',
        1,
        'Phase 1：阻断性数值与事实修复',
        '优先关闭 Track A 已确认数值冲突、样本量/划分不一致与统计复算问题，确保事实底座稳固。',
    ),
    (
        'phase_2_compliance_declarations',
        2,
        'Phase 2：缺失合规声明补齐',
        '按目标模板补齐伦理审查、数据/代码可用性、利益冲突、作者贡献与研究局限性等合规声明。',
    ),
    (
        'phase_3_figures_citations',
        3,
        'Phase 3：图表与引文核对',
        '修复图表悬空/未引用编号、核对参考文献 DOI/元数据及摘要/正文篇幅格式要求。',
    ),
    (
        'phase_4_repro_final_review',
        4,
        'Phase 4：复现信息完善与最终复核',
        '补全实验可复现细节与补充材料核验，并执行全量定向复审验证所有修复闭环。',
    ),
)

_EFFORT_ESTIMATE_MINUTES: dict[tuple[str, str], int] = {
    ('unsatisfied', 'blocking'): 45,
    ('unsatisfied', 'major'): 30,
    ('unsatisfied', 'minor'): 15,
    ('unsatisfied', 'info'): 10,
    ('partially_satisfied', 'blocking'): 30,
    ('partially_satisfied', 'major'): 20,
    ('partially_satisfied', 'minor'): 15,
    ('partially_satisfied', 'info'): 10,
    ('needs_verification', 'blocking'): 25,
    ('needs_verification', 'major'): 20,
    ('needs_verification', 'minor'): 15,
    ('needs_verification', 'info'): 10,
}

_PRIORITY_BY_SEVERITY = {
    'blocking': 'P0',
    'major': 'P1',
    'minor': 'P2',
    'info': 'P3',
}


def _assign_phase(gap: dict[str, Any]) -> str:
    req_id = str(gap.get('requirement_id') or '')
    cat = str(gap.get('category') or '')
    if cat in ('consistency', 'closure') or req_id in (
        'open_findings_closure',
        'table_prose_numeric_consistency',
        'sample_size_split_consistency',
        'statistical_recomputation',
    ):
        return 'phase_1_blocking_facts'
    if cat == 'compliance' or req_id in ('limitations_discussion', 'objective_conclusion'):
        return 'phase_2_compliance_declarations'
    if cat in ('citations', 'formatting') or req_id == 'figure_table_crossrefs':
        return 'phase_3_figures_citations'
    return 'phase_4_repro_final_review'


def _suggested_agent_goal_for_gap(gap: dict[str, Any], template_name: str) -> str:
    req_id = str(gap.get('requirement_id') or '')
    title = str(gap.get('title') or req_id)
    cat = str(gap.get('category') or '')
    if cat in ('consistency', 'closure'):
        return f'[{template_name}] 针对「{title}」执行统计复算、数值账本与跨段落一致性核查并定位修订锚点'
    if cat == 'citations' or req_id == 'figure_table_crossrefs':
        return f'[{template_name}] 针对「{title}」核查参考文献元数据与图表交叉引用一致性并生成修订建议'
    if cat == 'reproducibility':
        return f'[{template_name}] 针对「{title}」核查可复现要素缺口并生成投稿前 12 维体检与补充清单'
    return f'[{template_name}] 针对「{title}」执行投稿前合规声明核查并起草对应补充段落与回复说明'


def generate_submission_action_plan(gap_analysis: dict[str, Any]) -> dict[str, Any]:
    """Convert non-satisfied gaps into a dependency-ordered 4-phase executable action plan.

    Every effort estimate is explicitly labeled as an estimate (`effort_is_estimate: True`,
    `estimate_notice: '预估工作量（仅供参考，非实际耗时）'`).
    """
    if not isinstance(gap_analysis, dict) or not isinstance(gap_analysis.get('gaps'), list):
        raise ValueError('generate_submission_action_plan 需要有效的 gap_analysis 字典。')

    template = _as_dict(gap_analysis.get('template'))
    template_id = str(template.get('id') or 'generic_preprint_v1')
    template_name = str(template.get('name') or template_id)
    template_authority = str(template.get('template_authority') or 'reference_guide')
    manuscript_title = str(gap_analysis.get('manuscript_title') or '未命名稿件')

    actionable = [
        g for g in _as_list(gap_analysis.get('gaps'))
        if isinstance(g, dict) and g.get('status') in ('unsatisfied', 'partially_satisfied', 'needs_verification')
    ]

    buckets: dict[str, list[dict[str, Any]]] = {spec[0]: [] for spec in _PHASE_SPECS}
    for gap in actionable:
        buckets[_assign_phase(gap)].append(gap)

    for phase_gaps in buckets.values():
        phase_gaps.sort(
            key=lambda g: (
                SEVERITY_RANK.get(str(g.get('severity')), 9),
                STATUS_RANK.get(str(g.get('status')), 9),
                str(g.get('requirement_id') or ''),
            )
        )

    all_steps: list[dict[str, Any]] = []
    phase_outputs: list[dict[str, Any]] = []
    phase_step_ids: dict[str, list[str]] = {spec[0]: [] for spec in _PHASE_SPECS}
    blocking_p1_ids: list[str] = []
    step_counter = 0

    for phase_id, phase_num, phase_title, phase_desc in _PHASE_SPECS:
        steps_in_phase: list[dict[str, Any]] = []
        for gap in buckets[phase_id]:
            step_counter += 1
            step_id = f'act_{step_counter:02d}'
            sev = str(gap.get('severity') or 'minor')
            st = str(gap.get('status') or 'needs_verification')
            effort = _EFFORT_ESTIMATE_MINUTES.get((st, sev), 20)

            depends_on: list[str] = []
            if phase_id == 'phase_2_compliance_declarations':
                depends_on = list(blocking_p1_ids)
            elif phase_id == 'phase_3_figures_citations':
                depends_on = list(blocking_p1_ids)
            elif phase_id == 'phase_4_repro_final_review':
                depends_on = list(phase_step_ids['phase_1_blocking_facts']) + list(
                    phase_step_ids['phase_2_compliance_declarations'][:2]
                )

            basis = _as_dict(gap.get('basis'))
            step = {
                'step_id': step_id,
                'phase_id': phase_id,
                'phase_number': phase_num,
                'phase_title': phase_title,
                'title': f'处理：{gap.get("title") or gap.get("requirement_id")}',
                'priority': _PRIORITY_BY_SEVERITY.get(sev, 'P2'),
                'severity': sev,
                'severity_label': SEVERITY_LABELS.get(sev, sev),
                'status': st,
                'status_label': GAP_STATUS_LABELS.get(st, st),
                'depends_on': depends_on,
                'linked_requirement_id': str(gap.get('requirement_id') or ''),
                'estimated_effort_minutes': effort,
                'effort_is_estimate': True,
                'estimate_notice': ESTIMATE_NOTICE,
                'action_detail': f'{basis.get("summary") or ""} {gap.get("action_hint") or ""}'.strip(),
                'locators': _as_list(basis.get('locators'))[:4],
                'suggested_agent_goal': _suggested_agent_goal_for_gap(gap, template_name),
            }
            steps_in_phase.append(step)
            all_steps.append(step)
            phase_step_ids[phase_id].append(step_id)
            if phase_id == 'phase_1_blocking_facts' and sev == 'blocking':
                blocking_p1_ids.append(step_id)

        # Add final deterministic verification closure step to Phase 4 whenever earlier work exists
        if phase_id == 'phase_4_repro_final_review' and all_steps:
            step_counter += 1
            final_id = f'act_{step_counter:02d}'
            prior_deps = [s['step_id'] for s in all_steps]
            final_step = {
                'step_id': final_id,
                'phase_id': phase_id,
                'phase_number': phase_num,
                'phase_title': phase_title,
                'title': '最终定向复审与投稿前全量体检验收',
                'priority': 'P1',
                'severity': 'major',
                'severity_label': SEVERITY_LABELS['major'],
                'status': 'needs_verification',
                'status_label': GAP_STATUS_LABELS['needs_verification'],
                'depends_on': prior_deps,
                'linked_requirement_id': 'open_findings_closure',
                'estimated_effort_minutes': 15,
                'effort_is_estimate': True,
                'estimate_notice': ESTIMATE_NOTICE,
                'action_detail': '所有前置修复与声明补齐完成后，重新运行 Track A 确定性审查、12 维就绪检查与目标模板差距分析，确认阻断项清零。',
                'locators': [],
                'suggested_agent_goal': f'[{template_name}] 对《{manuscript_title}》执行投稿前 12 维全量体检、跨段落一致性影响分析与最终复审验收',
            }
            steps_in_phase.append(final_step)
            all_steps.append(final_step)
            phase_step_ids[phase_id].append(final_id)

        phase_minutes = sum(s['estimated_effort_minutes'] for s in steps_in_phase)
        phase_outputs.append({
            'phase_id': phase_id,
            'phase_number': phase_num,
            'title': phase_title,
            'description': phase_desc,
            'step_count': len(steps_in_phase),
            'estimated_minutes': phase_minutes,
            'effort_is_estimate': True,
            'estimate_notice': ESTIMATE_NOTICE,
            'steps': steps_in_phase,
        })

    total_minutes = sum(s['estimated_effort_minutes'] for s in all_steps)
    if all_steps:
        focus_titles = '、'.join(s['linked_requirement_id'] for s in all_steps[:4])
        combined_goal = (
            f'按照「{template_name}」投稿行动计划对《{manuscript_title}》执行统计复算、'
            f'12 维投稿体检、引文元数据与跨段落一致性核查（共 {len(all_steps)} 步，重点：{focus_titles}）'
        )
    else:
        combined_goal = f'对《{manuscript_title}》执行「{template_name}」投稿前最终确定性复核确认'

    return {
        'schema': ACTION_PLAN_SCHEMA,
        'template_id': template_id,
        'template_name': template_name,
        'template_authority': template_authority,
        'manuscript_title': manuscript_title,
        'effort_is_estimate': True,
        'estimate_notice': ESTIMATE_NOTICE,
        'total_steps': len(all_steps),
        'total_estimated_minutes': total_minutes,
        'phases': phase_outputs,
        'steps': all_steps,
        'combined_agent_goal': combined_goal,
        'honesty_notice': (
            f'{ESTIMATE_NOTICE}。行动计划依据本机确定性缺口自动生成，所有修改均须由作者本人审签确认，'
            '绝不自动关闭规则工单或替代人工终审。'
        ),
    }
