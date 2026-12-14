# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Deterministic 12-dimension pre-submission compliance & readiness analyzer.

Audits 12 concrete academic submission dimensions strictly from local structured
manuscript paragraphs, tables, references, experiment records, and Track A
deterministic review findings:
  - Zero LLM calls
  - Zero external network calls
  - Zero fabricated composite "paper score" or acceptance prediction
  - Explicit evidence anchors back to real manuscript paragraphs / findings
  - Ready-to-export Markdown pre-submission checklist
"""
from __future__ import annotations

import re
from typing import Any

from prototype.engine import review as run_deterministic_review

SCHEMA = 'lunheng.submission_readiness.v1'
HONESTY_NOTICE = '声明缺口提示不等于研究存在错误，仅用于投稿前自查补齐；不预测期刊录用结果。'

VALID_STATUSES = ('pass', 'attention', 'missing_declaration', 'not_applicable')
STATUS_LABELS = {
    'pass': '通过',
    'attention': '待修订',
    'missing_declaration': '未检出声明',
    'not_applicable': '不适用',
}
CATEGORY_LABELS = {
    'structure': '结构与引用',
    'consistency': '数值与统计一致性',
    'reproducibility': '可复现性与开源',
    'compliance': '伦理与合规声明',
    'closure': '审计工单闭环',
}

# --- Compiled deterministic regexes ---

_RE_OBJECTIVE_HEADING = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:abstract|introduction|background|overview|'
    r'problem\s+statement|motivation|objectives?|摘要|引言|绪论|研究背景|研究目标)\b',
    re.I,
)
_RE_OBJECTIVE_PROSE = re.compile(
    r'(?:\b(?:we\s+(?:present|introduce|propose|investigate|study|develop|design|construct|evaluate)|'
    r'this\s+(?:paper|article|work|study)\s+(?:presents?|introduces?|proposes?|investigates?|addresses?)|'
    r'our\s+(?:goal|objective|aim|contributions?))\b|'
    r'本文(?:提出|介绍|研究|构建|探讨|展示|旨在)|研究目标|研究目的)',
    re.I,
)
_RE_CONCLUSION_HEADING = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:conclusions?|discussion|summary|concluding\s+remarks|'
    r'discussion\s+and\s+conclusions?|conclusions?\s+and\s+future\s+work|'
    r'limitations?|结论|讨论|总结|结论与展望|讨论与结论)\b',
    re.I,
)
_RE_CONCLUSION_PROSE = re.compile(
    r'(?:\b(?:in\s+conclusion|to\s+conclude|we\s+conclude|in\s+summary|'
    r'our\s+findings\s+(?:demonstrate|suggest|show|reveal)|'
    r'experiments?\s+revealed?\s+that)\b|'
    r'综上所述|总结而言|本文总结|研究表明|实验结果表明)',
    re.I,
)

_RE_TABLE_DEF = re.compile(r'^(?:表|Tables?|Tab\.?)\s*(\d+)\b', re.I)
_RE_FIG_DEF = re.compile(r'^(?:图|Figures?|Figs?\.?)\s*(\d+)\b', re.I)
_RE_TABLE_REF_BLOCK = re.compile(
    r'(?:\b(?:Tables?|Tabs?\.?)\s*(\d+(?:\s*(?:,|and|&|[-–—]|to)\s*\d+)*)|'
    r'表\s*(\d+(?:\s*(?:、|,|和|与|至|[-–—])\s*\d+)*))',
    re.I,
)
_RE_FIG_REF_BLOCK = re.compile(
    r'(?:\b(?:Figures?|Figs?\.?)\s*(\d+(?:\s*(?:,|and|&|[-–—]|to)\s*\d+)*)|'
    r'图\s*(\d+(?:\s*(?:、|,|和|与|至|[-–—])\s*\d+)*))',
    re.I,
)

_RE_DOI = re.compile(r'\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b')
_RE_ARXIV = re.compile(r'\barXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?\b', re.I)
_RE_REF_HEADING = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:references?|bibliograph(?:y|ical\s+references?)|参考文献)\b',
    re.I,
)
_RE_INLINE_CITE = re.compile(r'\[[A-Za-z0-9_.:-]{2,40}(?:,\s*[A-Za-z0-9_.:-]{2,40})*\]|\\cite[a-z]*\{')

_REPRO_FACETS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        'dataset',
        '数据集/语料说明',
        re.compile(
            r'\b(?:datasets?|corpora|corpus|benchmarks?|cifar-?\d+|imagenet|squad|qasper|casimir|mnist|glue)\b|'
            r'数据集|语料库|基准测试集',
            re.I,
        ),
    ),
    (
        'split',
        '训练/验证/测试划分',
        re.compile(
            r'\b(?:train(?:ing)?\s*(?:/|and|,)?\s*(?:dev|val(?:idation)?|test)|data\s+splits?|'
            r'corpus\s+split|cross-?validation|\d+-?fold|test\s+(?:set|split|dataset)|'
            r'dev(?:elopment)?\s+set|held-?out)\b|'
            r'训练集|验证集|测试集|交叉验证|数据划分',
            re.I,
        ),
    ),
    (
        'metrics',
        '评估指标定义',
        re.compile(
            r'\b(?:accuracy|f1(?:\s*-?\s*score)?|answer-?f1|evidence-?f1|bleu|rouge(?:-[l12])?|'
            r'sari|bertscore|exact-?match|precision|recall|auc|roc|map|miou|perplexity|rmse|mae|'
            r'evaluation\s+metrics?)\b|'
            r'准确率|精确率|召回率|评估指标|评价指标',
            re.I,
        ),
    ),
    (
        'hyperparams_seed',
        '超参数/优化器/随机种子',
        re.compile(
            r'\b(?:hyper-?parameters?|learning\s+rate|batch\s+size|epochs?|optimi[sz]er|'
            r'adamw?|sgd|warmup|scheduler|dropout|weight\s+decay|random\s+seeds?|'
            r'temperature|beam\s+(?:search|size)|training\s+details)\b|'
            r'超参数|学习率|批大小|优化器|随机种子|迭代轮数',
            re.I,
        ),
    ),
    (
        'compute_env',
        '算力硬件与软件环境',
        re.compile(
            r'\b(?:gpus?|tpus?|v100|a100|a40|h100|rtx\s*\d+|nvidia|cuda|hpc\s+resources?|'
            r'hardware\s+(?:limitations?|environment|setup)|compute\s+(?:budget|resources?)|'
            r'pytorch|tensorflow|jax|huggingface|transformers\s+library|cpu|ram|memory\s+limit)\b|'
            r'显卡|算力|硬件环境|计算资源|运行环境',
            re.I,
        ),
    ),
)

_RE_AVAIL_HEADING_OR_PHRASE = re.compile(
    r'(?:\b(?:data\s+availability|code\s+availability|availability\s+of\s+(?:data|code|materials)|'
    r'reproducibility\s+statement|open-?source\s+(?:code|repository|dataset))\b|'
    r'数据可用性|代码可用性|数据与代码获取|开源代码|开源地址)',
    re.I,
)
_RE_REPO_URL = re.compile(
    r'https?://(?:www\.)?(?:github\.com|gitlab\.com|zenodo\.org|huggingface\.co|'
    r'osf\.io|figshare\.com|datadryad\.org|kaggle\.com|bitbucket\.org|allenai\.org)/[^\s)\]}"\'，。；]+',
    re.I,
)
_RE_RELEASE_LIVE = re.compile(
    r'(?:\b(?:(?:our\s+|the\s+)?(?:dataset|corpus|code|baseline\s+code|implementation|scripts?|models?)\s+'
    r'(?:is|are)\s+(?:publicly\s+|freely\s+|openly\s+)?available|'
    r'we\s+(?:release|released|make\s+(?:publicly\s+|freely\s+)?available)\s+(?:a\s+|an\s+|our\s+|the\s+)?'
    r'(?:[\w-]+\s+){0,4}(?:code|dataset|corpus|repository))\b|'
    r'(?:代码|数据(?:集)?|语料)(?:已|均已)?(?:公开|开源|免费获取))',
    re.I,
)
_RE_RELEASE_DEFERRED = re.compile(
    r'(?:\b(?:will\s+be\s+(?:made\s+)?(?:publicly\s+)?(?:available|released)\s+(?:upon|after)\s+'
    r'(?:acceptance|publication)|available\s+(?:from\s+the\s+(?:corresponding\s+)?authors?\s+)?upon\s+reasonable\s+request)\b|'
    r'(?:录用后|发表后)(?:公开|开源)|合理请求下提供)',
    re.I,
)

_RE_ETHICS = re.compile(
    r'(?:\b(?:ethic(?:s|al)\s+(?:considerations?|statement|approval|review|board|committee|issues?)|'
    r'institutional\s+review\s+board|\bIRB\b|broader\s+impact|human\s+subjects?|'
    r'informed\s+consent|annotator\s+(?:compensation|pay|wage|background|consent)|'
    r'minimum\s+wage|privacy\s+(?:protection|considerations?)|helsinki\s+declaration)\b|'
    r'伦理(?:审查|声明|考量|委员会|规范)|知情同意|人类受试者|社会影响|隐私保护)',
    re.I,
)

_RE_COI = re.compile(
    r'(?:\b(?:conflict(?:s)?\s+of\s+interest|competing\s+(?:financial\s+|non-?financial\s+)?interests?|'
    r'financial\s+disclosures?|declaration\s+of\s+(?:competing\s+)?interests?|'
    r'no\s+competing\s+interests?)\b|'
    r'利益冲突|竞争性利益|利益披露)',
    re.I,
)
_RE_FUNDING = re.compile(
    r'(?:\b(?:this\s+(?:work|research|study)\s+(?:was|is)\s+(?:partially\s+|partly\s+)?(?:supported|funded)|'
    r'funding\s+(?:statement|sources?|information|acknowledg)|'
    r'funded\s+by|supported\s+by\s+(?:the\s+)?(?:grant|national|nsf|nih|erc|anr|nsfc|horizon|genci)|'
    r'grant\s+(?:no\.?|number|#)|under\s+the\s+allocation)\b|'
    r'基金资助|资助项目|国家自然科学基金|本项目受.*资助)',
    re.I,
)

_RE_AUTHOR_CONTRIB = re.compile(
    r'(?:\b(?:author\s+contributions?|contributions?\s+of\s+(?:the\s+)?authors?|'
    r'CRediT\s+(?:authorship|contribution)|author\s+statement)\b|'
    r'作者贡献|贡献声明)',
    re.I,
)
_RE_ACK_HEADING = re.compile(
    r'^(?:\d+(?:\.\d+)*\.?\s*)?(?:acknowledg(?:e)?ments?|致谢|鸣谢)\b',
    re.I,
)
_RE_ACK_PROSE = re.compile(
    r'(?:\b(?:acknowledg(?:e)?ments?\s*[:：]|we\s+(?:would\s+like\s+to\s+)?(?:thank|acknowledge)|'
    r'gratefully\s+acknowledge|special\s+thanks\s+to)\b|致谢\s*[:：]|感谢.*(?:支持|帮助|资助))',
    re.I,
)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _status_bucket(status: Any) -> str:
    raw = str(status or '').strip().lower()
    if raw == 'confirmed':
        return 'confirmed'
    if raw in ('unverified', 'needs_verification', 'pending', 'pending_verification'):
        return 'needs_verification'
    if raw in ('resolved', 'clear', 'closed'):
        return 'resolved'
    return 'other'


def _snippet(text: str, start: int = 0, end: int | None = None, max_len: int = 150) -> str:
    clean = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not clean:
        return ''
    if end is not None and len(clean) > max_len:
        half = max_len // 2
        lo = max(0, start - half // 2)
        hi = min(len(clean), max(end + half // 2, lo + max_len))
        piece = clean[lo:hi].strip()
        if lo > 0:
            piece = '…' + piece
        if hi < len(clean):
            piece = piece + '…'
        return piece
    return clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + '…'


def _para_anchor(para: dict[str, Any], label: str | None = None, quote: str | None = None) -> dict[str, Any]:
    pid = str(para.get('id') or '')
    kind = 'table' if (para.get('table') or para.get('kind') == 'table') else 'paragraph'
    return {
        'kind': kind,
        'ref': pid,
        'paragraph_id': pid,
        'label': label or f'§{pid}',
        'quote': _snippet(quote if quote is not None else str(para.get('text') or '')),
    }


def _finding_anchors(finding: dict[str, Any], max_items: int = 3) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for anc in _as_list(finding.get('anchors')):
        if not isinstance(anc, dict):
            continue
        kind = str(anc.get('kind') or 'paragraph')
        ref = str(anc.get('ref') or anc.get('paragraph_id') or '')
        pid = anc.get('paragraph_id')
        if not pid and kind == 'paragraph' and ref:
            pid = ref
        key = (kind, ref)
        if not ref or key in seen:
            continue
        seen.add(key)
        out.append({
            'kind': kind,
            'ref': ref,
            'paragraph_id': str(pid) if isinstance(pid, str) and pid.strip() else None,
            'label': str(anc.get('label') or (f'§{pid}' if pid else ref)),
            'quote': _snippet(str(anc.get('context_quote') or anc.get('quote') or finding.get('title') or '')),
        })
        if len(out) >= max_items:
            break
    if not out and finding.get('id'):
        out.append({
            'kind': 'finding',
            'ref': str(finding['id']),
            'paragraph_id': None,
            'label': str(finding.get('id')),
            'quote': _snippet(str(finding.get('title') or '')),
        })
    return out


def _dedupe_anchors(anchors: list[dict[str, Any]], max_items: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for anc in anchors:
        key = (str(anc.get('kind') or ''), str(anc.get('ref') or ''))
        if key in seen or not key[1]:
            continue
        seen.add(key)
        out.append(anc)
        if len(out) >= max_items:
            break
    return out


def _expand_num_list(spec: str) -> list[str]:
    """Expand '1, 2 and 3' or '1-3' into ['1', '2', '3'] safely (capped range <= 20)."""
    nums: list[str] = []
    for chunk in re.split(r'\s*(?:,|、|and|&|和|与)\s*', spec.strip(), flags=re.I):
        chunk = chunk.strip()
        if not chunk:
            continue
        rng = re.fullmatch(r'(\d+)\s*(?:[-–—]|to|至)\s*(\d+)', chunk, flags=re.I)
        if rng:
            a, b = int(rng.group(1)), int(rng.group(2))
            if 0 < a <= b and (b - a) <= 20:
                nums.extend(str(n) for n in range(a, b + 1))
                continue
        for m in re.finditer(r'\d+', chunk):
            nums.append(str(int(m.group(0))))
    return nums


def _extract_role_checks(review: dict[str, Any] | None, role_id: str) -> dict[str, str]:
    if not isinstance(review, dict):
        return {}
    for role in _as_list(review.get('roles')):
        if isinstance(role, dict) and role.get('id') == role_id:
            checks = role.get('checks')
            return dict(checks) if isinstance(checks, dict) else {}
    return {}


def _has_role_executed(review: dict[str, Any] | None, role_id: str) -> bool:
    if not isinstance(review, dict):
        return False
    return any(isinstance(r, dict) and r.get('id') == role_id for r in _as_list(review.get('roles')))


def _dim(
    dim_id: str,
    title: str,
    category: str,
    status: str,
    evidence_anchors: list[dict[str, Any]],
    detail: str,
    action_hint: str,
) -> dict[str, Any]:
    assert status in VALID_STATUSES
    return {
        'id': dim_id,
        'title': title,
        'category': category,
        'category_label': CATEGORY_LABELS.get(category, category),
        'status': status,
        'status_label': STATUS_LABELS[status],
        'evidence_anchors': _dedupe_anchors(evidence_anchors),
        'detail': detail,
        'action_hint': action_hint,
    }


def _check_objective_conclusion(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    obj_anchor: dict[str, Any] | None = None
    concl_anchor: dict[str, Any] | None = None
    has_obj_heading = False
    has_concl_heading = False

    non_table = [p for p in paragraphs if not (p.get('table') or p.get('kind') == 'table')]

    for idx, p in enumerate(non_table):
        text = str(p.get('text') or '').strip()
        is_heading = p.get('kind') == 'heading' or (len(text) <= 80 and '\n' not in text)
        if not has_obj_heading and is_heading and _RE_OBJECTIVE_HEADING.search(text):
            has_obj_heading = True
            obj_anchor = _para_anchor(p, label=f'§{p["id"]}（摘要/引言标题）')
        if not has_concl_heading and is_heading and _RE_CONCLUSION_HEADING.search(text):
            has_concl_heading = True
            concl_anchor = _para_anchor(p, label=f'§{p["id"]}（结论/讨论标题）')

    if obj_anchor is None:
        for p in non_table[:6]:
            m = _RE_OBJECTIVE_PROSE.search(str(p.get('text') or ''))
            if m:
                obj_anchor = _para_anchor(p, label=f'§{p["id"]}（研究目标表述）', quote=_snippet(p['text'], m.start(), m.end()))
                break

    if concl_anchor is None and non_table:
        tail_start = max(0, len(non_table) - max(6, len(non_table) // 3))
        for p in non_table[tail_start:]:
            m = _RE_CONCLUSION_PROSE.search(str(p.get('text') or ''))
            if m:
                concl_anchor = _para_anchor(p, label=f'§{p["id"]}（结论表述）', quote=_snippet(p['text'], m.start(), m.end()))
                break

    anchors = [a for a in (obj_anchor, concl_anchor) if a is not None]
    if obj_anchor and concl_anchor:
        if has_obj_heading or has_concl_heading or len(non_table) >= 6:
            return _dim(
                'objective_conclusion_presence',
                '研究目标与结论结构完整度',
                'structure',
                'pass',
                anchors,
                '已检出摘要/引言研究目标与结论/讨论部分，稿件首尾论证结构闭环。',
                '投稿前确认摘要与结论中的核心发现、范围限定保持一致。',
            )
    if obj_anchor or concl_anchor:
        missing_part = '结论/讨论章节' if obj_anchor else '摘要/引言研究目标'
        return _dim(
            'objective_conclusion_presence',
            '研究目标与结论结构完整度',
            'structure',
            'attention',
            anchors,
            f'已检出部分结构线索，但缺少明确的{missing_part}（当前共 {len(non_table)} 段正文）。',
            f'补充清晰的{missing_part}并核对摘要目标与最终结论的对应关系。',
        )
    return _dim(
        'objective_conclusion_presence',
        '研究目标与结论结构完整度',
        'structure',
        'missing_declaration',
        [],
        '未在当前提取正文中检出明确的摘要/引言研究目标或结论/讨论章节。',
        '确认稿件完整导入（未遗漏首尾页），并补齐研究目标与结论小节。',
    )


def _check_sample_size_consistency(
    document: dict[str, Any],
    review: dict[str, Any] | None,
) -> dict[str, Any]:
    findings = _as_list((review or {}).get('findings'))
    sample_findings = [
        f for f in findings
        if isinstance(f, dict) and (
            f.get('id') == 'data.leakage'
            or str(f.get('id') or '').startswith((
                'ledger.count_conflict.',
                'ledger.partition.',
                'ledger.table_partition.',
                'ledger.table_conflict.sample.',
                'ledger.table_conflict.correct.',
            ))
        )
    ]

    confirmed = [f for f in sample_findings if _status_bucket(f.get('status')) == 'confirmed']
    ledger_unverified = [
        f for f in sample_findings
        if _status_bucket(f.get('status')) == 'needs_verification'
        and str(f.get('id') or '').startswith('ledger.')
    ]
    data_unverified = [
        f for f in sample_findings
        if _status_bucket(f.get('status')) == 'needs_verification'
        and f.get('id') == 'data.leakage'
    ]
    resolved = [f for f in sample_findings if _status_bucket(f.get('status')) == 'resolved']
    data_checks = _extract_role_checks(review, 'data')
    ledger_checks = _extract_role_checks(review, 'ledger')

    if confirmed:
        anchors: list[dict[str, Any]] = []
        for f in confirmed:
            anchors.extend(_finding_anchors(f, max_items=2))
        titles = '；'.join(f'{f.get("title")}（{f.get("id")}）' for f in confirmed[:3])
        return _dim(
            'sample_size_consistency',
            '样本量与数据划分一致性',
            'consistency',
            'attention',
            anchors,
            f'Track A 检出 {len(confirmed)} 项已确认的样本量/划分冲突：{titles}。',
            '逐处核对正文与表格中的训练/验证/测试样本量，若指不同规模子集须在紧邻位置明确限定词，或排除训练测试集样本交集。',
        )

    if ledger_unverified:
        anchors = []
        for f in ledger_unverified:
            anchors.extend(_finding_anchors(f, max_items=2))
        return _dim(
            'sample_size_consistency',
            '样本量与数据划分一致性',
            'consistency',
            'attention',
            anchors,
            f'Track A 数值账本存在 {len(ledger_unverified)} 项样本量/划分待核实事项，需人工确认是否指同一划分。',
            '在正文或表注中明确各数据划分的互斥性与合计口径。',
        )

    exp = _as_dict(document.get('experiment'))
    has_split_records = bool(_as_list(exp.get('train_ids')) and _as_list(exp.get('test_rows')))

    if data_checks.get('data.leakage') == 'clear' or any(f.get('id') == 'data.leakage' for f in resolved):
        clear_ledger_counts = [
            k for k, v in ledger_checks.items()
            if v == 'clear' and k.startswith(('ledger.count_conflict.', 'ledger.partition.', 'ledger.table_partition.'))
        ]
        note = f'（账本另通过 {len(clear_ledger_counts)} 项样本量规则）' if clear_ledger_counts else ''
        return _dim(
            'sample_size_consistency',
            '样本量与数据划分一致性',
            'consistency',
            'pass',
            [],
            f'训练集与测试集 ID 互斥核验通过，且正文/表格未触发样本量冲突{note}。',
            '若后续新增外部测试集或重新切分样本，请重新运行本机核查。',
        )

    if data_unverified or not has_split_records:
        anchors = []
        for f in data_unverified:
            anchors.extend(_finding_anchors(f, max_items=2))
        return _dim(
            'sample_size_consistency',
            '样本量与数据划分一致性',
            'consistency',
            'missing_declaration',
            anchors,
            '正文未触发已确认的样本量冲突，但尚未提供逐行 train/test ID 清单，无法完成数据泄漏独立性复核。',
            '可在“导入与核查设置”附带实验 CSV（含 id、split 列）以完成训练集/测试集交集检查。',
        )

    return _dim(
        'sample_size_consistency',
        '样本量与数据划分一致性',
        'consistency',
        'pass',
        [],
        '当前样本量与数据划分检查未发现冲突。',
        '保持正文、表格与实验记录中的样本数口径一致。',
    )


def _check_table_prose_consistency(
    paragraphs: list[dict[str, Any]],
    review: dict[str, Any] | None,
) -> dict[str, Any]:
    table_pids = {
        str(p['id']) for p in paragraphs
        if p.get('id') and (p.get('table') or p.get('kind') == 'table')
    }
    prose_pids = {
        str(p['id']) for p in paragraphs
        if p.get('id') and str(p['id']) not in table_pids
    }

    findings = _as_list((review or {}).get('findings'))
    ledger_checks = _extract_role_checks(review, 'ledger')

    def is_table_prose_finding(f: dict[str, Any]) -> bool:
        fid = str(f.get('id') or '')
        if not fid.startswith('ledger.table_conflict.'):
            return False
        title = str(f.get('title') or '')
        if '正文与表格' in title:
            return True
        if '两处表格' in title:
            return False
        anchor_pids = {
            str(a.get('paragraph_id') or a.get('ref') or '')
            for a in _as_list(f.get('anchors'))
            if isinstance(a, dict)
        }
        has_tbl = bool(anchor_pids & table_pids)
        has_prose = bool(anchor_pids & prose_pids)
        if has_tbl and has_prose:
            return True
        return _status_bucket(f.get('status')) == 'confirmed'

    tp_open: list[dict[str, Any]] = []
    tp_resolved: list[dict[str, Any]] = []
    table_to_table_unverified: list[dict[str, Any]] = []

    for f in findings:
        if not isinstance(f, dict):
            continue
        fid = str(f.get('id') or '')
        if not fid.startswith('ledger.table_conflict.'):
            continue
        bucket = _status_bucket(f.get('status'))
        if is_table_prose_finding(f):
            if bucket in ('confirmed', 'needs_verification'):
                tp_open.append(f)
            elif bucket == 'resolved':
                tp_resolved.append(f)
        elif bucket == 'needs_verification':
            table_to_table_unverified.append(f)

    if tp_open:
        anchors: list[dict[str, Any]] = []
        for f in tp_open:
            anchors.extend(_finding_anchors(f, max_items=3))
        summary_titles = '；'.join(f'{f.get("title")}（{f.get("id")}）' for f in tp_open[:3])
        return _dim(
            'table_prose_consistency',
            '表格与正文数值一致性',
            'consistency',
            'attention',
            anchors,
            f'Track A 检出 {len(tp_open)} 项表格与正文数值不一致：{summary_titles}。',
            '点击上方证据锚点核对正文句与对应表格单元格，统一报告值或注明不同实验条件后复审。',
        )

    clear_table_checks = [
        k for k, v in ledger_checks.items()
        if k.startswith('ledger.table_conflict.') and v == 'clear'
    ]
    if not table_pids and not clear_table_checks and not tp_resolved:
        return _dim(
            'table_prose_consistency',
            '表格与正文数值一致性',
            'consistency',
            'not_applicable',
            [],
            '当前稿件未提取到结构化表格，表格与正文数值交叉核对不适用。',
            '若原稿含表格但被转为纯文本，请优先导入 LaTeX 源码或 Word（.docx）以启用单元格级核查。',
        )

    if not _has_role_executed(review, 'ledger'):
        return _dim(
            'table_prose_consistency',
            '表格与正文数值一致性',
            'consistency',
            'missing_declaration',
            [],
            f'稿件含 {len(table_pids)} 张结构化表格，但尚未执行 Track A 数值一致性审查。',
            '请先在“证据预审”执行本机核查以完成表格-正文一致性比对。',
        )

    anchors = []
    for p in paragraphs:
        if str(p.get('id') or '') in table_pids:
            anchors.append(_para_anchor(p, label=f'表格 §{p["id"]}'))
            if len(anchors) >= 2:
                break
    extra = ''
    if clear_table_checks or tp_resolved:
        closed_n = len(set(clear_table_checks) | {str(f.get('id')) for f in tp_resolved})
        extra += f'已复核并确认一致的表格对照项共 {closed_n} 项。'
    if table_to_table_unverified:
        extra += f'（注：另检出 {len(table_to_table_unverified)} 项跨表待人工核实项，已在工单池单列。）'
    return _dim(
        'table_prose_consistency',
        '表格与正文数值一致性',
        'consistency',
        'pass',
        anchors,
        f'已对 {len(table_pids)} 张结构化表格执行 Track A 正文-表格数值核对，未发现正文与表格数值冲突。{extra}',
        '若后续修改表格或摘要数字，请重新执行定向复审保持同步。',
    )


def _check_statistical_recomputation(
    document: dict[str, Any],
    review: dict[str, Any] | None,
) -> dict[str, Any]:
    findings = _as_list((review or {}).get('findings'))
    stat_findings = [
        f for f in findings
        if isinstance(f, dict) and (
            f.get('role') == 'statistics'
            or str(f.get('id') or '').startswith(('statistics.', 'ledger.ratio.', 'ledger.significance.'))
        )
    ]
    confirmed = [f for f in stat_findings if _status_bucket(f.get('status')) == 'confirmed']
    ledger_unverified = [
        f for f in stat_findings
        if _status_bucket(f.get('status')) == 'needs_verification'
        and str(f.get('id') or '').startswith('ledger.')
    ]
    stat_checks = _extract_role_checks(review, 'statistics')
    resolved_stat = any(
        f.get('id') == 'statistics.accuracy' and _status_bucket(f.get('status')) == 'resolved'
        for f in stat_findings
    )

    if confirmed:
        anchors: list[dict[str, Any]] = []
        for f in confirmed:
            anchors.extend(_finding_anchors(f, max_items=2))
        titles = '；'.join(str(f.get('title') or f.get('id')) for f in confirmed[:3])
        return _dim(
            'statistical_recomputation',
            '统计指标复算与逐行数据覆盖',
            'consistency',
            'attention',
            anchors,
            f'Track A 检出 {len(confirmed)} 项统计复算或显著性方向冲突：{titles}。',
            '核对逐行预测记录、四舍五入精度或 p 值显著性表述，修正表格与正文后再复核。',
        )

    if ledger_unverified:
        anchors = []
        for f in ledger_unverified:
            anchors.extend(_finding_anchors(f, max_items=2))
        return _dim(
            'statistical_recomputation',
            '统计指标复算与逐行数据覆盖',
            'consistency',
            'attention',
            anchors,
            f'存在 {len(ledger_unverified)} 项比例或显著性表述待人工复核。',
            '补充明确的分母、检验阈值或统计检验方法说明。',
        )

    exp = _as_dict(document.get('experiment'))
    test_rows = _as_list(exp.get('test_rows'))
    reported = exp.get('reported_accuracy')

    if stat_checks.get('statistics.accuracy') == 'clear' or resolved_stat:
        return _dim(
            'statistical_recomputation',
            '统计指标复算与逐行数据覆盖',
            'consistency',
            'pass',
            [],
            f'已基于 {len(test_rows)} 条逐行测试记录完成精确有理数复算，与报告准确率（{reported}）相容且无显著性方向矛盾。',
            '建议在正文中同时报告置信区间或多次随机种子波动范围。',
        )

    return _dim(
        'statistical_recomputation',
        '统计指标复算与逐行数据覆盖',
        'consistency',
        'missing_declaration',
        [],
        f'当前结构化实验记录含 {len(test_rows)} 条逐行预测，报告准确率为'
        f'{"未提供" if reported is None else reported}，尚无法执行独立逐行混淆矩阵复算。',
        '如需程序独立复算指标，请上传实验 CSV（含 id、split、y_true、y_pred）并在“确认实验信息”填写报告值。',
    )


def _check_figure_table_references(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    defined_tables: dict[str, dict[str, Any]] = {}
    defined_figs: dict[str, dict[str, Any]] = {}
    cited_tables: dict[str, dict[str, Any]] = {}
    cited_figs: dict[str, dict[str, Any]] = {}

    for p in paragraphs:
        pid = str(p.get('id') or '')
        text = str(p.get('text') or '').strip()
        kind = p.get('kind')
        tbl = p.get('table')

        if tbl or kind == 'table':
            num = str(_as_dict(tbl).get('number') or '').strip()
            if not num:
                m = _RE_TABLE_DEF.match(text)
                if m:
                    num = str(int(m.group(1)))
            if num:
                defined_tables.setdefault(num, p)
            # A table caption itself may reference another table (e.g. "from Table 2"), so scan caption line only
            first_line = text.split('\n', 1)[0]
            rest = _RE_TABLE_DEF.sub('', first_line, count=1)
            for m in _RE_TABLE_REF_BLOCK.finditer(rest):
                spec = m.group(1) or m.group(2) or ''
                for n in _expand_num_list(spec):
                    if n != num:
                        cited_tables.setdefault(n, p)
            for m in _RE_FIG_REF_BLOCK.finditer(rest):
                spec = m.group(1) or m.group(2) or ''
                for n in _expand_num_list(spec):
                    cited_figs.setdefault(n, p)
            continue

        if kind == 'caption':
            m_fig = _RE_FIG_DEF.match(text)
            if m_fig:
                defined_figs.setdefault(str(int(m_fig.group(1))), p)
                continue
            m_tab = _RE_TABLE_DEF.match(text)
            if m_tab:
                defined_tables.setdefault(str(int(m_tab.group(1))), p)
                continue

        # Prose scanning
        for m in _RE_TABLE_REF_BLOCK.finditer(text):
            spec = m.group(1) or m.group(2) or ''
            for n in _expand_num_list(spec):
                cited_tables.setdefault(n, p)
        for m in _RE_FIG_REF_BLOCK.finditer(text):
            spec = m.group(1) or m.group(2) or ''
            for n in _expand_num_list(spec):
                cited_figs.setdefault(n, p)

    if not defined_tables and not defined_figs and not cited_tables and not cited_figs:
        return _dim(
            'figure_table_references',
            '图表编号与正文交叉引用完整性',
            'structure',
            'not_applicable',
            [],
            '未在稿件中检出图表定义或正文图表编号引用。',
            '若稿件包含图表，请确认已采用标准“表 N / Table N / 图 N / Figure N”编号。',
        )

    uncited_tables = sorted(set(defined_tables) - set(cited_tables), key=int)
    dangling_tables = sorted(set(cited_tables) - set(defined_tables), key=int)
    uncited_figs = sorted(set(defined_figs) - set(cited_figs), key=int)
    dangling_figs = sorted(set(cited_figs) - set(defined_figs), key=int)

    issues: list[str] = []
    anchors: list[dict[str, Any]] = []
    if uncited_tables:
        issues.append('正文未引用表格：表 ' + '、'.join(uncited_tables))
        for n in uncited_tables[:2]:
            anchors.append(_para_anchor(defined_tables[n], label=f'未引用表 {n}（§{defined_tables[n]["id"]}）'))
    if dangling_tables:
        issues.append('疑似悬空表格引用：表 ' + '、'.join(dangling_tables))
        for n in dangling_tables[:2]:
            anchors.append(_para_anchor(cited_tables[n], label=f'引用表 {n}（§{cited_tables[n]["id"]}）'))
    if uncited_figs:
        issues.append('正文未引用图件：图 ' + '、'.join(uncited_figs))
        for n in uncited_figs[:2]:
            anchors.append(_para_anchor(defined_figs[n], label=f'未引用图 {n}（§{defined_figs[n]["id"]}）'))
    if dangling_figs:
        issues.append('疑似悬空图件引用：图 ' + '、'.join(dangling_figs))
        for n in dangling_figs[:2]:
            anchors.append(_para_anchor(cited_figs[n], label=f'引用图 {n}（§{cited_figs[n]["id"]}）'))

    if issues:
        return _dim(
            'figure_table_references',
            '图表编号与正文交叉引用完整性',
            'structure',
            'attention',
            anchors,
            f'共检出 {len(defined_tables)} 张表、{len(defined_figs)} 幅图；发现交叉引用缺口：{"；".join(issues)}。',
            '为所有图件和表格补齐正文交叉引用，并核对是否存在编号错位或附录图表未并入主文件。',
        )

    sample_anchors = [
        _para_anchor(p, label=f'表 {n}（§{p["id"]}）') for n, p in list(defined_tables.items())[:2]
    ] + [
        _para_anchor(p, label=f'图 {n}（§{p["id"]}）') for n, p in list(defined_figs.items())[:2]
    ]
    return _dim(
        'figure_table_references',
        '图表编号与正文交叉引用完整性',
        'structure',
        'pass',
        sample_anchors,
        f'已检出 {len(defined_tables)} 张表与 {len(defined_figs)} 幅图，全部在正文中存在对应引用，未发现悬空编号。',
        '最终排版后再次核对跨章节 \\ref 编号无 “??” 占位符。',
    )


def _check_reference_metadata(
    document: dict[str, Any],
    paragraphs: list[dict[str, Any]],
) -> dict[str, Any]:
    refs = [r for r in _as_list(document.get('references')) if isinstance(r, dict)]
    ref_paras = [p for p in paragraphs if p.get('kind') == 'reference']
    ref_heading = next(
        (p for p in paragraphs if _RE_REF_HEADING.search(str(p.get('text') or '').strip()) and len(str(p.get('text') or '')) <= 80),
        None,
    )
    has_inline_cites = any(_RE_INLINE_CITE.search(str(p.get('text') or '')) for p in paragraphs[:60])

    if not refs:
        anchors = []
        if ref_heading is not None:
            anchors.append(_para_anchor(ref_heading, label=f'§{ref_heading["id"]}（参考文献标题）'))
        elif ref_paras:
            anchors.append(_para_anchor(ref_paras[0], label=f'§{ref_paras[0]["id"]}（参考文献条目）'))
        if ref_paras or ref_heading or has_inline_cites:
            return _dim(
                'reference_metadata_completeness',
                '参考文献元数据与标识符完整性',
                'compliance',
                'missing_declaration',
                anchors,
                f'正文检出引文标记或参考文献章节（{len(ref_paras)} 条文本引文），但尚未提取结构化 DOI/arXiv 元数据条目。',
                '在稿件中补充标准 DOI/arXiv 标识符，或导入含 BibTeX/结构化引文记录后运行 Crossref 元数据核验。',
            )
        return _dim(
            'reference_metadata_completeness',
            '参考文献元数据与标识符完整性',
            'compliance',
            'missing_declaration',
            [],
            '未检出结构化参考文献列表或 DOI/arXiv 标识符。',
            '确认参考文献列表已包含在提交稿件中，并检查关键引文的 DOI、年份和作者拼写。',
        )

    missing_id_refs: list[dict[str, Any]] = []
    missing_title_refs: list[dict[str, Any]] = []
    seen_dois: dict[str, str] = {}
    dup_dois: list[str] = []
    seen_titles: dict[str, str] = {}
    dup_titles: list[str] = []
    with_identifier = 0

    for ref in refs:
        rid = str(ref.get('id') or '?')
        doi = str(ref.get('doi') or '').strip()
        title = str(ref.get('title') or '').strip()
        blob = ' '.join(str(ref.get(k) or '') for k in ('doi', 'url', 'arxiv', 'title', 'excerpt', 'provenance'))
        has_doi = bool(_RE_DOI.search(doi or blob))
        has_arxiv = bool(_RE_ARXIV.search(blob))
        if has_doi or has_arxiv:
            with_identifier += 1
            if has_doi:
                norm_doi = _RE_DOI.search(doi or blob).group(0).lower()
                if norm_doi in seen_dois:
                    dup_dois.append(norm_doi)
                else:
                    seen_dois[norm_doi] = rid
        else:
            missing_id_refs.append(ref)
        if not title:
            missing_title_refs.append(ref)
        else:
            norm_title = re.sub(r'\W+', ' ', title.lower()).strip()
            if norm_title and norm_title in seen_titles:
                dup_titles.append(title[:60])
            elif norm_title:
                seen_titles[norm_title] = rid

    anchors: list[dict[str, Any]] = []
    for ref in (missing_id_refs + missing_title_refs)[:3] or refs[:2]:
        pid = ref.get('paragraph_id')
        anchors.append({
            'kind': 'paragraph' if pid else 'reference',
            'ref': str(pid or ref.get('id') or ''),
            'paragraph_id': str(pid) if pid else None,
            'label': f'引文 {ref.get("id")}' + (f'（§{pid}）' if pid else ''),
            'quote': _snippet(str(ref.get('title') or ref.get('doi') or '未填写标题与 DOI')),
        })

    problems: list[str] = []
    if dup_dois:
        problems.append(f'存在 {len(dup_dois)} 条重复 DOI')
    if dup_titles:
        problems.append(f'存在 {len(dup_titles)} 条重复标题')
    if missing_id_refs:
        problems.append(f'{len(missing_id_refs)}/{len(refs)} 条缺少 DOI/arXiv 标识符')
    if missing_title_refs:
        problems.append(f'{len(missing_title_refs)}/{len(refs)} 条缺少结构化标题字段')

    if problems:
        return _dim(
            'reference_metadata_completeness',
            '参考文献元数据与标识符完整性',
            'compliance',
            'attention',
            anchors,
            f'共检出 {len(refs)} 条结构化引文（{with_identifier}/{len(refs)} 条带 DOI/arXiv）；{"，".join(problems)}。',
            '补全缺失的文献标题与 DOI/arXiv 标识符，去重并在“联网与模型”页执行 Crossref 元数据核验。',
        )

    return _dim(
        'reference_metadata_completeness',
        '参考文献元数据与标识符完整性',
        'compliance',
        'pass',
        anchors,
        f'全部 {len(refs)} 条结构化引文均包含标题与 DOI/arXiv 标识符，且未发现重复条目。',
        '如需核验标题/年份与 Crossref 一致性，可在“联网与模型”页手动发起 DOI 核验。',
    )


def _check_reproducibility_details(
    document: dict[str, Any],
    paragraphs: list[dict[str, Any]],
) -> dict[str, Any]:
    matched_labels: list[str] = []
    missing_labels: list[str] = []
    anchors: list[dict[str, Any]] = []

    exp = _as_dict(document.get('experiment'))
    has_exp_rows = bool(_as_list(exp.get('test_rows')) or _as_list(exp.get('train_ids')))

    for key, label, pattern in _REPRO_FACETS:
        found_para: dict[str, Any] | None = None
        found_match: re.Match[str] | None = None
        for p in paragraphs:
            m = pattern.search(str(p.get('text') or ''))
            if m:
                found_para = p
                found_match = m
                break
        if found_para is not None and found_match is not None:
            matched_labels.append(label)
            anchors.append(
                _para_anchor(
                    found_para,
                    label=f'{label}（§{found_para["id"]}）',
                    quote=_snippet(found_para['text'], found_match.start(), found_match.end()),
                )
            )
        elif key == 'split' and has_exp_rows:
            matched_labels.append(label)
        else:
            missing_labels.append(label)

    hit = len(matched_labels)
    total = len(_REPRO_FACETS)
    if hit >= 4:
        miss_note = f'；未检出：{"、".join(missing_labels)}' if missing_labels else ''
        return _dim(
            'reproducibility_details',
            '实验可复现性要素完备度',
            'reproducibility',
            'pass',
            anchors,
            f'已检出 {hit}/{total} 项复现关键要素（{"、".join(matched_labels)}）{miss_note}。',
            '对照目标期刊/会议 Reproducibility Checklist，确认随机种子、运行环境与关键超参数数值完整。',
        )
    if hit >= 2:
        return _dim(
            'reproducibility_details',
            '实验可复现性要素完备度',
            'reproducibility',
            'attention',
            anchors,
            f'仅检出 {hit}/{total} 项复现要素（已有：{"、".join(matched_labels)}；缺少：{"、".join(missing_labels)}）。',
            f'建议在实验设置或附录中补齐：{"、".join(missing_labels)}。',
        )
    return _dim(
        'reproducibility_details',
        '实验可复现性要素完备度',
        'reproducibility',
        'missing_declaration',
        anchors,
        f'当前正文仅检出 {hit}/{total} 项实验可复现性要素。',
        '补充数据集来源、划分方式、评价指标、关键超参数/随机种子及硬件环境说明。',
    )


def _check_data_code_availability(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    url_anchors: list[dict[str, Any]] = []
    live_anchors: list[dict[str, Any]] = []
    deferred_anchors: list[dict[str, Any]] = []

    for p in paragraphs:
        text = str(p.get('text') or '')
        m_url = _RE_REPO_URL.search(text)
        if m_url:
            url_anchors.append(
                _para_anchor(p, label=f'开源/仓库链接（§{p["id"]}）', quote=_snippet(text, m_url.start(), m_url.end()))
            )
            continue
        m_head = _RE_AVAIL_HEADING_OR_PHRASE.search(text)
        m_live = _RE_RELEASE_LIVE.search(text)
        m_def = _RE_RELEASE_DEFERRED.search(text)
        if m_head or m_live:
            m = m_head or m_live
            assert m is not None
            live_anchors.append(
                _para_anchor(p, label=f'可用性声明（§{p["id"]}）', quote=_snippet(text, m.start(), m.end()))
            )
        elif m_def:
            deferred_anchors.append(
                _para_anchor(p, label=f'延后公开声明（§{p["id"]}）', quote=_snippet(text, m_def.start(), m_def.end()))
            )

    if url_anchors or live_anchors:
        anchors = (url_anchors + live_anchors)[:3]
        url_note = f'并定位到 {len(url_anchors)} 处公开仓库/平台链接' if url_anchors else '但尚未附具体仓库 URL/Zenodo DOI'
        return _dim(
            'data_code_availability',
            '数据与代码可用性声明',
            'reproducibility',
            'pass',
            anchors,
            f'已检出数据或代码可用性声明（{url_note}）。',
            '投稿前检查匿名评审双盲要求（是否需替换作者机构链接为匿名仓库），定稿前补齐永久归档 DOI。',
        )
    if deferred_anchors:
        return _dim(
            'data_code_availability',
            '数据与代码可用性声明',
            'reproducibility',
            'attention',
            deferred_anchors[:2],
            '仅检出“录用后公开/依合理请求提供”类延后可用性表述，未附可复核的数据或代码访问入口。',
            '若目标期刊要求评审期可复现，建议提供匿名代码包或明确说明数据受限原因。',
        )
    return _dim(
        'data_code_availability',
        '数据与代码可用性声明',
        'reproducibility',
        'missing_declaration',
        [],
        '未在稿件中检出 Data Availability / Code Availability 声明或 GitHub/Zenodo/HuggingFace 等访问链接。',
        '新增独立“数据与代码可用性”小节，明确公开仓库、归档 DOI 或合法受限访问条件。',
    )


def _check_ethics_irb(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    anchors: list[dict[str, Any]] = []
    for p in paragraphs:
        text = str(p.get('text') or '')
        m = _RE_ETHICS.search(text)
        if m:
            anchors.append(
                _para_anchor(p, label=f'伦理/影响声明（§{p["id"]}）', quote=_snippet(text, m.start(), m.end()))
            )
            if len(anchors) >= 3:
                break
    if anchors:
        return _dim(
            'ethics_irb_statement',
            '伦理审查、IRB 与社会影响声明',
            'compliance',
            'pass',
            anchors,
            f'已检出 {len(anchors)} 处伦理考量、IRB/知情同意或社会影响相关表述。',
            '涉及人类受试者、临床数据或众包标注时，请核对审批编号、知情同意与薪酬合规说明。',
        )
    return _dim(
        'ethics_irb_statement',
        '伦理审查、IRB 与社会影响声明',
        'compliance',
        'missing_declaration',
        [],
        '未检出伦理审查（Ethics/IRB）、人类受试者保护或社会影响（Broader Impact）声明。',
        '如涉及人/动物/隐私数据请补齐伦理审批信息；如不涉及，建议按期刊模板补充“不适用”说明。',
    )


def _check_conflict_of_interest(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    coi_anchors: list[dict[str, Any]] = []
    funding_anchors: list[dict[str, Any]] = []

    for p in paragraphs:
        text = str(p.get('text') or '')
        m_coi = _RE_COI.search(text)
        if m_coi and len(coi_anchors) < 2:
            coi_anchors.append(
                _para_anchor(p, label=f'利益冲突披露（§{p["id"]}）', quote=_snippet(text, m_coi.start(), m_coi.end()))
            )
        m_fund = _RE_FUNDING.search(text)
        if m_fund and len(funding_anchors) < 2:
            funding_anchors.append(
                _para_anchor(p, label=f'基金资助披露（§{p["id"]}）', quote=_snippet(text, m_fund.start(), m_fund.end()))
            )

    if coi_anchors and funding_anchors:
        return _dim(
            'conflict_of_interest',
            '利益冲突与基金资助披露',
            'compliance',
            'pass',
            coi_anchors + funding_anchors,
            '已同时检出利益冲突（Competing Interests / COI）声明与基金资助披露。',
            '确认所有作者的商业关联、专利及资助编号与投稿系统填写完全一致。',
        )
    if coi_anchors:
        return _dim(
            'conflict_of_interest',
            '利益冲突与基金资助披露',
            'compliance',
            'pass',
            coi_anchors,
            '已检出明确的利益冲突（Competing Interests / COI）披露；正文未单独检出基金资助编号。',
            '如有项目资助请补充基金号；若无外部资助可保留“无专项资助”声明。',
        )
    if funding_anchors:
        return _dim(
            'conflict_of_interest',
            '利益冲突与基金资助披露',
            'compliance',
            'attention',
            funding_anchors,
            '已检出基金资助信息，但未检出明确的利益冲突（Conflict of Interest / Competing Interests）声明。',
            '多数期刊要求独立写明“The authors declare no competing interests”或披露潜在冲突，请补充。',
        )
    return _dim(
        'conflict_of_interest',
        '利益冲突与基金资助披露',
        'compliance',
        'missing_declaration',
        [],
        '未检出利益冲突（COI）声明与基金资助（Funding）披露。',
        '定稿（非双盲阶段或独立声明文件）前请按期刊规范补充利益冲突与资助信息。',
    )


def _check_author_contributions(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    contrib_anchors: list[dict[str, Any]] = []
    ack_anchors: list[dict[str, Any]] = []

    for p in paragraphs:
        text = str(p.get('text') or '').strip()
        m_c = _RE_AUTHOR_CONTRIB.search(text)
        if m_c and len(contrib_anchors) < 2:
            contrib_anchors.append(
                _para_anchor(p, label=f'作者贡献声明（§{p["id"]}）', quote=_snippet(text, m_c.start(), m_c.end()))
            )
        is_heading = p.get('kind') == 'heading' or (len(text) <= 60 and '\n' not in text)
        m_a = _RE_ACK_HEADING.search(text) if is_heading else _RE_ACK_PROSE.search(text)
        if m_a and len(ack_anchors) < 2:
            ack_anchors.append(
                _para_anchor(p, label=f'致谢（§{p["id"]}）', quote=_snippet(text, m_a.start(), m_a.end()))
            )

    if contrib_anchors:
        note = '并检出致谢小节' if ack_anchors else '未检出单独致谢小节'
        return _dim(
            'author_contributions',
            '作者贡献声明与致谢',
            'compliance',
            'pass',
            contrib_anchors + ack_anchors[:1],
            f'已检出作者贡献（Author Contributions / CRediT）声明（{note}）。',
            '核对每位共同作者的 CRediT 角色与署名顺序是否一致。',
        )
    if ack_anchors:
        return _dim(
            'author_contributions',
            '作者贡献声明与致谢',
            'compliance',
            'attention',
            ack_anchors,
            '已检出致谢（Acknowledgments）章节，但未检出结构化作者贡献（Author Contributions / CRediT）声明。',
            '按目标期刊要求补充每位作者的具体贡献（如 Conceptualization, Methodology, Writing 等）。',
        )
    return _dim(
        'author_contributions',
        '作者贡献声明与致谢',
        'compliance',
        'missing_declaration',
        [],
        '未检出作者贡献（Author Contributions / CRediT）声明或致谢章节。',
        '双盲审稿阶段可暂隐作者身份，终稿或独立 Cover Letter 中请补全作者贡献说明。',
    )


def _check_open_findings_closure(
    review: dict[str, Any] | None,
    revision: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, int]]:
    if not isinstance(review, dict):
        counts = {'total': 0, 'confirmed': 0, 'needs_verification': 0, 'resolved': 0, 'clear': 0}
        return (
            _dim(
                'open_findings_closure',
                'Track A 确定性审计工单闭环状态',
                'closure',
                'missing_declaration',
                [],
                '尚未运行 Track A 本机确定性预审，暂无工单闭环统计。',
                '请先在“证据预审”执行本机规则核查，再逐条核对并闭环工单。',
            ),
            counts,
        )

    findings = [f for f in _as_list(review.get('findings')) if isinstance(f, dict)]
    confirmed = [f for f in findings if _status_bucket(f.get('status')) == 'confirmed']
    needs_ver = [f for f in findings if _status_bucket(f.get('status')) == 'needs_verification']
    resolved = [f for f in findings if str(f.get('status') or '').lower() == 'resolved']
    clear = [f for f in findings if str(f.get('status') or '').lower() in ('clear', 'closed')]

    counts = {
        'total': len(findings),
        'confirmed': len(confirmed),
        'needs_verification': len(needs_ver),
        'resolved': len(resolved),
        'clear': len(clear),
    }

    rev_note = ''
    if isinstance(revision, dict):
        recheck_items = _as_list(revision.get('items'))
        recheck_n = sum(
            1 for item in recheck_items
            if isinstance(item, dict) and item.get('needs_recheck')
        )
        if recheck_items:
            rev_note = f'（修订基线对照中另有 {recheck_n}/{len(recheck_items)} 项需重新确认。）'

    if confirmed:
        anchors: list[dict[str, Any]] = []
        for f in confirmed[:3]:
            anchors.extend(_finding_anchors(f, max_items=2))
        return (
            _dim(
                'open_findings_closure',
                'Track A 确定性审计工单闭环状态',
                'closure',
                'attention',
                anchors,
                f'尚有 {len(confirmed)} 条已确认问题未关闭，{len(needs_ver)} 条待核实，{len(resolved)} 条已解决。{rev_note}',
                '优先修改所有“已确认”高风险工单对应的正文/表格或实验记录，提交定向复审直至确认冲突清零。',
            ),
            counts,
        )

    if needs_ver:
        def _has_para_anchor(f: dict[str, Any]) -> bool:
            return any(
                isinstance(a, dict) and (a.get('paragraph_id') or a.get('kind') == 'paragraph')
                for a in _as_list(f.get('anchors'))
            )

        ordered_ver = sorted(needs_ver, key=lambda f: (0 if _has_para_anchor(f) else 1))
        anchors = []
        for f in ordered_ver[:4]:
            anchors.extend(_finding_anchors(f, max_items=2))
        return (
            _dim(
                'open_findings_closure',
                'Track A 确定性审计工单闭环状态',
                'closure',
                'attention',
                anchors,
                f'已确认冲突已清零（0 条）；尚有 {len(needs_ver)} 条待核实事项需作者结合原始记录确认（待核实不等于错误），{len(resolved)} 条已解决。{rev_note}',
                '逐条检查待核实事项，补充逐行记录或引文核验依据，确认无需改动处可留存人工核查记录。',
            ),
            counts,
        )

    return (
        _dim(
            'open_findings_closure',
            'Track A 确定性审计工单闭环状态',
            'closure',
            'pass',
            [],
            f'Track A 确定性工单全部闭环（已确认 0 · 待核实 0 · 已解决 {len(resolved)} · 已通过 {len(clear)}）。{rev_note}',
            '确定性规则未发现未闭合冲突；投稿前仍须人工通读全文与补充材料。',
        ),
        counts,
    )


def _render_markdown_checklist(
    title: str,
    summary: dict[str, int],
    finding_counts: dict[str, int],
    dimensions: list[dict[str, Any]],
) -> str:
    lines = [
        f'# 投稿前 12 维确定性就绪检查清单 — {title}',
        '',
        '## 覆盖统计（纯本机确定性核查 · 0 模型调用 · 无综合打分）',
        f"- 检查维度总数：{summary['checked_total']} 项（适用 {summary['applicable_total']} 项 / 不适用 {summary['not_applicable_count']} 项）",
        f"- 通过：{summary['pass_count']} 项",
        f"- 待修订：{summary['attention_count']} 项",
        f"- 未检出声明：{summary['missing_declaration_count']} 项",
        f"- Track A 工单状态：已确认 {finding_counts['confirmed']} · 待核实 {finding_counts['needs_verification']} · 已解决 {finding_counts['resolved']}",
        '',
        '## 逐项自查明细',
        '',
    ]
    marks = {
        'pass': '[x]',
        'attention': '[ ]',
        'missing_declaration': '[ ]',
        'not_applicable': '[-]',
    }
    for idx, item in enumerate(dimensions, start=1):
        box = marks[item['status']]
        status_zh = STATUS_LABELS[item['status']]
        lines.append(f"{idx}. {box} **{item['title']}** (`{item['id']}`) — `{status_zh}`")
        lines.append(f"   - 核查结论：{item['detail']}")
        if item['evidence_anchors']:
            anchor_labels = '、'.join(a['label'] for a in item['evidence_anchors'])
            lines.append(f"   - 证据定位：{anchor_labels}")
        lines.append(f"   - 自查建议：{item['action_hint']}")
    lines.extend([
        '',
        '---',
        f'> **诚实声明**：{HONESTY_NOTICE}',
        '',
    ])
    return '\n'.join(lines)


def evaluate_submission_readiness(
    document: dict[str, Any],
    review: dict[str, Any] | None = None,
    *,
    revision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate 12 pre-submission academic readiness dimensions.

    Zero LLM calls, zero external network calls, zero fabricated composite score.
    """
    if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
        raise ValueError('输入必须包含 manuscript 对象。')

    effective_review = review
    if effective_review is None and isinstance(document.get('experiment'), dict):
        try:
            effective_review = run_deterministic_review(document)
        except (ValueError, KeyError, TypeError):
            effective_review = None

    manuscript = _as_dict(document.get('manuscript'))
    paragraphs = [p for p in _as_list(manuscript.get('paragraphs')) if isinstance(p, dict) and p.get('id')]
    title = str(manuscript.get('title') or '').strip() or '未命名稿件'
    table_count = sum(1 for p in paragraphs if p.get('table') or p.get('kind') == 'table')
    reference_count = len([r for r in _as_list(document.get('references')) if isinstance(r, dict)])

    closure_dim, finding_counts = _check_open_findings_closure(effective_review, revision)

    dimensions: list[dict[str, Any]] = [
        _check_objective_conclusion(paragraphs),
        _check_sample_size_consistency(document, effective_review),
        _check_table_prose_consistency(paragraphs, effective_review),
        _check_statistical_recomputation(document, effective_review),
        _check_figure_table_references(paragraphs),
        _check_reference_metadata(document, paragraphs),
        _check_reproducibility_details(document, paragraphs),
        _check_data_code_availability(paragraphs),
        _check_ethics_irb(paragraphs),
        _check_conflict_of_interest(paragraphs),
        _check_author_contributions(paragraphs),
        closure_dim,
    ]

    pass_count = sum(1 for d in dimensions if d['status'] == 'pass')
    attention_count = sum(1 for d in dimensions if d['status'] == 'attention')
    missing_count = sum(1 for d in dimensions if d['status'] == 'missing_declaration')
    na_count = sum(1 for d in dimensions if d['status'] == 'not_applicable')

    summary = {
        'checked_total': len(dimensions),
        'pass_count': pass_count,
        'attention_count': attention_count,
        'missing_declaration_count': missing_count,
        'not_applicable_count': na_count,
        'applicable_total': len(dimensions) - na_count,
    }

    markdown_checklist = _render_markdown_checklist(title, summary, finding_counts, dimensions)

    return {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'manuscript_title': title,
        'paragraph_count': len(paragraphs),
        'table_count': table_count,
        'reference_count': reference_count,
        'summary': summary,
        'finding_counts': finding_counts,
        'dimensions': dimensions,
        'markdown_checklist': markdown_checklist,
        'honesty_notice': HONESTY_NOTICE,
    }
