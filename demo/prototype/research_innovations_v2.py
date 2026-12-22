# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Round 2 Section 10 Product Innovations for LunHeng (论衡).

Implements all four Section 10 flagship scientific innovations, 100% locally and
deterministically (0 LLM calls, 0 external network calls):

  10.1 Research Decision Memory (`ResearchDecisionMemoryStore`):
       Project-isolated SQLite WAL store in `v8_workspace_v2.sqlite3` recording
       issue fingerprints, ticket references, rule IDs, author actions
       (`adopted_revision` / `rejected_suggestion` / `deferred` /
       `overturned_on_recheck`), adopted evidence, rule effectiveness
       (`validated_useful` / `false_positive` / `context_dependent`), and prior
       judgment overturn flags. Enforces hard privacy invariants:
       `external_training_allowed = False` and `cross_project_sharing_allowed = False`
       both in Python guards and SQLite CHECK constraints. Zero cross-project leakage.

  10.2 Scientific Revision Impact Graph (`compute_scientific_revision_impact`):
       Computes exact paragraph-level unified and word-level diffs between original
       and revised documents, deterministically traces blast radius across all 7
       scientific targets (`affected_claims`, `affected_evidence`,
       `affected_figures`, `affected_citations`, `affected_tickets`,
       `affected_expert_conclusions`, and `minimal_recheck_plan`), explicitly skips
       untouched sections, and emits a renderable impact graph (`nodes`, `edges`).

  10.3 Submission Readiness Intelligence (`evaluate_submission_readiness_v2`):
       Synthesizes 10-dimension quality report, Ticket V2 closure state, evidence
       sufficiency, revision progress, discipline-specific reminders, and venue
       template constraints (reusing `prototype.venue_templates.get_template`) into
       a 4-bucket actionable pre-submission checklist (`blockers`,
       `recommended_before_submit`, `verified_ready`,
       `unknowns_requiring_author_check`). Enforces the hard epistemic invariant:
       `predicts_acceptance = False`, `acceptance_probability = None`.

  10.4 Explainable Research Decisions (`build_explainable_decision_card`):
       Transforms any finding, ticket, quality issue, or expert adjudication into
       a unified 7-field explanation card (`why_triggered`, `supporting_evidence`,
       `rules_applied`, `unknown_information`, `counter_evidence`,
       `revision_rationale`, `author_confirmation_needed`).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any
from uuid import uuid4

from prototype.venue_templates import (
    BUILTIN_TEMPLATES,
    evaluate_venue_gap_analysis,
    get_template,
)

SCHEMA_INNOVATIONS_V2 = 'lunheng.research-innovations.v8'
DEFAULT_V8_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'v8_workspace_v2.sqlite3'

# 10.1 Enums
VALID_AUTHOR_ACTIONS_V2: tuple[str, ...] = (
    'adopted_revision',
    'rejected_suggestion',
    'deferred',
    'overturned_on_recheck',
)

VALID_RULE_EFFECTIVENESS_V2: tuple[str, ...] = (
    'validated_useful',
    'false_positive',
    'context_dependent',
)

MEMORY_PRIVACY_NOTICE = (
    '科研决策记忆严格按 project_id 物理隔离，仅用于当前项目内部复盘与规则有效性校准：'
    'external_training_allowed 恒为 False，cross_project_sharing_allowed 恒为 False，'
    '绝不跨项目泄漏，绝不用于任何外部模型训练。'
)

READINESS_HONESTY_NOTICE = (
    '投稿就绪智能清单仅反映当前稿件在规则检查、工单闭环、证据充分性与公开参考模板维度的完成情况：'
    'predicts_acceptance 恒为 False，acceptance_probability 恒为 None；'
    '清单全部通过不代表保证录用或发表，也不预测期刊/会议录用概率，终审责任归属作者本人。'
)

# Discipline-specific pre-submission reminders (Section 10.3)
DISCIPLINE_SUBMISSION_CHECKLISTS: dict[str, list[dict[str, str]]] = {
    'clinical': [
        {
            'id': 'disc_clinical_irb_trial_reg',
            'title': '临床试验注册号与伦理批件（CONSORT / STROBE）核对',
            'detail': '核对临床研究是否披露伦理委员会批号、知情同意、试验注册号（如 ClinicalTrials.gov / ChiCTR）及主要终点预定义说明。',
            'keywords': 'irb|ethics|consort|strobe|clinicaltrials|chictr|nct\\d+|伦理|临床试验注册|知情同意',
        },
        {
            'id': 'disc_clinical_itt_pp',
            'title': '意向性分析（ITT）与脱落/缺失数据处理披露',
            'detail': '确认受试者入排标准、随机盲法细节、失访比例与缺失值处理策略在方法与结果章节一致。',
            'keywords': 'intention-to-treat|itt|per-protocol|dropout|attrition|randomiz|blinding|随机|盲法|失访',
        },
    ],
    'biomedical': [
        {
            'id': 'disc_biomed_reagents_ethics',
            'title': '动物伦理/细胞系鉴定与关键试剂批号/RRID 披露',
            'detail': '核查实验动物伦理审批、细胞系 STR/支原体检测、抗体/试剂货号或 RRID 及生物学重复次数（n）。',
            'keywords': 'iacuc|animal|rrid|mycoplasma|biological replicates|antibody|动物伦理|生物学重复|细胞系',
        },
    ],
    'engineering_cs': [
        {
            'id': 'disc_cs_repro_compute',
            'title': '随机种子、超参数、算力预算与代码/权重获取路径核对',
            'detail': '确认多随机种子均值与方差、基线公平对比配置、训练算力开销及代码仓库/匿名复现链接。',
            'keywords': 'seed|hyperparameter|ablation|gpu|compute|github|repository|code availability|随机种子|消融|代码',
        },
    ],
    'physical_chem_materials': [
        {
            'id': 'disc_pcm_uncertainty_calibration',
            'title': '仪器校准、测量不确定度与合成/表征条件完整性核对',
            'detail': '确认测试仪器型号、标样校准、有效数字与误差棒定义、温压/纯度等制备表征参数完整可复现。',
            'keywords': 'calibration|uncertainty|error bar|purity|temperature|characterization|xrd|sem|tem|校准|不确定度|表征',
        },
    ],
    'social_psych': [
        {
            'id': 'disc_soc_prereg_power',
            'title': '预注册、样本量功效分析（Power Analysis）与测量信效度核对',
            'detail': '核查是否报告预注册编号、先验功效分析、量表信效度（如 Cronbach alpha）与样本代表性局限。',
            'keywords': 'preregist|power analysis|g\\*power|cronbach|irb|likert|effect size|预注册|功效分析|信效度',
        },
    ],
}

