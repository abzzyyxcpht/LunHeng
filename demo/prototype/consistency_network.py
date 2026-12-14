# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V5 Scientific Consistency Network, Claim-Evidence Matrix & Revision Impact Map.

100% deterministic, offline, read-only analysis (0 LLM calls, 0 network calls):
  A. Structural Section Decomposition (`sections`)
  B. Figure & Table Cross-Reference Integrity (`figure_table_audit`)
  C. Claim-Evidence-Counterevidence Matrix (`claim_matrix`)
  D. Risk Propagation & Revision Impact Map (`impact_network`)
  E. Method Reproducibility Checklist (`reproducibility_profile`)

Strict epistemic honesty:
  - Deterministic rule facts (Track A findings, claim ledger typed mentions,
    exact regex/anchor matches) are explicitly separated from structural
    heuristic cues (section classification, heuristic claim extraction,
    reproducibility presence scan).
  - Every graph edge is backed by an explicit traceable record (finding anchor,
    shared paragraph, shared table reference, or exact deterministic ledger
    metric+split key). Zero invented connections.
  - Absence of a reproducibility cue is reported as
    "未检出描述（不直接判定为错误）", never as proof of omission or fault.
"""
from __future__ import annotations

import copy
import re
from collections import defaultdict
from typing import Any

from .claim_ledger import build_ledger
from .engine import digest, review as run_review, validate_input
from .insights import rule_paragraph_id

SCHEMA = 'lunheng.consistency-network.v1'

HONESTY_NOTICE = (
    '本模块在本地确定性运行（0 次模型调用，0 次联网请求）。'
    '【确定性事实（deterministic_fact）】仅来源于轨道 A 规则工单、主张账本精确解析与逐字锚点；'
    '【结构启发式线索（heuristic_extraction）】用于章节归类、非账本主张摘取与可复现性文本扫描，'
    '仅作作者自查定位辅助，不直接判定对错、不代表录用意见，也不自动关闭任何工单。'
)

REPRODUCIBILITY_ABSENT_LABEL = '未检出描述（不直接判定为错误）'
REPRODUCIBILITY_PRESENT_LABEL = '已检出描述'
REPRODUCIBILITY_BOUNDARY_NOTICE = (
    '可复现性清单基于双语词表与模式对当前载入段落执行本机确定性扫描；'
    '“未检出描述（不直接判定为错误）”仅表明当前文本未匹配常见表述，相关细节可能位于附录、'
    '图表、外部代码仓库或使用不同术语，不构成学术缺陷判定。'
)

CANONICAL_SECTIONS: tuple[tuple[str, str], ...] = (
    ('abstract', '摘要'),
    ('introduction', '引言与背景'),
    ('method', '方法与数据构建'),
    ('experiments', '实验设置'),
    ('results', '实验结果与分析'),
    ('discussion', '讨论与结论'),
    ('limitations', '局限性与伦理'),
    ('references', '参考文献'),
    ('appendix', '附录与补充材料'),
    ('body', '正文（未归类章节）'),
)
SECTION_LABELS: dict[str, str] = dict(CANONICAL_SECTIONS)
SECTION_ORDER: dict[str, int] = {key: idx for idx, (key, _) in enumerate(CANONICAL_SECTIONS)}

_SECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('abstract', re.compile(r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:abstract|摘要)\b', re.I)),
    ('limitations', re.compile(
        r'\b(?:limitations?|ethical\s+considerations?|ethics(?:\s+statement)?|broader\s+impacts?|'
        r'impact\s+statement|societal\s+impacts?|reproducibility(?:\s+statement)?)\b|'
        r'局限性?|伦理|道德考量|不足与展望',
        re.I,
    )),
    ('references', re.compile(
        r'\b(?:bibliographical\s+)?references?\b|\bbibliography\b|参考文献|引用文献',
        re.I,
    )),
    ('appendix', re.compile(
        r'\b(?:appendix|appendices|supplementary(?:\s+material)?|supplemental)\b|附录|补充材料',
        re.I,
    )),
    ('discussion', re.compile(
        r'\b(?:discussion|conclusions?|concluding\s+remarks?|summary|future\s+work|acknowledg(?:e)?ments?)\b|'
        r'讨论|结论|结语|总结|展望|致谢',
        re.I,
    )),
    ('results', re.compile(
        r'\b(?:results?|main\s+results?|findings?|error\s+analysis|ablation(?:\s+stud(?:y|ies))?|'
        r'qualitative\s+analysis|case\s+stud(?:y|ies)|analysis)\b|'
        r'实验结果|结果与分析|结果|误差分析|消融|分析',
        re.I,
    )),
    ('experiments', re.compile(
        r'\b(?:experiments?|experimental\s+setup|experimental\s+settings?|evaluation(?:\s+setup|\s+metrics)?|'
        r'training\s+details?|implementation\s+details?|baselines?|benchmarks?|setup|metrics?)\b|'
        r'实验设置|实验设计|实验|评测|评估|基线|训练细节|实现细节',
        re.I,
    )),
    ('method', re.compile(
        r'\b(?:methods?|methodology|approach|modeling|models?|architecture|framework|algorithm|formulation|'
        r'dataset|corpus|building|data\s+collection|task\s+setup|construction|design|problem\s+definition)\b|'
        r'方法|模型|架构|框架|数据集|语料|构建|算法|设计|问题定义',
        re.I,
    )),
    ('introduction', re.compile(
        r'\b(?:introduction|related\s+work|background|motivation|overview|preliminaries?)\b|'
        r'引言|绪论|背景|相关工作|研究动机',
        re.I,
    )),
)

_STANDALONE_HEADING_RE = re.compile(
    r'^(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+)?'
    r'(?:abstract|introduction|related\s+work|background|methods?|methodology|approach|modeling|'
    r'experiments?|experimental\s+setup|results?|discussion|conclusions?|limitations?|'
    r'ethical\s+considerations?|references?|bibliography|appendix|supplementary\s+material|'
    r'摘要|引言|绪论|相关工作|方法|模型|实验|实验设置|结果|实验结果|讨论|结论|局限性?|参考文献|附录)$',
    re.I,
)
_INLINE_ABSTRACT_RE = re.compile(r'^(?:abstract|摘要)\s*[:：]\s*', re.I)

# Figure & Table definition and cross-reference patterns
_TABLE_CAPTION_HEAD_RE = re.compile(
    r'^(?:表|Table|Tab\.)\s*([A-Za-z]?\d+(?:\.\d+)?)\s*(?:[:：.\u3000—–-]|\s|$)',
    re.I,
)
_TABLE_CAPTION_STRICT_RE = re.compile(
    r'^(?:表|Table|Tab\.)\s*([A-Za-z]?\d+(?:\.\d+)?)\s*(?:[:：.\u3000—–-])',
    re.I,
)
_FIG_CAPTION_HEAD_RE = re.compile(
    r'^(?:图|Figure|Fig\.)\s*([A-Za-z]?\d+(?:\.\d+)?)\s*(?:[:：.\u3000—–-]|\s|$)',
    re.I,
)
_FIG_CAPTION_STRICT_RE = re.compile(
    r'^(?:图|Figure|Fig\.)\s*([A-Za-z]?\d+(?:\.\d+)?)\s*(?:[:：.\u3000—–-])',
    re.I,
)
_PROSE_VERB_AFTER_LABEL_RE = re.compile(
    r'^\s*(?:shows?|presents?|reports?|lists?|summarizes?|compares?|illustrates?|depicts?|'
    r'demonstrates?|displays?|gives?|contains?|provides?|indicates?|reveals?|highlights?|'
    r'is|are|was|were|显示|给出|展示|列举|列出|汇总|比较|说明|呈现|反映)',
    re.I,
)
_LATEX_TABLE_LABEL_RE = re.compile(r'\\label\{(tab:[^}]+)\}', re.I)
_LATEX_FIG_LABEL_RE = re.compile(r'\\label\{(fig:[^}]+)\}', re.I)
_LATEX_REF_RE = re.compile(r'\\(?:auto|c|C)?ref\{((?:tab|fig):[^}]+)\}', re.I)

_REF_TOKEN = r'[A-Za-z]?\d+(?:\.\d+)?(?:\s*\([a-f]\)|[a-f])?'
_EN_TABLE_REF_RE = re.compile(
    rf'(?<![A-Za-z0-9_])(?:Tables?|Tabs?\.)\s*(?P<nums>{_REF_TOKEN}'
    rf'(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s*&\s*|\s*[–—-]\s*|\s+to\s+){_REF_TOKEN})*)',
    re.I,
)
_EN_FIG_REF_RE = re.compile(
    rf'(?<![A-Za-z0-9_])(?:Figures?|Figs?\.?)\s*(?P<nums>{_REF_TOKEN}'
    rf'(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s*&\s*|\s*[–—-]\s*|\s+to\s+){_REF_TOKEN})*)',
    re.I,
)
_CN_TABLE_REF_RE = re.compile(
    r'(?<![A-Za-z0-9_])表\s*(?P<nums>[A-Za-z]?\d+(?:\.\d+)?'
    r'(?:\s*(?:[、,，]\s*|\s*(?:和|与|及|至|到|[–—-])\s*)(?:表\s*)?[A-Za-z]?\d+(?:\.\d+)?)*)'
)
_CN_FIG_REF_RE = re.compile(
    r'(?<![A-Za-z0-9_])图\s*(?P<nums>[A-Za-z]?\d+(?:\.\d+)?'
    r'(?:\s*(?:[、,，]\s*|\s*(?:和|与|及|至|到|[–—-])\s*)(?:图\s*)?[A-Za-z]?\d+(?:\.\d+)?)*)'
)
_RANGE_PAIR_RE = re.compile(r'^(\d+)\s*(?:[–—-]|to|至|到)\s*(\d+)$', re.I)
_SINGLE_NUM_RE = re.compile(r'^([A-Za-z]?\d+(?:\.\d+)?)(?:\s*\([a-f]\)|[a-f])?$', re.I)

# Heuristic claim extraction patterns
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[。！？!?])\s*|(?<=[.])\s+(?=[A-Z0-9\u4e00-\u9fff])|\n+')
_QUANT_NUM_RE = re.compile(r'\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|％|[KMB]\b)?')
_QUANT_CUE_RE = re.compile(
    r'\b(?:accuracy|acc|f1|answer-f1|evidence-f1|bleu|rouge|sari|bertscore|precision|recall|auc|auroc|'
    r'error\s+rate|perplexity|exact[- ]?match|outperforms?|achieves?|reaches?|obtains?|improves?|'
    r'contains?|consists?|encompasses?|dataset|corpus|questions?|papers?|articles?|pairs?|samples?|'
    r'examples?|sentences?|test\s+set|train(?:ing)?\s+set|validation\s+set)\b|'
    r'准确率|正确率|召回率|精确率|错误率|提升|达到|超越|包含|样本|记录|数据集|训练集|测试集|验证集',
    re.I,
)
_SCOPE_CUE_RE = re.compile(
    r'\b(?:all\s+sources?|universally|generaliz(?:e|es|ing|ation)|state-of-the-art|sota|'
    r'largest\s+(?:corpus|dataset)|outperforms?\s+all|across\s+all|in\s+all\s+cases|'
    r'only\s+evaluated\s+on|due\s+to\s+(?:hardware|material)\s+limitations?)\b|'
    r'普遍适用|所有来源|全面超越|普遍有效|泛化|外推|局限',
    re.I,
)
_METHOD_CUE_RE = re.compile(
    r'\b(?:we\s+(?:split|divide|divided|train|trained|evaluate|evaluated|use|used|propose|present|introduce)|'
    r'disjoint|non-overlapping|mutually\s+exclusive|each\s+paper\s+appears\s+in\s+only\s+one|'
    r'hyperparameter\s+search|learning\s+rate|batch\s+size)\b|'
    r'互不重叠|独立测试集|划分为|作为训练集|作为独立测试集|实验设置|随机种子',
    re.I,
)

# 8 Method Reproducibility Facets
REPRODUCIBILITY_FACETS: tuple[dict[str, Any], ...] = (
    {
        'key': 'dataset_named',
        'label': '数据集名称与来源',
        'pattern': re.compile(
            r'\b(?:dataset|corpus|benchmark|cifar-?10|cifar-?100|imagenet|mnist|squad|qasper|casimir|'
            r's2orc|glue|wikiqa|newsqa|msmarco|natural\s+questions|pubmedqa|openreview|mimic|arxiv)\b|'
            r'数据集|语料库|基准数据|公开数据',
            re.I,
        ),
    },
    {
        'key': 'data_split_stated',
        'label': '训练 / 验证 / 测试划分',
        'pattern': re.compile(
            r'\b(?:data\s+splits?|corpus\s+split|train(?:ing)?\s*(?:,|/|and)\s*(?:val(?:idation)?|dev(?:elopment)?|test)|'
            r'validation\s+and\s+test|held[- ]?out|cross[- ]?validation|k-?fold|'
            r'\d+%\s*(?:for\s+)?(?:training|validation|testing|test\s+split)|'
            r'test\s+split|train(?:ing)?\s+set|test\s+set|validation\s+set|dev\s+set)\b|'
            r'训练集|验证集|测试集|数据划分|留出|交叉验证',
            re.I,
        ),
    },
    {
        'key': 'evaluation_metrics',
        'label': '评估指标定义',
        'pattern': re.compile(
            r'\b(?:evaluation\s+metrics?|accuracy|f1(?:[- ]?score)?|answer-?f1|evidence-?f1|exact[- ]?match|'
            r'precision|recall|auroc|roc[- ]?auc|bleu|rouge(?:-[12l])?|sari|bertscore|perplexity|'
            r'miou|dice|rmse|mae|micro-?accuracy)\b|'
            r'评估指标|评价指标|准确率|正确率|精确率|召回率|错误率',
            re.I,
        ),
    },
    {
        'key': 'baselines_compared',
        'label': '基线方法对比',
        'pattern': re.compile(
            r'\b(?:baselines?|heuristic\s+baselines?|compared\s+(?:with|to|against)|competing\s+methods?|'
            r'baseline\s+models?|lower[- ]?bound\s+human|prior\s+methods?|all\s+baselines)\b|'
            r'基线方法|基线模型|对比方法|对比实验|现有方法',
            re.I,
        ),
    },
    {
        'key': 'hyperparameters_or_seed',
        'label': '超参数或随机种子',
        'pattern': re.compile(
            r'\b(?:hyperparameters?|learning\s+rate|batch\s+size|epochs?|optimizer|adamw?|sgd|warmup|'
            r'weight\s+decay|dropout|random\s+seed|seed\s*[=:]?\s*\d+|gradient\s+checkpointing|'
            r'beam\s+size|temperature)\b|'
            r'超参数|学习率|批大小|训练轮数|优化器|随机种子',
            re.I,
        ),
    },
    {
        'key': 'compute_environment',
        'label': '算力硬件与运行环境',
        'pattern': re.compile(
            r'\b(?:gpus?|tpus?|cpus?|rtx\s*\d+|a100|h100|v100|t4|nvidia|cuda|pytorch|tensorflow|jax|'
            r'minutes?\s+per\s+epoch|hours?\s+per\s+epoch|hardware\s+limitations?|material\s+limitations?|'
            r'compute\s+budget|vram|memory\s+consumption)\b|'
            r'显卡|算力|硬件环境|运行环境|训练耗时|计算资源',
            re.I,
        ),
    },
    {
        'key': 'statistical_uncertainty',
        'label': '统计显著性与不确定性',
        'pattern': re.compile(
            r'±|\+/-|\b(?:std\.?|standard\s+deviation|variance|confidence\s+interval|p-?value|'
            r'p\s*[<≤=]\s*0?\.\d+|t-?test|wilcoxon|bootstrap|significance\s+test|error\s+bars?|'
            r'inter-?annotator\s+agreement|measures?\s+of\s+agreement|agreement\s+between\s+annotators|'
            r'krippendorff|cohen.?s?\s+kappa|fleiss)\b|'
            r'标准差|方差|置信区间|显著性检验|误差棒|标注一致性',
            re.I,
        ),
    },
    {
        'key': 'code_or_data_availability',
        'label': '代码或数据可获取性',
        'pattern': re.compile(
            r'https?://(?:github\.com|gitlab\.com|huggingface\.co|zenodo\.org|osf\.io|figshare\.com|'
            r'allenai\.org|drive\.google\.com)|'
            r'\b(?:baseline\s+code|code\s+(?:is|will\s+be)\s+(?:available|released)|freely\s+available|'
            r'open[- ]?source|publicly\s+available|open-?access|github|huggingface)\b|'
            r'代码开源|公开获取|开源代码|仓库地址|公开可用',
            re.I,
        ),
    },
)


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _paragraphs(document: dict) -> list[dict]:
    manuscript = document.get('manuscript') if isinstance(document, dict) else {}
    if not isinstance(manuscript, dict):
        return []
    return [p for p in _as_list(manuscript.get('paragraphs')) if isinstance(p, dict) and isinstance(p.get('id'), str)]


def _truncate(text: str, limit: int = 240) -> str:
    cleaned = re.sub(r'\s+', ' ', str(text or '')).strip()
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1].rstrip() + '…'


def _extract_source_locator(paragraph: dict) -> dict[str, Any]:
    """Extract normalized verbatim source path / line range / page metadata."""
    pid = str(paragraph.get('id') or '')
    source_path = ''
    line_start: int | None = None
    line_end: int | None = None
    page = paragraph.get('page') if isinstance(paragraph.get('page'), int) else None

    locator = paragraph.get('locator') if isinstance(paragraph.get('locator'), dict) else {}
    if isinstance(locator.get('source_path'), str) and locator['source_path'].strip():
        source_path = locator['source_path'].strip()
        if isinstance(locator.get('line_start'), int):
            line_start = locator['line_start']
        if isinstance(locator.get('line_end'), int):
            line_end = locator['line_end']
        if page is None and isinstance(locator.get('page'), int):
            page = locator['page']

    if not source_path:
        if isinstance(paragraph.get('source_path'), str) and paragraph['source_path'].strip():
            source_path = paragraph['source_path'].strip()
        ranges = [r for r in _as_list(paragraph.get('source_ranges')) if isinstance(r, dict)]
        if ranges:
            first = ranges[0]
            if not source_path and isinstance(first.get('source_path'), str):
                source_path = first['source_path'].strip()
            if line_start is None and isinstance(first.get('line_start'), int):
                line_start = first['line_start']
            if line_end is None and isinstance(first.get('line_end'), int):
                line_end = first['line_end']

    if not source_path and isinstance(paragraph.get('table'), dict):
        for row in _as_list(paragraph['table'].get('source_cells')):
            for cell in _as_list(row):
                if isinstance(cell, dict) and isinstance(cell.get('source_path'), str) and cell['source_path'].strip():
                    source_path = cell['source_path'].strip()
                    if line_start is None and isinstance(cell.get('line_start'), int):
                        line_start = cell['line_start']
                    if line_end is None and isinstance(cell.get('line_end'), int):
                        line_end = cell['line_end']
                    break
            if source_path:
                break

    if source_path:
        if line_start is not None:
            if line_end is not None and line_end != line_start:
                label = f'{source_path}:{line_start}-{line_end}'
            else:
                label = f'{source_path}:{line_start}'
        else:
            label = source_path
    elif page is not None:
        label = f'第 {page} 页 · {pid}'
    else:
        label = pid

    return {
        'paragraph_id': pid,
        'source_path': source_path,
        'line_start': line_start,
        'line_end': line_end,
        'page': page,
        'label': label,
    }


def _classify_heading(text: str) -> str | None:
    cleaned = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not cleaned:
        return None
    for sec_id, pattern in _SECTION_RULES:
        if pattern.search(cleaned):
            return sec_id
    return None


def _is_standalone_heading(paragraph: dict) -> bool:
    if paragraph.get('kind') == 'heading':
        return True
    if paragraph.get('kind') in ('table', 'caption', 'reference', 'code'):
        return False
    text = str(paragraph.get('text') or '').strip()
    if not text or '\n' in text or len(text) > 72:
        return False
    return bool(_STANDALONE_HEADING_RE.match(text))


# ---------------------------------------------------------------------------
# Module A: Structural Section Decomposition
# ---------------------------------------------------------------------------
def _decompose_sections(
    paragraphs: list[dict],
    findings: list[dict],
    locators: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    paragraph_sections: dict[str, str] = {}
    section_buckets: dict[str, dict[str, Any]] = {}

    def ensure_bucket(sec_id: str, method: str) -> dict[str, Any]:
        if sec_id not in section_buckets:
            section_buckets[sec_id] = {
                'id': sec_id,
                'label': SECTION_LABELS.get(sec_id, sec_id),
                'headings': [],
                'paragraph_ids': [],
                'prose_count': 0,
                'table_ids': [],
                'caption_ids': [],
                'source_paths': [],
                'line_spans': [],
                'finding_ids': [],
                'finding_count': 0,
                'confirmed_count': 0,
                'unverified_count': 0,
                'high_severity_count': 0,
                'classification_method': method,
            }
        return section_buckets[sec_id]

    current_section = 'body'
    current_method = 'fallback_body'

    for para in paragraphs:
        pid = para['id']
        kind = para.get('kind')
        text = str(para.get('text') or '').strip()

        if _is_standalone_heading(para):
            matched = _classify_heading(text)
            level = para.get('level') if isinstance(para.get('level'), int) else 1
            if matched is not None:
                current_section = matched
                current_method = 'heading_rule'
            elif level <= 1:
                current_section = 'body'
                current_method = 'fallback_body'
            # Sub-headings (level >= 2) without explicit canonical keyword inherit parent section.
            sec_id = current_section
            bucket = ensure_bucket(sec_id, current_method)
            if text and text not in bucket['headings']:
                bucket['headings'].append(text)
        else:
            if current_section == 'body' and _INLINE_ABSTRACT_RE.match(text):
                sec_id = 'abstract'
                method = 'heading_rule'
            else:
                sec_id = current_section
                method = current_method
            bucket = ensure_bucket(sec_id, method)

        paragraph_sections[pid] = sec_id
        bucket['paragraph_ids'].append(pid)
        if kind == 'table':
            bucket['table_ids'].append(pid)
        elif kind == 'caption':
            bucket['caption_ids'].append(pid)
        elif kind != 'heading':
            bucket['prose_count'] += 1

        loc = locators[pid]
        sp = loc['source_path']
        if sp and sp not in bucket['source_paths']:
            bucket['source_paths'].append(sp)
        if sp and loc['line_start'] is not None:
            bucket['line_spans'].append({
                'paragraph_id': pid,
                'source_path': sp,
                'line_start': loc['line_start'],
                'line_end': loc['line_end'] if loc['line_end'] is not None else loc['line_start'],
            })

    # Attach finding counts per section strictly from verified paragraph anchors
    for finding in findings:
        fid = str(finding.get('id') or '')
        if not fid:
            continue
        touched_sections: set[str] = set()
        for anchor in _as_list(finding.get('anchors')):
            if not isinstance(anchor, dict):
                continue
            ref_pid = rule_paragraph_id(anchor)
            if ref_pid and ref_pid in paragraph_sections:
                touched_sections.add(paragraph_sections[ref_pid])
        for sec_id in touched_sections:
            bucket = section_buckets[sec_id]
            if fid not in bucket['finding_ids']:
                bucket['finding_ids'].append(fid)
                bucket['finding_count'] += 1
                if finding.get('status') == 'confirmed':
                    bucket['confirmed_count'] += 1
                elif finding.get('status') == 'unverified':
                    bucket['unverified_count'] += 1
                if finding.get('severity') == 'high' and finding.get('status') not in ('resolved', 'clear'):
                    bucket['high_severity_count'] += 1

    # Compress per-section line spans to contiguous file ranges for clean output
    ordered_sections = sorted(section_buckets.values(), key=lambda s: SECTION_ORDER.get(s['id'], 99))
    for sec in ordered_sections:
        by_file: dict[str, tuple[int, int]] = {}
        for span in sec['line_spans']:
            sp = span['source_path']
            s_line, e_line = span['line_start'], span['line_end']
            if sp not in by_file:
                by_file[sp] = (s_line, e_line)
            else:
                prev_s, prev_e = by_file[sp]
                by_file[sp] = (min(prev_s, s_line), max(prev_e, e_line))
        sec['line_spans'] = [
            {'source_path': sp, 'line_start': bounds[0], 'line_end': bounds[1]}
            for sp, bounds in by_file.items()
        ]

    return ordered_sections, paragraph_sections


# ---------------------------------------------------------------------------
# Module B: Figure & Table Cross-Reference Integrity
# ---------------------------------------------------------------------------
def _normalize_ref_num(token: str) -> str:
    cleaned = token.strip()
    m = _SINGLE_NUM_RE.match(cleaned)
    if not m:
        return ''
    return m.group(1).upper()


def _expand_num_list(raw_nums: str) -> list[str]:
    """Expand '1, 2, and 3', '1-3', '1 和表 2', '1、2' into normalized number strings."""
    cleaned = re.sub(r'(?:表|图)\s*', '', raw_nums)
    parts = re.split(r'\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s*&\s*|[、,，]\s*|\s*(?:和|与|及)\s*)\s*', cleaned, flags=re.I)
    result: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        rm = _RANGE_PAIR_RE.match(part)
        if rm:
            start_i, end_i = int(rm.group(1)), int(rm.group(2))
            if start_i <= end_i and (end_i - start_i) <= 20:
                result.extend(str(n) for n in range(start_i, end_i + 1))
                continue
        norm = _normalize_ref_num(part)
        if norm:
            result.append(norm)
    return result


def _audit_figure_table_refs(
    paragraphs: list[dict],
    paragraph_sections: dict[str, str],
    locators: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    defined_tables: list[dict[str, Any]] = []
    defined_figures: list[dict[str, Any]] = []
    defined_table_by_id: dict[str, dict[str, Any]] = {}
    defined_figure_by_id: dict[str, dict[str, Any]] = {}
    label_to_canonical: dict[str, str] = {}
    para_defined_ids: dict[str, set[str]] = defaultdict(set)

    # Pass 1: Detect all defined tables and figures
    fallback_table_idx = 0
    for para in paragraphs:
        pid = para['id']
        kind = para.get('kind')
        text = str(para.get('text') or '')
        stripped = text.strip()
        loc = locators[pid]
        sec = paragraph_sections.get(pid, 'body')
        locator_excerpt = str((para.get('locator') or {}).get('source_excerpt') or '')
        combined_raw = text + '\n' + locator_excerpt

        # 1a. Tables
        if kind == 'table':
            table_meta = para.get('table') if isinstance(para.get('table'), dict) else {}
            num = str(table_meta.get('number') or '').strip()
            if not num:
                hm = _TABLE_CAPTION_HEAD_RE.match(stripped)
                if hm:
                    num = hm.group(1)
            if not num:
                fallback_table_idx += 1
                num = str(fallback_table_idx)
            num_norm = num.upper()
            canon_id = f'Table {num_norm}'
            caption = str(table_meta.get('caption') or stripped.splitlines()[0] if stripped else '').strip()
            label = str(table_meta.get('label') or '').strip()
            if not label:
                lm = _LATEX_TABLE_LABEL_RE.search(combined_raw)
                if lm:
                    label = lm.group(1).strip()
            if canon_id not in defined_table_by_id:
                entry = {
                    'id': canon_id,
                    'kind': 'table',
                    'number': num_norm,
                    'paragraph_id': pid,
                    'section': sec,
                    'section_label': SECTION_LABELS.get(sec, sec),
                    'caption': _truncate(caption, 200),
                    'label': label,
                    'source_locator': loc,
                    'referenced': False,
                    'referenced_by_paragraph_ids': [],
                }
                defined_tables.append(entry)
                defined_table_by_id[canon_id] = entry
                para_defined_ids[pid].add(canon_id)
                if label:
                    label_to_canonical[label.lower()] = canon_id
            continue

        # 1b. Table captions outside kind=='table' (e.g., PDF/Markdown/raw LaTeX)
        tab_match = (
            _TABLE_CAPTION_HEAD_RE.match(stripped)
            if kind == 'caption'
            else _TABLE_CAPTION_STRICT_RE.match(stripped)
        )
        tab_label_match = _LATEX_TABLE_LABEL_RE.search(combined_raw)
        if tab_match:
            after = stripped[tab_match.end():]
            if kind == 'caption' or not _PROSE_VERB_AFTER_LABEL_RE.match(after):
                num_norm = tab_match.group(1).upper()
                canon_id = f'Table {num_norm}'
                label = tab_label_match.group(1).strip() if tab_label_match else ''
                if canon_id not in defined_table_by_id:
                    entry = {
                        'id': canon_id,
                        'kind': 'table',
                        'number': num_norm,
                        'paragraph_id': pid,
                        'section': sec,
                        'section_label': SECTION_LABELS.get(sec, sec),
                        'caption': _truncate(stripped, 200),
                        'label': label,
                        'source_locator': loc,
                        'referenced': False,
                        'referenced_by_paragraph_ids': [],
                    }
                    defined_tables.append(entry)
                    defined_table_by_id[canon_id] = entry
                    para_defined_ids[pid].add(canon_id)
                    if label:
                        label_to_canonical[label.lower()] = canon_id
        elif tab_label_match:
            label = tab_label_match.group(1).strip()
            fallback_table_idx += 1
            canon_id = f'Table {label}'
            if canon_id not in defined_table_by_id:
                entry = {
                    'id': canon_id,
                    'kind': 'table',
                    'number': label,
                    'paragraph_id': pid,
                    'section': sec,
                    'section_label': SECTION_LABELS.get(sec, sec),
                    'caption': _truncate(stripped, 200),
                    'label': label,
                    'source_locator': loc,
                    'referenced': False,
                    'referenced_by_paragraph_ids': [],
                }
                defined_tables.append(entry)
                defined_table_by_id[canon_id] = entry
                para_defined_ids[pid].add(canon_id)
                label_to_canonical[label.lower()] = canon_id

        # 1c. Figures (kind=='caption' or strict caption line or \label{fig:...})
        fig_match = (
            _FIG_CAPTION_HEAD_RE.match(stripped)
            if kind == 'caption'
            else _FIG_CAPTION_STRICT_RE.match(stripped)
        )
        fig_label_match = _LATEX_FIG_LABEL_RE.search(combined_raw)
        if fig_match:
            after = stripped[fig_match.end():]
            if kind == 'caption' or not _PROSE_VERB_AFTER_LABEL_RE.match(after):
                num_norm = fig_match.group(1).upper()
                canon_id = f'Figure {num_norm}'
                label = fig_label_match.group(1).strip() if fig_label_match else ''
                if canon_id not in defined_figure_by_id:
                    entry = {
                        'id': canon_id,
                        'kind': 'figure',
                        'number': num_norm,
                        'paragraph_id': pid,
                        'section': sec,
                        'section_label': SECTION_LABELS.get(sec, sec),
                        'caption': _truncate(stripped, 200),
                        'label': label,
                        'source_locator': loc,
                        'referenced': False,
                        'referenced_by_paragraph_ids': [],
                    }
                    defined_figures.append(entry)
                    defined_figure_by_id[canon_id] = entry
                    para_defined_ids[pid].add(canon_id)
                    if label:
                        label_to_canonical[label.lower()] = canon_id
        elif fig_label_match:
            label = fig_label_match.group(1).strip()
            canon_id = f'Figure {label}'
            if canon_id not in defined_figure_by_id:
                entry = {
                    'id': canon_id,
                    'kind': 'figure',
                    'number': label,
                    'paragraph_id': pid,
                    'section': sec,
                    'section_label': SECTION_LABELS.get(sec, sec),
                    'caption': _truncate(stripped, 200),
                    'label': label,
                    'source_locator': loc,
                    'referenced': False,
                    'referenced_by_paragraph_ids': [],
                }
                defined_figures.append(entry)
                defined_figure_by_id[canon_id] = entry
                para_defined_ids[pid].add(canon_id)
                label_to_canonical[label.lower()] = canon_id

    # Pass 2: Scan prose (and cross-references inside other captions) for citations
    refs_map: dict[str, dict[str, Any]] = {}

    def record_ref(canon_id: str, ref_kind: str, number: str, pid: str, quote: str, context: str) -> None:
        if canon_id in para_defined_ids.get(pid, set()):
            return  # Do not count a table/figure's own caption prefix as a prose citation
        loc = locators[pid]
        sec = paragraph_sections.get(pid, 'body')
        if canon_id not in refs_map:
            defined_entry = defined_table_by_id.get(canon_id) or defined_figure_by_id.get(canon_id)
            refs_map[canon_id] = {
                'id': canon_id,
                'kind': ref_kind,
                'number': number,
                'defined': defined_entry is not None,
                'defined_paragraph_id': defined_entry['paragraph_id'] if defined_entry else None,
                'mention_count': 0,
                'paragraph_ids': [],
                'mentions': [],
            }
        bucket = refs_map[canon_id]
        bucket['mention_count'] += 1
        if pid not in bucket['paragraph_ids']:
            bucket['paragraph_ids'].append(pid)
        if len(bucket['mentions']) < 12:
            bucket['mentions'].append({
                'paragraph_id': pid,
                'section': sec,
                'section_label': SECTION_LABELS.get(sec, sec),
                'quote': quote,
                'context': _truncate(context, 160),
                'source_locator': loc,
            })

    for para in paragraphs:
        pid = para['id']
        kind = para.get('kind')
        if kind in ('heading', 'reference', 'code'):
            continue
        text = str(para.get('text') or '')
        scan_text = text
        # For tables/captions, skip the leading caption identifier so only true cross-refs count
        if pid in para_defined_ids:
            m_t = _TABLE_CAPTION_HEAD_RE.match(scan_text.strip())
            m_f = _FIG_CAPTION_HEAD_RE.match(scan_text.strip())
            lead = m_t or m_f
            if lead:
                scan_text = scan_text.strip()[lead.end():]
            if kind == 'table':
                # Only scan the caption line of a table for cross-references, not cell digits
                scan_text = scan_text.splitlines()[0] if scan_text else ''

        for pattern, ref_kind, prefix in (
            (_EN_TABLE_REF_RE, 'table', 'Table'),
            (_CN_TABLE_REF_RE, 'table', 'Table'),
            (_EN_FIG_REF_RE, 'figure', 'Figure'),
            (_CN_FIG_REF_RE, 'figure', 'Figure'),
        ):
            for match in pattern.finditer(scan_text):
                nums = _expand_num_list(match.group('nums'))
                ctx_start = max(0, match.start() - 40)
                ctx_end = min(len(scan_text), match.end() + 60)
                ctx = scan_text[ctx_start:ctx_end]
                for num in nums:
                    record_ref(f'{prefix} {num}', ref_kind, num, pid, match.group(0).strip(), ctx)

        # Raw LaTeX \ref{tab:...} / \ref{fig:...}
        for match in _LATEX_REF_RE.finditer(scan_text):
            lbl = match.group(1).strip()
            canon = label_to_canonical.get(lbl.lower())
            ref_kind = 'table' if lbl.lower().startswith('tab:') else 'figure'
            prefix = 'Table' if ref_kind == 'table' else 'Figure'
            target_id = canon or f'{prefix} {lbl}'
            target_num = target_id.split(' ', 1)[1] if ' ' in target_id else lbl
            ctx = scan_text[max(0, match.start() - 40):min(len(scan_text), match.end() + 60)]
            record_ref(target_id, ref_kind, target_num, pid, match.group(0), ctx)

    # Link references back to defined items
    for item in defined_tables + defined_figures:
        ref_info = refs_map.get(item['id'])
        if ref_info and ref_info['paragraph_ids']:
            item['referenced'] = True
            item['referenced_by_paragraph_ids'] = list(ref_info['paragraph_ids'])

    def _sort_key(item_id: str) -> tuple[int, int, str]:
        prefix, _, rest = item_id.partition(' ')
        kind_rank = 0 if prefix == 'Table' else 1
        num_match = re.match(r'^(\d+)', rest)
        return (kind_rank, int(num_match.group(1)) if num_match else 9999, rest)

    referenced_ids = sorted(refs_map.keys(), key=_sort_key)
    references_detail = [refs_map[rid] for rid in referenced_ids]

    unreferenced_items = [
        {
            'id': item['id'],
            'kind': item['kind'],
            'number': item['number'],
            'paragraph_id': item['paragraph_id'],
            'section': item['section'],
            'section_label': item['section_label'],
            'caption': item['caption'],
            'source_locator': item['source_locator'],
            'reason': f"稿件定义了 {item['id']}（{item['paragraph_id']}），但在正文中未检出显式交叉引用。",
        }
        for item in sorted(defined_tables + defined_figures, key=lambda x: _sort_key(x['id']))
        if not item['referenced']
    ]

    dangling_references = [
        {
            'id': info['id'],
            'kind': info['kind'],
            'number': info['number'],
            'mention_count': info['mention_count'],
            'paragraph_ids': info['paragraph_ids'],
            'mentions': info['mentions'],
            'reason': f"正文在 {', '.join(info['paragraph_ids'])} 引用了 {info['id']}，但当前稿件未检出对应的图表定义或图题。",
        }
        for info in references_detail
        if not info['defined']
    ]

    if dangling_references:
        status = 'dangling_reference'
    elif unreferenced_items:
        status = 'unreferenced_items'
    elif not defined_tables and not defined_figures and not referenced_ids:
        status = 'empty'
    else:
        status = 'consistent'

    return {
        'defined_tables': defined_tables,
        'defined_figures': defined_figures,
        'referenced_ids': referenced_ids,
        'references_detail': references_detail,
        'unreferenced_items': unreferenced_items,
        'dangling_references': dangling_references,
        'status': status,
        'summary': {
            'defined_table_count': len(defined_tables),
            'defined_figure_count': len(defined_figures),
            'referenced_count': len(referenced_ids),
            'unreferenced_count': len(unreferenced_items),
            'dangling_count': len(dangling_references),
        },
    }


# ---------------------------------------------------------------------------
# Module C: Claim-Evidence-Counterevidence Matrix
# ---------------------------------------------------------------------------
def _split_sentences(text: str) -> list[str]:
    parts = _SENTENCE_SPLIT_RE.split(str(text or '').strip())
    return [p.strip() for p in parts if p and p.strip()]


def _extract_sentence_for_quote(text: str, quote: str) -> str:
    if not text:
        return quote
    if not quote:
        sents = _split_sentences(text)
        return _truncate(sents[0] if sents else text, 260)
    for sent in _split_sentences(text):
        if quote in sent:
            return _truncate(sent, 260)
    idx = text.find(quote)
    if idx >= 0:
        lo = max(0, idx - 80)
        hi = min(len(text), idx + len(quote) + 120)
        return _truncate(text[lo:hi], 260)
    return _truncate(text, 260)


def _build_claim_matrix(
    document: dict,
    paragraphs: list[dict],
    paragraph_sections: dict[str, str],
    locators: dict[str, dict[str, Any]],
    findings: list[dict],
    ledger: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    para_by_id = {p['id']: p for p in paragraphs}
    mentions = _as_list(ledger.get('mentions'))

    # Map paragraph_id -> related findings + anchors
    para_findings: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    scope_finding_ids: list[str] = []
    for finding in findings:
        fid = str(finding.get('id') or '')
        if not fid:
            continue
        if finding.get('role') == 'scope' or fid.startswith('scope.'):
            scope_finding_ids.append(fid)
        for anchor in _as_list(finding.get('anchors')):
            if not isinstance(anchor, dict):
                continue
            ref_pid = rule_paragraph_id(anchor)
            if ref_pid and ref_pid in para_by_id:
                para_findings[ref_pid].append((finding, anchor))

    # Index typed table/record mentions by (metric, split, printed) for deterministic corroboration
    corroboration_index: dict[tuple[str | None, str | None, str], list[dict]] = defaultdict(list)
    paragraph_typed_mentions: dict[str, list[dict]] = defaultdict(list)
    for m in mentions:
        if not isinstance(m, dict) or m.get('status') != 'typed':
            continue
        pid = m.get('paragraph_id')
        if isinstance(pid, str) and pid in para_by_id:
            paragraph_typed_mentions[pid].append(m)
        if m.get('source') in ('table', 'records'):
            key = (m.get('metric'), m.get('split'), str(m.get('printed') or ''))
            corroboration_index[key].append(m)

    claims: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    claim_ledger_keys: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def add_claim(
        *,
        pid: str,
        claim_type: str,
        claim_text: str,
        evidence_status: str,
        supporting_anchors: list[dict[str, Any]],
        counterevidence_or_conflicts: list[dict[str, Any]],
        related_finding_ids: list[str],
        provenance_tag: str,
        extracted_values: list[str],
        metric_keys: list[dict[str, Any]] | None = None,
    ) -> str | None:
        norm_text = re.sub(r'\s+', ' ', claim_text).strip()
        if not norm_text or len(norm_text) < 6:
            return None
        dedup_key = (pid, norm_text[:120].lower())
        if dedup_key in seen_keys:
            return None
        seen_keys.add(dedup_key)
        claim_id = f'CLM-{len(claims) + 1:03d}'
        sec = paragraph_sections.get(pid, 'body')
        claims.append({
            'claim_id': claim_id,
            'section': sec,
            'section_label': SECTION_LABELS.get(sec, sec),
            'paragraph_id': pid,
            'source_locator': locators[pid],
            'claim_type': claim_type,
            'claim_text': norm_text,
            'extracted_values': list(dict.fromkeys(v for v in extracted_values if v)),
            'evidence_status': evidence_status,
            'supporting_anchors': supporting_anchors,
            'counterevidence_or_conflicts': counterevidence_or_conflicts,
            'related_finding_ids': list(dict.fromkeys(related_finding_ids)),
            'provenance_tag': provenance_tag,
        })
        if metric_keys:
            claim_ledger_keys[claim_id].extend(metric_keys)
        return claim_id

    # Tier 1: Deterministic claims directly anchored by Track A findings
    for pid, pairs in para_findings.items():
        para = para_by_id[pid]
        text = str(para.get('text') or '')
        loc = locators[pid]
        grouped_by_finding: dict[str, list[dict]] = defaultdict(list)
        finding_objs: dict[str, dict] = {}
        for finding, anchor in pairs:
            fid = str(finding['id'])
            finding_objs[fid] = finding
            grouped_by_finding[fid].append(anchor)

        for fid, anchors in grouped_by_finding.items():
            finding = finding_objs[fid]
            status = finding.get('status')
            if status == 'confirmed':
                ev_status = 'conflict_detected'
            elif status == 'unverified':
                ev_status = 'needs_verification'
            else:
                ev_status = 'verified_by_rule'

            quotes = [str(a.get('quote') or '').strip() for a in anchors if a.get('quote')]
            first_quote = quotes[0] if quotes else ''
            ctx_quote = next((str(a.get('context_quote') or '').strip() for a in anchors if a.get('context_quote')), '')
            claim_text = _truncate(ctx_quote, 260) if ctx_quote else _extract_sentence_for_quote(text, first_quote)

            supporting = [
                {
                    'paragraph_id': pid,
                    'kind': str(a.get('kind') or 'paragraph'),
                    'quote': str(a.get('quote') or ''),
                    'label': str(a.get('label') or loc['label']),
                    'source_locator': loc,
                }
                for a in anchors
            ]

            conflicts: list[dict[str, Any]] = []
            # Look at sibling anchors on the same finding to surface exact opposing counterevidence
            sibling_anchors = [
                a for a in _as_list(finding.get('anchors'))
                if isinstance(a, dict) and (rule_paragraph_id(a) != pid or str(a.get('quote') or '') not in quotes)
            ]
            if sibling_anchors:
                for sa in sibling_anchors:
                    op_pid = rule_paragraph_id(sa)
                    conflicts.append({
                        'finding_id': fid,
                        'status': status,
                        'severity': finding.get('severity', 'medium'),
                        'summary': str(finding.get('title') or fid),
                        'opposing_paragraph_id': op_pid or str(sa.get('ref') or ''),
                        'opposing_quote': str(sa.get('quote') or sa.get('label') or ''),
                        'opposing_source_locator': locators.get(op_pid) if op_pid in locators else None,
                    })
            elif status in ('confirmed', 'unverified'):
                # Same-paragraph multi-value conflict (e.g. CASIMIR PG1-P63: 3,733 vs 1,062)
                conflicts.append({
                    'finding_id': fid,
                    'status': status,
                    'severity': finding.get('severity', 'medium'),
                    'summary': str(finding.get('title') or fid),
                    'opposing_paragraph_id': pid,
                    'opposing_quote': ' vs '.join(dict.fromkeys(quotes)) if len(quotes) > 1 else first_quote,
                    'opposing_source_locator': loc,
                })

            role = str(finding.get('role') or '')
            claim_type = 'citation' if role == 'references' else ('scope' if role == 'scope' else 'quantitative')
            m_keys = [
                {
                    'metric': m.get('metric'),
                    'split': m.get('split'),
                    'role': m.get('role'),
                    'entity': m.get('entity'),
                    'printed': str(m.get('printed') or ''),
                }
                for m in paragraph_typed_mentions.get(pid, [])
                if m.get('metric') or m.get('role') == 'sample_count'
            ]
            add_claim(
                pid=pid,
                claim_type=claim_type,
                claim_text=claim_text,
                evidence_status=ev_status,
                supporting_anchors=supporting,
                counterevidence_or_conflicts=conflicts,
                related_finding_ids=[fid],
                provenance_tag='deterministic_fact',
                extracted_values=quotes or [str(m['span']['quote']) for m in paragraph_typed_mentions.get(pid, []) if m.get('span')],
                metric_keys=m_keys,
            )

    # Tier 2: Deterministic typed ledger mentions in prose paragraphs (not yet covered)
    for pid, m_list in paragraph_typed_mentions.items():
        para = para_by_id[pid]
        if para.get('kind') == 'table':
            continue  # Table cells stay as table nodes unless directly flagged by a finding
        loc = locators[pid]
        by_sent: dict[str, list[dict]] = defaultdict(list)
        for m in m_list:
            sent = str((m.get('context') or {}).get('quote') or '').strip()
            if not sent:
                sent = _extract_sentence_for_quote(str(para.get('text') or ''), str((m.get('span') or {}).get('quote') or ''))
            by_sent[sent].append(m)

        rel_findings = [f for f, _ in para_findings.get(pid, [])]
        rel_fids = [str(f['id']) for f in rel_findings]
        has_confirmed = any(f.get('status') == 'confirmed' for f in rel_findings)
        has_unverified = any(f.get('status') == 'unverified' for f in rel_findings)

        for sent, group in by_sent.items():
            supporting = [
                {
                    'paragraph_id': pid,
                    'kind': 'span',
                    'quote': str((m.get('span') or {}).get('quote') or m.get('printed') or ''),
                    'label': f"{m.get('metric') or m.get('role')} ({m.get('split') or 'unspecified'}) = {m.get('printed')}",
                    'source_locator': loc,
                }
                for m in group
            ]
            corroborators: list[dict[str, Any]] = []
            for m in group:
                ckey = (m.get('metric'), m.get('split'), str(m.get('printed') or ''))
                for corr in corroboration_index.get(ckey, []):
                    if corr.get('paragraph_id') == pid:
                        continue
                    cpid = corr.get('paragraph_id')
                    corroborators.append({
                        'paragraph_id': cpid or str(corr.get('ref') or 'records'),
                        'kind': str(corr.get('source') or 'table'),
                        'quote': str((corr.get('span') or {}).get('quote') or corr.get('printed') or ''),
                        'label': f"一致数值对照：{corr.get('metric') or corr.get('role')} = {corr.get('printed')}",
                        'source_locator': locators.get(cpid) if isinstance(cpid, str) and cpid in locators else None,
                    })
            supporting.extend(corroborators[:4])

            if has_confirmed:
                ev_status = 'conflict_detected'
            elif has_unverified:
                ev_status = 'needs_verification'
            elif corroborators:
                ev_status = 'verified_by_rule'
            else:
                ev_status = 'candidate_unverified'

            m_keys = [
                {
                    'metric': m.get('metric'),
                    'split': m.get('split'),
                    'role': m.get('role'),
                    'entity': m.get('entity'),
                    'printed': str(m.get('printed') or ''),
                }
                for m in group
            ]
            add_claim(
                pid=pid,
                claim_type='quantitative',
                claim_text=_truncate(sent, 260),
                evidence_status=ev_status,
                supporting_anchors=supporting,
                counterevidence_or_conflicts=[],
                related_finding_ids=rel_fids,
                provenance_tag='deterministic_fact',
                extracted_values=[str((m.get('span') or {}).get('quote') or m.get('printed') or '') for m in group],
                metric_keys=m_keys,
            )

    # Tier 3: Deterministic pattern-based heuristic claims (quantitative / scope / methodological)
    max_heuristic = 36
    heuristic_added = 0
    claim_scope_global = (document.get('manuscript') or {}).get('claim_scope') == 'global'

    for para in paragraphs:
        if heuristic_added >= max_heuristic:
            break
        pid = para['id']
        if para.get('kind') in ('heading', 'table', 'caption', 'reference', 'code'):
            continue
        sec = paragraph_sections.get(pid, 'body')
        if sec == 'references':
            continue
        loc = locators[pid]
        para_finding_pairs = para_findings.get(pid, [])

        for sent in _split_sentences(str(para.get('text') or '')):
            if heuristic_added >= max_heuristic:
                break
            if len(sent) < 18:
                continue
            nums = [m.group(0).strip() for m in _QUANT_NUM_RE.finditer(sent)]
            # Skip pure citation years like 2020 without other metrics
            substantive_nums = [n for n in nums if not re.fullmatch(r'(?:19|20)\d{2}', n)]

            ctype: str | None = None
            if substantive_nums and _QUANT_CUE_RE.search(sent):
                ctype = 'quantitative'
            elif _SCOPE_CUE_RE.search(sent):
                ctype = 'scope'
            elif _METHOD_CUE_RE.search(sent) and sec in ('abstract', 'method', 'experiments', 'body'):
                ctype = 'methodological'

            if ctype is None:
                continue

            # Only attach paragraph findings whose anchor either has no specific quote
            # (paragraph-level) or whose verbatim quote actually appears in this sentence.
            matched_sent_findings: list[dict] = []
            for f_obj, a_obj in para_finding_pairs:
                aq = str(a_obj.get('quote') or '').strip()
                if not aq or aq in sent:
                    if f_obj not in matched_sent_findings:
                        matched_sent_findings.append(f_obj)

            row_fids = [str(f['id']) for f in matched_sent_findings]
            if ctype == 'scope' and claim_scope_global:
                for sfid in scope_finding_ids:
                    if sfid not in row_fids:
                        row_fids.append(sfid)

            if any(f.get('status') == 'confirmed' for f in matched_sent_findings):
                ev_status = 'conflict_detected'
            elif any(f.get('status') == 'unverified' for f in matched_sent_findings) or (
                ctype == 'scope' and claim_scope_global and scope_finding_ids
            ):
                ev_status = 'needs_verification'
            else:
                ev_status = 'candidate_unverified'

            cid = add_claim(
                pid=pid,
                claim_type=ctype,
                claim_text=_truncate(sent, 260),
                evidence_status=ev_status,
                supporting_anchors=[{
                    'paragraph_id': pid,
                    'kind': 'paragraph',
                    'quote': _truncate(sent, 120),
                    'label': loc['label'],
                    'source_locator': loc,
                }],
                counterevidence_or_conflicts=[],
                related_finding_ids=row_fids,
                provenance_tag='heuristic_extraction',
                extracted_values=substantive_nums[:6],
            )
            if cid is not None:
                heuristic_added += 1

    # Prioritize conflicts & verified/needs_verification rows first for readability
    status_rank = {
        'conflict_detected': 0,
        'needs_verification': 1,
        'verified_by_rule': 2,
        'candidate_unverified': 3,
    }
    prov_rank = {'deterministic_fact': 0, 'heuristic_extraction': 1}
    claims.sort(key=lambda c: (
        status_rank.get(c['evidence_status'], 9),
        prov_rank.get(c['provenance_tag'], 9),
        SECTION_ORDER.get(c['section'], 99),
        c['claim_id'],
    ))
    return claims, claim_ledger_keys


# ---------------------------------------------------------------------------
# Module D: Risk Propagation & Revision Impact Map
# ---------------------------------------------------------------------------
def _build_impact_network(
    sections: list[dict[str, Any]],
    paragraph_sections: dict[str, str],
    locators: dict[str, dict[str, Any]],
    figure_table_audit: dict[str, Any],
    claim_matrix: list[dict[str, Any]],
    claim_ledger_keys: dict[str, list[dict[str, Any]]],
    findings: list[dict],
    ledger: dict[str, Any],
) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    node_map: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_keys: set[tuple[str, str, str]] = set()
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def add_node(node: dict[str, Any]) -> str:
        nid = node['id']
        if nid not in node_map:
            node_map[nid] = node
            nodes.append(node)
        return nid

    def add_edge(source: str, target: str, edge_type: str, reason: str, trace_evidence: dict[str, Any]) -> None:
        if source == target or source not in node_map or target not in node_map:
            return
        key = (source, target, edge_type)
        if key in edge_keys:
            return
        edge_keys.add(key)
        edge = {
            'id': f'E{len(edges) + 1}',
            'source': source,
            'target': target,
            'edge_type': edge_type,
            'reason': reason,
            'trace_evidence': trace_evidence,
        }
        edges.append(edge)
        outgoing[source].append(edge)

    # 1. Section nodes
    sec_by_id = {s['id']: s for s in sections}
    for sec in sections:
        add_node({
            'id': f"section:{sec['id']}",
            'kind': 'section',
            'section_id': sec['id'],
            'label': sec['label'],
            'paragraph_count': len(sec['paragraph_ids']),
            'finding_count': sec['finding_count'],
        })

    # 2. Table nodes (connected to their containing section via shared_paragraph)
    table_by_pid: dict[str, dict[str, Any]] = {}
    table_by_canon: dict[str, dict[str, Any]] = {}
    for tbl in figure_table_audit['defined_tables']:
        tpid = tbl['paragraph_id']
        tnid = add_node({
            'id': f'table:{tpid}',
            'kind': 'table',
            'table_id': tbl['id'],
            'paragraph_id': tpid,
            'section': tbl['section'],
            'label': f"{tbl['id']} ({tpid})",
            'caption': tbl['caption'],
            'source_locator': tbl['source_locator'],
        })
        table_by_pid[tpid] = tbl
        table_by_canon[tbl['id']] = tbl
        if tbl['section'] in sec_by_id:
            add_edge(
                tnid,
                f"section:{tbl['section']}",
                'shared_paragraph',
                f"{tbl['id']} 位于章节「{SECTION_LABELS.get(tbl['section'], tbl['section'])}」",
                {'paragraph_id': tpid, 'section_id': tbl['section']},
            )

    # 3. Claim nodes (connected to their containing section via shared_paragraph)
    claims_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    claim_by_id: dict[str, dict[str, Any]] = {}
    for claim in claim_matrix:
        cid = claim['claim_id']
        cnid = add_node({
            'id': f'claim:{cid}',
            'kind': 'claim',
            'claim_id': cid,
            'paragraph_id': claim['paragraph_id'],
            'section': claim['section'],
            'evidence_status': claim['evidence_status'],
            'provenance_tag': claim['provenance_tag'],
            'label': f"{cid} · {claim['paragraph_id']}",
            'claim_text': _truncate(claim['claim_text'], 140),
            'source_locator': claim['source_locator'],
        })
        claims_by_pid[claim['paragraph_id']].append(claim)
        claim_by_id[cid] = claim
        if claim['section'] in sec_by_id:
            add_edge(
                cnid,
                f"section:{claim['section']}",
                'shared_paragraph',
                f"主张 {cid}（{claim['paragraph_id']}）属于章节「{claim['section_label']}」",
                {'paragraph_id': claim['paragraph_id'], 'section_id': claim['section']},
            )

    # 4. Traceable shared_table edges (prose paragraph referencing a defined table)
    for tbl in figure_table_audit['defined_tables']:
        tpid = tbl['paragraph_id']
        tnid = f'table:{tpid}'
        for citing_pid in tbl.get('referenced_by_paragraph_ids', []):
            citing_sec = paragraph_sections.get(citing_pid)
            if citing_pid in claims_by_pid:
                for claim in claims_by_pid[citing_pid]:
                    add_edge(
                        tnid,
                        f"claim:{claim['claim_id']}",
                        'shared_table',
                        f"正文 {citing_pid} 显式引用 {tbl['id']}",
                        {'table_id': tbl['id'], 'table_paragraph_id': tpid, 'citing_paragraph_id': citing_pid},
                    )
            elif citing_sec and citing_sec in sec_by_id:
                add_edge(
                    tnid,
                    f'section:{citing_sec}',
                    'shared_table',
                    f"章节「{SECTION_LABELS.get(citing_sec, citing_sec)}」段落 {citing_pid} 显式引用 {tbl['id']}",
                    {'table_id': tbl['id'], 'table_paragraph_id': tpid, 'citing_paragraph_id': citing_pid},
                )

    # 5. Traceable shared_metric edges strictly from deterministic ledger typed mentions
    # Index table (metric, split) pairs from claim_ledger
    table_metric_index: dict[tuple[str, str], list[tuple[str, dict]]] = defaultdict(list)
    for m in _as_list(ledger.get('mentions')):
        if not isinstance(m, dict) or m.get('status') != 'typed':
            continue
        if m.get('source') == 'table' and m.get('metric') and m.get('split'):
            tpid = m.get('paragraph_id')
            if isinstance(tpid, str) and tpid in table_by_pid:
                table_metric_index[(str(m['metric']), str(m['split']))].append((tpid, m))

    for cid, m_keys in claim_ledger_keys.items():
        claim = claim_by_id.get(cid)
        if not claim:
            continue
        cnid = f'claim:{cid}'
        for mk in m_keys:
            metric, split = mk.get('metric'), mk.get('split')
            if not metric or not split:
                continue
            for tpid, tm in table_metric_index.get((str(metric), str(split)), []):
                if tpid == claim['paragraph_id']:
                    continue
                # Require matching entity when both sides specify one
                c_ent = (mk.get('entity') or '').strip().lower()
                t_ent = (tm.get('entity') or '').strip().lower()
                if c_ent and t_ent and c_ent != t_ent:
                    continue
                tnid = f'table:{tpid}'
                tbl = table_by_pid[tpid]
                add_edge(
                    cnid,
                    tnid,
                    'shared_metric',
                    f"同指标同划分账本关联：{metric}/{split}（{claim['paragraph_id']} ↔ {tbl['id']}）",
                    {
                        'metric': str(metric),
                        'split': str(split),
                        'claim_paragraph_id': claim['paragraph_id'],
                        'table_paragraph_id': tpid,
                        'table_id': tbl['id'],
                    },
                )
                add_edge(
                    tnid,
                    cnid,
                    'shared_metric',
                    f"同指标同划分账本关联：{metric}/{split}（{tbl['id']} ↔ {claim['paragraph_id']}）",
                    {
                        'metric': str(metric),
                        'split': str(split),
                        'table_paragraph_id': tpid,
                        'claim_paragraph_id': claim['paragraph_id'],
                        'table_id': tbl['id'],
                    },
                )

    # 6. Finding nodes & finding_anchor edges (strictly from finding['anchors'] + related_finding_ids)
    severity_rank = {'high': 0, 'medium': 1, 'low': 2}
    status_rank = {'confirmed': 0, 'unverified': 1, 'resolved': 2, 'clear': 3}
    sorted_findings = sorted(
        [f for f in findings if isinstance(f, dict) and isinstance(f.get('id'), str) and f['id']],
        key=lambda f: (
            status_rank.get(f.get('status'), 9),
            severity_rank.get(f.get('severity'), 9),
            f['id'],
        ),
    )

    finding_direct_pids: dict[str, list[str]] = defaultdict(list)
    finding_direct_sources: dict[str, list[str]] = defaultdict(list)
    finding_direct_tables: dict[str, list[str]] = defaultdict(list)

    for finding in sorted_findings:
        fid = finding['id']
        fnid = add_node({
            'id': f'finding:{fid}',
            'kind': 'finding',
            'finding_id': fid,
            'label': str(finding.get('title') or fid),
            'severity': str(finding.get('severity') or 'medium'),
            'status': str(finding.get('status') or 'unverified'),
            'role': str(finding.get('role') or ''),
        })

        for anchor in _as_list(finding.get('anchors')):
            if not isinstance(anchor, dict):
                continue
            ref_pid = rule_paragraph_id(anchor)
            if not ref_pid or ref_pid not in locators:
                continue
            if ref_pid not in finding_direct_pids[fid]:
                finding_direct_pids[fid].append(ref_pid)
            sp = str(anchor.get('source_path') or locators[ref_pid]['source_path'] or '').strip()
            if sp and sp not in finding_direct_sources[fid]:
                finding_direct_sources[fid].append(sp)

            quote = str(anchor.get('quote') or '')
            if ref_pid in table_by_pid:
                tbl = table_by_pid[ref_pid]
                if ref_pid not in finding_direct_tables[fid]:
                    finding_direct_tables[fid].append(ref_pid)
                add_edge(
                    fnid,
                    f'table:{ref_pid}',
                    'finding_anchor',
                    f"工单 {fid} 直接锚定 {tbl['id']}（{ref_pid}）",
                    {'finding_id': fid, 'paragraph_id': ref_pid, 'table_id': tbl['id'], 'quote': quote},
                )
            for claim in claims_by_pid.get(ref_pid, []):
                if fid in claim['related_finding_ids']:
                    add_edge(
                        fnid,
                        f"claim:{claim['claim_id']}",
                        'finding_anchor',
                        f"工单 {fid} 直接锚定主张 {claim['claim_id']}（{ref_pid}）",
                        {'finding_id': fid, 'paragraph_id': ref_pid, 'claim_id': claim['claim_id'], 'quote': quote},
                    )
            sec_id = paragraph_sections.get(ref_pid)
            if sec_id and sec_id in sec_by_id and ref_pid not in table_by_pid and not claims_by_pid.get(ref_pid):
                add_edge(
                    fnid,
                    f'section:{sec_id}',
                    'finding_anchor',
                    f"工单 {fid} 锚定章节「{SECTION_LABELS.get(sec_id, sec_id)}」中的 {ref_pid}",
                    {'finding_id': fid, 'paragraph_id': ref_pid, 'section_id': sec_id, 'quote': quote},
                )

        # Also link claims explicitly tied to this finding (e.g. scope.generalization -> scope claim)
        for claim in claim_matrix:
            if fid in claim['related_finding_ids']:
                add_edge(
                    fnid,
                    f"claim:{claim['claim_id']}",
                    'finding_anchor',
                    f"工单 {fid} 关联主张 {claim['claim_id']}（{claim['paragraph_id']}）",
                    {'finding_id': fid, 'paragraph_id': claim['paragraph_id'], 'claim_id': claim['claim_id']},
                )

    # 7. Compute Blast Radius per finding via bounded traceable BFS (never expanding out of sections!)
    blast_radius: dict[str, dict[str, Any]] = {}
    for finding in sorted_findings:
        fid = finding['id']
        start_node = f'finding:{fid}'
        visited: set[str] = {start_node}
        queue: list[tuple[str, list[str], list[str]]] = [(start_node, [start_node], [])]

        affected_sec_map: dict[str, dict[str, Any]] = {}
        affected_tbl_map: dict[str, dict[str, Any]] = {}
        affected_claim_ids: list[str] = []
        affected_pids: list[str] = list(finding_direct_pids.get(fid, []))
        paths: list[dict[str, Any]] = []

        while queue:
            curr, path_nodes, path_edges = queue.pop(0)
            depth = len(path_edges)
            if depth >= 3:
                continue
            # Sections are propagation sinks so unrelated claims in the same section are never falsely blamed.
            if curr.startswith('section:'):
                continue

            for edge in outgoing.get(curr, []):
                nxt = edge['target']
                if nxt in path_nodes:
                    continue
                new_nodes = path_nodes + [nxt]
                new_edges = path_edges + [edge['edge_type']]
                target_node = node_map[nxt]
                tkind = target_node['kind']

                if tkind == 'section':
                    sid = target_node['section_id']
                    if sid not in affected_sec_map:
                        affected_sec_map[sid] = {
                            'section_id': sid,
                            'label': target_node['label'],
                            'via': edge['edge_type'],
                        }
                elif tkind == 'table':
                    tpid = target_node['paragraph_id']
                    if tpid not in affected_tbl_map:
                        tbl = table_by_pid[tpid]
                        affected_tbl_map[tpid] = {
                            'table_id': tbl['id'],
                            'paragraph_id': tpid,
                            'section': tbl['section'],
                            'section_label': tbl['section_label'],
                            'source_path': tbl['source_locator']['source_path'],
                            'source_locator': tbl['source_locator'],
                            'caption': tbl['caption'],
                        }
                    if tpid not in affected_pids:
                        affected_pids.append(tpid)
                elif tkind == 'claim':
                    cid = target_node['claim_id']
                    if cid not in affected_claim_ids:
                        affected_claim_ids.append(cid)
                    cpid = target_node['paragraph_id']
                    if cpid not in affected_pids:
                        affected_pids.append(cpid)

                if len(paths) < 16 and tkind in ('table', 'claim', 'section'):
                    readable_nodes = [node_map[n]['label'] for n in new_nodes]
                    paths.append({
                        'nodes': new_nodes,
                        'edge_types': new_edges,
                        'summary': ' → '.join(readable_nodes),
                    })

                if nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, new_nodes, new_edges))

        affected_sections = sorted(
            affected_sec_map.values(),
            key=lambda s: SECTION_ORDER.get(s['section_id'], 99),
        )
        affected_tables = list(affected_tbl_map.values())
        sev = str(finding.get('severity') or 'medium')
        st = str(finding.get('status') or 'unverified')

        if st in ('resolved', 'clear'):
            impact_level = 'low'
        elif sev == 'high' and (
            st == 'confirmed'
            or len(affected_tables) >= 1
            or len(affected_sections) >= 2
            or len(affected_claim_ids) >= 2
        ):
            impact_level = 'high'
        elif sev == 'high' or st == 'confirmed' or len(affected_tables) >= 1 or len(affected_claim_ids) >= 1:
            impact_level = 'medium'
        else:
            impact_level = 'low'

        direct_pids = finding_direct_pids.get(fid, [])
        direct_sources = finding_direct_sources.get(fid, [])
        direct_tables = finding_direct_tables.get(fid, [])
        first_prose_pid = next((p for p in direct_pids if p not in table_by_pid), None)
        first_table_pid = direct_tables[0] if direct_tables else (affected_tables[0]['paragraph_id'] if affected_tables else None)

        if affected_sections or affected_tables or affected_claim_ids:
            src_note = f"（来源：{'、'.join(direct_sources[:2])}）" if direct_sources else ''
            impact_summary = (
                f"修改此项{src_note}将牵连 {len(affected_sections)} 个章节、"
                f"{len(affected_tables)} 张表格与 {len(affected_claim_ids)} 条主张。"
            )
        else:
            impact_summary = '此工单属于实验记录或全局元信息缺口，未直接绑定正文段落/表格。'

        blast_radius[fid] = {
            'finding_id': fid,
            'title': str(finding.get('title') or fid),
            'severity': sev,
            'status': st,
            'role': str(finding.get('role') or ''),
            'direct_paragraph_ids': direct_pids,
            'direct_source_paths': direct_sources,
            'affected_sections': affected_sections,
            'affected_tables': affected_tables,
            'affected_claim_ids': affected_claim_ids,
            'affected_paragraph_ids': affected_pids,
            'propagation_paths': paths,
            'impact_level': impact_level,
            'impact_summary': impact_summary,
            'sandbox_target': {
                'paragraph_id': first_prose_pid or (direct_pids[0] if direct_pids else None),
                'table_id': first_table_pid,
                'source_path': direct_sources[0] if direct_sources else '',
            },
        }

    edge_type_counts: dict[str, int] = defaultdict(int)
    for e in edges:
        edge_type_counts[e['edge_type']] += 1

    return {
        'nodes': nodes,
        'edges': edges,
        'blast_radius': blast_radius,
        'ordered_finding_ids': [f['id'] for f in sorted_findings],
        'stats': {
            'node_count': len(nodes),
            'edge_count': len(edges),
            'edge_types': dict(edge_type_counts),
        },
    }


# ---------------------------------------------------------------------------
# Module E: Method Reproducibility Checklist
# ---------------------------------------------------------------------------
def _audit_reproducibility(
    document: dict,
    paragraphs: list[dict],
    paragraph_sections: dict[str, str],
    locators: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    facets_out: list[dict[str, Any]] = []
    experiment = document.get('experiment') if isinstance(document.get('experiment'), dict) else {}

    for spec in REPRODUCIBILITY_FACETS:
        key = spec['key']
        pattern: re.Pattern[str] = spec['pattern']
        matched_pids: list[str] = []
        matches: list[dict[str, Any]] = []

        for para in paragraphs:
            pid = para['id']
            if para.get('kind') in ('heading', 'reference', 'code'):
                continue
            sec = paragraph_sections.get(pid, 'body')
            if sec == 'references':
                continue
            text = str(para.get('text') or '')
            m = pattern.search(text)
            if not m:
                continue
            if pid not in matched_pids:
                matched_pids.append(pid)
            if len(matches) < 4:
                lo = max(0, m.start() - 45)
                hi = min(len(text), m.end() + 75)
                matches.append({
                    'paragraph_id': pid,
                    'section': sec,
                    'section_label': SECTION_LABELS.get(sec, sec),
                    'matched_text': m.group(0),
                    'excerpt': _truncate(text[lo:hi], 160),
                    'source_locator': locators[pid],
                })

        # Structured experiment fallbacks (read-only facts from submitted JSON/CSV)
        structured_note = ''
        if key == 'data_split_stated' and not matched_pids:
            if _as_list(experiment.get('train_ids')) and _as_list(experiment.get('test_rows')):
                structured_note = '已在结构化实验记录中提供 train_ids 与 test_rows。'
        elif key == 'dataset_named' and not matched_pids:
            if _as_list(experiment.get('sites')):
                structured_note = f"已在实验信息中声明来源站点：{', '.join(str(s) for s in experiment['sites'][:4])}。"

        detected = bool(matched_pids) or bool(structured_note)
        facets_out.append({
            'key': key,
            'label': spec['label'],
            'status': 'detected' if detected else 'not_detected',
            'status_label': REPRODUCIBILITY_PRESENT_LABEL if detected else REPRODUCIBILITY_ABSENT_LABEL,
            'matched_paragraph_ids': matched_pids[:8],
            'matches': matches,
            'note': (
                structured_note
                if structured_note and not matched_pids
                else (
                    f"在 {len(matched_pids)} 处段落检出相关表述（示例：{', '.join(matched_pids[:3])}）。"
                    if matched_pids
                    else REPRODUCIBILITY_ABSENT_LABEL
                )
            ),
        })

    detected_count = sum(1 for f in facets_out if f['status'] == 'detected')
    return {
        'facets': facets_out,
        'detected_count': detected_count,
        'not_detected_count': len(facets_out) - detected_count,
        'total_facets': len(facets_out),
        'boundary_notice': REPRODUCIBILITY_BOUNDARY_NOTICE,
    }


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------
def _safe_review_and_ledger(document: dict, provided_review: dict | None) -> tuple[dict, dict]:
    """Obtain Track A review and deterministic claim ledger without mutating caller inputs."""
    review_obj: dict[str, Any]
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

    return review_obj, ledger_obj


def analyze_consistency_network(
    document: dict,
    review: dict | None = None,
    *,
    revision: dict | None = None,
) -> dict[str, Any]:
    """Run deterministic V5 Scientific Consistency Network analysis on a manuscript.

    Parameters
    ----------
    document : dict
        LunHeng structured document (`{'manuscript': {'paragraphs': [...]}, ...}`).
        Never mutated.
    review : dict | None
        Optional existing Track A review snapshot. If omitted, deterministic Track A
        `engine.review` is executed on a deep copy when `document` is valid.
    revision : dict | None
        Optional revision document or revision tracking report for comparative delta.

    Returns
    -------
    dict
        Pure JSON-serializable dictionary containing `sections`, `figure_table_audit`,
        `claim_matrix`, `impact_network`, `reproducibility_profile`, `summary`,
        and `honesty_notice`. Always 0 LLM calls and 0 network calls.
    """
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('一致网络分析需要包含 manuscript 对象的有效文档。')

    paragraphs = _paragraphs(document)
    review_obj, ledger_obj = _safe_review_and_ledger(document, review)
    findings = [f for f in _as_list(review_obj.get('findings')) if isinstance(f, dict)]

    locators = {p['id']: _extract_source_locator(p) for p in paragraphs}

    # A. Structural Section Decomposition
    sections, paragraph_sections = _decompose_sections(paragraphs, findings, locators)

    # B. Figure & Table Cross-Reference Integrity
    figure_table_audit = _audit_figure_table_refs(paragraphs, paragraph_sections, locators)

    # C. Claim-Evidence-Counterevidence Matrix
    claim_matrix, claim_ledger_keys = _build_claim_matrix(
        document, paragraphs, paragraph_sections, locators, findings, ledger_obj,
    )

    # D. Risk Propagation & Revision Impact Map
    impact_network = _build_impact_network(
        sections, paragraph_sections, locators, figure_table_audit,
        claim_matrix, claim_ledger_keys, findings, ledger_obj,
    )

    # E. Method Reproducibility Checklist
    reproducibility_profile = _audit_reproducibility(document, paragraphs, paragraph_sections, locators)

    conflict_claims = sum(1 for c in claim_matrix if c['evidence_status'] == 'conflict_detected')
    needs_verif_claims = sum(1 for c in claim_matrix if c['evidence_status'] == 'needs_verification')
    verified_claims = sum(1 for c in claim_matrix if c['evidence_status'] == 'verified_by_rule')
    high_impact = sum(1 for b in impact_network['blast_radius'].values() if b['impact_level'] == 'high')

    summary = {
        'section_count': len(sections),
        'paragraph_count': len(paragraphs),
        'table_count': figure_table_audit['summary']['defined_table_count'],
        'figure_count': figure_table_audit['summary']['defined_figure_count'],
        'claim_count': len(claim_matrix),
        'conflict_claim_count': conflict_claims,
        'needs_verification_claim_count': needs_verif_claims,
        'verified_claim_count': verified_claims,
        'finding_count': len(findings),
        'high_impact_findings': high_impact,
        'reproducibility_detected': reproducibility_profile['detected_count'],
        'reproducibility_total': reproducibility_profile['total_facets'],
        'figure_table_status': figure_table_audit['status'],
    }

    # Optional comparative revision delta (non-recursive)
    revision_delta: dict[str, Any] | None = None
    if isinstance(revision, dict):
        if isinstance(revision.get('manuscript'), dict):
            rev_analysis = analyze_consistency_network(revision, review=None, revision=None)
            rev_sum = rev_analysis['summary']
            revision_delta = {
                'mode': 'document_comparison',
                'revision_hash': rev_analysis['input_hash'],
                'conflict_claims_delta': rev_sum['conflict_claim_count'] - conflict_claims,
                'high_impact_findings_delta': rev_sum['high_impact_findings'] - high_impact,
                'dangling_refs_delta': (
                    rev_analysis['figure_table_audit']['summary']['dangling_count']
                    - figure_table_audit['summary']['dangling_count']
                ),
                'reproducibility_delta': (
                    rev_sum['reproducibility_detected'] - summary['reproducibility_detected']
                ),
            }
        elif isinstance(revision.get('items'), list):
            revision_delta = {
                'mode': 'revision_track_report',
                'tracked_items': len(revision['items']),
                'recheck_required': sum(
                    1 for item in revision['items']
                    if isinstance(item, dict) and item.get('recheck_required')
                ),
            }

    return {
        'ok': True,
        'schema_version': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'input_hash': digest(document),
        'manuscript_title': str((document.get('manuscript') or {}).get('title') or '未命名稿件'),
        'summary': summary,
        'sections': sections,
        'paragraph_sections': paragraph_sections,
        'figure_table_audit': figure_table_audit,
        'claim_matrix': claim_matrix,
        'impact_network': impact_network,
        'reproducibility_profile': reproducibility_profile,
        'revision_delta': revision_delta,
        'honesty_notice': HONESTY_NOTICE,
    }
