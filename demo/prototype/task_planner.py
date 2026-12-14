# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V5 Autonomous Research Task Planner, WAL Checkpointed Executor & Command Router.

Provides:
  A. Persistent SQLite WAL task store (`ResearchTaskStore`) backed by `agent_tasks`.
  B. Dynamic goal-driven DAG research planner (`plan_research_task`) that analyzes
     bilingual Chinese/English research goals and actual manuscript structure to
     assemble tailored, explainable multi-step execution DAGs over REAL local tools.
  C. Real step-by-step executor (`execute_research_task`, `resume_research_task`,
     `cancel_research_task`) with per-step SQLite WAL checkpointing, pause/resume
     with 0 recomputation of already-completed steps, failure retry, real wall-clock
     `elapsed_ms`, verbatim anchors, and structured Markdown mission reports.
  D. Bilingual natural-language command router (`route_natural_command`) mapping
     author intents to explainable, confirmation-aware workspace actions.

Epistemic & safety guarantees:
  - Track A deterministic tools run 100% locally with 0 LLM calls and 0 external
    network requests.
  - Track B (`react_deep_investigation`) strictly defaults to `allow_model=False`
    (offline deterministic fallback) unless the author explicitly consents.
  - Never auto-closes deterministic rule findings and never predicts acceptance.
  - All tool backends are imported lazily inside their execution helpers (zero
    circular imports and instant module startup).
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import importlib
import importlib.util
import inspect
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any
from uuid import uuid4

SCHEMA_VERSION = 'lunheng.task-planner.v1'
PLAN_SCHEMA_VERSION = 'lunheng.task-plan.v1'
DEFAULT_TASK_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'agent_tasks.sqlite3'

DEMO_ROOT = Path(__file__).resolve().parent.parent
REPRO_EXPERT_PATH = (
    DEMO_ROOT / 'ecosystem' / 'scientific-reproducibility-expert' / 'reproducibility_expert.py'
)
_REPRO_EXPERT_MODULE_NAME = 'lunheng_ecosystem_scientific_reproducibility_expert'

VALID_TASK_STATUSES = ('planned', 'running', 'paused', 'completed', 'failed', 'cancelled')
VALID_STEP_STATUSES = ('pending', 'running', 'completed', 'paused', 'skipped', 'failed', 'cancelled')
TASK_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{3,63}$')

PLANNER_EPISTEMIC_NOTICE = (
    '所有轨道 A 工具均在本机确定性执行（0 外部网络请求、0 隐式模型外发）；'
    '轨道 B 深度调查严格遵守 allow_model 显式授权，绝不自动关闭规则工单，亦不预测录用结果。'
)

# Canonical tool catalog (topological preference order).
TOOL_CATALOG: dict[str, dict[str, Any]] = {
    'deterministic_audit': {
        'tool_name': 'deterministic_audit',
        'title': '轨道 A 确定性规则全量预审',
        'track': 'A_deterministic',
        'order': 10,
        'summary_hint': '执行数据完整性、统计复核、主张边界、引文证据与数值账本 5 类本地规则检查。',
    },
    'computed_facts': {
        'tool_name': 'computed_facts',
        'title': '实验记录精确有理数复算',
        'track': 'A_deterministic',
        'order': 20,
        'summary_hint': '对实验逐行测试记录与划分清单执行只读复算，生成 SHA-256 校验锚定的 facts_hash。',
    },
    'qualifier_disambiguation': {
        'tool_name': 'qualifier_disambiguation',
        'title': '子集限定词口径消歧核查',
        'track': 'A_deterministic',
        'order': 30,
        'summary_hint': '调用 scientific-reproducibility-expert 识别 large/small、full/subset 等成对子集限定词以防误报。',
    },
    'citation_metadata_audit': {
        'tool_name': 'citation_metadata_audit',
        'title': '引文元数据离线格式与抗 SSRF 核查',
        'track': 'A_deterministic',
        'order': 40,
        'summary_hint': '基于 AcademicCitationConnector 对参考文献 DOI/arXiv 执行防 SSRF 白名单规范化与本地登记核对。',
    },
    'submission_readiness': {
        'tool_name': 'submission_readiness',
        'title': '投稿前 12 维就绪度体检',
        'track': 'A_deterministic',
        'order': 50,
        'summary_hint': '从规则覆盖、数值一致、引文完整与溯源绑定等维度输出带分母口径的投稿前体检清单。',
    },
    'consistency_impact': {
        'tool_name': 'consistency_impact',
        'title': '跨段落/跨表格一致性影响网络分析',
        'track': 'A_deterministic',
        'order': 60,
        'summary_hint': '追踪已发现冲突在多文件源码、正文段落与实验表格之间的关联影响范围。',
    },
    'rebuttal_preview': {
        'tool_name': 'rebuttal_preview',
        'title': '逐点审稿回复信与证据索引草拟',
        'track': 'A_deterministic',
        'order': 70,
        'summary_hint': '基于真实工单与逐字锚点确定性生成逐点回复信草稿，未决项显式标注待作者补证。',
    },
    'react_deep_investigation': {
        'tool_name': 'react_deep_investigation',
        'title': 'openJiuwen ReAct 证据深度调查',
        'track': 'B_agent',
        'order': 80,
        'summary_hint': '调用 openJiuwen 证据调查员对高风险工单执行逐字引文核查（未授权 allow_model 时保持本地离线模式）。',
    },
}

_INTENT_PATTERNS: dict[str, re.Pattern[str]] = {
    'stats_repro': re.compile(
        r'(统计|样本量?|复算|复现|可复现|限定词|消歧|误报|混淆矩阵|泄漏|准确率|数据划分|子集|'
        r'\b(?:stat(?:istic)?s?|sample(?:\s+size)?|reproducib\w*|qualifier|disambiguat\w*|'
        r'confusion|leakage|accuracy|split|subset|large\s*/\s*small)\b)',
        re.I,
    ),
    'submission': re.compile(
        r'(投稿|体检|12\s*维|十二维|全维度|全量|全面|就绪|自查|清单|准备|终审|出稿|'
        r'\b(?:submi\w*|readiness|checklist|pre[- ]?submission|12[- ]?dim\w*|comprehensive|full\s+audit)\b)',
        re.I,
    ),
    'citation': re.compile(
        r'(文献|引文|参考文献|doi|arxiv|crossref|ssrf|元数据|书目|'
        r'\b(?:citation|reference|bibliograph\w*|metadata)\b)',
        re.I,
    ),
    'rebuttal': re.compile(
        r'(回复信|审稿回复|返修|逐点回复|补证信|审稿意见|'
        r'\b(?:rebuttal|response\s+letter|reviewer\s+response|point[- ]by[- ]point)\b)',
        re.I,
    ),
    'consistency': re.compile(
        r'(一致性|影响网络|传播|关联图|图谱|跨表|跨文件|连锁|波及|冲突网络|'
        r'\b(?:consistency|impact(?:\s+network)?|propagat\w*|cross[- ]?(?:table|file)|conflict\s+graph)\b)',
        re.I,
    ),
    'deep_investigate': re.compile(
        r'(深度|深查|反证|调查|追查|react|ai\s*调查|调查员|修订建议|逐字补丁|'
        r'\b(?:deep|investigat\w*|counterevidence|counter[- ]?evidence|react\b|agent\s+investigat\w*)\b)',
        re.I,
    ),
    'checkpoint_demo': re.compile(
        r'(断点|暂停|恢复|演练|wal\s*恢复|分步演示|'
        r'\b(?:checkpoint|pause|resume|wal\s+demo|step[- ]by[- ]step\s+demo)\b)',
        re.I,
    ),
}

_QUALIFIER_CUE_RE = re.compile(
    r'(?:\b(?:large|small|full|subset|subsample|dev|development|validation|train|training|'
    r'test|holdout|in[- ]domain|out[- ]of[- ]domain|internal|external)\b|'
    r'大测试集|小测试集|子集|全量|训练集|测试集|验证集|开发集|域内|域外)',
    re.I,
)
_NUMERIC_CUE_RE = re.compile(r'(?:\d+(?:,\d{3})+|\d+(?:\.\d+)?\s*%|\b(?:accuracy|f1|precision|recall|samples?|pairs?)\b|准确率|样本)', re.I)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def valid_task_id(task_id: Any) -> bool:
    return isinstance(task_id, str) and bool(TASK_ID_RE.fullmatch(task_id))


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _safe_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return copy.deepcopy(default)
    try:
        return json.loads(raw)
    except ValueError:
        return copy.deepcopy(default)