# Regex patterns for Revision Impact Graph extraction
_RE_NUMBER_TOKEN = re.compile(
    r'(?:(?<![A-Za-z0-9_])(?:p\s*[<>=≤≥]\s*0?\.\d+|r\s*=\s*-?0?\.\d+|n\s*=\s*\d[\d,]*|'
    r'HR\s*=\s*\d+(?:\.\d+)?|OR\s*=\s*\d+(?:\.\d+)?|CI\s*[:=]?\s*[\[(]?\s*-?\d+(?:\.\d+)?\s*[-–—,to]+\s*-?\d+(?:\.\d+)?[\])]?|'
    r'-?\d+(?:,\d{3})*(?:\.\d+)?\s*%?))',
    re.I,
)
_RE_FIGURE_REF = re.compile(
    r'(?:\b(?:Figures?|Figs?\.?|Extended\s+Data\s+Fig\.?|Supplementary\s+Fig\.?)\s*(\d+[a-z]?)\b|'
    r'(?:附?图)\s*(\d+[a-z]?))',
    re.I,
)
_RE_TABLE_REF = re.compile(
    r'(?:\b(?:Tables?|Tabs?\.?)\s*(\d+[a-z]?)\b|(?:附?表)\s*(\d+[a-z]?))',
    re.I,
)
_RE_CITATION_REF = re.compile(
    r'(\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]|'
    r'\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\-]+))?,?\s*(?:19|20)\d{2}[a-z]?\)|'
    r'\\cite[a-z]*\{[^}]+\}|'
    r'\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b|'
    r'\barXiv:\s*\d{4}\.\d{4,5}(?:v\d+)?\b)',
    re.I,
)
_RE_CLAIM_CUE = re.compile(
    r'(?:\b(?:demonstrat(?:es?|ed)|proves?|proved|shows?|showed|confirm(?:s|ed)|'
    r'significan(?:t|tly)|outperform(?:s|ed)|improves?|improved|causes?|caused|'
    r'reduces?|reduced|increases?|increased|conclude|suggests?|indicates?)\b|'
    r'表明|证明|显著|优于|提高|降低|导致|结论|显示)',
    re.I,
)
_RE_STAT_CUE = re.compile(
    r'(?:\bp\s*[<>=≤≥]|95%\s*CI|\b(?:anova|t-?test|chi-?square|regression|cox|hazard\s+ratio|'
    r'odds\s+ratio|sd|se|iqr|auc|f1|accuracy|rmse|pearson|spearman|bonferroni|fdr)\b|'
    r'显著性|置信区间|标准差|标准误|回归|方差分析|卡方|效应量|准确率)',
    re.I,
)
_RE_CAUSAL_CUE = re.compile(
    r'(?:\b(?:causes?|caused|causally|proves?\s+that|directly\s+leads?\s+to|determines?|universal)\b|'
    r'导致|引起|证明因果|普遍适用|绝对有效)',
    re.I,
)
_RE_METHOD_CUE = re.compile(
    r'(?:\b(?:method|protocol|sample|cohort|dataset|split|train|test|randomiz|blinding|hyperparameter|baseline)\b|'
    r'方法|样本|队列|数据集|划分|随机|盲法|基线|实验设计)',
    re.I,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(_canonical_json(obj).encode('utf-8')).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(str(text or '').encode('utf-8')).hexdigest()


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        parsed = json.loads(raw)
        if default is None:
            return parsed
        return parsed if isinstance(parsed, type(default)) else default
    except ValueError:
        return default


def _require_project_id(project_id: Any) -> str:
    pid = str(project_id if project_id is not None else '').strip()
    if not pid:
        raise ValueError('project_id 不能为空，严格执行项目级物理隔离。')
    if len(pid) > 128:
        raise ValueError('project_id 长度不能超过 128 个字符。')
    return pid


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _normalize_str_list(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        items = [values]
    elif isinstance(values, (list, tuple, set)):
        items = list(values)
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for it in items:
        s = str(it or '').strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _snippet(text: Any, max_len: int = 180) -> str:
    clean = re.sub(r'\s+', ' ', str(text or '')).strip()
    return clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + '…'


def _extract_paragraphs_flexible(doc: Any) -> list[dict[str, str]]:
    """Extract normalized `[{'id': ..., 'section': ..., 'text': ...}]` from any doc shape."""
    if doc is None:
        return []
    if isinstance(doc, str):
        chunks = [c.strip() for c in re.split(r'\n\s*\n', doc) if c.strip()]
        return [{'id': f'p{i + 1}', 'section': 'General', 'text': c} for i, c in enumerate(chunks)]
    if not isinstance(doc, dict):
        return []

    raw_paras = None
    if isinstance(doc.get('manuscript'), dict) and isinstance(doc['manuscript'].get('paragraphs'), list):
        raw_paras = doc['manuscript']['paragraphs']
    elif isinstance(doc.get('paragraphs'), list):
        raw_paras = doc['paragraphs']
    elif isinstance(doc.get('sections'), list):
        out: list[dict[str, str]] = []
        idx = 1
        for sec in doc['sections']:
            if not isinstance(sec, dict):
                continue
            sname = str(sec.get('section') or sec.get('title') or sec.get('name') or 'General').strip()
            if isinstance(sec.get('paragraphs'), list):
                for p in sec['paragraphs']:
                    if isinstance(p, dict):
                        out.append({
                            'id': str(p.get('id') or f'p{idx}'),
                            'section': str(p.get('section') or sname),
                            'text': str(p.get('text') or ''),
                        })
                    else:
                        out.append({'id': f'p{idx}', 'section': sname, 'text': str(p or '')})
                    idx += 1
            elif sec.get('text'):
                out.append({
                    'id': str(sec.get('id') or f'p{idx}'),
                    'section': sname,
                    'text': str(sec.get('text') or ''),
                })
                idx += 1
        return out

    if not raw_paras:
        return []

    out = []
    current_section = 'General'
    for idx, p in enumerate(raw_paras, start=1):
        if isinstance(p, dict):
            pid = str(p.get('id') or f'p{idx}').strip()
            text = str(p.get('text') or '')
            sec = str(p.get('section') or '').strip()
            if not sec:
                sec = _infer_section_from_text(text, current_section)
            current_section = sec
            out.append({'id': pid, 'section': sec, 'text': text})
        elif isinstance(p, str):
            sec = _infer_section_from_text(p, current_section)
            current_section = sec
            out.append({'id': f'p{idx}', 'section': sec, 'text': p})
    return out


def _infer_section_from_text(text: str, default_section: str = 'General') -> str:
    head = str(text or '').strip()[:80].lower()
    patterns: tuple[tuple[str, str], ...] = (
        (r'^(?:\d+\.?\s*)?(?:abstract|摘要)\b', 'Abstract'),
        (r'^(?:\d+\.?\s*)?(?:introduction|background|引言|绪论)\b', 'Introduction'),
        (r'^(?:\d+\.?\s*)?(?:methods?|methodology|materials?\s+and\s+methods?|方法|实验设计)\b', 'Methods'),
        (r'^(?:\d+\.?\s*)?(?:results?|experiments?|结果|实验结果)\b', 'Results'),
        (r'^(?:\d+\.?\s*)?(?:discussion|讨论)\b', 'Discussion'),
        (r'^(?:\d+\.?\s*)?(?:limitations?|局限)\b', 'Limitations'),
        (r'^(?:\d+\.?\s*)?(?:conclusions?|结论)\b', 'Conclusion'),
        (r'^(?:\d+\.?\s*)?(?:references?|参考文献)\b', 'References'),
    )
    for pat, label in patterns:
        if re.match(pat, head, re.I):
            return label
    return default_section or 'General'


def _word_diff_ops(old_text: str, new_text: str) -> tuple[list[dict[str, Any]], list[str], list[str], float]:
    orig_words = re.findall(r'[\u4e00-\u9fff]|[A-Za-z0-9_.-]+|[^\s\w]', str(old_text or ''))
    rev_words = re.findall(r'[\u4e00-\u9fff]|[A-Za-z0-9_.-]+|[^\s\w]', str(new_text or ''))
    matcher = difflib.SequenceMatcher(None, orig_words, rev_words)
    ops: list[dict[str, Any]] = []
    added: list[str] = []
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        ops.append({
            'op': tag,
            'original': ' '.join(orig_words[i1:i2]),
            'revised': ' '.join(rev_words[j1:j2]),
        })
        if tag in ('insert', 'replace'):
            added.extend(rev_words[j1:j2])
        if tag in ('delete', 'replace'):
            removed.extend(orig_words[i1:i2])
    return ops, added, removed, round(1.0 - matcher.ratio(), 4)


def _extract_figure_ids(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _RE_FIGURE_REF.finditer(str(text or '')):
        num = (m.group(1) or m.group(2) or '').strip()
        if num:
            canon = f'Figure {num}'
            if canon.lower() not in seen:
                seen.add(canon.lower())
                out.append(canon)
    return out


def _extract_table_ids(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _RE_TABLE_REF.finditer(str(text or '')):
        num = (m.group(1) or m.group(2) or '').strip()
        if num:
            canon = f'Table {num}'
            if canon.lower() not in seen:
                seen.add(canon.lower())
                out.append(canon)
    return out


def _extract_citations(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _RE_CITATION_REF.finditer(str(text or '')):
        tok = re.sub(r'\s+', ' ', m.group(0)).strip()
        if tok and tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    return out


def _extract_numbers(text: str) -> list[str]:
    return [re.sub(r'\s+', ' ', m.group(0)).strip() for m in _RE_NUMBER_TOKEN.finditer(str(text or ''))]


def _extract_keywords(text: str) -> set[str]:
    low = str(text or '').lower()
    stop = {
        'the', 'and', 'for', 'with', 'that', 'this', 'from', 'are', 'was', 'were',
        'has', 'have', 'had', 'not', 'but', 'into', 'only', 'their', 'our', 'also',
    }
    toks = {t for t in re.findall(r'[a-z][a-z0-9_-]{2,}', low) if t not in stop}
    cjk = re.findall(r'[\u4e00-\u9fff]', low)
    for i in range(len(cjk) - 1):
        toks.add(cjk[i] + cjk[i + 1])
    return toks


# ===========================================================================
# 10.1 Research Decision Memory (Strict Project Isolation & Privacy Invariant)
# ===========================================================================

_MEM_STORE_INSTANCES: dict[tuple[str, str], 'ResearchDecisionMemoryStore'] = {}
_MEM_STORE_INSTANCES_LOCK = threading.Lock()


class ResearchDecisionMemoryStore:
    """SQLite WAL store for project-isolated scientific decision memory (Section 10.1).

    Hard privacy & isolation invariants:
      - `project_id` is mandatory on every write and query (`WHERE project_id = ?`).
      - `external_training_allowed` is ALWAYS `False` (enforced in Python + SQLite CHECK).
      - `cross_project_sharing_allowed` is ALWAYS `False` (enforced in Python + SQLite CHECK).
      - Zero cross-project leakage across projects A and B.
    """

    def __new__(cls, db_path: Path | str | None = None):
        path_key = str(Path(db_path or DEFAULT_V8_DB_PATH).resolve())
        key = (cls.__name__, path_key)
        with _MEM_STORE_INSTANCES_LOCK:
            inst = _MEM_STORE_INSTANCES.get(key)
            if inst is None:
                inst = super().__new__(cls)
                inst._init_lock = threading.RLock()
                _MEM_STORE_INSTANCES[key] = inst
            return inst

    def __init__(self, db_path: Path | str | None = None) -> None:
        path = Path(db_path or DEFAULT_V8_DB_PATH).resolve()
        with self._init_lock:
            if getattr(self, '_init_done_path', None) == str(path) and path.is_file():
                return
            self.path = path
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._lock = threading.RLock()
            self._init_schema()
            self._init_done_path = str(path)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=30000')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            mode_row = conn.execute('PRAGMA journal_mode').fetchone()
            if not mode_row or str(mode_row[0]).lower() != 'wal':
                conn.execute('PRAGMA journal_mode=WAL')

            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_decision_memory_v2 (
                    memory_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    issue_fingerprint TEXT NOT NULL,
                    ticket_id TEXT NOT NULL DEFAULT '',
                    rule_ids_json TEXT NOT NULL DEFAULT '[]',
                    author_action TEXT NOT NULL,
                    adopted_evidence_json TEXT NOT NULL DEFAULT '[]',
                    rule_effectiveness TEXT NOT NULL,
                    overturned_prior_judgment INTEGER NOT NULL DEFAULT 0,
                    rationale TEXT NOT NULL DEFAULT '',
                    external_training_allowed INTEGER NOT NULL DEFAULT 0 CHECK(external_training_allowed = 0),
                    cross_project_sharing_allowed INTEGER NOT NULL DEFAULT 0 CHECK(cross_project_sharing_allowed = 0),
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_rdm_v2_project_created
                    ON research_decision_memory_v2(project_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_rdm_v2_project_fp
                    ON research_decision_memory_v2(project_id, issue_fingerprint);
                CREATE INDEX IF NOT EXISTS idx_rdm_v2_project_ticket
                    ON research_decision_memory_v2(project_id, ticket_id);
                """
            )

    @staticmethod
    def compute_issue_fingerprint(
        *,
        section: str = '',
        rule_ids: list[str] | str | None = None,
        verbatim_quote: str = '',
        title: str = '',
    ) -> str:
        norm_rules = sorted(r.lower() for r in _normalize_str_list(rule_ids))
        payload = {
            'section': str(section or '').strip().lower(),
            'rule_ids': norm_rules,
            'anchor': re.sub(r'\s+', ' ', str(verbatim_quote or title or '')).strip().lower()[:180],
        }
        return _sha256_json(payload)[:32]

    @staticmethod
    def _hydrate(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'schema': SCHEMA_INNOVATIONS_V2,
            'memory_id': row['memory_id'],
            'project_id': row['project_id'],
            'issue_fingerprint': row['issue_fingerprint'],
            'ticket_id': row['ticket_id'],
            'rule_ids': _safe_json_loads(row['rule_ids_json'], []),
            'author_action': row['author_action'],
            'adopted_evidence': _safe_json_loads(row['adopted_evidence_json'], []),
            'rule_effectiveness': row['rule_effectiveness'],
            'overturned_prior_judgment': bool(row['overturned_prior_judgment']),
            'rationale': row['rationale'],
            'external_training_allowed': False,
            'cross_project_sharing_allowed': False,
            'privacy_policy': {
                'project_scoped_only': True,
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'notice': MEMORY_PRIVACY_NOTICE,
            },
            'metadata': _safe_json_loads(row['metadata_json'], {}),
            'created_at': row['created_at'],
        }

    def record_decision(
        self,
        project_id: str,
        *,
        issue_fingerprint: str,
        author_action: str,
        rule_ids: list[str] | str | None = None,
        ticket_id: str = '',
        adopted_evidence: list[Any] | Any | None = None,
        rule_effectiveness: str = 'context_dependent',
        overturned_prior_judgment: bool = False,
        rationale: str = '',
        metadata: dict[str, Any] | None = None,
        external_training_allowed: bool = False,
        cross_project_sharing_allowed: bool = False,
    ) -> dict[str, Any]:
        clean_pid = _require_project_id(project_id)
        if external_training_allowed is True or cross_project_sharing_allowed is True:
            raise PermissionError(
                '硬性隐私隔离门禁：科研决策记忆严禁开启 external_training_allowed 或 cross_project_sharing_allowed。'
            )

        clean_fp = str(issue_fingerprint or '').strip()
        if not clean_fp:
            raise ValueError('issue_fingerprint 不能为空。')

        clean_action = str(author_action or '').strip()
        if clean_action not in VALID_AUTHOR_ACTIONS_V2:
            raise ValueError(
                f'无效的 author_action={author_action!r}，仅支持 {VALID_AUTHOR_ACTIONS_V2}。'
            )

        clean_eff = str(rule_effectiveness or '').strip()
        if clean_eff not in VALID_RULE_EFFECTIVENESS_V2:
            raise ValueError(
                f'无效的 rule_effectiveness={rule_effectiveness!r}，仅支持 {VALID_RULE_EFFECTIVENESS_V2}。'
            )

        clean_rules = _normalize_str_list(rule_ids)
        clean_ticket = str(ticket_id or '').strip()
        if adopted_evidence is None:
            clean_ev: list[Any] = []
        elif isinstance(adopted_evidence, list):
            clean_ev = list(adopted_evidence)
        else:
            clean_ev = [adopted_evidence]

        mid = 'rdm_' + uuid4().hex[:14]
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO research_decision_memory_v2 (
                    memory_id, project_id, issue_fingerprint, ticket_id, rule_ids_json,
                    author_action, adopted_evidence_json, rule_effectiveness,
                    overturned_prior_judgment, rationale,
                    external_training_allowed, cross_project_sharing_allowed,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    mid,
                    clean_pid,
                    clean_fp,
                    clean_ticket,
                    json.dumps(clean_rules, ensure_ascii=False),
                    clean_action,
                    json.dumps(clean_ev, ensure_ascii=False),
                    clean_eff,
                    1 if overturned_prior_judgment else 0,
                    str(rationale or '').strip(),
                    json.dumps(dict(metadata or {}), ensure_ascii=False),
                    now,
                ),
            )
            row = conn.execute(
                'SELECT * FROM research_decision_memory_v2 WHERE memory_id = ? AND project_id = ?',
                (mid, clean_pid),
            ).fetchone()
        assert row is not None
        return self._hydrate(row)

    def query_project_memory(
        self,
        project_id: str,
        *,
        issue_fingerprint: str | None = None,
        ticket_id: str | None = None,
        rule_id: str | None = None,
        author_action: str | None = None,
        rule_effectiveness: str | None = None,
        overturned_only: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Query decision memory strictly scoped to `project_id` (`WHERE project_id = ?`)."""
        clean_pid = _require_project_id(project_id)
        cap = max(1, min(1000, int(limit)))

        clauses = ['project_id = ?']
        params: list[Any] = [clean_pid]

        if issue_fingerprint is not None and str(issue_fingerprint).strip():
            clauses.append('issue_fingerprint = ?')
            params.append(str(issue_fingerprint).strip())
        if ticket_id is not None and str(ticket_id).strip():
            clauses.append('ticket_id = ?')
            params.append(str(ticket_id).strip())
        if author_action is not None and str(author_action).strip():
            clauses.append('author_action = ?')
            params.append(str(author_action).strip())
        if rule_effectiveness is not None and str(rule_effectiveness).strip():
            clauses.append('rule_effectiveness = ?')
            params.append(str(rule_effectiveness).strip())
        if overturned_only:
            clauses.append('overturned_prior_judgment = 1')

        where_sql = ' AND '.join(clauses)
        params.append(cap)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM research_decision_memory_v2 WHERE {where_sql} ORDER BY created_at DESC LIMIT ?',
                tuple(params),
            ).fetchall()

        records = [self._hydrate(r) for r in rows]
        if rule_id is not None and str(rule_id).strip():
            target_rule = str(rule_id).strip().lower()
            records = [
                rec for rec in records
                if any(str(r).strip().lower() == target_rule for r in rec['rule_ids'])
            ]
        return records

    def summarize_project_memory(self, project_id: str) -> dict[str, Any]:
        """Aggregate rule effectiveness & decision patterns strictly inside `project_id`."""
        clean_pid = _require_project_id(project_id)
        entries = self.query_project_memory(clean_pid, limit=1000)
        by_action: Counter[str] = Counter()
        by_effectiveness: Counter[str] = Counter()
        per_rule: dict[str, Counter[str]] = defaultdict(Counter)
        overturned_count = 0

        for entry in entries:
            by_action[entry['author_action']] += 1
            by_effectiveness[entry['rule_effectiveness']] += 1
            if entry['overturned_prior_judgment']:
                overturned_count += 1
            for rid in entry['rule_ids']:
                per_rule[rid][entry['rule_effectiveness']] += 1
                per_rule[rid]['total'] += 1

        rule_stats = {
            rid: {
                'total': cnt['total'],
                'validated_useful': cnt['validated_useful'],
                'false_positive': cnt['false_positive'],
                'context_dependent': cnt['context_dependent'],
                'false_positive_rate': round(cnt['false_positive'] / cnt['total'], 4) if cnt['total'] else 0.0,
            }
            for rid, cnt in sorted(per_rule.items())
        }

        return {
            'schema': SCHEMA_INNOVATIONS_V2,
            'project_id': clean_pid,
            'total_records': len(entries),
            'by_author_action': dict(by_action),
            'by_rule_effectiveness': dict(by_effectiveness),
            'overturned_prior_judgment_count': overturned_count,
            'rule_effectiveness_by_rule': rule_stats,
            'external_training_allowed': False,
            'cross_project_sharing_allowed': False,
            'privacy_notice': MEMORY_PRIVACY_NOTICE,
        }


# ===========================================================================
# 10.2 Scientific Revision Impact Graph
# ===========================================================================

def compute_scientific_revision_impact(
    original_document: dict[str, Any] | str,
    revised_document: dict[str, Any] | str,
    *,
    tickets: list[dict[str, Any]] | None = None,
    quality_report: dict[str, Any] | None = None,
    expert_result: dict[str, Any] | None = None,
    figures_report: dict[str, Any] | None = None,
    evidence_network: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute paragraph/word-level diff and deterministic blast-radius impact graph
    across all 7 scientific targets plus a minimal targeted recheck plan.
    """
    orig_paras = _extract_paragraphs_flexible(original_document)
    rev_paras = _extract_paragraphs_flexible(revised_document)

    orig_by_id = {p['id']: p for p in orig_paras}
    rev_by_id = {p['id']: p for p in rev_paras}
    ordered_ids: list[str] = []
    seen_ids: set[str] = set()
    for p in orig_paras + rev_paras:
        if p['id'] not in seen_ids:
            seen_ids.add(p['id'])
            ordered_ids.append(p['id'])

    changed_paragraphs: list[dict[str, Any]] = []
    added_paragraphs: list[dict[str, Any]] = []
    removed_paragraphs: list[dict[str, Any]] = []
    unchanged_paragraphs: list[dict[str, Any]] = []

    touched_para_ids: set[str] = set()
    touched_sections: set[str] = set()
    all_sections: set[str] = set()
    changed_numbers_all: set[str] = set()
    touched_figure_refs: set[str] = set()
    touched_table_refs: set[str] = set()
    touched_citation_refs: set[str] = set()
    changed_keywords_all: set[str] = set()

    for pid in ordered_ids:
        op = orig_by_id.get(pid)
        rp = rev_by_id.get(pid)
        if op is not None:
            all_sections.add(op['section'])
        if rp is not None:
            all_sections.add(rp['section'])

        if op is not None and rp is not None:
            if op['text'] == rp['text']:
                unchanged_paragraphs.append({
                    'paragraph_id': pid,
                    'section': rp['section'],
                    'sha256': _sha256_text(rp['text']),
                })
                continue

            unified = list(
                difflib.unified_diff(
                    op['text'].splitlines(),
                    rp['text'].splitlines(),
                    fromfile=f'{pid}:original',
                    tofile=f'{pid}:revised',
                    lineterm='',
                )
            )
            word_ops, added_toks, removed_toks, change_ratio = _word_diff_ops(op['text'], rp['text'])
            old_nums = set(_extract_numbers(op['text']))
            new_nums = set(_extract_numbers(rp['text']))
            num_delta = sorted((old_nums - new_nums) | (new_nums - old_nums))

            old_figs = set(_extract_figure_ids(op['text']))
            new_figs = set(_extract_figure_ids(rp['text']))
            fig_refs = sorted(old_figs | new_figs)

            old_tabs = set(_extract_table_ids(op['text']))
            new_tabs = set(_extract_table_ids(rp['text']))
            tab_refs = sorted(old_tabs | new_tabs)

            old_cites = set(_extract_citations(op['text']))
            new_cites = set(_extract_citations(rp['text']))
            cite_refs = sorted(old_cites | new_cites)

            touched_para_ids.add(pid)
            touched_sections.add(rp['section'])
            changed_numbers_all.update(num_delta)
            touched_figure_refs.update(fig_refs)
            touched_table_refs.update(tab_refs)
            touched_citation_refs.update(cite_refs)
            changed_keywords_all.update(_extract_keywords(op['text'] + ' ' + rp['text']))

            changed_paragraphs.append({
                'paragraph_id': pid,
                'section': rp['section'],
                'original_text': op['text'],
                'revised_text': rp['text'],
                'unified_diff': unified,
                'word_diff': word_ops,
                'added_tokens': added_toks[:40],
                'removed_tokens': removed_toks[:40],
                'change_ratio': change_ratio,
                'numbers_changed': num_delta,
                'figure_refs_touched': fig_refs,
                'table_refs_touched': tab_refs,
                'citation_refs_touched': cite_refs,
                'citations_added': sorted(new_cites - old_cites),
                'citations_removed': sorted(old_cites - new_cites),
            })

        elif op is None and rp is not None:
            touched_para_ids.add(pid)
            touched_sections.add(rp['section'])
            figs = _extract_figure_ids(rp['text'])
            tabs = _extract_table_ids(rp['text'])
            cites = _extract_citations(rp['text'])
            nums = _extract_numbers(rp['text'])
            changed_numbers_all.update(nums)
            touched_figure_refs.update(figs)
            touched_table_refs.update(tabs)
            touched_citation_refs.update(cites)
            changed_keywords_all.update(_extract_keywords(rp['text']))
            added_paragraphs.append({
                'paragraph_id': pid,
                'section': rp['section'],
                'revised_text': rp['text'],
                'numbers_present': nums,
                'figure_refs_touched': figs,
                'citation_refs_touched': cites,
            })

        elif op is not None and rp is None:
            touched_para_ids.add(pid)
            touched_sections.add(op['section'])
            figs = _extract_figure_ids(op['text'])
            tabs = _extract_table_ids(op['text'])
            cites = _extract_citations(op['text'])
            nums = _extract_numbers(op['text'])
            changed_numbers_all.update(nums)
            touched_figure_refs.update(figs)
            touched_table_refs.update(tabs)
            touched_citation_refs.update(cites)
            changed_keywords_all.update(_extract_keywords(op['text']))
            removed_paragraphs.append({
                'paragraph_id': pid,
                'section': op['section'],
                'original_text': op['text'],
                'numbers_present': nums,
                'figure_refs_touched': figs,
                'citation_refs_touched': cites,
            })

    # ---- Target 1: affected_claims ----
    affected_claims: list[dict[str, Any]] = []
    seen_claim_ids: set[str] = set()

    for ch in changed_paragraphs:
        if _RE_CLAIM_CUE.search(ch['original_text']) or _RE_CLAIM_CUE.search(ch['revised_text']) or ch['numbers_changed']:
            cid = f'claim_{ch["paragraph_id"]}'
            seen_claim_ids.add(cid)
            affected_claims.append({
                'claim_id': cid,
                'paragraph_id': ch['paragraph_id'],
                'section': ch['section'],
                'impact_type': 'direct_claim_edit',
                'original_excerpt': _snippet(ch['original_text'], 140),
                'revised_excerpt': _snippet(ch['revised_text'], 140),
                'numbers_changed': ch['numbers_changed'],
            })
    for ap in added_paragraphs:
        if _RE_CLAIM_CUE.search(ap['revised_text']):
            cid = f'claim_added_{ap["paragraph_id"]}'
            seen_claim_ids.add(cid)
            affected_claims.append({
                'claim_id': cid,
                'paragraph_id': ap['paragraph_id'],
                'section': ap['section'],
                'impact_type': 'new_claim_added',
                'revised_excerpt': _snippet(ap['revised_text'], 140),
            })
    for rm in removed_paragraphs:
        if _RE_CLAIM_CUE.search(rm['original_text']):
            cid = f'claim_removed_{rm["paragraph_id"]}'
            seen_claim_ids.add(cid)
            affected_claims.append({
                'claim_id': cid,
                'paragraph_id': rm['paragraph_id'],
                'section': rm['section'],
                'impact_type': 'claim_removed',
                'original_excerpt': _snippet(rm['original_text'], 140),
            })

    # Downstream propagation: if Results/Methods numeric values changed, inspect Abstract/Conclusion claims mentioning same numbers/metrics
    upstream_num_changed = any(
        ch['numbers_changed'] and any(k in ch['section'].lower() for k in ('method', 'result', 'experiment', '方法', '结果'))
        for ch in changed_paragraphs
    )
    if upstream_num_changed and changed_numbers_all:
        for p in rev_paras:
            if p['id'] in touched_para_ids:
                continue
            if any(k in p['section'].lower() for k in ('abstract', 'conclusion', 'discussion', '摘要', '结论', '讨论')):
                p_nums = set(_extract_numbers(p['text']))
                shared_nums = sorted(p_nums & changed_numbers_all)
                if shared_nums:
                    cid = f'claim_downstream_{p["id"]}'
                    if cid not in seen_claim_ids:
                        seen_claim_ids.add(cid)
                        affected_claims.append({
                            'claim_id': cid,
                            'paragraph_id': p['id'],
                            'section': p['section'],
                            'impact_type': 'downstream_numeric_dependency',
                            'shared_numbers': shared_nums,
                            'revised_excerpt': _snippet(p['text'], 140),
                        })

    # Claims explicitly present in evidence_network
    ev_net = _as_dict(evidence_network)
    for node in _as_list(ev_net.get('nodes')):
        if not isinstance(node, dict):
            continue
        ntype = str(node.get('type') or node.get('entity_type') or '').lower()
        npid = str(node.get('paragraph_id') or '').strip()
        if ntype == 'claim' and npid in touched_para_ids:
            cid = str(node.get('id') or f'net_claim_{npid}')
            if cid not in seen_claim_ids:
                seen_claim_ids.add(cid)
                affected_claims.append({
                    'claim_id': cid,
                    'paragraph_id': npid,
                    'section': str(node.get('section') or ''),
                    'impact_type': 'evidence_network_claim',
                    'revised_excerpt': _snippet(node.get('label') or node.get('text') or '', 140),
                })

    # ---- Target 2: affected_evidence ----
    affected_evidence: list[dict[str, Any]] = []
    seen_ev_ids: set[str] = set()
    for node in _as_list(ev_net.get('nodes')):
        if not isinstance(node, dict):
            continue
        ntype = str(node.get('type') or node.get('entity_type') or '').lower()
        npid = str(node.get('paragraph_id') or '').strip()
        ntext = str(node.get('label') or node.get('text') or '')
        if ntype in ('evidence', 'result', 'dataset', 'method') and (
            npid in touched_para_ids or bool(set(_extract_numbers(ntext)) & changed_numbers_all)
        ):
            eid = str(node.get('id') or f'ev_{len(affected_evidence) + 1}')
            if eid not in seen_ev_ids:
                seen_ev_ids.add(eid)
                affected_evidence.append({
                    'evidence_id': eid,
                    'entity_type': ntype,
                    'paragraph_id': npid,
                    'summary': _snippet(ntext, 150),
                    'reason': 'paragraph_modified' if npid in touched_para_ids else 'shared_numeric_value',
                })

    for ch in changed_paragraphs:
        if ch['numbers_changed'] or _RE_STAT_CUE.search(ch['original_text']) or _RE_STAT_CUE.search(ch['revised_text']):
            eid = f'ev_stat_{ch["paragraph_id"]}'
            if eid not in seen_ev_ids:
                seen_ev_ids.add(eid)
                affected_evidence.append({
                    'evidence_id': eid,
                    'entity_type': 'statistical_or_numeric_evidence',
                    'paragraph_id': ch['paragraph_id'],
                    'section': ch['section'],
                    'numbers_changed': ch['numbers_changed'],
                    'summary': f'段落 {ch["paragraph_id"]} 中的数值或统计证据发生修订。',
                    'reason': 'numeric_or_statistical_edit',
                })

    # ---- Target 3: affected_figures ----
    affected_figures: list[dict[str, Any]] = []
    seen_fig_keys: set[str] = set()
    for fref in sorted(touched_figure_refs):
        key = fref.lower()
        if key not in seen_fig_keys:
            seen_fig_keys.add(key)
            ref_paras = [
                ch['paragraph_id'] for ch in changed_paragraphs if fref in ch['figure_refs_touched']
            ] + [
                ap['paragraph_id'] for ap in added_paragraphs if fref in ap['figure_refs_touched']
            ] + [
                rm['paragraph_id'] for rm in removed_paragraphs if fref in rm['figure_refs_touched']
            ]
            affected_figures.append({
                'figure_id': fref,
                'paragraph_ids': ref_paras,
                'impact_type': 'text_reference_modified',
                'needs_cross_modal_recheck': True,
            })

    fig_rep = _as_dict(figures_report)
    fig_entries = (
        _as_list(fig_rep.get('figures'))
        or _as_list(fig_rep.get('figure_results'))
        or _as_list(fig_rep.get('results'))
        or ([fig_rep] if fig_rep.get('figure_id') or fig_rep.get('chart_type') else [])
    )
    for idx, fitem in enumerate(fig_entries, start=1):
        if not isinstance(fitem, dict):
            continue
        fid = str(fitem.get('figure_id') or fitem.get('id') or f'Figure {idx}')
        linked = set(_normalize_str_list(fitem.get('paragraph_id') or fitem.get('paragraph_ids') or fitem.get('linked_paragraphs')))
        caption = str(fitem.get('caption') or '')
        cap_nums = set(_extract_numbers(caption))
        touched = (
            bool(linked & touched_para_ids)
            or any(fid.lower() in ref.lower() or ref.lower() in fid.lower() for ref in touched_figure_refs)
            or bool(cap_nums & changed_numbers_all)
        )
        if touched and fid.lower() not in seen_fig_keys:
            seen_fig_keys.add(fid.lower())
            affected_figures.append({
                'figure_id': fid,
                'chart_type': fitem.get('chart_type') or '',
                'paragraph_ids': sorted(linked & touched_para_ids),
                'impact_type': 'figure_report_linked_edit',
                'needs_cross_modal_recheck': True,
            })

    # ---- Target 4: affected_citations ----
    affected_citations: list[dict[str, Any]] = []
    seen_cite_keys: set[str] = set()
    for ch in changed_paragraphs:
        for c in ch['citation_refs_touched']:
            ck = (c.lower(), ch['paragraph_id'])
            if ck in seen_cite_keys:
                continue
            seen_cite_keys.add(ck)
            change_kind = (
                'citation_added' if c in ch['citations_added']
                else ('citation_removed' if c in ch['citations_removed'] else 'citation_context_modified')
            )
            affected_citations.append({
                'citation_ref': c,
                'paragraph_id': ch['paragraph_id'],
                'section': ch['section'],
                'impact_type': change_kind,
            })
    for ap in added_paragraphs:
        for c in ap['citation_refs_touched']:
            ck = (c.lower(), ap['paragraph_id'])
            if ck not in seen_cite_keys:
                seen_cite_keys.add(ck)
                affected_citations.append({
                    'citation_ref': c,
                    'paragraph_id': ap['paragraph_id'],
                    'section': ap['section'],
                    'impact_type': 'citation_added',
                })
    for rm in removed_paragraphs:
        for c in rm['citation_refs_touched']:
            ck = (c.lower(), rm['paragraph_id'])
            if ck not in seen_cite_keys:
                seen_cite_keys.add(ck)
                affected_citations.append({
                    'citation_ref': c,
                    'paragraph_id': rm['paragraph_id'],
                    'section': rm['section'],
                    'impact_type': 'citation_removed',
                })

    # ---- Target 5: affected_tickets (Direct + Dependency Propagation) ----
    ticket_list = [t for t in _as_list(tickets) if isinstance(t, dict)]
    affected_tickets_map: dict[str, dict[str, Any]] = {}
    rev_full_text = '\n'.join(p['text'] for p in rev_paras)

    for t in ticket_list:
        tid = str(t.get('ticket_id') or t.get('id') or '')
        if not tid:
            continue
        t_pid = str(t.get('paragraph_id') or '').strip()
        t_quote = str(t.get('verbatim_quote') or '').strip()
        t_sec = str(t.get('section') or '').strip()

        impact_type = ''
        if t_pid and t_pid in touched_para_ids:
            impact_type = 'direct_paragraph_edit'
        elif t_quote and t_quote not in rev_full_text and any(
            t_quote in ch['original_text'] for ch in changed_paragraphs + removed_paragraphs
        ):
            impact_type = 'quote_modified'
        elif touched_figure_refs and any(
            fref.lower() in f"{t.get('title', '')} {t_quote}".lower() for fref in touched_figure_refs
        ):
            impact_type = 'figure_overlap'
        elif changed_numbers_all and (
            set(_extract_numbers(f"{t.get('title', '')} {t_quote}")) & changed_numbers_all
        ):
            impact_type = 'metric_value_overlap'

        if impact_type:
            affected_tickets_map[tid] = {
                'ticket_id': tid,
                'title': str(t.get('title') or ''),
                'current_status': str(t.get('status') or ''),
                'risk_level': str(t.get('risk_level') or 'medium'),
                'section': t_sec,
                'paragraph_id': t_pid,
                'triggered_rules': _normalize_str_list(t.get('triggered_rules')),
                'impact_type': impact_type,
                'needs_recheck': True,
                'propagated_from': [],
            }

    # Transitive dependency propagation across tickets
    changed_prop = True
    while changed_prop:
        changed_prop = False
        for t in ticket_list:
            tid = str(t.get('ticket_id') or t.get('id') or '')
            if not tid or tid in affected_tickets_map:
                continue
            deps = _normalize_str_list(t.get('dependencies'))
            hit_deps = [d for d in deps if d in affected_tickets_map]
            if hit_deps:
                affected_tickets_map[tid] = {
                    'ticket_id': tid,
                    'title': str(t.get('title') or ''),
                    'current_status': str(t.get('status') or ''),
                    'risk_level': str(t.get('risk_level') or 'medium'),
                    'section': str(t.get('section') or ''),
                    'paragraph_id': str(t.get('paragraph_id') or ''),
                    'triggered_rules': _normalize_str_list(t.get('triggered_rules')),
                    'impact_type': 'dependency_propagated',
                    'needs_recheck': True,
                    'propagated_from': hit_deps,
                }
                changed_prop = True

    affected_tickets = list(affected_tickets_map.values())

    # ---- Target 6: affected_expert_conclusions ----
    affected_expert_conclusions: list[dict[str, Any]] = []
    seen_exp_ids: set[str] = set()
    exp_dict = _as_dict(expert_result)
    exp_candidates: list[dict[str, Any]] = []
    for k in ('expert_opinions', 'opinions', 'adjudications', 'counter_reviews', 'panel_results', 'conclusions'):
        for item in _as_list(exp_dict.get(k)):
            if isinstance(item, dict):
                exp_candidates.append({'_bucket': k, **item})

    touched_sections_lower = {s.lower() for s in touched_sections}
    for idx, ex in enumerate(exp_candidates, start=1):
        ex_pid = str(ex.get('paragraph_id') or '').strip()
        ex_sec = str(ex.get('section') or '').strip()
        ex_tid = str(ex.get('ticket_id') or '').strip()
        ex_role = str(ex.get('expert_role') or ex.get('role') or ex.get('_bucket') or f'expert_{idx}')
        ex_text = str(ex.get('summary') or ex.get('conclusion') or ex.get('rationale') or ex.get('title') or '')
        hit = (
            (ex_pid and ex_pid in touched_para_ids)
            or (ex_tid and ex_tid in affected_tickets_map)
            or (ex_sec and ex_sec.lower() in touched_sections_lower)
            or bool(set(_extract_numbers(ex_text)) & changed_numbers_all)
        )
        if hit:
            ex_id = str(ex.get('id') or ex.get('opinion_id') or f'exp_{idx}_{ex_role}')
            if ex_id not in seen_exp_ids:
                seen_exp_ids.add(ex_id)
                affected_expert_conclusions.append({
                    'conclusion_id': ex_id,
                    'expert_role': ex_role,
                    'bucket': ex.get('_bucket'),
                    'paragraph_id': ex_pid,
                    'section': ex_sec,
                    'ticket_id': ex_tid,
                    'summary': _snippet(ex_text, 160),
                    'needs_re_evaluation': True,
                })

    # ---- Target 7: minimal_recheck_plan (NEVER blindly re-run untouched sections!) ----
    rules_to_rerun: list[str] = []
    experts_to_rerun: list[str] = []
    checks_to_rerun: list[dict[str, Any]] = []

    def _add_unique(target: list[str], val: str) -> None:
        if val and val not in target:
            target.append(val)

    # Pull rules from affected tickets
    for at in affected_tickets:
        for r in at['triggered_rules']:
            _add_unique(rules_to_rerun, r)
        checks_to_rerun.append({
            'check_id': f'recheck_ticket:{at["ticket_id"]}',
            'target_scope': 'ticket',
            'paragraph_ids': [at['paragraph_id']] if at['paragraph_id'] else [],
            'reason': f'工单 {at["ticket_id"]} 受修订影响（{at["impact_type"]}）',
        })

    # Pull rules from quality_report findings on touched paragraphs ONLY
    qrep = _as_dict(quality_report)
    q_findings: list[dict[str, Any]] = []
    for k in ('findings', 'issues', 'rule_hits', 'claim_risks', 'statistical_checks'):
        q_findings.extend(it for it in _as_list(qrep.get(k)) if isinstance(it, dict))
    dims = qrep.get('dimensions')
    if isinstance(dims, dict):
        for dv in dims.values():
            if isinstance(dv, dict):
                q_findings.extend(it for it in _as_list(dv.get('findings') or dv.get('issues')) if isinstance(it, dict))
    for qf in q_findings:
        q_pid = str(qf.get('paragraph_id') or '').strip()
        if not q_pid and isinstance(qf.get('anchors'), list) and qf['anchors']:
            a0 = qf['anchors'][0]
            if isinstance(a0, dict):
                q_pid = str(a0.get('paragraph_id') or a0.get('ref') or '').strip()
        if q_pid and q_pid in touched_para_ids:
            for rid in _normalize_str_list(qf.get('rule_ids') or qf.get('rule_id') or qf.get('triggered_rules')):
                _add_unique(rules_to_rerun, rid)

    # Content-triggered targeted rules & minimal expert routing
    touched_text_blob = ' '.join(
        [ch['original_text'] + ' ' + ch['revised_text'] for ch in changed_paragraphs]
        + [ap['revised_text'] for ap in added_paragraphs]
        + [rm['original_text'] for rm in removed_paragraphs]
    )
    touched_pids_sorted = sorted(touched_para_ids)

    if changed_numbers_all or _RE_STAT_CUE.search(touched_text_blob):
        _add_unique(rules_to_rerun, 'STAT:NUMERIC_CONSISTENCY')
        _add_unique(rules_to_rerun, 'STAT:RECOMPUTATION')
        _add_unique(experts_to_rerun, 'statistical_methodologist')
        checks_to_rerun.append({
            'check_id': 'recheck_numeric_stat_consistency',
            'target_scope': 'touched_paragraphs',
            'paragraph_ids': touched_pids_sorted,
            'reason': '修订涉及数值或统计表述，仅对受影响段落与关联下游主张执行定向复算。',
        })

    if affected_figures or touched_table_refs:
        _add_unique(rules_to_rerun, 'FIG:CROSS_MODAL_CONSISTENCY')
        _add_unique(experts_to_rerun, 'figure_data_verifier')
        checks_to_rerun.append({
            'check_id': 'recheck_figure_text_alignment',
            'target_scope': 'affected_figures',
            'paragraph_ids': touched_pids_sorted,
            'figures': [f['figure_id'] for f in affected_figures],
            'reason': '修订涉及插图/表格引用或关联数值，仅复核受影响图表。',
        })

    if affected_citations:
        _add_unique(rules_to_rerun, 'CITE:REFERENCE_PROVENANCE')
        _add_unique(experts_to_rerun, 'citation_evidence_verifier')
        checks_to_rerun.append({
            'check_id': 'recheck_citations',
            'target_scope': 'affected_citations',
            'paragraph_ids': touched_pids_sorted,
            'citations': [c['citation_ref'] for c in affected_citations],
            'reason': '修订新增、删除或修改了引文上下文，仅复核变动引文。',
        })

    if affected_claims or _RE_CAUSAL_CUE.search(touched_text_blob):
        _add_unique(rules_to_rerun, 'CLAIM:EVIDENCE_BOUNDARY')
        _add_unique(experts_to_rerun, 'claim_evidence_auditor')
        checks_to_rerun.append({
            'check_id': 'recheck_claim_boundaries',
            'target_scope': 'affected_claims',
            'paragraph_ids': sorted({c['paragraph_id'] for c in affected_claims if c.get('paragraph_id')}),
            'reason': '修订涉及研究主张或因果强弱措辞，仅复核受影响主张边界。',
        })

    if _RE_METHOD_CUE.search(touched_text_blob):
        _add_unique(rules_to_rerun, 'DESIGN:METHOD_REPRODUCIBILITY')
        _add_unique(experts_to_rerun, 'domain_methodologist')

    for aec in affected_expert_conclusions:
        _add_unique(experts_to_rerun, str(aec['expert_role']))

    if any(t['risk_level'] in ('critical', 'high') for t in affected_tickets) or len(affected_expert_conclusions) > 0:
        _add_unique(experts_to_rerun, 'independent_counter_reviewer')

    skipped_unchanged_sections = sorted(
        sec for sec in all_sections if sec not in touched_sections
    )
    total_para_count = max(1, len(ordered_ids))
    scope_ratio = round(len(touched_para_ids) / total_para_count, 4)

    minimal_recheck_plan = {
        'targeted_paragraph_ids': touched_pids_sorted,
        'targeted_sections': sorted(touched_sections),
        'skipped_unchanged_sections': skipped_unchanged_sections,
        'skipped_unchanged_paragraph_ids': [u['paragraph_id'] for u in unchanged_paragraphs],
        'rules_to_rerun': rules_to_rerun,
        'experts_to_rerun': experts_to_rerun,
        'checks_to_rerun': checks_to_rerun,
        'recheck_scope_ratio': scope_ratio,
        'full_rerun_avoided': len(unchanged_paragraphs) > 0,
        'no_op': len(touched_para_ids) == 0,
    }

    # ---- Build Renderable Impact Graph (`nodes`, `edges`) ----
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    added_node_ids: set[str] = set()

    def _add_node(nid: str, ntype: str, label: str, **extra: Any) -> None:
        if nid not in added_node_ids:
            added_node_ids.add(nid)
            nodes.append({'id': nid, 'type': ntype, 'label': label, **extra})

    for ch in changed_paragraphs:
        pnid = f'para:{ch["paragraph_id"]}'
        _add_node(pnid, 'changed_paragraph', f'{ch["section"]} §{ch["paragraph_id"]}', section=ch['section'], change_ratio=ch['change_ratio'])
    for ap in added_paragraphs:
        pnid = f'para:{ap["paragraph_id"]}'
        _add_node(pnid, 'added_paragraph', f'+ {ap["section"]} §{ap["paragraph_id"]}', section=ap['section'])
    for rm in removed_paragraphs:
        pnid = f'para:{rm["paragraph_id"]}'
        _add_node(pnid, 'removed_paragraph', f'- {rm["section"]} §{rm["paragraph_id"]}', section=rm['section'])

    for cl in affected_claims:
        cnid = f'claim:{cl["claim_id"]}'
        _add_node(cnid, 'claim', cl.get('revised_excerpt') or cl.get('original_excerpt') or cl['claim_id'], impact_type=cl['impact_type'])
        if cl.get('paragraph_id') and f'para:{cl["paragraph_id"]}' in added_node_ids:
            edges.append({'source': f'para:{cl["paragraph_id"]}', 'target': cnid, 'type': 'impacts_claim'})
        elif changed_paragraphs:
            edges.append({'source': f'para:{changed_paragraphs[0]["paragraph_id"]}', 'target': cnid, 'type': 'propagates_claim'})

    for ev in affected_evidence:
        enid = f'evidence:{ev["evidence_id"]}'
        _add_node(enid, 'evidence', ev['summary'], entity_type=ev['entity_type'])
        if ev.get('paragraph_id') and f'para:{ev["paragraph_id"]}' in added_node_ids:
            edges.append({'source': f'para:{ev["paragraph_id"]}', 'target': enid, 'type': 'impacts_evidence'})

    for fig in affected_figures:
        fnid = f'figure:{fig["figure_id"]}'
        _add_node(fnid, 'figure', fig['figure_id'], impact_type=fig['impact_type'])
        for pid_ref in fig.get('paragraph_ids') or []:
            if f'para:{pid_ref}' in added_node_ids:
                edges.append({'source': f'para:{pid_ref}', 'target': fnid, 'type': 'impacts_figure'})

    for cite in affected_citations:
        ctnid = f'citation:{cite["citation_ref"]}@{cite["paragraph_id"]}'
        _add_node(ctnid, 'citation', cite['citation_ref'], impact_type=cite['impact_type'])
        if f'para:{cite["paragraph_id"]}' in added_node_ids:
            edges.append({'source': f'para:{cite["paragraph_id"]}', 'target': ctnid, 'type': 'impacts_citation'})

    for tkt in affected_tickets:
        tnid = f'ticket:{tkt["ticket_id"]}'
        _add_node(tnid, 'ticket', tkt['title'] or tkt['ticket_id'], risk_level=tkt['risk_level'], status=tkt['current_status'], impact_type=tkt['impact_type'])
        if tkt.get('paragraph_id') and f'para:{tkt["paragraph_id"]}' in added_node_ids:
            edges.append({'source': f'para:{tkt["paragraph_id"]}', 'target': tnid, 'type': 'impacts_ticket'})
        for dep_tid in tkt.get('propagated_from') or []:
            edges.append({'source': f'ticket:{dep_tid}', 'target': tnid, 'type': 'propagates_to_ticket'})

    for aec in affected_expert_conclusions:
        xnid = f'expert:{aec["conclusion_id"]}'
        _add_node(xnid, 'expert_conclusion', f'{aec["expert_role"]}: {aec["summary"]}', expert_role=aec['expert_role'])
        if aec.get('paragraph_id') and f'para:{aec["paragraph_id"]}' in added_node_ids:
            edges.append({'source': f'para:{aec["paragraph_id"]}', 'target': xnid, 'type': 'invalidates_expert_conclusion'})
        elif aec.get('ticket_id') and f'ticket:{aec["ticket_id"]}' in added_node_ids:
            edges.append({'source': f'ticket:{aec["ticket_id"]}', 'target': xnid, 'type': 'invalidates_expert_conclusion'})

    for chk in checks_to_rerun:
        rnid = f'recheck:{chk["check_id"]}'
        _add_node(rnid, 'recheck_task', chk['check_id'], reason=chk['reason'])
        for pid_ref in chk.get('paragraph_ids') or []:
            if f'para:{pid_ref}' in added_node_ids:
                edges.append({'source': f'para:{pid_ref}', 'target': rnid, 'type': 'schedules_recheck'})

    return {
        'schema': SCHEMA_INNOVATIONS_V2,
        'diff_summary': {
            'total_paragraphs': len(ordered_ids),
            'changed_count': len(changed_paragraphs),
            'added_count': len(added_paragraphs),
            'removed_count': len(removed_paragraphs),
            'unchanged_count': len(unchanged_paragraphs),
        },
        'changed_paragraphs': changed_paragraphs,
        'added_paragraphs': added_paragraphs,
        'removed_paragraphs': removed_paragraphs,
        'unchanged_paragraphs': unchanged_paragraphs,
        'affected_claims': affected_claims,
        'affected_evidence': affected_evidence,
        'affected_figures': affected_figures,
        'affected_citations': affected_citations,
        'affected_tickets': affected_tickets,
        'affected_expert_conclusions': affected_expert_conclusions,
        'minimal_recheck_plan': minimal_recheck_plan,
        'nodes': nodes,
        'edges': edges,
        'graph': {
            'nodes': nodes,
            'edges': edges,
        },
    }


# ===========================================================================
# 10.3 Submission Readiness Intelligence (Hard No-Acceptance-Prediction Invariant)
# ===========================================================================

def evaluate_submission_readiness_v2(
    *,
    document: dict[str, Any] | None = None,
    quality_report: dict[str, Any] | None = None,
    tickets: list[dict[str, Any]] | None = None,
    evidence_sufficiency_summary: dict[str, Any] | None = None,
    revision_progress: dict[str, Any] | None = None,
    discipline: str = 'general',
    venue_template_id: str = 'generic_preprint_v1',
    project_id: str | None = None,
    venue_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Synthesize quality dimensions, Ticket V2 state, evidence sufficiency,
    revision progress, discipline reminders, and venue template rules into a
    prioritized 4-bucket pre-submission checklist.

    HARD EPISTEMIC INVARIANT:
      - `predicts_acceptance` is ALWAYS `False`.
      - `acceptance_probability` is ALWAYS `None`.
      - `guarantees_publication` is ALWAYS `False`.
    """
    blockers: list[dict[str, Any]] = []
    recommended_before_submit: list[dict[str, Any]] = []
    verified_ready: list[dict[str, Any]] = []
    unknowns_requiring_author_check: list[dict[str, Any]] = []

    def _item(
        item_id: str,
        category: str,
        title: str,
        detail: str,
        *,
        priority: str = 'P1',
        source: str = 'readiness_v2',
        action: str = '',
        ticket_id: str = '',
    ) -> dict[str, Any]:
        return {
            'item_id': item_id,
            'category': category,
            'title': title,
            'detail': detail,
            'priority': priority,
            'source': source,
            'action': action,
            'ticket_id': ticket_id,
        }

    # 1. Resolve venue template cleanly via prototype.venue_templates.get_template
    template_used = get_template(
        venue_template_id,
        project_id=project_id,
        db_path=venue_db_path,
    )
    template_fallback_used = False
    if template_used is None:
        template_fallback_used = True
        template_used = get_template('generic_preprint_v1') or dict(BUILTIN_TEMPLATES['generic_preprint_v1'])
        unknowns_requiring_author_check.append(
            _item(
                'venue_template_missing',
                'venue_template',
                f'未找到目标模板 {venue_template_id!r}，已回退至通用预印本参考模板',
                '请核对目标期刊/会议模板编号，或按目标期刊最新作者指南人工逐项复核。',
                priority='P1',
                source='venue_templates',
            )
        )

    # Run deterministic venue gap analysis if document has manuscript paragraphs
    venue_gap_summary: dict[str, Any] | None = None
    if isinstance(document, dict):
        doc_for_venue = document
        if 'manuscript' not in document and isinstance(document.get('paragraphs'), list):
            doc_for_venue = {'manuscript': {'title': document.get('title', ''), 'paragraphs': document['paragraphs']}}
        if isinstance(doc_for_venue.get('manuscript'), dict) and isinstance(doc_for_venue['manuscript'].get('paragraphs'), list):
            try:
                gap_res = evaluate_venue_gap_analysis(
                    doc_for_venue,
                    template_id=template_used['id'],
                    project_id=project_id,
                    db_path=venue_db_path,
                )
                venue_gap_summary = gap_res.get('summary') if isinstance(gap_res.get('summary'), dict) else {}
                for gap in _as_list(gap_res.get('gaps')):
                    if not isinstance(gap, dict):
                        continue
                    g_status = str(gap.get('status') or '')
                    g_sev = str(gap.get('severity') or 'minor')
                    g_id = f'venue:{gap.get("requirement_id", "")}'
                    g_title = str(gap.get('title') or g_id)
                    g_detail = str(_as_dict(gap.get('basis')).get('summary') or gap.get('action_hint') or '')
                    g_action = str(gap.get('action_hint') or '')
                    if g_status == 'satisfied':
                        verified_ready.append(
                            _item(g_id, 'venue_template', g_title, g_detail, priority='P3', source='venue_templates')
                        )
                    elif g_status == 'unsatisfied' and g_sev == 'blocking':
                        blockers.append(
                            _item(g_id, 'venue_template', g_title, g_detail, priority='P0', source='venue_templates', action=g_action)
                        )
                    elif g_status in ('unsatisfied', 'partially_satisfied'):
                        recommended_before_submit.append(
                            _item(g_id, 'venue_template', g_title, g_detail, priority='P1' if g_sev == 'major' else 'P2', source='venue_templates', action=g_action)
                        )
                    elif g_status == 'needs_verification':
                        unknowns_requiring_author_check.append(
                            _item(g_id, 'venue_template', g_title, g_detail, priority='P1', source='venue_templates', action=g_action)
                        )
            except Exception:
                pass

    # 2. Synthesize Tickets V2 status & risk closure
    ticket_list = [t for t in _as_list(tickets) if isinstance(t, dict)]
    ticket_counts = Counter(str(t.get('status') or 'Unknown') for t in ticket_list)
    open_high_tickets = 0
    resolved_tickets = 0

    for t in ticket_list:
        tid = str(t.get('ticket_id') or t.get('id') or '')
        status = str(t.get('status') or 'Detected')
        risk = str(t.get('risk_level') or 'medium').lower()
        title = str(t.get('title') or tid)
        uncertainty = str(t.get('uncertainty') or '').strip()

        if status == 'Resolved':
            resolved_tickets += 1
            verified_ready.append(
                _item(
                    f'ticket:{tid}',
                    'ticket_closure',
                    f'已闭环工单：{title}',
                    '已通过定向复核回执并完成作者确认。',
                    priority='P3',
                    source='ticket_workflow_v2',
                    ticket_id=tid,
                )
            )
        elif status == 'Rejected with Evidence':
            verified_ready.append(
                _item(
                    f'ticket:{tid}',
                    'ticket_closure',
                    f'作者附证据驳回：{title}',
                    '作者已提供实质反证并记录于审计链。',
                    priority='P3',
                    source='ticket_workflow_v2',
                    ticket_id=tid,
                )
            )
        elif status == 'Deferred':
            recommended_before_submit.append(
                _item(
                    f'ticket:{tid}',
                    'ticket_closure',
                    f'暂缓工单待投稿前复查：{title}',
                    '当前处于 Deferred 状态，建议投稿前确认是否需要补充说明或修订。',
                    priority='P2',
                    source='ticket_workflow_v2',
                    action='确认暂缓理由是否应在局限性或答复信中说明。',
                    ticket_id=tid,
                )
            )
        elif status in ('Evidence Pending', 'Counter Review') and risk not in ('critical', 'high'):
            unknowns_requiring_author_check.append(
                _item(
                    f'ticket:{tid}',
                    'ticket_evidence',
                    f'待补证据/反方审查中：{title}',
                    uncertainty or '当前工单缺少充分证据或正处于独立反方审查，需要作者提供证据或确认。',
                    priority='P1',
                    source='ticket_workflow_v2',
                    action='补充原始数据、方法依据或回应反方审查意见。',
                    ticket_id=tid,
                )
            )
        else:
            if risk in ('critical', 'high'):
                open_high_tickets += 1
                blockers.append(
                    _item(
                        f'ticket:{tid}',
                        'ticket_closure',
                        f'未闭环高风险工单 [{risk}]：{title}',
                        f'当前状态为 {status}，须完成实质修订与定向复核闭环后再投稿。',
                        priority='P0',
                        source='ticket_workflow_v2',
                        action=str(t.get('revision_suggestion') or '提交修订文本并完成定向复核。'),
                        ticket_id=tid,
                    )
                )
            else:
                recommended_before_submit.append(
                    _item(
                        f'ticket:{tid}',
                        'ticket_closure',
                        f'未闭环中低风险工单 [{risk}]：{title}',
                        f'当前状态为 {status}。',
                        priority='P1' if risk == 'medium' else 'P2',
                        source='ticket_workflow_v2',
                        action=str(t.get('revision_suggestion') or '建议投稿前修订或附证据说明。'),
                        ticket_id=tid,
                    )
                )
            if uncertainty:
                unknowns_requiring_author_check.append(
                    _item(
                        f'ticket_unc:{tid}',
                        'uncertainty',
                        f'工单存在未决不确定性：{title}',
                        uncertainty,
                        priority='P1',
                        source='ticket_workflow_v2',
                        ticket_id=tid,
                    )
                )

    # 3. Synthesize 10-Dimension Quality Report
    qrep = _as_dict(quality_report)
    dims = qrep.get('dimensions')
    dim_summary: dict[str, Any] = {}
    if isinstance(dims, dict):
        for dim_name, dim_val in dims.items():
            d = _as_dict(dim_val)
            d_status = str(d.get('status') or '').lower()
            d_issues = _as_list(d.get('findings') or d.get('issues'))
            dim_summary[dim_name] = {'status': d_status or ('pass' if not d_issues else 'attention'), 'issue_count': len(d_issues)}
            if d_status in ('pass', 'clear', 'satisfied', 'ok') and not d_issues:
                verified_ready.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度通过：{dim_name}', '该维度未检出阻断性规则冲突。', priority='P3', source='quality_report')
                )
            elif d_status in ('blocking', 'fail', 'failed', 'critical'):
                blockers.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度阻断：{dim_name}', str(d.get('summary') or f'检出 {len(d_issues)} 项高风险问题。'), priority='P0', source='quality_report')
                )
            elif d_status in ('unknown', 'needs_verification', 'insufficient_data', 'requires_raw_data'):
                unknowns_requiring_author_check.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度待人工核验：{dim_name}', str(d.get('summary') or '缺少逐行原始数据或上下文，无法自动确证。'), priority='P1', source='quality_report')
                )
            elif d_issues:
                recommended_before_submit.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度建议修订：{dim_name}', str(d.get('summary') or f'检出 {len(d_issues)} 项待关注问题。'), priority='P1', source='quality_report')
                )
    elif isinstance(dims, list):
        for d in dims:
            if not isinstance(d, dict):
                continue
            dim_name = str(d.get('dimension') or d.get('name') or 'unknown')
            d_status = str(d.get('status') or '').lower()
            d_issues = _as_list(d.get('findings') or d.get('issues'))
            dim_summary[dim_name] = {'status': d_status or ('pass' if not d_issues else 'attention'), 'issue_count': len(d_issues)}
            if d_status in ('pass', 'clear', 'satisfied', 'ok') and not d_issues:
                verified_ready.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度通过：{dim_name}', '该维度未检出阻断性规则冲突。', priority='P3', source='quality_report')
                )
            elif d_status in ('blocking', 'fail', 'failed', 'critical'):
                blockers.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度阻断：{dim_name}', str(d.get('summary') or f'检出 {len(d_issues)} 项高风险问题。'), priority='P0', source='quality_report')
                )
            elif d_status in ('unknown', 'needs_verification', 'insufficient_data', 'requires_raw_data'):
                unknowns_requiring_author_check.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度待人工核验：{dim_name}', str(d.get('summary') or '缺少原始数据，需作者核验。'), priority='P1', source='quality_report')
                )
            elif d_issues:
                recommended_before_submit.append(
                    _item(f'quality_dim:{dim_name}', 'quality_dimension', f'质量维度建议修订：{dim_name}', str(d.get('summary') or f'检出 {len(d_issues)} 项待关注问题。'), priority='P1', source='quality_report')
                )

    for qf in _as_list(qrep.get('findings') or qrep.get('issues')):
        if not isinstance(qf, dict):
            continue
        vb = str(qf.get('verification_boundary') or '').lower()
        sev = str(qf.get('risk_level') or qf.get('severity') or 'medium').lower()
        qtitle = str(qf.get('title') or qf.get('message') or qf.get('rule_id') or '质量核查项')
        qid = str(qf.get('id') or qf.get('finding_id') or qf.get('rule_id') or qtitle[:24])
        if vb in ('requires_raw_data', 'requires_biostatistician_review'):
            unknowns_requiring_author_check.append(
                _item(f'q_bound:{qid}', 'verification_boundary', f'需原始数据/专家核验：{qtitle}', f'验证边界：{vb}', priority='P1', source='quality_report')
            )
        elif sev in ('critical', 'blocking') and not ticket_list:
            blockers.append(
                _item(f'q_crit:{qid}', 'quality_finding', f'关键质量问题：{qtitle}', str(qf.get('suggestion') or qtitle), priority='P0', source='quality_report')
            )

    # 4. Synthesize Evidence Sufficiency Summary
    ev_sum = _as_dict(evidence_sufficiency_summary)
    if ev_sum:
        if ev_sum.get('missing_raw_data') or ev_sum.get('requires_raw_data_count', 0) > 0:
            unknowns_requiring_author_check.append(
                _item(
                    'ev:missing_raw_data',
                    'evidence_sufficiency',
                    '存在缺少逐行原始数据的统计/实验指标',
                    '系统未获取逐行原始实验数据，无法对分布假设与原始统计量执行完整复算，请作者核对原始记录。',
                    priority='P1',
                    source='evidence_sufficiency',
                )
            )
        if ev_sum.get('independence_unconfirmed_count', 0) > 0 or ev_sum.get('has_independence_unconfirmed'):
            unknowns_requiring_author_check.append(
                _item(
                    'ev:independence_unconfirmed',
                    'evidence_sufficiency',
                    '部分交叉引文证据存在“独立性未确认”',
                    '引文未披露完整数据集/队列来源，有效独立证据数仅能给出区间估计，需作者人工确认。',
                    priority='P1',
                    source='evidence_sufficiency',
                )
            )
        if ev_sum.get('non_fulltext_citation_count', 0) > 0:
            unknowns_requiring_author_check.append(
                _item(
                    'ev:non_fulltext_citations',
                    'evidence_sufficiency',
                    f'存在 {int(ev_sum["non_fulltext_citation_count"])} 条仅元数据/仅摘要引文未全文核验',
                    'can_verify_fulltext 为 False 的引文不可视为全文已验证，请作者查阅原文核实引用细节。',
                    priority='P1',
                    source='evidence_sufficiency',
                )
            )
        if ev_sum.get('unresolved_true_conflicts', 0) > 0:
            blockers.append(
                _item(
                    'ev:true_conflicts',
                    'evidence_sufficiency',
                    f'存在 {int(ev_sum["unresolved_true_conflicts"])} 项未解释的跨论文真实证据冲突',
                    '在相同队列、条件与统计口径下存在直接矛盾，投稿前须完成说明或实验核实。',
                    priority='P0',
                    source='evidence_sufficiency',
                )
            )
        if (
            not ev_sum.get('unresolved_true_conflicts')
            and not ev_sum.get('missing_raw_data')
            and ev_sum.get('verified_evidence_count', 0) > 0
        ):
            verified_ready.append(
                _item(
                    'ev:verified_core',
                    'evidence_sufficiency',
                    f'已核验 {int(ev_sum["verified_evidence_count"])} 条支撑证据',
                    '当前已提供的可验证证据链核查通过。',
                    priority='P3',
                    source='evidence_sufficiency',
                )
            )

    # 5. Synthesize Revision Progress
    rev_prog = _as_dict(revision_progress)
    if rev_prog:
        pending_revs = int(rev_prog.get('pending_revisions') or 0)
        unverified_verbal = int(rev_prog.get('verbal_only_responses') or 0)
        rechecked_passed = int(rev_prog.get('rechecked_passed') or 0)
        if unverified_verbal > 0:
            blockers.append(
                _item(
                    'rev:verbal_only',
                    'revision_progress',
                    f'存在 {unverified_verbal} 项仅口头回复而未经实质修订验证的问题',
                    '口头文字说明不能关闭证据核验类工单，请提交正文/数据实质修订并执行定向复核。',
                    priority='P0',
                    source='revision_progress',
                )
            )
        if pending_revs > 0:
            recommended_before_submit.append(
                _item(
                    'rev:pending',
                    'revision_progress',
                    f'尚有 {pending_revs} 项修订任务未提交或未复核',
                    '建议完成全部修订并运行修订影响图最小复核计划。',
                    priority='P1',
                    source='revision_progress',
                )
            )
        if rechecked_passed > 0:
            verified_ready.append(
                _item(
                    'rev:rechecked_passed',
                    'revision_progress',
                    f'已完成 {rechecked_passed} 项修订的定向复核验收',
                    '修订 Diff 与确定性复核均已留存审计记录。',
                    priority='P3',
                    source='revision_progress',
                )
            )

    # 6. Discipline-specific checklist reminders
    disc_key = str(discipline or 'general').strip().lower()
    full_doc_text = '\n'.join(p['text'] for p in _extract_paragraphs_flexible(document))
    for dchk in DISCIPLINE_SUBMISSION_CHECKLISTS.get(disc_key, []):
        if full_doc_text and re.search(dchk['keywords'], full_doc_text, re.I):
            verified_ready.append(
                _item(
                    dchk['id'],
                    f'discipline:{disc_key}',
                    f'[{disc_key}] 检出学科要素：{dchk["title"]}',
                    dchk['detail'],
                    priority='P3',
                    source='discipline_checklist',
                )
            )
        else:
            unknowns_requiring_author_check.append(
                _item(
                    dchk['id'],
                    f'discipline:{disc_key}',
                    f'[{disc_key}] 请作者人工核对：{dchk["title"]}',
                    dchk['detail'],
                    priority='P1',
                    source='discipline_checklist',
                    action='结合本学科报告规范核对稿件与补充材料是否已完整披露。',
                )
            )

    if blockers:
        readiness_stage = 'blocked_by_open_issues'
    elif unknowns_requiring_author_check:
        readiness_stage = 'needs_author_verification'
    elif recommended_before_submit:
        readiness_stage = 'recommended_polish_remaining'
    else:
        readiness_stage = 'checklist_ready_for_author_final_review'

    return {
        'schema': SCHEMA_INNOVATIONS_V2,
        'discipline': disc_key,
        'venue_template': {
            'template_id': template_used['id'],
            'requested_template_id': venue_template_id,
            'fallback_used': template_fallback_used,
            'name': template_used.get('name', ''),
            'venue_family': template_used.get('venue_family', ''),
            'template_authority': template_used.get('template_authority', 'reference_guide'),
            'is_official_requirement': False,
            'source': template_used.get('source', ''),
            'version': template_used.get('version', '1.0'),
            'gap_summary': venue_gap_summary,
        },
        'readiness_stage': readiness_stage,
        'summary': {
            'blocker_count': len(blockers),
            'recommended_count': len(recommended_before_submit),
            'verified_ready_count': len(verified_ready),
            'unknowns_count': len(unknowns_requiring_author_check),
            'total_tickets': len(ticket_list),
            'open_high_risk_tickets': open_high_tickets,
            'resolved_tickets': resolved_tickets,
            'tickets_by_status': dict(ticket_counts),
            'quality_dimensions_evaluated': len(dim_summary),
        },
        'blockers': blockers,
        'recommended_before_submit': recommended_before_submit,
        'verified_ready': verified_ready,
        'unknowns_requiring_author_check': unknowns_requiring_author_check,
        # HARD EPISTEMIC INVARIANT — NEVER predicts acceptance or guarantees publication!
        'predicts_acceptance': False,
        'acceptance_probability': None,
        'guarantees_publication': False,
        'honesty_notice': READINESS_HONESTY_NOTICE,
    }


# ===========================================================================
# 10.4 Explainable Research Decisions (7-Field Structured Explanation Card)
# ===========================================================================

def build_explainable_decision_card(
    item: dict[str, Any],
    *,
    source_kind: str = 'auto',
    document: dict[str, Any] | None = None,
    related_memory: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a unified 7-field explainable research decision card from any ticket,
    quality finding, or expert adjudication record.
    """
    if not isinstance(item, dict):
        raise ValueError('item 必须为 dict 对象。')

    detected_kind = source_kind
    if detected_kind == 'auto':
        if 'ticket_id' in item or 'triggered_rules' in item:
            detected_kind = 'ticket'
        elif any(k in item for k in ('expert_role', 'adjudication_basis', 'panel_verdict', 'counter_reviews')):
            detected_kind = 'expert_adjudication'
        elif any(k in item for k in ('rule_id', 'dimension', 'verification_boundary', 'risk_type')):
            detected_kind = 'quality_finding'
        else:
            detected_kind = 'generic_finding'

    doc_paras = {p['id']: p for p in _extract_paragraphs_flexible(document)} if document else {}

    title = str(
        item.get('title')
        or item.get('summary')
        or item.get('message')
        or item.get('claim')
        or item.get('rule_id')
        or '科研审查发现'
    ).strip()
    section = str(item.get('section') or item.get('dimension') or 'General').strip()
    paragraph_id = str(item.get('paragraph_id') or '').strip()
    anchors = _as_list(item.get('anchors'))
    if not paragraph_id and anchors and isinstance(anchors[0], dict):
        paragraph_id = str(anchors[0].get('paragraph_id') or anchors[0].get('ref') or '').strip()
    if paragraph_id in doc_paras and section == 'General':
        section = doc_paras[paragraph_id]['section']

    risk_level = str(item.get('risk_level') or item.get('severity') or 'medium').lower()

    # 1. why_triggered
    trigger_chain: list[str] = []
    if item.get('triggered_rules'):
        trigger_chain.append(f'命中规则：{", ".join(_normalize_str_list(item.get("triggered_rules")))}')
    elif item.get('rule_id'):
        trigger_chain.append(f'命中规则：{item["rule_id"]}')
    if item.get('expert_role'):
        trigger_chain.append(f'专家视角：{item["expert_role"]}')
    if item.get('adjudication_basis'):
        trigger_chain.append(f'裁决依据：{item["adjudication_basis"]}')
    if not trigger_chain:
        trigger_chain.append(f'基于 {detected_kind} 确定性核查条件触发')

    why_triggered = {
        'summary': str(item.get('why_triggered') or item.get('rationale') or item.get('message') or title).strip(),
        'source_kind': detected_kind,
        'risk_level': risk_level,
        'section': section,
        'paragraph_id': paragraph_id,
        'trigger_chain': trigger_chain,
    }

    # 2. supporting_evidence (with verbatim quotes & locators)
    supporting_evidence: list[dict[str, Any]] = []
    seen_quotes: set[str] = set()

    def _push_support(quote: str, pid: str, sec: str, source: str, locator: dict[str, Any] | None = None) -> None:
        q = str(quote or '').strip()
        key = f'{pid}|{q[:100]}'
        if not q and not pid:
            return
        if key in seen_quotes:
            return
        seen_quotes.add(key)
        supporting_evidence.append({
            'quote': q or _snippet(doc_paras.get(pid, {}).get('text', ''), 180),
            'paragraph_id': pid,
            'section': sec or doc_paras.get(pid, {}).get('section', section),
            'source': source,
            'locator': locator or {'kind': 'paragraph', 'paragraph_id': pid, 'section': sec or section},
        })

    if item.get('verbatim_quote') or item.get('quote'):
        _push_support(
            str(item.get('verbatim_quote') or item.get('quote')),
            paragraph_id,
            section,
            'manuscript_verbatim',
        )

    for anc in anchors:
        if isinstance(anc, dict):
            apid = str(anc.get('paragraph_id') or anc.get('ref') or paragraph_id)
            _push_support(
                str(anc.get('quote') or anc.get('label') or ''),
                apid,
                str(anc.get('section') or section),
                str(anc.get('kind') or 'anchor'),
                locator=dict(anc),
            )

    for raw_ev in _as_list(item.get('supporting_evidence') or item.get('evidence')):
        if isinstance(raw_ev, dict):
            epid = str(raw_ev.get('paragraph_id') or raw_ev.get('ref') or paragraph_id)
            _push_support(
                str(raw_ev.get('quote') or raw_ev.get('verbatim_quote') or raw_ev.get('summary') or raw_ev.get('text') or ''),
                epid,
                str(raw_ev.get('section') or section),
                str(raw_ev.get('source') or raw_ev.get('role') or 'supporting_evidence'),
                locator=raw_ev.get('locator') if isinstance(raw_ev.get('locator'), dict) else None,
            )
        elif isinstance(raw_ev, str) and raw_ev.strip():
            _push_support(raw_ev.strip(), paragraph_id, section, 'supporting_evidence')

    if not supporting_evidence and paragraph_id in doc_paras:
        _push_support(doc_paras[paragraph_id]['text'], paragraph_id, doc_paras[paragraph_id]['section'], 'manuscript_lookup')

    # 3. rules_applied (each carries rule_id, version, discipline, source_basis)
    rules_applied: list[dict[str, Any]] = []
    default_disc = str(item.get('discipline') or _as_dict(item.get('metadata')).get('discipline') or 'general').strip()
    default_ver = str(item.get('rule_version') or item.get('version') or 'v8.0').strip()
    default_basis = str(
        item.get('source_basis')
        or item.get('basis')
        or item.get('adjudication_basis')
        or 'LunHeng V8 deterministic scientific quality & epistemology standard'
    ).strip()

    raw_rules = item.get('rules_applied') or item.get('triggered_rules') or item.get('rule_ids')
    if isinstance(raw_rules, list) and raw_rules:
        for rr in raw_rules:
            if isinstance(rr, dict):
                rules_applied.append({
                    'rule_id': str(rr.get('rule_id') or rr.get('id') or 'UNSPECIFIED_RULE'),
                    'version': str(rr.get('version') or default_ver),
                    'discipline': str(rr.get('discipline') or default_disc),
                    'source_basis': str(rr.get('source_basis') or rr.get('basis') or default_basis),
                })
            else:
                rid = str(rr or '').strip()
                if rid:
                    rules_applied.append({
                        'rule_id': rid,
                        'version': default_ver,
                        'discipline': default_disc,
                        'source_basis': default_basis,
                    })
    elif item.get('rule_id') or item.get('risk_type'):
        rules_applied.append({
            'rule_id': str(item.get('rule_id') or item.get('risk_type')),
            'version': default_ver,
            'discipline': default_disc,
            'source_basis': default_basis,
        })
    else:
        rules_applied.append({
            'rule_id': f'{detected_kind.upper()}:GENERIC',
            'version': default_ver,
            'discipline': default_disc,
            'source_basis': default_basis,
        })

    # 4. unknown_information
    unknown_information: list[str] = []
    for k in ('unknown_information', 'missing_information', 'uncertainties', 'epistemic_limits'):
        val = item.get(k)
        if isinstance(val, list):
            for entry in val:
                s = str(entry or '').strip()
                if s and s not in unknown_information:
                    unknown_information.append(s)
        elif isinstance(val, str) and val.strip() and val.strip() not in unknown_information:
            unknown_information.append(val.strip())

    unc_single = str(item.get('uncertainty') or '').strip()
    if unc_single and unc_single not in unknown_information:
        unknown_information.append(unc_single)

    vb = str(item.get('verification_boundary') or '').strip()
    if vb:
        vb_msg = f'验证边界限制：{vb}（缺少原始实验记录时不可替代人工与原始数据复算）'
        if vb_msg not in unknown_information:
            unknown_information.append(vb_msg)

    if not unknown_information:
        unknown_information.append(
            '当前审查仅基于稿件可见文本与结构化元数据；未获取逐行原始实验数据与未公开实验记录，需作者结合原始数据核实。'
        )

    # 5. counter_evidence
    counter_evidence: list[dict[str, Any]] = []
    for ce in _as_list(item.get('counter_evidence') or item.get('counter_arguments') or item.get('alternative_hypotheses')):
        if isinstance(ce, dict):
            counter_evidence.append({
                'source': str(ce.get('source') or ce.get('expert_role') or 'counter_evidence'),
                'summary': str(ce.get('summary') or ce.get('argument') or ce.get('quote') or ce.get('text') or _canonical_json(ce)),
                'paragraph_id': str(ce.get('paragraph_id') or ''),
            })
        elif isinstance(ce, str) and ce.strip():
            counter_evidence.append({'source': 'counter_evidence', 'summary': ce.strip(), 'paragraph_id': ''})

    for op in _as_list(item.get('expert_opinions')):
        if not isinstance(op, dict):
            continue
        stance = str(op.get('stance') or op.get('verdict') or '').lower()
        if stance in ('counter', 'oppose', 'refute', 'challenge', 'disagree', 'downgrade', 'abstain', 'false_positive') or op.get('has_dispute'):
            counter_evidence.append({
                'source': str(op.get('expert_role') or op.get('role') or 'dissenting_expert'),
                'summary': str(op.get('summary') or op.get('rationale') or op.get('argument') or '存在专家异议/反方审查意见'),
                'paragraph_id': str(op.get('paragraph_id') or ''),
            })

    # 6. revision_rationale
    suggestion_text = str(
        item.get('revision_suggestion')
        or item.get('suggestion')
        or item.get('action_hint')
        or item.get('remediation')
        or '建议作者结合原始数据与方法章节核对相关表述，并在必要时提交精准文本修订或附证据说明。'
    ).strip()
    revision_rationale = {
        'suggestion': suggestion_text,
        'rationale': str(
            item.get('revision_rationale')
            or f'针对 {section} 中的触发依据提供可验证的修订路径，确保主张强度、数值与证据边界一致。'
        ).strip(),
        'expected_verification_step': (
            '作者提交实质修订文本后，经由 Scientific Revision Impact Graph 触发最小必要定向复核，'
            '复核回执通过且经作者明确确认后方可关闭工单。'
        ),
        'auto_rewrite_applied': False,
    }

    # 7. author_confirmation_needed
    ev_required = bool(item.get('evidence_verification_required', True))
    checklist_questions = [
        f'该位于 {section}（段落 {paragraph_id or "待定位"}）的表述是否与您的原始实验记录完全一致？',
        '若选择修改，修订后的正文是否已同步更新摘要、图表与结论中的关联表述？',
        '若认为本提示属于语境特例或误报，请提供可复核的反证/原始说明以执行附证据驳回。',
    ]
    author_confirmation_needed = {
        'required': True,
        'evidence_verification_required': ev_required,
        'cannot_auto_close': True,
        'reason': (
            '科研审查系统绝不替作者做最终学术裁决，模型/Agent/系统永不可自动关闭工单；'
            '仅口头说明亦不可关闭需要证据核验的问题。'
        ),
        'checklist_questions': checklist_questions,
    }

    card: dict[str, Any] = {
        'schema': SCHEMA_INNOVATIONS_V2,
        'card_id': 'expcard_' + _sha256_json({'kind': detected_kind, 'title': title, 'pid': paragraph_id})[:16],
        'source_kind': detected_kind,
        'item_id': str(item.get('ticket_id') or item.get('finding_id') or item.get('id') or ''),
        'title': title,
        'why_triggered': why_triggered,
        'supporting_evidence': supporting_evidence,
        'rules_applied': rules_applied,
        'unknown_information': unknown_information,
        'counter_evidence': counter_evidence,
        'revision_rationale': revision_rationale,
        'author_confirmation_needed': author_confirmation_needed,
    }

    if related_memory is not None:
        card['related_project_memory'] = [
            {
                'memory_id': m.get('memory_id'),
                'author_action': m.get('author_action'),
                'rule_effectiveness': m.get('rule_effectiveness'),
                'overturned_prior_judgment': bool(m.get('overturned_prior_judgment')),
                'rationale': m.get('rationale', ''),
            }
            for m in related_memory
            if isinstance(m, dict)
        ]

    return card