def _load_repro_expert_module():
    """Safely load scientific-reproducibility-expert without mutating sys.path."""
    existing = sys.modules.get(_REPRO_EXPERT_MODULE_NAME)
    if existing is not None:
        return existing
    if not REPRO_EXPERT_PATH.is_file():
        raise FileNotFoundError(f'Scientific Reproducibility Expert 模块不存在：{REPRO_EXPERT_PATH}')
    spec = importlib.util.spec_from_file_location(_REPRO_EXPERT_MODULE_NAME, str(REPRO_EXPERT_PATH))
    if spec is None or spec.loader is None:
        raise ImportError(f'无法创建可复现性专家模块规范：{REPRO_EXPERT_PATH}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[_REPRO_EXPERT_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_REPRO_EXPERT_MODULE_NAME, None)
        raise
    return module


def _call_adapted(func: Any, **candidates: Any) -> Any:
    """Invoke a lazily imported callable matching its declared parameters safely."""
    sig = inspect.signature(func)
    params = sig.parameters
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_var_kw:
        return func(**candidates)

    kwargs: dict[str, Any] = {}
    positional_args: list[Any] = []
    aliases = {
        'doc': 'document',
        'input': 'document',
        'input_doc': 'document',
        'review_result': 'review',
        'facts': 'computed_facts',
        'facts_bundle': 'computed_facts',
    }
    for name, param in params.items():
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            continue
        source_key = name if name in candidates else aliases.get(name)
        if source_key and source_key in candidates and candidates[source_key] is not None:
            if param.kind == inspect.Parameter.POSITIONAL_ONLY:
                positional_args.append(candidates[source_key])
            else:
                kwargs[name] = candidates[source_key]
        elif param.default is inspect.Parameter.empty:
            if source_key and source_key in candidates:
                if param.kind == inspect.Parameter.POSITIONAL_ONLY:
                    positional_args.append(candidates[source_key])
                else:
                    kwargs[name] = candidates[source_key]
    return func(*positional_args, **kwargs)


# =============================================================================
# A. Persistent SQLite WAL Task Store (`ResearchTaskStore`)
# =============================================================================
class ResearchTaskStore:
    """SQLite WAL persistent store for autonomous research tasks and checkpoints."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_TASK_DB_PATH).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS agent_tasks (
                    task_id TEXT PRIMARY KEY,
                    goal TEXT NOT NULL,
                    manuscript_title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    error TEXT,
                    allow_model INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    elapsed_ms INTEGER NOT NULL DEFAULT 0
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_agent_tasks_updated ON agent_tasks(updated_at DESC)'
            )

    @staticmethod
    def _sanitize_results_for_public(results: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in results.items() if not str(k).startswith('_')}

    @classmethod
    def _row_to_task(cls, row: sqlite3.Row, *, include_internal: bool = False) -> dict[str, Any]:
        raw = dict(row)
        plan = _safe_loads(raw.pop('plan_json', None), {})
        full_results = _safe_loads(raw.pop('results_json', None), {})
        if not isinstance(full_results, dict):
            full_results = {}
        results = full_results if include_internal else cls._sanitize_results_for_public(full_results)
        steps = plan.get('steps') if isinstance(plan, dict) and isinstance(plan.get('steps'), list) else []
        completed_steps = sum(1 for s in steps if isinstance(s, dict) and s.get('status') == 'completed')
        pending_steps = sum(1 for s in steps if isinstance(s, dict) and s.get('status') in ('pending', 'paused'))
        failed_steps = sum(1 for s in steps if isinstance(s, dict) and s.get('status') == 'failed')
        return {
            'task_id': raw['task_id'],
            'goal': raw['goal'],
            'manuscript_title': raw['manuscript_title'],
            'status': raw['status'],
            'plan': plan,
            'results': results,
            'mission_report': str(full_results.get('mission_report') or ''),
            'error': raw.get('error'),
            'allow_model': bool(raw.get('allow_model')),
            'created_at': raw['created_at'],
            'updated_at': raw['updated_at'],
            'elapsed_ms': int(raw.get('elapsed_ms') or 0),
            'progress': {
                'total_steps': len(steps),
                'completed_steps': completed_steps,
                'pending_steps': pending_steps,
                'failed_steps': failed_steps,
            },
        }

    def create_task(
        self,
        goal: str,
        manuscript_title: str,
        plan: dict[str, Any],
        *,
        allow_model: bool = False,
        task_id: str | None = None,
        status: str = 'planned',
        results: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if status not in VALID_TASK_STATUSES:
            raise ValueError(f'无效任务状态：{status}')
        tid = task_id or f'task_{uuid4().hex[:12]}'
        if not valid_task_id(tid):
            raise ValueError(f'无效任务 ID：{tid}')
        now = _utc_now()
        init_results = results if isinstance(results, dict) else {
            'steps': [],
            'summary': {},
            'mission_report': '',
            'resume_count': 0,
            'resumed_step_ids': [],
            'recomputed_completed_steps': 0,
        }
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO agent_tasks (
                    task_id, goal, manuscript_title, status, plan_json, results_json,
                    error, allow_model, created_at, updated_at, elapsed_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tid,
                    str(goal),
                    str(manuscript_title or '未命名稿件'),
                    status,
                    _canonical_json(plan),
                    _canonical_json(init_results),
                    None,
                    1 if allow_model else 0,
                    now,
                    now,
                    0,
                ),
            )
            row = conn.execute('SELECT * FROM agent_tasks WHERE task_id = ?', (tid,)).fetchone()
        return self._row_to_task(row)

    def get_task(self, task_id: str, *, include_internal: bool = False) -> dict[str, Any] | None:
        if not valid_task_id(task_id):
            raise ValueError('任务 ID 格式不正确')
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM agent_tasks WHERE task_id = ?', (task_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_task(row, include_internal=include_internal)

    def list_tasks(self, *, limit: int = 30, status: str | None = None) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 30), 200))
        if status is not None and status not in VALID_TASK_STATUSES:
            raise ValueError(f'无效状态筛选：{status}')
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    'SELECT * FROM agent_tasks WHERE status = ? ORDER BY updated_at DESC LIMIT ?',
                    (status, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM agent_tasks ORDER BY updated_at DESC LIMIT ?',
                    (safe_limit,),
                ).fetchall()
        return [self._row_to_task(row, include_internal=False) for row in rows]

    def update_task(
        self,
        task_id: str,
        *,
        status: str | None = None,
        plan: dict[str, Any] | None = None,
        results: dict[str, Any] | None = None,
        error: Any = ...,
        elapsed_ms: int | None = None,
    ) -> dict[str, Any]:
        if not valid_task_id(task_id):
            raise ValueError('任务 ID 格式不正确')
        if status is not None and status not in VALID_TASK_STATUSES:
            raise ValueError(f'无效任务状态：{status}')

        fields: list[str] = ['updated_at = ?']
        params: list[Any] = [_utc_now()]
        if status is not None:
            fields.append('status = ?')
            params.append(status)
        if plan is not None:
            fields.append('plan_json = ?')
            params.append(_canonical_json(plan))
        if results is not None:
            fields.append('results_json = ?')
            params.append(_canonical_json(results))
        if error is not ...:
            fields.append('error = ?')
            params.append(None if error is None else str(error))
        if elapsed_ms is not None:
            fields.append('elapsed_ms = ?')
            params.append(max(0, int(elapsed_ms)))

        params.append(task_id)
        with self._connect() as conn:
            cur = conn.execute(
                f'UPDATE agent_tasks SET {", ".join(fields)} WHERE task_id = ?',
                tuple(params),
            )
            if cur.rowcount == 0:
                raise ValueError(f'任务不存在：{task_id}')
            row = conn.execute('SELECT * FROM agent_tasks WHERE task_id = ?', (task_id,)).fetchone()
        return self._row_to_task(row, include_internal=False)

    def delete_task(self, task_id: str) -> bool:
        if not valid_task_id(task_id):
            raise ValueError('任务 ID 格式不正确')
        with self._connect() as conn:
            cur = conn.execute('DELETE FROM agent_tasks WHERE task_id = ?', (task_id,))
            return cur.rowcount > 0


# =============================================================================
# B. Dynamic Goal-Driven Research Planner (`plan_research_task`)
# =============================================================================
def analyze_document_profile(document: dict[str, Any]) -> dict[str, Any]:
    """Inspect manuscript & experiment structure without mutating document."""
    if not isinstance(document, dict):
        raise ValueError('document 必须为 JSON 对象')
    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    experiment = document.get('experiment') if isinstance(document.get('experiment'), dict) else {}
    paragraphs = manuscript.get('paragraphs') if isinstance(manuscript.get('paragraphs'), list) else []
    references = document.get('references') if isinstance(document.get('references'), list) else []

    table_count = 0
    source_files: set[str] = set()
    qualifier_para_hits = 0
    numeric_para_hits = 0

    for para in paragraphs:
        if not isinstance(para, dict):
            continue
        if para.get('kind') == 'table' or isinstance(para.get('table'), dict):
            table_count += 1
        src = para.get('source_path')
        if not src and isinstance(para.get('locator'), dict):
            src = para['locator'].get('source_path')
        if isinstance(src, str) and src.strip():
            source_files.add(src.strip())
        table = para.get('table')
        if isinstance(table, dict):
            for row in table.get('source_cells') or []:
                if isinstance(row, list):
                    for cell in row:
                        if isinstance(cell, dict) and isinstance(cell.get('source_path'), str) and cell['source_path'].strip():
                            source_files.add(cell['source_path'].strip())
        text = str(para.get('text') or '')
        if _QUALIFIER_CUE_RE.search(text):
            qualifier_para_hits += 1
        if _NUMERIC_CUE_RE.search(text):
            numeric_para_hits += 1

    test_rows = experiment.get('test_rows') if isinstance(experiment.get('test_rows'), list) else []
    train_ids = experiment.get('train_ids') if isinstance(experiment.get('train_ids'), list) else []
    reported_accuracy = experiment.get('reported_accuracy')

    title = str(manuscript.get('title') or '').strip() or '未命名稿件'
    sorted_files = sorted(source_files)
    return {
        'title': title,
        'paragraph_count': len(paragraphs),
        'table_count': table_count,
        'has_tables': table_count > 0,
        'test_row_count': len(test_rows),
        'train_id_count': len(train_ids),
        'has_reported_accuracy': reported_accuracy is not None,
        'has_experiment': bool(test_rows or train_ids or reported_accuracy is not None),
        'reference_count': len(references),
        'has_references': len(references) > 0,
        'source_file_count': len(sorted_files),
        'source_files': sorted_files[:20],
        'has_multi_file_source': len(sorted_files) > 1,
        'qualifier_cue_paragraphs': qualifier_para_hits,
        'has_qualifier_signals': qualifier_para_hits > 0,
        'numeric_cue_paragraphs': numeric_para_hits,
        'has_numeric_signals': numeric_para_hits > 0,
    }


def _detect_goal_intents(goal: str) -> list[str]:
    intents: list[str] = []
    for name, pattern in _INTENT_PATTERNS.items():
        if pattern.search(goal):
            intents.append(name)
    return intents


def _build_step_reason(tool_name: str, intents: list[str], profile: dict[str, Any], allow_model: bool) -> str:
    if tool_name == 'deterministic_audit':
        return (
            f"建立轨道 A 确定性事实基线（覆盖 {profile['paragraph_count']} 段正文、"
            f"{profile['table_count']} 张表格、{profile['reference_count']} 条引文与 5 类规则角色）。"
        )
    if tool_name == 'computed_facts':
        if profile['has_experiment']:
            return (
                f"针对目标中的统计/复算关注，对 {profile['test_row_count']} 条测试记录与 "
                f"{profile['train_id_count']} 条训练 ID 执行精确有理数复算与泄漏交集核验。"
            )
        return '按统计与样本量核查目标执行只读事实复算校验并锚定 facts_hash（诚实披露未附逐行 CSV）。'
    if tool_name == 'qualifier_disambiguation':
        return (
            f"在全稿 {profile['qualifier_cue_paragraphs']} 处含划分/规模信号段落及数值冲突锚点上运行 "
            'scientific-reproducibility-expert，识别 large/small、full/subset 等成对限定词以防误报。'
        )
    if tool_name == 'citation_metadata_audit':
        if profile['has_references']:
            return (
                f"对稿件登记的 {profile['reference_count']} 条参考文献运行 AcademicCitationConnector "
                '离线格式规范化、抗 SSRF 白名单校验与本地缓存元数据核对（0 外部网络请求）。'
            )
        return '执行引文元数据离线核查与抗 SSRF 校验管道检查（当前结构化 references 清单为 0 条，诚实记录缺口）。'
    if tool_name == 'submission_readiness':
        return (
            f"面向投稿前自查目标，结合 {profile['source_file_count'] or 1} 份来源文件与规则执行覆盖，"
            '逐项计算 12 维投稿前就绪度体检清单与分母口径。'
        )
    if tool_name == 'consistency_impact':
        return (
            f"当前稿件含 {profile['table_count']} 张表格与 {profile['source_file_count'] or 1} 份源码文件，"
            '追踪已检出冲突在正文段落、表格单元与跨文件引用间的联动影响范围。'
        )
    if tool_name == 'rebuttal_preview':
        return '汇总本轮确定性工单与逐字证据锚点，预生成逐点审稿回复信草稿（未决项显式标注待作者补证）。'
    if tool_name == 'react_deep_investigation':
        mode_hint = '已获显式授权，启用模型推理并受 VerbatimEvidenceRail 护栏审计' if allow_model else '默认离线确定性调查（allow_model=False，0 模型调用）'
        return f'调用 openJiuwen ReAct 调查员对最高优先级未决工单执行逐字上下文核验与反证检索（{mode_hint}）。'
    return TOOL_CATALOG[tool_name]['summary_hint']


def plan_research_task(
    goal: str,
    document: dict[str, Any],
    *,
    allow_model: bool = False,
) -> dict[str, Any]:
    """Analyze natural-language goal & document structure to build a tailored Execution DAG."""
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError('任务目标 goal 不能为空。')
    goal_clean = goal.strip()
    if len(goal_clean) > 1000:
        raise ValueError('任务目标 goal 不能超过 1000 字。')
    if not isinstance(allow_model, bool):
        raise ValueError('allow_model 必须为布尔值。')

    profile = analyze_document_profile(document)
    intents = _detect_goal_intents(goal_clean)

    selected: list[str] = ['deterministic_audit']

    def add_tool(name: str) -> None:
        if name not in selected and name in TOOL_CATALOG:
            selected.append(name)

    if 'checkpoint_demo' in intents and len(intents) == 1:
        # Dedicated 4-step checkpoint showcase DAG for pause/resume demonstration
        add_tool('computed_facts')
        add_tool('qualifier_disambiguation')
        if profile['has_references']:
            add_tool('citation_metadata_audit')
        add_tool('rebuttal_preview')
    elif intents:
        if 'stats_repro' in intents:
            add_tool('computed_facts')
            add_tool('qualifier_disambiguation')
            if 'consistency' in intents:
                add_tool('consistency_impact')
        if 'submission' in intents:
            add_tool('submission_readiness')
            add_tool('citation_metadata_audit')
            if profile['has_tables'] or profile['has_multi_file_source'] or 'consistency' in intents:
                add_tool('consistency_impact')
            if 'rebuttal' in intents or re.search(r'(回复|准备|全量|12\s*维|十二维)', goal_clean, re.I):
                add_tool('rebuttal_preview')
        if 'citation' in intents:
            add_tool('citation_metadata_audit')
        if 'consistency' in intents:
            add_tool('consistency_impact')
            if profile['has_qualifier_signals'] or profile['has_tables']:
                add_tool('qualifier_disambiguation')
        if 'rebuttal' in intents:
            add_tool('rebuttal_preview')
        if 'deep_investigate' in intents:
            if (profile['has_tables'] or profile['has_multi_file_source']) and 'citation' in intents:
                add_tool('consistency_impact')
            add_tool('react_deep_investigation')
        if 'checkpoint_demo' in intents and len(selected) < 4:
            for extra in ('computed_facts', 'qualifier_disambiguation', 'submission_readiness', 'rebuttal_preview'):
                add_tool(extra)
                if len(selected) >= 4:
                    break
    else:
        # Document-driven adaptive default plan when no specialized keyword matched
        if profile['has_experiment']:
            add_tool('computed_facts')
        if profile['has_qualifier_signals'] or profile['has_tables']:
            add_tool('qualifier_disambiguation')
        if profile['has_references']:
            add_tool('citation_metadata_audit')
        add_tool('submission_readiness')
        if profile['has_multi_file_source'] or profile['has_tables']:
            add_tool('consistency_impact')

    # Sort selected tools into canonical topological execution order
    selected.sort(key=lambda t: TOOL_CATALOG[t]['order'])

    tool_to_step_id: dict[str, str] = {
        tool_name: f'step_{idx}' for idx, tool_name in enumerate(selected, 1)
    }

    steps: list[dict[str, Any]] = []
    root_id = tool_to_step_id['deterministic_audit']

    for tool_name in selected:
        step_id = tool_to_step_id[tool_name]
        meta = TOOL_CATALOG[tool_name]
        deps: list[str] = []
        if tool_name == 'deterministic_audit':
            deps = []
        elif tool_name == 'computed_facts':
            deps = [root_id]
        elif tool_name == 'qualifier_disambiguation':
            deps = [root_id]
            if 'computed_facts' in tool_to_step_id:
                deps.append(tool_to_step_id['computed_facts'])
        elif tool_name == 'citation_metadata_audit':
            deps = [root_id]
        elif tool_name == 'submission_readiness':
            deps = [root_id]
        elif tool_name == 'consistency_impact':
            deps = [root_id]
            if 'qualifier_disambiguation' in tool_to_step_id:
                deps.append(tool_to_step_id['qualifier_disambiguation'])
        elif tool_name == 'rebuttal_preview':
            predecessors = [
                tool_to_step_id[t]
                for t in selected
                if TOOL_CATALOG[t]['order'] < meta['order'] and t != 'deterministic_audit'
            ]
            deps = predecessors[-3:] if predecessors else [root_id]
        elif tool_name == 'react_deep_investigation':
            predecessors = [
                tool_to_step_id[t]
                for t in selected
                if TOOL_CATALOG[t]['order'] < meta['order'] and t != 'deterministic_audit'
            ]
            deps = predecessors[-2:] if predecessors else [root_id]

        steps.append({
            'step_id': step_id,
            'tool_name': tool_name,
            'title': meta['title'],
            'reason': _build_step_reason(tool_name, intents, profile, allow_model),
            'depends_on': deps,
            'status': 'pending',
            'track': meta['track'],
            'requires_model_consent': bool(meta['track'] == 'B_agent' and allow_model),
        })

    intent_labels = {
        'stats_repro': '统计与样本复现',
        'submission': '投稿前全维体检',
        'citation': '引文元数据核查',
        'rebuttal': '回复信草拟',
        'consistency': '一致性影响分析',
        'deep_investigate': '证据与反证深查',
        'checkpoint_demo': 'WAL 断点暂停/恢复',
    }
    intent_text = '、'.join(intent_labels.get(i, i) for i in intents) if intents else '按稿件结构自适应组合'
    rationale = (
        f"识别意图：[{intent_text}]；稿件特征：段落 {profile['paragraph_count']}、表格 {profile['table_count']}、"
        f"实验行 {profile['test_row_count']}、引文 {profile['reference_count']}、来源文件 {profile['source_file_count'] or 1}。"
        f"据此动态编排 {len(steps)} 步执行 DAG（"
        + ' → '.join(s['tool_name'] for s in steps)
        + '）。'
    )

    return {
        'schema_version': PLAN_SCHEMA_VERSION,
        'goal': goal_clean,
        'manuscript_title': profile['title'],
        'allow_model': bool(allow_model),
        'detected_intents': intents,
        'document_profile': profile,
        'planner_rationale': rationale,
        'step_count': len(steps),
        'steps': steps,
        'epistemic_notice': PLANNER_EPISTEMIC_NOTICE,
    }


# =============================================================================
# C. Real Tool Executors (Lazy-Loaded, Zero Fake Data)
# =============================================================================
def _compact_anchor(raw: dict[str, Any], *, finding_id: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if finding_id:
        out['finding_id'] = finding_id
    for key in ('kind', 'ref', 'paragraph_id', 'label', 'source_path', 'table_id', 'cell'):
        val = raw.get(key)
        if val not in (None, ''):
            out[key] = val
    if raw.get('source_line_start') is not None:
        s, e = raw.get('source_line_start'), raw.get('source_line_end')
        out['source_lines'] = f'{s}-{e}' if e is not None and e != s else str(s)
    elif raw.get('source_lines') not in (None, ''):
        out['source_lines'] = str(raw['source_lines'])
    quote = raw.get('quote') or raw.get('context_quote') or raw.get('excerpt') or ''
    if isinstance(quote, str) and quote.strip():
        out['quote'] = re.sub(r'\s+', ' ', quote).strip()[:180]
    return out


def _strip_review_for_checkpoint(rev: dict[str, Any]) -> dict[str, Any]:
    """Keep full deterministic review payload minus bulky `input_snapshot` for compact WAL storage."""
    if not isinstance(rev, dict):
        return {}
    return {k: copy.deepcopy(v) for k, v in rev.items() if k != 'input_snapshot'}


def _hydrate_review(compact_rev: dict[str, Any] | None, document: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(compact_rev, dict) or not compact_rev:
        return None
    hydrated = copy.deepcopy(compact_rev)
    hydrated['input_snapshot'] = copy.deepcopy(document)
    return hydrated


def _exec_deterministic_audit(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from prototype.engine import review as run_review

    rev = run_review(document)
    ctx['review'] = rev
    findings = rev.get('findings') if isinstance(rev.get('findings'), list) else []
    confirmed = [f for f in findings if f.get('status') == 'confirmed']
    unverified = [f for f in findings if f.get('status') in ('unverified', 'needs_verification')]
    resolved = [f for f in findings if f.get('status') == 'resolved']

    anchors: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for f in findings:
        fid = str(f.get('id') or '')
        for a in f.get('anchors') or []:
            if not isinstance(a, dict):
                continue
            ca = _compact_anchor(a, finding_id=fid)
            key = (str(ca.get('finding_id') or ''), str(ca.get('paragraph_id') or ca.get('ref') or ''), str(ca.get('quote') or '')[:40])
            if key not in seen:
                seen.add(key)
                anchors.append(ca)
            if len(anchors) >= 14:
                break
        if len(anchors) >= 14:
            break

    open_count = len(confirmed) + len(unverified)
    summary = (
        f"轨道 A 规则审查完成：共检出 {len(findings)} 条工单"
        f"（已确认 {len(confirmed)} · 待核实 {len(unverified)} · 已解决 {len(resolved)}），"
        f"当前建议「{rev.get('decision', '待核查')}」。"
    )
    return {
        'findings_count': open_count,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'version': rev.get('version'),
            'decision': rev.get('decision'),
            'total_findings': len(findings),
            'confirmed': len(confirmed),
            'unverified': len(unverified),
            'resolved': len(resolved),
            'input_hash': rev.get('input_hash'),
            'chain_head': (rev.get('integrity') or {}).get('chain_head'),
            'finding_ids': [f.get('id') for f in findings if isinstance(f, dict) and f.get('id')],
        },
    }


def _exec_computed_facts(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from prototype.computed_facts import compute_facts

    bundle = compute_facts(document)
    ctx['computed_facts'] = bundle
    facts = bundle.get('facts') if isinstance(bundle.get('facts'), list) else []
    by_id = {f['id']: f for f in facts if isinstance(f, dict) and isinstance(f.get('id'), str)}

    acc = by_id.get('accuracy') or {}
    overlap = by_id.get('split.overlap') or {}
    rep_cmp = by_id.get('accuracy.reported_comparison') or {}

    anomalies = 0
    if overlap.get('status') == 'confirmed':
        anomalies += 1
    if rep_cmp.get('status') == 'confirmed':
        anomalies += 1

    total_rows = int(acc.get('total_count') or 0)
    train_count = int(overlap.get('train_count') or 0)
    overlap_count = int(overlap.get('overlap_count') or 0)

    anchors = [
        {'kind': 'data', 'ref': 'experiment.test_rows', 'label': f'测试逐行记录 ({total_rows} 行)'},
        {'kind': 'data', 'ref': 'experiment.train_ids', 'label': f'训练样本清单 ({train_count} 条)'},
    ]
    if rep_cmp.get('reported_percent') is not None:
        anchors.append({
            'kind': 'data',
            'ref': 'experiment.reported_accuracy',
            'label': f"稿件报告准确率 {rep_cmp.get('reported_percent')}%",
        })

    if total_rows == 0:
        summary = (
            f"已完成只读事实复算校验（facts_hash={str(bundle.get('facts_hash') or '')[:12]}）："
            '当前稿件未随附逐行 test_rows CSV，样本交集与准确率比对诚实保持未验证状态（0 臆测）。'
        )
    else:
        pct = acc.get('percent')
        pct_str = f'{pct:.2f}%' if isinstance(pct, (int, float)) else '—'
        summary = (
            f"逐行精确复算 {total_rows} 条测试样本：准确率 {acc.get('exact_fraction')}（{pct_str}），"
            f"训练/测试 ID 重叠 {overlap_count} 条，报告准确率一致性状态={rep_cmp.get('status')}。"
        )

    return {
        'findings_count': anomalies,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'facts_hash': bundle.get('facts_hash'),
            'input_hash': bundle.get('input_hash'),
            'test_row_count': total_rows,
            'train_id_count': train_count,
            'overlap_count': overlap_count,
            'exact_accuracy_fraction': acc.get('exact_fraction'),
            'accuracy_percent': acc.get('percent'),
            'reported_comparison_status': rep_cmp.get('status'),
            'boundary': bundle.get('boundary'),
        },
    }


def _exec_qualifier_disambiguation(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    expert_mod = _load_repro_expert_module()
    detect_subset_qualifiers = expert_mod.detect_subset_qualifiers

    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    paragraphs = [
        p for p in (manuscript.get('paragraphs') or [])
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    para_by_id = {p['id']: p for p in paragraphs}

    rev = ctx.get('review') if isinstance(ctx.get('review'), dict) else None
    conflict_para_to_findings: dict[str, list[str]] = {}
    if rev:
        for f in rev.get('findings') or []:
            if not isinstance(f, dict):
                continue
            fid = str(f.get('id') or '')
            role = str(f.get('role') or '')
            if role in ('ledger', 'statistics', 'data') or 'conflict' in fid or 'count' in fid:
                for a in f.get('anchors') or []:
                    if not isinstance(a, dict):
                        continue
                    pid = a.get('paragraph_id') or (a.get('ref') if a.get('ref') in para_by_id else None)
                    if isinstance(pid, str) and pid in para_by_id:
                        conflict_para_to_findings.setdefault(pid, [])
                        if fid not in conflict_para_to_findings[pid]:
                            conflict_para_to_findings[pid].append(fid)

    # Scan conflict-linked paragraphs first, then any paragraph carrying qualifier/numeric cues
    ordered_pids: list[str] = list(conflict_para_to_findings.keys())
    seen_pids = set(ordered_pids)
    for p in paragraphs:
        pid = p['id']
        if pid in seen_pids:
            continue
        text = str(p.get('text') or '')
        if _QUALIFIER_CUE_RE.search(text):
            ordered_pids.append(pid)
            seen_pids.add(pid)

    paired_hits: list[dict[str, Any]] = []
    conflict_linked_hits = 0
    anchors: list[dict[str, Any]] = []

    for pid in ordered_pids:
        para = para_by_id[pid]
        text = str(para.get('text') or '')
        res = detect_subset_qualifiers(text)
        if not res.get('has_paired_qualifiers'):
            continue
        linked = conflict_para_to_findings.get(pid, [])
        if linked:
            conflict_linked_hits += 1
        pairs = res.get('paired_qualifiers') or []
        pair_summary = '；'.join(
            f"{p['phrases'][0]} vs {p['phrases'][1]}" for p in pairs
        )
        src_path = para.get('source_path') or (
            para['locator'].get('source_path') if isinstance(para.get('locator'), dict) else None
        )
        src_lines = para.get('source_lines')
        hit_item = {
            'paragraph_id': pid,
            'source_path': src_path,
            'source_lines': src_lines,
            'linked_finding_ids': linked,
            'paired_qualifiers': pairs,
            'distinct_counts_detected': any(p.get('distinct_counts_detected') for p in pairs),
            'guidance': res.get('disambiguation_guidance'),
        }
        paired_hits.append(hit_item)
        if len(anchors) < 12:
            anchor_entry: dict[str, Any] = {
                'kind': 'paragraph',
                'ref': pid,
                'paragraph_id': pid,
                'label': f'§{pid} 成对限定词：{pair_summary}',
                'quote': re.sub(r'\s+', ' ', text).strip()[:180],
            }
            if src_path:
                anchor_entry['source_path'] = src_path
            if src_lines:
                anchor_entry['source_lines'] = str(src_lines)
            if linked:
                anchor_entry['finding_id'] = linked[0]
            anchors.append(anchor_entry)

    ctx['qualifier_disambiguation'] = {
        'scanned_paragraphs': len(ordered_pids),
        'paired_hit_count': len(paired_hits),
        'conflict_linked_hits': conflict_linked_hits,
    }

    if paired_hits:
        first_desc = '；'.join(
            f"{h['paragraph_id']}({h['paired_qualifiers'][0]['phrases'][0]} vs {h['paired_qualifiers'][0]['phrases'][1]})"
            for h in paired_hits[:3]
        )
        summary = (
            f"扫描 {len(ordered_pids)} 个候选段落，识别出 {len(paired_hits)} 处成对子集限定词"
            f"（其中 {conflict_linked_hits} 处直接关联数值冲突工单：{first_desc}）。"
            '仅作口径消歧提示，不自动关闭轨道 A 工单。'
        )
    else:
        summary = (
            f"扫描 {len(ordered_pids)} 个候选段落，未检测到成对子集限定词（large/small、full/subset 等）；"
            '若存在同口径多值冲突，建议按常规规则工单核实。'
        )

    return {
        'findings_count': len(paired_hits),
        'anchors': anchors,
        'summary': summary,
        'details': {
            'expert_id': getattr(expert_mod, 'EXPERT_ID', 'scientific-reproducibility-expert'),
            'scanned_paragraphs': len(ordered_pids),
            'conflict_paragraphs_checked': len(conflict_para_to_findings),
            'paired_hit_count': len(paired_hits),
            'conflict_linked_hits': conflict_linked_hits,
            'hits': paired_hits[:10],
            'epistemic_notice': getattr(expert_mod, 'EPISTEMIC_BOUNDARY_QUALIFIERS', ''),
        },
    }


def _exec_citation_metadata_audit(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from prototype.connector_probe import run_connector_sandbox

    refs = document.get('references') if isinstance(document.get('references'), list) else []
    audited: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    counts = {
        'total': len(refs),
        'verified_cache': 0,
        'format_valid_offline': 0,
        'mismatch': 0,
        'anti_ssrf_blocked': 0,
        'invalid_format': 0,
        'missing_identifier': 0,
    }

    for ref in refs:
        if not isinstance(ref, dict):
            continue
        rid = str(ref.get('id') or '').strip() or 'R?'
        pid = str(ref.get('paragraph_id') or '').strip()
        doi = str(ref.get('doi') or '').strip()
        arxiv_id = str(ref.get('arxiv_id') or '').strip()
        raw_id = doi or arxiv_id

        if not raw_id:
            counts['missing_identifier'] += 1
            entry = {
                'ref_id': rid,
                'paragraph_id': pid or None,
                'status': 'missing_identifier',
                'format_valid': False,
                'anti_ssrf_triggered': False,
                'message': f'参考文献 {rid} 缺少 DOI 或 arXiv 标识符。',
            }
            audited.append(entry)
            if len(anchors) < 12:
                anchors.append({
                    'kind': 'reference',
                    'ref': rid,
                    'paragraph_id': pid or None,
                    'label': f'引文 {rid} · 缺少 DOI/arXiv',
                    'quote': str(ref.get('title') or ref.get('excerpt') or '')[:140],
                })
            continue

        year_opt = None
        if ref.get('year') is not None:
            try:
                year_opt = int(ref['year'])
            except (TypeError, ValueError):
                year_opt = None

        probe = run_connector_sandbox({
            'provider': 'crossref' if doi else 'arxiv',
            'identifier': raw_id,
            'expected_title': ref.get('title') or '',
            'expected_year': year_opt,
        })

        if probe.get('blocked'):
            if probe.get('anti_ssrf_triggered'):
                counts['anti_ssrf_blocked'] += 1
                eff_status = 'anti_ssrf_blocked'
            else:
                counts['invalid_format'] += 1
                eff_status = 'invalid_format'
        elif probe.get('status') == 'mismatch':
            counts['mismatch'] += 1
            eff_status = 'metadata_mismatch'
        elif probe.get('status') == 'not_found':
            counts['format_valid_offline'] += 1
            eff_status = 'format_valid_offline'
        else:
            counts['verified_cache'] += 1
            eff_status = 'verified_cache'

        entry = {
            'ref_id': rid,
            'paragraph_id': pid or None,
            'identifier': raw_id,
            'normalized_identifier': probe.get('normalized_identifier'),
            'provider': probe.get('provider'),
            'status': eff_status,
            'format_valid': not bool(probe.get('blocked')),
            'anti_ssrf_triggered': bool(probe.get('anti_ssrf_triggered')),
            'mismatched_fields': probe.get('mismatched_fields') or [],
            'external_network_calls': 0,
            'message': probe.get('message'),
        }
        audited.append(entry)
        if len(anchors) < 12:
            anchors.append({
                'kind': 'reference',
                'ref': rid,
                'paragraph_id': pid or None,
                'label': f"引文 {rid} · {eff_status} ({probe.get('normalized_identifier') or raw_id})",
                'quote': str(ref.get('title') or raw_id)[:140],
            })

    issue_count = (
        counts['missing_identifier']
        + counts['invalid_format']
        + counts['anti_ssrf_blocked']
        + counts['mismatch']
    )
    if counts['total'] == 0:
        summary = (
            '离线引文管道检查完成：当前稿件结构化 references 为 0 条（未发起外部联网查询，'
            'AcademicCitationConnector 防 SSRF 白名单就绪）。'
        )
    else:
        summary = (
            f"离线核查 {counts['total']} 条参考文献（0 外网请求）：缓存命中 {counts['verified_cache']}、"
            f"防 SSRF 格式合规待联网核验 {counts['format_valid_offline']}、缺标识符 {counts['missing_identifier']}、"
            f"异常/阻断 {counts['invalid_format'] + counts['anti_ssrf_blocked'] + counts['mismatch']}。"
        )

    return {
        'findings_count': issue_count,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'counts': counts,
            'external_network_calls': 0,
            'items': audited[:20],
            'epistemic_notice': '仅执行本地格式规范化、抗 SSRF 防护与离线缓存核对，未联网抓取亦不证明全文支持。',
        },
    }


def _exec_submission_readiness(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    rev = ctx.get('review')
    if not isinstance(rev, dict):
        from prototype.engine import review as run_review
        rev = run_review(document)
        ctx['review'] = rev

    # Prefer dedicated V5 prototype.submission_readiness when available
    try:
        mod = importlib.import_module('prototype.submission_readiness')
        evaluator = getattr(mod, 'evaluate_submission_readiness', None)
        if callable(evaluator):
            raw = _call_adapted(evaluator, document=document, review=rev, computed_facts=ctx.get('computed_facts'))
            if isinstance(raw, dict):
                dims = raw.get('dimensions') or raw.get('checks') or raw.get('items') or []
                dim_list = dims if isinstance(dims, list) else []
                raw_sum = raw.get('summary') if isinstance(raw.get('summary'), dict) else {}
                ok_states = ('pass', 'passed', 'clear', 'ready', 'ok', 'not_applicable')
                attention = sum(
                    1 for d in dim_list
                    if isinstance(d, dict) and str(d.get('status') or '').lower() not in ok_states
                )
                pass_n = int(raw_sum.get('pass_count') or sum(1 for d in dim_list if isinstance(d, dict) and d.get('status') == 'pass'))
                attn_n = int(raw_sum.get('attention_count') or sum(1 for d in dim_list if isinstance(d, dict) and d.get('status') == 'attention'))
                miss_n = int(raw_sum.get('missing_declaration_count') or sum(1 for d in dim_list if isinstance(d, dict) and d.get('status') == 'missing_declaration'))
                anchors: list[dict[str, Any]] = []
                for d in dim_list:
                    if not isinstance(d, dict):
                        continue
                    ev_anchors = d.get('evidence_anchors') if isinstance(d.get('evidence_anchors'), list) else []
                    first_ev = ev_anchors[0] if ev_anchors and isinstance(ev_anchors[0], dict) else {}
                    anchors.append({
                        'kind': str(first_ev.get('kind') or 'readiness'),
                        'ref': str(first_ev.get('ref') or d.get('id') or 'dim'),
                        'paragraph_id': first_ev.get('paragraph_id'),
                        'label': f"{d.get('title') or d.get('id')} · {d.get('status_label') or d.get('status')}",
                        'quote': str(first_ev.get('quote') or d.get('detail') or '')[:160],
                    })
                    if len(anchors) >= 12:
                        break
                summary = (
                    f"已完成 {len(dim_list)} 维投稿前就绪度体检：通过 {pass_n}/{len(dim_list)}、"
                    f"待修订 {attn_n}、未检出声明 {miss_n}（仅作自查补齐，不预测录用）。"
                )
                return {
                    'findings_count': attention,
                    'anchors': anchors,
                    'summary': summary,
                    'details': {
                        'source_module': 'prototype.submission_readiness',
                        'fallback_used': False,
                        'dimension_count': len(dim_list),
                        'pass_count': pass_n,
                        'attention_count': attn_n,
                        'missing_declaration_count': miss_n,
                        'raw_summary': raw_sum,
                        'dimensions': dim_list[:12],
                    },
                }
    except (ImportError, ModuleNotFoundError):
        pass

    # Deterministic fallback backed by real prototype.insights.build_insights
    from prototype.insights import build_insights

    insights = build_insights(document, rev)
    findings = rev.get('findings') if isinstance(rev.get('findings'), list) else []
    profile = analyze_document_profile(document)
    by_role: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        if isinstance(f, dict):
            by_role.setdefault(str(f.get('role') or ''), []).append(f)

    def _role_state(role_key: str) -> str:
        items = by_role.get(role_key) or []
        if any(f.get('status') == 'confirmed' for f in items):
            return 'action_required'
        if any(f.get('status') in ('unverified', 'needs_verification') for f in items):
            return 'needs_verification'
        return 'clear'

    role_cov = (insights.get('coverage') or {}).get('role_coverage')
    metrics = insights.get('metrics') if isinstance(insights.get('metrics'), dict) else {}
    anchored_cov = metrics.get('anchored_coverage')
    source_cov = metrics.get('source_linked_coverage')
    high_open = sum(1 for f in findings if f.get('severity') == 'high' and f.get('status') not in ('resolved', 'clear'))

    dimensions = [
        {'id': 'dim_01_data_split', 'title': '训练/测试划分独立性', 'status': _role_state('data'), 'detail': f"训练 {profile['train_id_count']} / 测试 {profile['test_row_count']}"},
        {'id': 'dim_02_stat_recompute', 'title': '统计指标有理数复算', 'status': _role_state('statistics'), 'detail': '核对报告准确率与逐行记录'},
        {'id': 'dim_03_claim_scope', 'title': '结论适用边界声明', 'status': _role_state('scope'), 'detail': f"claim_scope={document.get('manuscript', {}).get('claim_scope', 'unspecified')}"},
        {'id': 'dim_04_references', 'title': '参考文献与 DOI 覆盖', 'status': _role_state('references') if profile['has_references'] else 'needs_verification', 'detail': f"结构化引文 {profile['reference_count']} 条"},
        {'id': 'dim_05_numeric_ledger', 'title': '正文与表格数值账本一致', 'status': _role_state('ledger'), 'detail': f"表格 {profile['table_count']} 张，正文 {profile['paragraph_count']} 段"},
        {'id': 'dim_06_high_severity', 'title': '高优先级未决工单清零', 'status': 'action_required' if high_open else 'clear', 'detail': f'高风险未决 {high_open} 条'},
        {'id': 'dim_07_role_coverage', 'title': '五类确定性规则执行覆盖', 'status': 'clear' if role_cov == 1.0 else 'needs_verification', 'detail': f'role_coverage={role_cov}'},
        {'id': 'dim_08_anchor_binding', 'title': '工单逐字锚点可定位率', 'status': 'clear' if (anchored_cov or 0) >= 0.99 else 'needs_verification', 'detail': f'anchored_coverage={anchored_cov}'},
        {'id': 'dim_09_source_provenance', 'title': '多文件源码行号/页码溯源', 'status': 'clear' if (source_cov or 0) > 0 else 'needs_verification', 'detail': f"来源文件 {profile['source_file_count']} 份 · source_linked={source_cov}"},
        {'id': 'dim_10_table_structure', 'title': '结构化实验表格提取完整性', 'status': 'clear' if profile['has_tables'] else 'needs_verification', 'detail': f"已提取结构化表格 {profile['table_count']} 张"},
        {'id': 'dim_11_experiment_csv', 'title': '逐行实验记录可复算支撑', 'status': 'clear' if profile['test_row_count'] > 0 else 'needs_verification', 'detail': f"test_rows={profile['test_row_count']}"},
        {'id': 'dim_12_rebuttal_ready', 'title': '作者核查依据与哈希链锚定', 'status': 'clear' if (rev.get('integrity') or {}).get('chain_head') else 'needs_verification', 'detail': f"chain_head={str((rev.get('integrity') or {}).get('chain_head') or '')[:12]}"},
    ]

    clear_n = sum(1 for d in dimensions if d['status'] == 'clear')
    action_n = sum(1 for d in dimensions if d['status'] == 'action_required')
    verify_n = sum(1 for d in dimensions if d['status'] == 'needs_verification')

    anchors = [
        {'kind': 'readiness', 'ref': d['id'], 'label': f"{d['title']} · {d['status']}", 'quote': d['detail']}
        for d in dimensions if d['status'] != 'clear'
    ][:12]

    summary = (
        f"12 维投稿前体检完成（基于 insights 确定性口径）：通过 {clear_n}/12、"
        f"须处理 {action_n}/12、待核实 {verify_n}/12；仅作作者自查，不代表期刊录用标准。"
    )
    return {
        'findings_count': action_n + verify_n,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'source_module': 'prototype.insights (deterministic fallback)',
            'fallback_used': True,
            'dimension_count': len(dimensions),
            'clear_count': clear_n,
            'action_required_count': action_n,
            'needs_verification_count': verify_n,
            'dimensions': dimensions,
        },
    }


def _exec_consistency_impact(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    rev = ctx.get('review')
    if not isinstance(rev, dict):
        from prototype.engine import review as run_review
        rev = run_review(document)
        ctx['review'] = rev

    # Prefer dedicated V5 prototype.consistency_network when available
    try:
        mod = importlib.import_module('prototype.consistency_network')
        analyzer = getattr(mod, 'analyze_consistency_network', None)
        if callable(analyzer):
            raw = _call_adapted(analyzer, document=document, review=rev, computed_facts=ctx.get('computed_facts'))
            if isinstance(raw, dict):
                impact = raw.get('impact_network') if isinstance(raw.get('impact_network'), dict) else {}
                raw_sum = raw.get('summary') if isinstance(raw.get('summary'), dict) else {}
                nodes = impact.get('nodes') if isinstance(impact.get('nodes'), list) else (
                    raw.get('nodes') if isinstance(raw.get('nodes'), list) else []
                )
                edges = impact.get('edges') if isinstance(impact.get('edges'), list) else (
                    raw.get('edges') if isinstance(raw.get('edges'), list) else []
                )
                ordered_fids = impact.get('ordered_finding_ids') if isinstance(impact.get('ordered_finding_ids'), list) else []
                conflict_count = int(
                    raw_sum.get('conflict_claim_count')
                    or raw_sum.get('high_impact_findings')
                    or len(ordered_fids)
                    or 0
                )
                anchors: list[dict[str, Any]] = []
                # Prioritize finding/claim/paragraph nodes carrying concrete anchors
                priority_nodes = [
                    n for n in nodes
                    if isinstance(n, dict) and n.get('kind') in ('finding', 'paragraph', 'table', 'claim')
                ] or [n for n in nodes if isinstance(n, dict)]
                for n in priority_nodes[:12]:
                    anchors.append({
                        'kind': str(n.get('kind') or 'node'),
                        'ref': str(n.get('id') or n.get('paragraph_id') or 'node'),
                        'paragraph_id': n.get('paragraph_id'),
                        'finding_id': n.get('finding_id'),
                        'label': str(n.get('label') or n.get('title') or n.get('id') or 'node'),
                        'quote': str(n.get('quote') or n.get('detail') or n.get('value') or '')[:150],
                    })
                summary = (
                    f"科学一致性与影响网络分析完成：节点 {len(nodes)}、关系边 {len(edges)}、"
                    f"章节 {raw_sum.get('section_count', '—')}、主张 {raw_sum.get('claim_count', '—')} 条"
                    f"（冲突主张 {raw_sum.get('conflict_claim_count', 0)} · 高影响工单 {raw_sum.get('high_impact_findings', 0)}）。"
                )
                return {
                    'findings_count': conflict_count,
                    'anchors': anchors,
                    'summary': summary,
                    'details': {
                        'source_module': 'prototype.consistency_network',
                        'fallback_used': False,
                        'node_count': len(nodes),
                        'edge_count': len(edges),
                        'conflict_count': conflict_count,
                        'ordered_finding_ids': ordered_fids[:12],
                        'network_summary': raw_sum,
                    },
                }
    except (ImportError, ModuleNotFoundError):
        pass

    # Real deterministic fallback: cross-paragraph / table / multi-file blast-radius graph over findings
    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    paragraphs = [p for p in (manuscript.get('paragraphs') or []) if isinstance(p, dict) and p.get('id')]
    para_by_id = {p['id']: p for p in paragraphs}
    findings = [f for f in (rev.get('findings') or []) if isinstance(f, dict)]

    affected_files: set[str] = set()
    affected_paragraphs: set[str] = set()
    affected_tables: set[str] = set()
    chains: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []

    for f in findings:
        if f.get('status') in ('resolved', 'clear'):
            continue
        fid = str(f.get('id') or '')
        f_files: set[str] = set()
        f_paras: set[str] = set()
        f_tables: set[str] = set()
        for a in f.get('anchors') or []:
            if not isinstance(a, dict):
                continue
            pid = a.get('paragraph_id') or (a.get('ref') if a.get('ref') in para_by_id else None)
            if isinstance(pid, str) and pid in para_by_id:
                f_paras.add(pid)
                affected_paragraphs.add(pid)
                para = para_by_id[pid]
                if para.get('kind') == 'table' or isinstance(para.get('table'), dict):
                    f_tables.add(pid)
                    affected_tables.add(pid)
                src = a.get('source_path') or para.get('source_path') or (
                    para['locator'].get('source_path') if isinstance(para.get('locator'), dict) else None
                )
                if isinstance(src, str) and src.strip():
                    f_files.add(src.strip())
                    affected_files.add(src.strip())
            elif isinstance(a.get('source_path'), str) and a['source_path'].strip():
                f_files.add(a['source_path'].strip())
                affected_files.add(a['source_path'].strip())
        if f_paras or f_files:
            cross_file = len(f_files) > 1
            cross_table = bool(f_tables and len(f_paras) > len(f_tables))
            chains.append({
                'finding_id': fid,
                'status': f.get('status'),
                'severity': f.get('severity'),
                'paragraphs': sorted(f_paras),
                'tables': sorted(f_tables),
                'source_files': sorted(f_files),
                'cross_file': cross_file,
                'cross_table_prose': cross_table,
            })
            if len(anchors) < 12:
                anchors.append({
                    'kind': 'impact_chain',
                    'ref': fid,
                    'finding_id': fid,
                    'label': (
                        f"{fid} · 波及 {len(f_paras)} 段 / {len(f_tables)} 表 / {len(f_files) or 1} 文件"
                        + ('（跨正文与表格）' if cross_table else '')
                    ),
                    'quote': str(f.get('title') or fid)[:140],
                })

    cross_table_count = sum(1 for c in chains if c['cross_table_prose'])
    cross_file_count = sum(1 for c in chains if c['cross_file'])
    summary = (
        f"一致性影响分析完成（基于规则锚点图谱）：追踪到 {len(chains)} 条未决影响链，"
        f"波及 {len(affected_paragraphs)} 个段落、{len(affected_tables)} 张表格、{len(affected_files)} 份来源文件"
        f"（跨正文-表格冲突 {cross_table_count} 处 · 跨文件冲突 {cross_file_count} 处）。"
    )
    return {
        'findings_count': len(chains),
        'anchors': anchors,
        'summary': summary,
        'details': {
            'source_module': 'prototype.task_planner (anchor-graph deterministic fallback)',
            'fallback_used': True,
            'chain_count': len(chains),
            'affected_paragraph_count': len(affected_paragraphs),
            'affected_table_count': len(affected_tables),
            'affected_file_count': len(affected_files),
            'affected_files': sorted(affected_files),
            'cross_table_conflicts': cross_table_count,
            'cross_file_conflicts': cross_file_count,
            'chains': chains[:12],
        },
    }


def _exec_rebuttal_preview(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    from prototype.rebuttal_composer import compose_rebuttal_letter

    rev = ctx.get('review')
    if not isinstance(rev, dict):
        from prototype.engine import review as run_review
        rev = run_review(document)
        ctx['review'] = rev

    draft = compose_rebuttal_letter(rev, document, style='academic_zh')
    ds = draft.get('summary') if isinstance(draft.get('summary'), dict) else {}
    pending_count = int(ds.get('confirmed') or 0) + int(ds.get('needs_verification') or 0)
    raw_anchors = draft.get('anchors') if isinstance(draft.get('anchors'), list) else []
    anchors = [
        _compact_anchor(a) for a in raw_anchors[:12] if isinstance(a, dict)
    ]
    summary = (
        f"已确定性草拟逐点回复信 `{draft.get('filename')}`：涵盖 {ds.get('total', 0)} 条工单"
        f"（已解决 {ds.get('resolved', 0)} · 待作者补证 {pending_count}），绑定 {ds.get('anchors_count', 0)} 处逐字证据锚点。"
    )
    return {
        'findings_count': pending_count,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'filename': draft.get('filename'),
            'style': draft.get('style'),
            'summary': ds,
            'honesty_notice': draft.get('honesty_notice'),
            'preview_excerpt': str(draft.get('content') or '')[:700],
        },
    }


def _exec_react_deep_investigation(
    document: dict[str, Any],
    ctx: dict[str, Any],
    *,
    goal: str,
    allow_model: bool,
    experience_store: Any = None,
) -> dict[str, Any]:
    from prototype.jiuwen_investigator import investigate_workspace

    rev = ctx.get('review')
    if not isinstance(rev, dict):
        from prototype.engine import review as run_review
        rev = run_review(document)
        ctx['review'] = rev

    findings = [f for f in (rev.get('findings') or []) if isinstance(f, dict)]
    open_findings = [f for f in findings if f.get('status') not in ('resolved', 'clear')]
    open_findings.sort(
        key=lambda f: (
            0 if f.get('status') == 'confirmed' else 1,
            {'high': 0, 'medium': 1, 'low': 2}.get(str(f.get('severity') or ''), 3),
        )
    )
    top_finding_id = open_findings[0].get('id') if open_findings else None
    session = {'input': document, 'review': rev}
    res = investigate_workspace(
        goal[:900],
        session,
        finding_id=top_finding_id,
        allow_model=bool(allow_model),
        experience_store=experience_store,
    )

    citations = [c for c in (res.get('citations') or []) if isinstance(c, dict)]
    rejected = [c for c in (res.get('rejected_citations') or []) if isinstance(c, dict)]
    patches = [p for p in (res.get('patches') or []) if isinstance(p, dict)]
    rail_audit = res.get('rail_audit') if isinstance(res.get('rail_audit'), dict) else {}

    anchors = [
        _compact_anchor(c, finding_id=top_finding_id)
        for c in citations[:12]
    ]
    mode = str(res.get('mode') or 'local-deterministic-fallback')
    summary = (
        f"调查员完成核查（模式={mode} · 目标工单={top_finding_id or '全稿'}）："
        f"逐字引文通过 {len(citations)} 条、拦截 {len(rejected)} 条、补丁建议 {len(patches)} 项。"
    )
    return {
        'findings_count': len(open_findings),
        'anchors': anchors,
        'summary': summary,
        'details': {
            'mode': mode,
            'model': res.get('model'),
            'allow_model_requested': bool(allow_model),
            'target_finding_id': top_finding_id,
            'citations_verified': len(citations),
            'citations_rejected': len(rejected),
            'patches_count': len(patches),
            'rail_audit': rail_audit,
            'answer_excerpt': str(res.get('answer') or '')[:600],
        },
    }


def _dispatch_step_tool(
    tool_name: str,
    document: dict[str, Any],
    ctx: dict[str, Any],
    *,
    goal: str,
    allow_model: bool,
    experience_store: Any = None,
) -> dict[str, Any]:
    if tool_name == 'deterministic_audit':
        return _exec_deterministic_audit(document, ctx)
    if tool_name == 'computed_facts':
        return _exec_computed_facts(document, ctx)
    if tool_name == 'qualifier_disambiguation':
        return _exec_qualifier_disambiguation(document, ctx)
    if tool_name == 'citation_metadata_audit':
        return _exec_citation_metadata_audit(document, ctx)
    if tool_name == 'submission_readiness':
        return _exec_submission_readiness(document, ctx)
    if tool_name == 'consistency_impact':
        return _exec_consistency_impact(document, ctx)
    if tool_name == 'rebuttal_preview':
        return _exec_rebuttal_preview(document, ctx)
    if tool_name == 'react_deep_investigation':
        return _exec_react_deep_investigation(
            document, ctx, goal=goal, allow_model=allow_model, experience_store=experience_store,
        )
    raise ValueError(f'未知规划工具：{tool_name}')


# =============================================================================
# Markdown Mission Report Builder
# =============================================================================
def build_mission_report(task: dict[str, Any]) -> str:
    """Render an auditable Markdown mission report over real step results and anchors."""
    plan = task.get('plan') if isinstance(task.get('plan'), dict) else {}
    results = task.get('results') if isinstance(task.get('results'), dict) else {}
    steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
    step_records = results.get('steps') if isinstance(results.get('steps'), list) else []
    rec_by_id = {
        r['step_id']: r for r in step_records if isinstance(r, dict) and isinstance(r.get('step_id'), str)
    }

    status_labels = {
        'planned': '已规划',
        'running': '执行中',
        'paused': '已暂停（WAL 断点）',
        'completed': '已完成',
        'failed': '执行失败',
        'cancelled': '已取消',
        'pending': '待执行',
        'skipped': '已跳过',
    }
    task_status = str(task.get('status') or 'planned')
    lines = [
        f"# 论衡 LunHeng · 自主科研任务审计报告",
        '',
        f"- **任务编号**：`{task.get('task_id', '')}`",
        f"- **目标稿件**：{task.get('manuscript_title', '未命名稿件')}",
        f"- **研究任务目标**：{task.get('goal', '')}",
        f"- **任务状态**：{status_labels.get(task_status, task_status)}（`{task_status}`）",
        f"- **模型外发授权**：{'已显式授权（allow_model=True）' if task.get('allow_model') else '本地零模型离线确定性（allow_model=False · 0 LLM 调用）'}",
        f"- **累计真实耗时**：{int(task.get('elapsed_ms') or 0)} ms",
        f"- **断点恢复次数**：{int(results.get('resume_count') or 0)}（已完成步骤重算次数：{int(results.get('recomputed_completed_steps') or 0)}）",
        '',
        '## 一、动态规划依据（Execution DAG）',
        '',
        str(plan.get('planner_rationale') or ''),
        '',
        '| 步骤 | 工具 | 轨道 | 依赖 | 状态 | 发现/关注数 | 耗时 (ms) | 执行摘要 |',
        '| --- | --- | --- | --- | --- | ---: | ---: | --- |',
    ]

    for step in steps:
        sid = str(step.get('step_id') or '')
        rec = rec_by_id.get(sid) or {}
        st = str(step.get('status') or 'pending')
        deps = ', '.join(step.get('depends_on') or []) or '—'
        track = '轨道 A 确定性' if step.get('track') == 'A_deterministic' else '轨道 B Agent'
        fc = rec.get('findings_count', '—')
        ms = rec.get('elapsed_ms', '—')
        summ = str(rec.get('summary') or step.get('reason') or '').replace('|', '\\|')
        lines.append(
            f"| `{sid}` | `{step.get('tool_name', '')}` | {track} | {deps} | "
            f"{status_labels.get(st, st)} | {fc} | {ms} | {summ} |"
        )

    lines.extend(['', '## 二、分步真实证据与逐字锚点', ''])
    for step in steps:
        sid = str(step.get('step_id') or '')
        rec = rec_by_id.get(sid) or {}
        st = str(step.get('status') or 'pending')
        lines.append(f"### {sid} · {step.get('title', '')} (`{step.get('tool_name', '')}`)")
        lines.append(f"- **状态**：{status_labels.get(st, st)} · **规划理由**：{step.get('reason', '')}")
        if rec.get('summary'):
            lines.append(f"- **执行结论**：{rec['summary']}")
        if rec.get('error'):
            lines.append(f"- **异常信息**：`{rec['error']}`")
        anchors = rec.get('anchors') if isinstance(rec.get('anchors'), list) else []
        if anchors:
            lines.append('- **真实锚点摘录**：')
            for a in anchors[:8]:
                loc_parts = [
                    str(a.get('finding_id') or ''),
                    str(a.get('paragraph_id') or a.get('ref') or ''),
                    str(a.get('source_path') or ''),
                    f"L{a['source_lines']}" if a.get('source_lines') else '',
                ]
                loc = ' · '.join(p for p in loc_parts if p)
                label = str(a.get('label') or '').strip()
                quote = str(a.get('quote') or '').strip()
                bullet = f"  - `{loc}`" if loc else '  -'
                if label:
                    bullet += f' {label}'
                if quote:
                    bullet += f' — “{quote}”'
                lines.append(bullet)
        lines.append('')

    lines.extend([
        '## 三、认知边界与诚实声明',
        '',
        f'> {PLANNER_EPISTEMIC_NOTICE}',
        '',
    ])
    return '\n'.join(lines).strip() + '\n'


def _build_results_summary(plan: dict[str, Any], step_records: list[dict[str, Any]]) -> dict[str, Any]:
    steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
    completed = sum(1 for s in steps if s.get('status') == 'completed')
    pending = sum(1 for s in steps if s.get('status') in ('pending', 'paused'))
    failed = sum(1 for s in steps if s.get('status') == 'failed')
    skipped = sum(1 for s in steps if s.get('status') == 'skipped')
    cancelled = sum(1 for s in steps if s.get('status') == 'cancelled')
    total_anchors = sum(len(r.get('anchors') or []) for r in step_records if isinstance(r, dict))
    total_findings = sum(int(r.get('findings_count') or 0) for r in step_records if isinstance(r, dict) and r.get('status') == 'completed')
    return {
        'total_steps': len(steps),
        'completed_steps': completed,
        'pending_steps': pending,
        'failed_steps': failed,
        'skipped_steps': skipped,
        'cancelled_steps': cancelled,
        'total_findings_across_steps': total_findings,
        'total_anchors_collected': total_anchors,
    }


def _validate_pause_after_step(pause_after_step: Any) -> int | None:
    if pause_after_step is None or pause_after_step == '':
        return None
    if isinstance(pause_after_step, bool) or not isinstance(pause_after_step, int) or pause_after_step < 1:
        raise ValueError('pause_after_step 必须为正整数或 None。')
    return pause_after_step


def _run_plan_loop(
    store: ResearchTaskStore,
    task_id: str,
    plan: dict[str, Any],
    results_state: dict[str, Any],
    document: dict[str, Any],
    *,
    allow_model: bool,
    pause_after_step: int | None,
    retry_failed: bool,
    is_resume: bool,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Shared checkpointed DAG runner for both initial execution and WAL resume."""
    steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
    existing_records: dict[str, dict[str, Any]] = {}
    for rec in results_state.get('steps') or []:
        if isinstance(rec, dict) and isinstance(rec.get('step_id'), str):
            existing_records[rec['step_id']] = copy.deepcopy(rec)

    shared_in = results_state.get('_shared_context') if isinstance(results_state.get('_shared_context'), dict) else {}
    ctx: dict[str, Any] = {}
    hydrated_review = _hydrate_review(shared_in.get('review'), document)
    if hydrated_review is not None:
        ctx['review'] = hydrated_review
    if isinstance(shared_in.get('computed_facts'), dict):
        ctx['computed_facts'] = copy.deepcopy(shared_in['computed_facts'])

    if is_resume and retry_failed:
        for step in steps:
            if step.get('status') in ('failed', 'skipped', 'paused'):
                step['status'] = 'pending'

    executed_this_run: list[str] = []
    executed_count_this_run = 0
    paused_now = False
    paused_after_step_id: str | None = None
    first_error: str | None = None

    def _ordered_records() -> list[dict[str, Any]]:
        out = []
        for s in steps:
            sid = s['step_id']
            if sid in existing_records:
                out.append(existing_records[sid])
        return out

    def _persist(task_status: str, err: str | None = None) -> dict[str, Any]:
        ordered = _ordered_records()
        total_elapsed = sum(int(r.get('elapsed_ms') or 0) for r in ordered)
        results_state['steps'] = ordered
        results_state['summary'] = _build_results_summary(plan, ordered)
        results_state['paused_after_step_id'] = paused_after_step_id if task_status == 'paused' else None
        results_state['_shared_context'] = {
            'review': _strip_review_for_checkpoint(ctx['review']) if isinstance(ctx.get('review'), dict) else None,
            'computed_facts': ctx.get('computed_facts') if isinstance(ctx.get('computed_facts'), dict) else None,
        }
        snapshot_for_report = {
            'task_id': task_id,
            'goal': plan.get('goal', ''),
            'manuscript_title': plan.get('manuscript_title', '未命名稿件'),
            'status': task_status,
            'allow_model': allow_model,
            'elapsed_ms': total_elapsed,
            'plan': plan,
            'results': results_state,
        }
        results_state['mission_report'] = build_mission_report(snapshot_for_report)
        return store.update_task(
            task_id,
            status=task_status,
            plan=plan,
            results=results_state,
            error=err,
            elapsed_ms=total_elapsed,
        )

    step_status_by_id = {s['step_id']: s.get('status', 'pending') for s in steps}

    for idx, step in enumerate(steps):
        sid = step['step_id']
        cur_status = step.get('status', 'pending')

        # NEVER recompute already-completed steps!
        if cur_status == 'completed':
            step_status_by_id[sid] = 'completed'
            continue

        if cur_status in ('failed', 'skipped') and not retry_failed:
            step_status_by_id[sid] = cur_status
            continue

        # Verify DAG dependencies
        deps = step.get('depends_on') if isinstance(step.get('depends_on'), list) else []
        unmet = [d for d in deps if step_status_by_id.get(d) != 'completed']
        if unmet:
            step['status'] = 'skipped'
            step_status_by_id[sid] = 'skipped'
            existing_records[sid] = {
                'step_id': sid,
                'tool_name': step['tool_name'],
                'title': step['title'],
                'track': step['track'],
                'status': 'skipped',
                'elapsed_ms': 0,
                'findings_count': 0,
                'anchors': [],
                'summary': f"前置步骤未完成（{', '.join(unmet)}），已跳过本步骤。",
                'details': {'unmet_dependencies': unmet},
                'error': None,
                'execution_count': int((existing_records.get(sid) or {}).get('execution_count') or 0),
                'executed_at': _utc_now(),
            }
            _persist('running', first_error)
            continue

        # Execute the real tool with real wall-clock timing
        step['status'] = 'running'
        t0 = time.perf_counter()
        prev_exec_count = int((existing_records.get(sid) or {}).get('execution_count') or 0)
        try:
            tool_out = _dispatch_step_tool(
                step['tool_name'],
                document,
                ctx,
                goal=str(plan.get('goal') or ''),
                allow_model=allow_model,
                experience_store=experience_store,
            )
            elapsed = max(0, int(round((time.perf_counter() - t0) * 1000)))
            step['status'] = 'completed'
            step_status_by_id[sid] = 'completed'
            existing_records[sid] = {
                'step_id': sid,
                'tool_name': step['tool_name'],
                'title': step['title'],
                'track': step['track'],
                'status': 'completed',
                'elapsed_ms': elapsed,
                'findings_count': int(tool_out.get('findings_count') or 0),
                'anchors': tool_out.get('anchors') if isinstance(tool_out.get('anchors'), list) else [],
                'summary': str(tool_out.get('summary') or ''),
                'details': tool_out.get('details') if isinstance(tool_out.get('details'), dict) else {},
                'error': None,
                'execution_count': prev_exec_count + 1,
                'executed_at': _utc_now(),
            }
        except Exception as exc:
            elapsed = max(0, int(round((time.perf_counter() - t0) * 1000)))
            err_msg = f'{type(exc).__name__}: {exc}'
            if first_error is None:
                first_error = err_msg
            step['status'] = 'failed'
            step_status_by_id[sid] = 'failed'
            existing_records[sid] = {
                'step_id': sid,
                'tool_name': step['tool_name'],
                'title': step['title'],
                'track': step['track'],
                'status': 'failed',
                'elapsed_ms': elapsed,
                'findings_count': 0,
                'anchors': [],
                'summary': f'步骤执行异常：{err_msg}',
                'details': {},
                'error': err_msg,
                'execution_count': prev_exec_count + 1,
                'executed_at': _utc_now(),
            }

        executed_this_run.append(sid)
        executed_count_this_run += 1

        # Check if we should pause after this step with remaining pending steps
        has_remaining = any(s.get('status') == 'pending' for s in steps[idx + 1:])
        if pause_after_step is not None and executed_count_this_run >= pause_after_step and has_remaining:
            paused_now = True
            paused_after_step_id = sid
            for rem in steps[idx + 1:]:
                if rem.get('status') == 'pending':
                    rem['status'] = 'paused'
            break

        # Incremental WAL checkpoint after every step
        _persist('running', first_error)

    if is_resume:
        results_state['resume_count'] = int(results_state.get('resume_count') or 0) + 1
        prev_resumed = results_state.get('resumed_step_ids') if isinstance(results_state.get('resumed_step_ids'), list) else []
        results_state['resumed_step_ids'] = prev_resumed + executed_this_run
        results_state['last_resumed_step_ids'] = executed_this_run
        results_state['recomputed_completed_steps'] = 0

    if paused_now:
        final_status = 'paused'
    elif any(s.get('status') == 'failed' for s in steps):
        final_status = 'failed'
    else:
        final_status = 'completed'

    return _persist(final_status, first_error)


def execute_research_task(
    store: ResearchTaskStore,
    goal: str,
    document: dict[str, Any],
    *,
    allow_model: bool = False,
    pause_after_step: int | None = None,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Plan and execute a research task step-by-step with SQLite WAL persistence."""
    from prototype.engine import validate_input

    if not isinstance(store, ResearchTaskStore):
        raise ValueError('store 必须为 ResearchTaskStore 实例。')
    validate_input(document)
    pause_n = _validate_pause_after_step(pause_after_step)

    plan = plan_research_task(goal, document, allow_model=allow_model)
    created = store.create_task(
        plan['goal'],
        plan['manuscript_title'],
        plan,
        allow_model=allow_model,
        status='running',
    )
    results_state: dict[str, Any] = {
        'steps': [],
        'summary': {},
        'mission_report': '',
        'resume_count': 0,
        'resumed_step_ids': [],
        'last_resumed_step_ids': [],
        'recomputed_completed_steps': 0,
        'paused_after_step_id': None,
    }
    return _run_plan_loop(
        store,
        created['task_id'],
        plan,
        results_state,
        document,
        allow_model=allow_model,
        pause_after_step=pause_n,
        retry_failed=False,
        is_resume=False,
        experience_store=experience_store,
    )


def resume_research_task(
    store: ResearchTaskStore,
    task_id: str,
    document: dict[str, Any],
    *,
    retry_failed: bool = True,
    pause_after_step: int | None = None,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Resume a paused or failed research task from SQLite WAL with 0 recomputation of done steps."""
    from prototype.engine import validate_input

    if not isinstance(store, ResearchTaskStore):
        raise ValueError('store 必须为 ResearchTaskStore 实例。')
    if not isinstance(retry_failed, bool):
        raise ValueError('retry_failed 必须为布尔值。')
    pause_n = _validate_pause_after_step(pause_after_step)

    task = store.get_task(task_id, include_internal=True)
    if task is None:
        raise ValueError(f'任务不存在：{task_id}')
    if task['status'] == 'cancelled':
        raise ValueError('已取消的任务无法恢复，请重新规划新任务。')
    if task['status'] == 'completed':
        return store.get_task(task_id, include_internal=False)  # type: ignore[return-value]

    validate_input(document)
    plan = copy.deepcopy(task['plan'])
    results_state = copy.deepcopy(task['results'])

    # Un-pause paused steps back to pending so the runner executes them
    for step in plan.get('steps') or []:
        if step.get('status') == 'paused':
            step['status'] = 'pending'

    return _run_plan_loop(
        store,
        task_id,
        plan,
        results_state,
        document,
        allow_model=bool(task.get('allow_model')),
        pause_after_step=pause_n,
        retry_failed=retry_failed,
        is_resume=True,
        experience_store=experience_store,
    )


def cancel_research_task(store: ResearchTaskStore, task_id: str) -> dict[str, Any]:
    """Cancel a planned/running/paused/failed task cleanly in SQLite WAL."""
    if not isinstance(store, ResearchTaskStore):
        raise ValueError('store 必须为 ResearchTaskStore 实例。')
    task = store.get_task(task_id, include_internal=True)
    if task is None:
        raise ValueError(f'任务不存在：{task_id}')
    if task['status'] == 'completed':
        raise ValueError('已完成的任务记录为只读审计档案，不能取消。')
    if task['status'] == 'cancelled':
        return store.get_task(task_id, include_internal=False)  # type: ignore[return-value]

    plan = copy.deepcopy(task['plan'])
    results_state = copy.deepcopy(task['results'])
    for step in plan.get('steps') or []:
        if step.get('status') in ('pending', 'paused', 'running'):
            step['status'] = 'cancelled'

    ordered = results_state.get('steps') if isinstance(results_state.get('steps'), list) else []
    results_state['summary'] = _build_results_summary(plan, ordered)
    results_state['paused_after_step_id'] = None
    snapshot = {
        **task,
        'status': 'cancelled',
        'plan': plan,
        'results': results_state,
    }
    results_state['mission_report'] = build_mission_report(snapshot)
    return store.update_task(
        task_id,
        status='cancelled',
        plan=plan,
        results=results_state,
        error=task.get('error'),
        elapsed_ms=int(task.get('elapsed_ms') or 0),
    )


# =============================================================================
# D. Natural-Language Agent Command Router (`route_natural_command`)
# =============================================================================
def route_natural_command(query: str) -> dict[str, Any]:
    """Map natural Chinese/English commands into explainable, confirmation-aware actions."""
    q = str(query or '').strip()
    if not q:
        return {
            'matched': False,
            'query': '',
            'intent': None,
            'label': '',
            'action_type': None,
            'target_tab': None,
            'params': {},
            'requires_confirmation': False,
            'confidence': 0.0,
            'explanation': '请输入中文或英文自然语言指令，例如「加载 QASPER」「打开审稿回复信」或「规划统计与复现核查」。',
        }

    # 1. Version comparison (check before fixture loading so "对比 QASPER 版本" routes here!)
    if re.search(r'(对比|比较|版本对照|版本对比|compare\s+version|diff\s+session)', q, re.I):
        demo = 'qasper' if re.search(r'qasper', q, re.I) else None
        return {
            'matched': True,
            'query': q,
            'intent': 'compare_versions',
            'label': '对比 QASPER 修订前后版本' if demo else '打开版本差异对比面板',
            'action_type': 'compare_versions',
            'target_tab': 'history',
            'params': {'demo': demo} if demo else {},
            'requires_confirmation': False,
            'confidence': 0.95,
            'explanation': '切换到「复审记录」并定位跨版本差异对比引擎（只读对照，不覆盖当前稿件）。',
        }

    # 2. Load built-in real-source fixtures (replaces current workspace -> requires_confirmation=True)
    if re.search(r'(加载|载入|打开|切换|导入|load|open)\s*.*?(qasper|casimir|合成实验|示例)', q, re.I) or re.fullmatch(
        r'(?:qasper|casimir)(?:\s*(?:修复|修订|原稿|冲突))?', q, re.I
    ):
        if re.search(r'casimir', q, re.I):
            fid, title = 'casimir_original', '载入 CASIMIR 原稿（large/small 限定词边界）'
        elif re.search(r'(修复|修订|repaired)', q, re.I) and re.search(r'qasper', q, re.I):
            fid, title = 'qasper_repaired', '载入 QASPER 修复副本（定向复核闭环）'
        elif re.search(r'qasper', q, re.I):
            fid, title = 'qasper_mutated', '载入 QASPER 多文件 LaTeX 实稿（含探针冲突）'
        else:
            fid, title = 'synthetic_benchmark', '载入合成实验基准（含逐行 CSV 复算）'
        return {
            'matched': True,
            'query': q,
            'intent': 'load_fixture',
            'label': title,
            'action_type': 'load_fixture',
            'target_tab': 'review',
            'params': {'fixture_id': fid},
            'requires_confirmation': True,
            'confidence': 0.96,
            'explanation': f'将调用本地内置实稿夹具 `{fid}` 并自动发起轨道 A 确定性预审；会替换当前工作区稿件，需点击确认。',
        }

    # 3. Rebuttal letter studio
    if re.search(r'(审稿回复信|回复信|返修信|逐点回复|rebuttal|response\s+letter)', q, re.I) and not re.search(r'(规划|计划|任务|plan)', q, re.I):
        style = 'latex' if re.search(r'latex', q, re.I) else ('academic_en' if re.search(r'(英文|english)', q, re.I) else 'academic_zh')
        return {
            'matched': True,
            'query': q,
            'intent': 'open_rebuttal',
            'label': '打开审稿回复信工作台（逐点回复与 Diff）',
            'action_type': 'open_rebuttal_studio',
            'target_tab': 'review',
            'params': {'style': style},
            'requires_confirmation': False,
            'confidence': 0.95,
            'explanation': '基于当前已检出规则工单与逐字锚点确定性生成逐点回复信草稿（只读预览，0 模型调用）。',
        }

    # 4. Evolution A/B Regression Gate
    if re.search(r'(a\s*/?\s*b\s*回归|回归门禁|演进门禁|进化门禁|evolution\s*gate|ab[- ]?eval)', q, re.I):
        preset = 'unsafe_regression' if re.search(r'(拦截|攻击|越权|退化|unsafe)', q, re.I) else 'safe_qualifier'
        return {
            'matched': True,
            'query': q,
            'intent': 'run_evolution_ab_gate',
            'label': '运行自演进 A/B 回归门禁检验',
            'action_type': 'run_evolution_ab_gate',
            'target_tab': 'settings',
            'params': {'preset': preset},
            'requires_confirmation': True,
            'confidence': 0.96,
            'explanation': '跳转至「显示设置 / 自演进门禁」并在本地基准集上执行候选规则 A/B 回归门禁校验，需点击确认触发。',
        }

    # 5. Sandbox patch workbench
    if re.search(r'(沙盒试修|试修沙盒|在线试修|补丁沙盒|patch\s*(?:sandbox|studio|workbench)|dry[- ]?run\s+patch)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'open_patch_sandbox',
            'label': '打开在线沙盒试修工作台（Dry-Run Recheck）',
            'action_type': 'open_patch_studio',
            'target_tab': 'review',
            'params': {},
            'requires_confirmation': False,
            'confidence': 0.95,
            'explanation': '打开内存级沙盒试修窗口，验证改稿前后规则工单变化（不改写原稿、不自动关闭正式工单）。',
        }

    # 6. Ecosystem AgentRail / Connector Sandbox
    if re.search(r'(生态护栏|护栏沙盒|攻防沙盒|引文沙盒|ssrf\s*沙盒|rail\s*sandbox|connector\s*sandbox|openjiuwen\s*生态)', q, re.I):
        section = 'connector_sandbox' if re.search(r'(引文|connector|ssrf)', q, re.I) else 'rail_sandbox'
        return {
            'matched': True,
            'query': q,
            'intent': 'open_ecosystem_sandbox',
            'label': '查看 openJiuwen 生态护栏与抗 SSRF 沙盒',
            'action_type': 'open_ecosystem_sandbox',
            'target_tab': 'ecosystem',
            'params': {'section': section},
            'requires_confirmation': False,
            'confidence': 0.94,
            'explanation': '切换到「openJiuwen 生态」工作区并定位至实时 AgentRail / AcademicCitationConnector 攻防演练沙盒。',
        }

    # 7. Autonomous Research Task Planning & Execution
    if re.search(r'(规划|任务规划|执行任务|科研任务|全量体检|12\s*维体检|断点暂停|统计与复现|plan\s+(?:audit|task|research))', q, re.I):
        intents = _detect_goal_intents(q)
        template = intents[0] if intents else 'adaptive'
        return {
            'matched': True,
            'query': q,
            'intent': 'plan_research_task',
            'label': f'规划并执行自主科研任务：{q[:28]}' + ('…' if len(q) > 28 else ''),
            'action_type': 'plan_and_execute_task',
            'target_tab': 'workflow',
            'params': {'goal': q, 'template': template, 'allow_model': False},
            'requires_confirmation': True,
            'confidence': 0.95,
            'explanation': '切换到「作者复核任务 · 自主规划中心」，按目标动态生成执行 DAG 并以本地零模型模式执行（需点击确认）。',
        }

    # 8. WorkSwarm dual-track swarm
    if re.search(r'(双轨蜂群|协同蜂群|启动蜂群|workswarm|swarm)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'start_mock_swarm',
            'label': '定位并启动 WorkSwarm 离线双轨协同蜂群（0 费用）',
            'action_type': 'start_mock_swarm',
            'target_tab': 'workflow',
            'params': {'mock_mode': True},
            'requires_confirmation': True,
            'confidence': 0.92,
            'explanation': '切换到「作者复核任务」并以零费用离线模式启动 WorkSwarm 双轨蜂群引擎，需点击确认。',
        }

    # 9. ReAct Investigator drawer
    if re.search(r'(ai\s*调查员|打开调查员|react\s*调查|证据调查员|investigator)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'open_investigator',
            'label': '打开 openJiuwen ReAct 自主证据调查抽屉',
            'action_type': 'open_investigator',
            'target_tab': 'review',
            'params': {},
            'requires_confirmation': False,
            'confidence': 0.92,
            'explanation': '展开侧边 ReAct 调查抽屉，支持 7 只读工具与逐字护栏实时审计。',
        }

    # 10. Deterministic review trigger
    if re.search(r'(开始本机核查|开始证据预审|运行预审|重新预审|run\s+review)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'run_deterministic_review',
            'label': '执行轨道 A 确定性证据预审（0 密钥本地）',
            'action_type': 'run_deterministic_review',
            'target_tab': 'review',
            'params': {},
            'requires_confirmation': True,
            'confidence': 0.93,
            'explanation': '对当前工作区稿件执行 5 类本地确定性规则检查，需点击确认。',
        }

    # 11. Benchmark replay / Evidence graph / Quality overview navigation
    if re.search(r'(压测回放|基准回放|telemetry|benchmark)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'open_benchmark_replay',
            'label': '查看端到端压测与轨迹回放面板',
            'action_type': 'open_benchmark_replay',
            'target_tab': 'ecosystem',
            'params': {'section': 'benchmark_replay'},
            'requires_confirmation': False,
            'confidence': 0.9,
            'explanation': '切换到「openJiuwen 生态」并滚动至真实端到端压测回放视图。',
        }
    if re.search(r'(证据图谱|完整证据链|evidence\s+graph)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'open_tab',
            'label': '查看证据图谱与完整证据链',
            'action_type': 'open_tab',
            'target_tab': 'graph',
            'params': {},
            'requires_confirmation': False,
            'confidence': 0.9,
            'explanation': '切换到「证据图谱」查看规则工单、原稿锚点与作者决定关系图。',
        }
    if re.search(r'(质量总览|投稿清单|quality\s+overview)', q, re.I):
        return {
            'matched': True,
            'query': q,
            'intent': 'open_tab',
            'label': '查看质量总览与覆盖口径',
            'action_type': 'open_tab',
            'target_tab': 'overview',
            'params': {},
            'requires_confirmation': False,
            'confidence': 0.9,
            'explanation': '切换到「质量总览」查看五类规则执行覆盖与证据缺口。',
        }

    return {
        'matched': False,
        'query': q,
        'intent': None,
        'label': '',
        'action_type': None,
        'target_tab': None,
        'params': {},
        'requires_confirmation': False,
        'confidence': 0.0,
        'explanation': '未命中确定性 Agent 意图指令，可直接使用下方工作台搜索结果，或以「规划…」开头创建自定义科研核查任务。',
    }
